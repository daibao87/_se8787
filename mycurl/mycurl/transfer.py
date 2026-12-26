"""一次傳輸的完整流程：連線、送出請求、處理轉址、寫出結果。"""

import base64
import os
import re
import socket
import sys
from dataclasses import dataclass
from typing import Optional

from . import __version__, errors, http1
from .body import Body
from .connection import Clock, Connection, bypass_proxy, proxy_from_env
from .errors import CurlError
from .output import Progress
from .url import URL, parse_url

REDIRECTS = {301, 302, 303, 307, 308}
RETRY_STATUS = {408, 429, 500, 502, 503, 504}


@dataclass
class Request:
    """由命令列選項整理出來的請求內容，同一組選項的多個 URL 共用。"""

    method: str = "GET"
    custom_method: Optional[str] = None  # -X
    headers: tuple = ()  # [(名稱, 值或 None)]；None 代表移除預設標頭
    body: Optional[Body] = None
    credentials: Optional[tuple] = None  # (帳號, 密碼)
    cookie: str = ""  # -b "a=1" 直接給的字串
    user_agent: Optional[str] = None
    referer: Optional[str] = None
    accept: str = "*/*"


class RetryableStatus(CurlError):
    """收到暫時性錯誤狀態碼，而且還有重試次數。"""

    def __init__(self, status, retry_after):
        super().__init__(errors.HTTP_ERROR, f"HTTP error {status}")
        self.retry_after = retry_after


def basic_auth(user, password):
    token = f"{user}:{password or ''}".encode("utf-8", "surrogateescape")
    return "Basic " + base64.b64encode(token).decode()


class Transfer:
    def __init__(self, options, request, jar, output, header_file=None):
        self.options = options
        self.request = request
        self.jar = jar  # None 代表沒有啟用 cookie 引擎
        self.output = output
        self.header_file = header_file
        self.clock = Clock(options.max_time)
        self.stats = {
            "http_code": "000",
            "response_code": "000",
            "num_redirects": 0,
            "size_download": 0,
            "size_upload": 0,
            "size_header": 0,
            "url_effective": "",
            "content_type": "",
            "redirect_url": "",
            "remote_ip": "",
            "http_version": "0",
        }

    # ---- 顯示 ----

    def _info(self, message):
        if self.options.verbose:
            print(f"* {message}", file=sys.stderr)

    def _trace(self, prefix, raw):
        if self.options.verbose:
            text = raw.decode("utf-8", "replace").replace("\r\n", "\n")
            for line in text.split("\n")[:-1]:
                print(f"{prefix} {line}", file=sys.stderr)

    # ---- 主流程 ----

    def run(self, url_text, can_retry=False):
        first = url = parse_url(url_text)
        method, body = self.request.method, self.request.body
        limit = 50 if self.options.max_redirs is None else self.options.max_redirs

        while True:
            self.stats["url_effective"] = str(url)
            trusted = url.origin == first.origin
            conn = Connection(self.clock, self._info)
            try:
                response = self._exchange(conn, url, first, method, body, trusted)
                location = response.get("Location") if response.status in REDIRECTS else None

                if location and self.options.location:
                    next_url = url.join(location)
                    self._emit_headers(response)
                    if 0 <= limit <= self.stats["num_redirects"]:
                        raise CurlError(
                            errors.TOO_MANY_REDIRECTS, f"Maximum ({limit}) redirects followed"
                        )
                    self.stats["num_redirects"] += 1
                    method, body = self._after_redirect(response.status, method, body)
                    self._info(f"Issue another request to this URL: '{next_url}'")
                    url = next_url
                    continue

                self.stats["redirect_url"] = self._redirect_url(url, location)
                if can_retry and response.status in RETRY_STATUS:
                    raise RetryableStatus(response.status, response.get("Retry-After"))
                self._emit_headers(response)
                self._receive(conn, response, method)
                return
            finally:
                conn.close()

    @staticmethod
    def _redirect_url(url, location):
        """沒有 -L 時只供 -w 顯示，所以格式錯誤或不支援的協定都不算失敗。"""
        if not location:
            return ""
        try:
            return str(url.join(location))
        except CurlError:
            return location

    @staticmethod
    def _after_redirect(status, method, body):
        """301/302 把 POST 改為 GET，303 一律改為 GET（HEAD 除外），307/308 維持不變。"""
        if status == 303 and method != "HEAD" or status in (301, 302) and method == "POST":
            return "GET", None
        return method, body

    def _exchange(self, conn, url, first, method, body, trusted):
        proxy = self._connect(conn, url)
        method_sent = self.request.custom_method or method
        headers = self._headers(url, first, method, body, trusted)
        if proxy and url.scheme == "http":
            target = f"http://{url.host_header}{url.target}"
            if proxy.user is not None:
                headers.append(("Proxy-Authorization", basic_auth(proxy.user, proxy.password)))
        else:
            target = url.target

        head = http1.encode_request(method_sent, target, headers)
        self.clock.mark("pretransfer")
        self._trace(">", head)
        conn.send(head)
        send_error = None
        if body is not None:
            chunked = any(k.lower() == "transfer-encoding" and "chunked" in v.lower() for k, v in headers)
            try:
                self._send_body(conn, body, chunked)
            except CurlError as exc:
                if exc.code != errors.SEND:
                    raise
                send_error = exc  # 伺服器可能提早回應（例如 413）並關閉，先試著讀回應

        try:
            while True:
                response = http1.read_response(conn)
                self.clock.marks.setdefault("starttransfer", self.clock.elapsed())
                self._trace("<", response.raw)
                self._remember(response, url)
                if response.status >= 200 or response.status == 101:
                    break
        except CurlError as exc:
            if send_error and exc.code in (errors.RECV, errors.EMPTY_REPLY):
                raise send_error from None
            raise
        return response

    def _connect(self, conn, url):
        """建立到目標（或 proxy）的連線，回傳使用中的 proxy URL。"""
        options = self.options
        common = {
            "connect_timeout": options.connect_timeout,
            "family": self._family(),
            "resolve": self._resolve_table(),
        }
        proxy = self._proxy_for(url)
        if proxy is None:
            conn.open(url.host, url.port, **common)
        else:
            conn.open(proxy.host, proxy.port, is_proxy=True, **common)
            if url.scheme == "https":
                self._tunnel(conn, proxy, url)
        self.stats["remote_ip"] = conn.remote_ip
        if url.scheme == "https":
            conn.start_tls(url.host, insecure=options.insecure, cafile=options.cacert)
        conn.established()
        return proxy

    def _family(self):
        if self.options.ipv4:
            return socket.AF_INET
        return socket.AF_INET6 if self.options.ipv6 else 0

    def _resolve_table(self):
        table = {}
        for entry in self.options.resolve:
            match = re.fullmatch(r"\+?([^:]+):([0-9]+):\[?([^\],]+)\]?", entry)
            if not match:
                raise CurlError(errors.USAGE, f"Couldn't parse --resolve entry '{entry}'")
            table[(match[1].lower(), int(match[2]))] = match[3]
        return table

    def _proxy_for(self, url):
        rules = self.options.noproxy
        if rules is None:
            rules = os.environ.get("no_proxy") or os.environ.get("NO_PROXY")
        text = self.options.proxy
        if text is None:
            text = proxy_from_env(url.scheme)
        if not text or bypass_proxy(url.host, rules):
            return None
        if "://" not in text:
            text = "http://" + text
        if not text.lower().startswith("http://"):
            raise CurlError(errors.CONNECT, "Only http:// proxies are supported")
        proxy = parse_url(text)
        if not re.search(r":[0-9]+/?$", text):  # curl 的 proxy 預設連接埠是 1080
            proxy = URL(proxy.scheme, proxy.host, 1080, "/", proxy.user, proxy.password)
        return proxy

    def _tunnel(self, conn, proxy, url):
        """透過 CONNECT 請 proxy 打通到 HTTPS 伺服器的通道。"""
        host = f"[{url.host}]" if ":" in url.host else url.host
        authority = f"{host}:{url.port}"
        headers = [("Host", authority), ("User-Agent", self._user_agent())]
        if proxy.user is not None:
            headers.append(("Proxy-Authorization", basic_auth(proxy.user, proxy.password)))
        head = http1.encode_request("CONNECT", authority, headers)
        self._trace(">", head)
        conn.send(head)
        response = http1.read_response(conn)
        self._trace("<", response.raw)
        if not 200 <= response.status < 300:
            raise CurlError(errors.RECV, f"CONNECT tunnel failed, response {response.status}")

    # ---- 請求標頭 ----

    def _user_agent(self):
        agent = self.request.user_agent
        return f"mycurl/{__version__}" if agent is None else agent

    def _headers(self, url, first, method, body, trusted):
        """先放預設標頭，再套用 -H。轉到別的來源時不帶認證與 cookie 字串，避免外洩。"""
        request, options = self.request, self.options
        headers = [("Host", url.host_header)]

        if trusted:
            if options.oauth2_bearer is not None:
                headers.append(("Authorization", f"Bearer {options.oauth2_bearer}"))
            elif request.credentials:
                headers.append(("Authorization", basic_auth(*request.credentials)))
            elif first.user is not None:
                headers.append(("Authorization", basic_auth(first.user, first.password)))
        if self._user_agent():
            headers.append(("User-Agent", self._user_agent()))
        headers.append(("Accept", request.accept))
        if options.compressed:
            headers.append(("Accept-Encoding", "deflate, gzip"))
        if request.referer:
            headers.append(("Referer", request.referer))

        offset = self._resume_offset()
        if offset:
            headers.append(("Range", f"bytes={offset}-"))
        elif options.range:
            headers.append(("Range", f"bytes={options.range}"))

        cookies = [self.jar.header_for(url)] if self.jar is not None else []
        if trusted:
            cookies.append(request.cookie)
        if any(cookies):
            headers.append(("Cookie", "; ".join(c for c in cookies if c)))

        if body is not None:
            if body.content_type:
                headers.append(("Content-Type", body.content_type))
            headers.append(("Content-Length", str(body.length)))
        headers.append(("Connection", "close"))

        custom = [
            (name, value)
            for name, value in request.headers
            if trusted or name.lower() not in ("authorization", "cookie", "host")
        ]
        replaced = {name.lower() for name, _ in custom}
        if any(n.lower() == "transfer-encoding" and v and "chunked" in v.lower() for n, v in custom):
            replaced.add("content-length")  # 兩者不能同時存在
        headers = [(n, v) for n, v in headers if n.lower() not in replaced]
        return headers + [(n, v) for n, v in custom if v is not None]

    def _resume_offset(self):
        value = self.options.continue_at
        if value is None:
            return 0
        if value == "-":
            return self.output.base
        if not re.fullmatch(r"[0-9]+", value):
            raise CurlError(errors.USAGE, "option -C: expected a number or -")
        return int(value)

    def _send_body(self, conn, body, chunked):
        for data in body.chunks():
            conn.send(b"%x\r\n%b\r\n" % (len(data), data) if chunked else data)
            self.stats["size_upload"] += len(data)
        if chunked:
            conn.send(b"0\r\n\r\n")

    # ---- 回應 ----

    def _remember(self, response, url):
        self.stats["http_code"] = self.stats["response_code"] = f"{response.status:03d}"
        self.stats["http_version"] = response.version
        self.stats["content_type"] = response.get("Content-Type", "")
        self.stats["size_header"] += len(response.raw)
        if self.jar is not None:
            for value in response.get_all("Set-Cookie"):
                self.jar.set_from_header(value, url)

    def _emit_headers(self, response):
        if self.header_file is not None:
            self.header_file.write(response.raw)
            self.header_file.flush()
        if self.options.include or self.options.head:
            self.output.write(response.raw)

    def _receive(self, conn, response, method):
        options = self.options
        failed = response.status >= 400
        failure = CurlError(
            errors.HTTP_ERROR, f"The requested URL returned error: {response.status}"
        )
        if failed and options.fail:
            raise failure

        offset = self._resume_offset()
        if offset and response.status == 416:
            total = re.fullmatch(r"bytes \*/([0-9]+)", response.get("Content-Range", ""))
            if total and int(total[1]) == offset:
                self._info("The file is already fully retrieved; nothing to do.")
                return
        if offset and not failed and http1.has_body(method, response.status):
            started_at = re.match(r"bytes ([0-9]+)-", response.get("Content-Range", ""))
            if response.status != 206 or not started_at or int(started_at[1]) != offset:
                raise CurlError(
                    errors.RANGE, "HTTP server doesn't seem to support byte ranges. Cannot resume."
                )
        if offset and failed:
            raise failure  # 不能把錯誤頁面接在下載到一半的檔案後面

        if http1.has_body(method, response.status):
            self._receive_body(conn, response, offset)
        self.output.open()  # 沒有內容時也建立空檔案，與 curl 相同
        if failed and options.fail_with_body:
            raise failure

    def _receive_body(self, conn, response, offset):
        length = None if http1.is_chunked(response) else http1.content_length(response)
        progress = Progress(
            enabled=self.output.path is not None and not self.options.silent and sys.stderr.isatty(),
            total=None if length is None else length + offset,
            done=offset,
        )

        def counted():
            for data in http1.iter_body(conn, response):
                self.stats["size_download"] += len(data)
                progress.update(len(data))
                yield data

        chunks = counted()
        if self.options.compressed:
            chunks = http1.decompress(chunks, response.get("Content-Encoding"))
        try:
            for data in chunks:
                self.output.write(data)
        finally:
            progress.finish()

    def variables(self):
        """-w 可用的變數。"""
        total = self.clock.elapsed()
        values = dict(self.stats)
        for name in ("namelookup", "connect", "appconnect", "pretransfer", "starttransfer"):
            values[f"time_{name}"] = f"{self.clock.marks.get(name, 0):.6f}"
        values["time_total"] = f"{total:.6f}"
        values["speed_download"] = int(self.stats["size_download"] / max(total, 1e-6))
        values["method"] = self.request.custom_method or self.request.method
        return values
