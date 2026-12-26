"""HTTP/1.1 訊息格式：組出請求、解析回應、還原 chunked 與壓縮。"""

import re
import zlib
from dataclasses import dataclass, field

from . import errors
from .errors import CurlError

MAX_HEADER_BYTES = 300 * 1024
_TOKEN = re.compile(r"[!#$%&'*+\-.^_`|~0-9A-Za-z]+")
_STATUS = re.compile(rb"HTTP/(\d(?:\.\d)?) +(\d{3})(?: ([^\r\n]*))?\r?\n?$")


# ---- 請求 ----


def encode_request(method, target, headers):
    """組出請求行與標頭。拒絕換行字元，避免 header injection。"""
    if not _TOKEN.fullmatch(method):
        raise CurlError(errors.BAD_ARGUMENT, f"Invalid request method: {method!r}")
    lines = [f"{method} {target} HTTP/1.1"]
    for name, value in headers:
        if not _TOKEN.fullmatch(name):
            raise CurlError(errors.BAD_ARGUMENT, f"Invalid header name: {name!r}")
        if any(c in value for c in "\r\n\0"):
            raise CurlError(errors.BAD_ARGUMENT, f"Invalid character in header {name}")
        lines.append(f"{name}: {value}" if value else f"{name}:")
    return ("\r\n".join(lines) + "\r\n\r\n").encode("utf-8", "surrogateescape")


# ---- 回應標頭 ----


@dataclass
class Response:
    version: str
    status: int
    reason: str
    headers: list = field(default_factory=list)  # [(名稱, 值)]，保留順序與重複項
    raw: bytes = b""

    def get(self, name, default=None):
        values = self.get_all(name)
        return values[-1] if values else default

    def get_all(self, name):
        name = name.lower()
        return [v for k, v in self.headers if k.lower() == name]


def _text(data):
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("latin-1")


def read_response(conn):
    """讀到標頭結束的空行為止。"""
    line = conn.read_line()
    if not line:
        raise CurlError(errors.EMPTY_REPLY, "Empty reply from server")
    match = _STATUS.match(line)
    if not match:
        raise CurlError(errors.UNSUPPORTED_PROTOCOL, "Received HTTP/0.9 when not allowed")
    response = Response(match[1].decode(), int(match[2]), _text(match[3] or b""))
    raw = bytearray(line)

    while True:
        line = conn.read_line()
        if not line.endswith(b"\n"):
            raise CurlError(errors.RECV, "Connection closed while reading response headers")
        raw += line
        if len(raw) > MAX_HEADER_BYTES:
            raise CurlError(errors.RECV, "Too large response headers")
        content = line.rstrip(b"\r\n")
        if not content:
            break
        if content[:1] in b" \t" and response.headers:  # 舊式的標頭折行
            name, value = response.headers[-1]
            response.headers[-1] = (name, f"{value} {_text(content.strip())}")
            continue
        name, colon, value = content.partition(b":")
        if not colon:
            raise CurlError(errors.WEIRD_REPLY, "Header without colon")
        response.headers.append((_text(name.strip()), _text(value.strip())))

    response.raw = bytes(raw)
    return response


def has_body(method, status):
    return method != "HEAD" and status >= 200 and status not in (204, 304)


def content_length(response):
    values = {v.strip() for h in response.get_all("Content-Length") for v in h.split(",")}
    if not values:
        return None
    if len(values) > 1 or not re.fullmatch(r"[0-9]+", next(iter(values))):
        raise CurlError(errors.WEIRD_REPLY, "Invalid Content-Length: value")
    return int(values.pop())


def is_chunked(response):
    codings = [c.strip().lower() for h in response.get_all("Transfer-Encoding") for c in h.split(",")]
    codings = [c for c in codings if c and c != "identity"]
    if not codings:
        return False
    if codings != ["chunked"]:
        raise CurlError(errors.BAD_ENCODING, f"Unsupported transfer encoding: {', '.join(codings)}")
    return True


# ---- 回應本體 ----


def iter_body(conn, response):
    """依 RFC 9112 的三種方式判斷本體長度：chunked、Content-Length、讀到連線關閉。"""
    if is_chunked(response):
        yield from _iter_chunked(conn)
        return
    length = content_length(response)
    if length is None:
        while data := conn.read_some():
            yield data
        return
    left = length
    while left:
        data = conn.read_some(left)
        if not data:
            raise CurlError(
                errors.PARTIAL, f"end of response with {left} bytes missing (expected {length})"
            )
        left -= len(data)
        yield data


def _iter_chunked(conn):
    truncated = CurlError(errors.PARTIAL, "transfer closed with outstanding read data remaining")
    while True:
        line = conn.read_line()
        if not line.endswith(b"\n"):
            raise truncated
        size_text = line.split(b";", 1)[0].strip()
        if not re.fullmatch(rb"[0-9A-Fa-f]{1,16}", size_text):
            raise CurlError(errors.RECV, "Invalid chunk size in chunked encoding")
        left = int(size_text, 16)
        if left == 0:
            break
        while left:
            data = conn.read_some(left)
            if not data:
                raise truncated
            left -= len(data)
            yield data
        if conn.read_line() not in (b"\r\n", b"\n"):
            raise CurlError(errors.RECV, "Malformed chunk in chunked encoding")
    while conn.read_line() not in (b"\r\n", b"\n", b""):  # trailer 直接略過
        pass


def decompress(chunks, encoding):
    """--compressed 用：邊收邊解壓縮。"""
    encoding = (encoding or "").strip().lower()
    if encoding in ("", "identity"):
        yield from chunks
        return
    if encoding in ("gzip", "x-gzip"):
        decoder = zlib.decompressobj(16 + zlib.MAX_WBITS)
    elif encoding == "deflate":
        decoder = None  # 有些伺服器送沒有 zlib 標頭的資料，看到第一個位元組再決定
    else:
        raise CurlError(errors.BAD_ENCODING, f"Unrecognized content encoding type: {encoding}")

    started = False
    try:
        for data in chunks:
            if not data:
                continue
            started = True
            if decoder is None:
                zlib_header = data[0] & 0x0F == 8 and data[0] >> 4 <= 7
                decoder = zlib.decompressobj(zlib.MAX_WBITS if zlib_header else -zlib.MAX_WBITS)
            while data:
                if decoder.eof:
                    if encoding == "deflate":
                        break
                    decoder = zlib.decompressobj(16 + zlib.MAX_WBITS)  # 多段 gzip 相接
                if out := decoder.decompress(data):
                    yield out
                data = decoder.unused_data
    except zlib.error as exc:
        raise CurlError(errors.BAD_ENCODING, f"Error while processing content unencoding: {exc}") from None
    if started and not decoder.eof:
        raise CurlError(errors.BAD_ENCODING, "Compressed data ended unexpectedly")
