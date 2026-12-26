"""網路層：DNS、TCP、TLS、proxy，以及有緩衝的讀取。"""

import ipaddress
import os
import socket
import ssl
import time

from . import errors
from .errors import CurlError

RECV_SIZE = 64 * 1024
MAX_LINE = 100 * 1024


class Clock:
    """記錄各階段耗時（給 -w 用），並計算 -m 與 --connect-timeout 的剩餘時間。"""

    def __init__(self, max_time=None):
        self.start = time.monotonic()
        self.max_time = max_time
        self.marks = {}

    def mark(self, name):
        self.marks[name] = self.elapsed()

    def elapsed(self):
        return time.monotonic() - self.start

    def remaining(self, limit=None):
        """limit 是另一個截止時間（monotonic 秒數）。回傳 None 代表沒有限制。"""
        candidates = []
        if self.max_time is not None:
            candidates.append(self.start + self.max_time)
        if limit is not None:
            candidates.append(limit)
        if not candidates:
            return None
        left = min(candidates) - time.monotonic()
        if left <= 0:
            raise self.timeout_error()
        return left

    def timeout_error(self):
        ms = int(self.elapsed() * 1000)
        return CurlError(errors.TIMEOUT, f"Operation timed out after {ms} milliseconds")


class Connection:
    def __init__(self, clock, info=lambda message: None):
        self.clock = clock
        self.info = info
        self.sock = None
        self.remote_ip = ""
        self._buffer = bytearray()
        self._limit = None  # 連線階段的截止時間，連上後就清除

    # ---- 建立連線 ----

    def open(self, host, port, *, connect_timeout=None, family=0, resolve=None, is_proxy=False):
        if connect_timeout is not None:
            self._limit = time.monotonic() + connect_timeout

        address = (resolve or {}).get((host.lower(), port), host)
        try:
            candidates = socket.getaddrinfo(address, port, family, socket.SOCK_STREAM)
        except (socket.gaierror, UnicodeError):
            code = errors.PROXY_RESOLVE if is_proxy else errors.RESOLVE
            kind = "proxy" if is_proxy else "host"
            raise CurlError(code, f"Could not resolve {kind}: {host}") from None
        self.clock.mark("namelookup")

        last_error = None
        for fam, kind, proto, _, sockaddr in candidates:
            self.info(f"Trying {sockaddr[0]}:{port}...")
            sock = socket.socket(fam, kind, proto)
            try:
                sock.settimeout(self.clock.remaining(self._limit))
                sock.connect(sockaddr)
            except socket.timeout:
                sock.close()
                raise self.clock.timeout_error() from None
            except CurlError:
                sock.close()
                raise
            except OSError as exc:
                sock.close()
                last_error = exc
                self.info(f"connect to {sockaddr[0]} port {port} failed: {exc.strerror or exc}")
                continue
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            self.sock = sock
            self.remote_ip = sockaddr[0]
            self.clock.mark("connect")
            self.info(f"Connected to {host} ({sockaddr[0]}) port {port}")
            return
        reason = last_error.strerror if last_error else "no address"
        raise CurlError(errors.CONNECT, f"Failed to connect to {host} port {port}: {reason}")

    def start_tls(self, host, *, insecure=False, cafile=None):
        try:
            context = ssl.create_default_context(cafile=cafile or os.environ.get("CURL_CA_BUNDLE"))
        except OSError as exc:
            raise CurlError(77, f"error setting certificate file: {cafile or exc}") from None
        if insecure:
            context.check_hostname = False
            context.verify_mode = ssl.CERT_NONE
        context.set_alpn_protocols(["http/1.1"])

        try:
            self.sock.settimeout(self.clock.remaining(self._limit))
            self.sock = context.wrap_socket(self.sock, server_hostname=host)
        except socket.timeout:
            raise self.clock.timeout_error() from None
        except ssl.SSLCertVerificationError as exc:
            raise CurlError(
                errors.CERTIFICATE, f"SSL certificate problem: {exc.verify_message}"
            ) from None
        except ssl.SSLError as exc:
            raise CurlError(errors.TLS_HANDSHAKE, f"TLS connect error: {exc.reason or exc}") from None
        except OSError as exc:
            raise CurlError(errors.TLS_HANDSHAKE, f"TLS connect error: {exc.strerror or exc}") from None

        self.clock.mark("appconnect")
        self.info(f"SSL connection using {self.sock.version()} / {self.sock.cipher()[0]}")
        cert = self.sock.getpeercert()
        if cert:
            subject = ", ".join(f"{k}={v}" for rdn in cert.get("subject", ()) for k, v in rdn)
            self.info(f"Server certificate: {subject}; expires {cert.get('notAfter')}")
        elif insecure:
            self.info("Server certificate NOT verified (-k)")

    def established(self):
        """連線階段結束，之後只受 -m 限制。"""
        self._limit = None

    # ---- 收送資料 ----

    def send(self, data):
        try:
            self.sock.settimeout(self.clock.remaining(self._limit))
            self.sock.sendall(data)
        except socket.timeout:
            raise self.clock.timeout_error() from None
        except OSError as exc:
            raise CurlError(errors.SEND, f"Send failure: {exc.strerror or exc}") from None

    def _fill(self):
        """從 socket 多讀一些到緩衝區；對方關閉連線時回傳 False。"""
        try:
            self.sock.settimeout(self.clock.remaining(self._limit))
            data = self.sock.recv(RECV_SIZE)
        except socket.timeout:
            raise self.clock.timeout_error() from None
        except OSError as exc:
            raise CurlError(errors.RECV, f"Recv failure: {exc.strerror or exc}") from None
        self._buffer += data
        return bool(data)

    def read_line(self):
        """讀一行（含換行字元）。連線已關閉且沒有資料時回傳 b""。"""
        searched = 0
        while True:
            end = self._buffer.find(b"\n", searched)
            if end >= 0:
                line = bytes(self._buffer[: end + 1])
                del self._buffer[: end + 1]
                return line
            searched = len(self._buffer)
            if searched > MAX_LINE:
                raise CurlError(errors.RECV, "Too large response headers")
            if not self._fill():
                line = bytes(self._buffer)
                self._buffer.clear()
                return line

    def read_some(self, limit=None):
        """有多少讀多少，最多 limit 個位元組；連線關閉時回傳 b""。"""
        if not self._buffer and not self._fill():
            return b""
        size = len(self._buffer) if limit is None else min(limit, len(self._buffer))
        data = bytes(self._buffer[:size])
        del self._buffer[:size]
        return data

    def close(self):
        if self.sock is not None:
            self.sock.close()
            self.sock = None


# ---- proxy 設定 ----


def proxy_from_env(scheme):
    """讀取 http_proxy、https_proxy、all_proxy。

    大寫的 HTTP_PROXY 刻意不採用：在 CGI 環境中，它可能被外部請求的 Proxy 標頭偽造。
    """
    names = [f"{scheme}_proxy"]
    if scheme != "http":
        names.append(f"{scheme}_proxy".upper())
    names += ["all_proxy", "ALL_PROXY"]
    for name in names:
        if os.environ.get(name):
            return os.environ[name]
    return None


def bypass_proxy(host, rules):
    """依 no_proxy 規則判斷此主機是否應該直接連線。"""
    host = host.lower().rstrip(".")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    for rule in (rules or "").replace(",", " ").split():
        if rule == "*":
            return True
        if ip is not None:
            try:
                if ip in ipaddress.ip_network(rule.strip("[]"), strict=False):
                    return True
            except ValueError:
                pass
            continue
        rule = rule.lower().lstrip("*").strip(".")
        if rule and (host == rule or host.endswith("." + rule)):
            return True
    return False
