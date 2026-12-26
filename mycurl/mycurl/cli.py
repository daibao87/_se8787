"""程式進入點：把命令列選項轉成 Request，並逐一處理每個 URL。"""

import getpass
import os
import platform
import re
import ssl
import sys
import time
from urllib.parse import quote

from . import __version__, errors
from .body import Body, FilePart, join_data, multipart, read_file
from .cookies import CookieJar
from .errors import CurlError
from .options import help_text, parse_args
from .output import Output, write_out
from .transfer import Request, RetryableStatus, Transfer
from .url import add_query, parse_url


def parse_headers(lines):
    """'Name: value' 設定、'Name:' 移除預設值、'Name;' 送出空值、'@file' 從檔案讀取。"""
    headers = []
    for line in lines:
        if line.startswith("@"):
            text = read_file(line[1:]).decode("utf-8", "surrogateescape")
            headers += parse_headers([part for part in text.splitlines() if part.strip()])
            continue
        name, colon, value = line.partition(":")
        if colon:
            headers.append((name.strip(), value.strip() or None))
        elif line.rstrip().endswith(";"):
            headers.append((line.rstrip()[:-1].strip(), ""))
        else:
            raise CurlError(errors.USAGE, f"Invalid header '{line}': expected 'Name: value'")
    return headers


def build_request(options):
    """回傳 (Request, 要接到 URL 後面的 query)。"""
    query = None
    request = Request(
        custom_method=options.request,
        headers=parse_headers(options.header),
        user_agent=options.user_agent,
        referer=options.referer,
    )

    data_is_body = bool(options.data) and not options.get
    if sum([data_is_body, bool(options.form), options.upload_file is not None, options.head]) > 1:
        raise CurlError(errors.USAGE, "You can only select one HTTP request method")

    if options.data:
        data = join_data(options.data)
        if options.get:
            query = data.decode("utf-8", "surrogateescape")
        else:
            is_json = any(kind == "json" for kind, _ in options.data)
            content_type = "application/json" if is_json else "application/x-www-form-urlencoded"
            request.method = "POST"
            request.body = Body([data], content_type)
            if is_json:
                request.accept = "application/json"
    elif options.form:
        request.method = "POST"
        request.body = multipart(options.form)
    elif options.upload_file is not None:
        path = options.upload_file
        request.method = "PUT"
        request.body = Body([read_file("-") if path == "-" else FilePart(path)])
    if options.head:
        request.method = "HEAD"

    if options.user is not None:
        user, colon, password = options.user.partition(":")
        if not colon:
            password = getpass.getpass(f"Enter host password for user '{user}': ")
        request.credentials = (user, password)
    request.cookie = "; ".join(c for c in options.cookie if "=" in c)
    return request, query


def remote_name(url_text):
    """-O 的檔名。只取最後一段，並排除會跳出目前目錄的名稱。"""
    name = parse_url(url_text).path.rpartition("/")[2]
    if os.name == "nt":
        name = re.sub(r'[\\:*?"<>|]', "_", name)
    if name in ("", ".", ".."):
        raise CurlError(errors.WRITE, "Remote file name has no length")
    return name


def output_path(options, index, url_text):
    """第 N 個 URL 對應第 N 個 -o 或 -O；沒有對應的就寫到標準輸出。"""
    if index >= len(options.outputs):
        return None
    kind, value = options.outputs[index]
    if kind == "remote":
        return remote_name(url_text)
    return None if value == "-" else value


def upload_url(options, url_text):
    """-T 且 URL 以 / 結尾時，自動補上檔名。"""
    path = options.upload_file
    if path in (None, "-") or not parse_url(url_text).target.endswith("/"):
        return url_text
    if "://" not in url_text:
        url_text = "http://" + url_text
    base = url_text if url_text.endswith("/") else url_text + "/"
    return base + quote(os.path.basename(path), safe="")


def retry_wait(options, attempt, error):
    if options.retry_delay is not None:
        return options.retry_delay
    after = getattr(error, "retry_after", None)
    if after and after.isdigit():
        return min(int(after), 600)
    return min(2**attempt, 600)


def transfer_one(options, request, jar, url_text, path, header_file):
    """處理一個 URL，包含重試。回傳結束代碼。"""
    output = Output(path, resume=options.continue_at is not None)
    retries = options.retry or 0
    attempt = 0
    while True:
        transfer = Transfer(options, request, jar, output, header_file)
        error = None
        try:
            try:
                transfer.run(url_text, can_retry=attempt < retries)
            finally:
                output.close()
        except CurlError as exc:
            error = exc
        # 已經印到螢幕上的內容收不回來，所以這種情況不重試
        replayable = path is not None or output.written == 0
        transient = isinstance(error, RetryableStatus) or (error and error.code == errors.TIMEOUT)
        if transient and replayable and attempt < retries:
            wait = retry_wait(options, attempt, error)
            if not options.silent:
                print(
                    f"Warning: {error.message}. Will retry in {wait:g} seconds. "
                    f"{retries - attempt} retries left.",
                    file=sys.stderr,
                )
            time.sleep(wait)
            output.reset()
            attempt += 1
            continue
        break

    if error:
        report(error, options)
    if options.write_out:
        template = options.write_out
        if template.startswith("@"):
            template = read_file(template[1:]).decode("utf-8", "replace")
        text = write_out(template, transfer.variables())
        sys.stdout.buffer.write(text.encode("utf-8", "surrogateescape"))
        sys.stdout.buffer.flush()
    return error.code if error else 0


def report(error, options=None):
    if options is None or not options.silent or options.show_error:
        print(f"mycurl: ({error.code}) {error.message}", file=sys.stderr)


def save_cookies(jar, path):
    text = jar.dumps()
    if path == "-":
        sys.stdout.write(text)
        return
    try:
        with open(path, "w", encoding="utf-8", errors="surrogateescape", newline="\n") as file:
            file.write(text)
    except OSError as exc:
        print(f"Warning: failed to save cookies in {path}: {exc.strerror}", file=sys.stderr)


def run(options):
    if options.help:
        print(help_text())
        return 0
    if options.version:
        print(f"mycurl {__version__} Python/{platform.python_version()} {ssl.OPENSSL_VERSION}")
        print("Protocols: http https")
        return 0
    if not options.urls:
        raise CurlError(errors.USAGE, "no URL specified\n用 mycurl --help 查看所有選項")

    request, query = build_request(options)
    jar = None
    if options.cookie or options.cookie_jar:
        jar = CookieJar()
        for item in options.cookie:
            if item and "=" not in item:
                jar.load(item)

    header_file = None
    if options.dump_header == "-":
        header_file = sys.stdout.buffer
    elif options.dump_header:
        try:
            header_file = open(options.dump_header, "wb")
        except OSError as exc:
            raise CurlError(errors.WRITE, f"Failed to open {options.dump_header}: {exc.strerror}") from None

    code = 0
    try:
        for index, url_text in enumerate(options.urls):
            try:
                path = output_path(options, index, url_text)
                target = upload_url(options, url_text)
                if query is not None:
                    target = add_query(target, query)
                code = transfer_one(options, request, jar, target, path, header_file)
            except CurlError as exc:
                report(exc, options)
                code = exc.code
    finally:
        if header_file is not None and options.dump_header != "-":
            header_file.close()
        if jar is not None and options.cookie_jar:
            save_cookies(jar, options.cookie_jar)
    return code


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")  # 舊版 Windows 主控台印不出的字不致當掉
    options = None
    try:
        options = parse_args(sys.argv[1:] if argv is None else argv)
        return run(options)
    except CurlError as exc:
        report(exc, options)
        return exc.code
    except KeyboardInterrupt:
        print(file=sys.stderr)
        return 130
