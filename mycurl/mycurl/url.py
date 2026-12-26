"""URL 解析。"""

from dataclasses import dataclass
from typing import Optional
from urllib.parse import quote, unquote, urljoin, urlsplit

from . import errors
from .errors import CurlError

DEFAULT_PORTS = {"http": 80, "https": 443}

# 已合法的字元與既有的 %XX 都保留，只編碼空白與非 ASCII 字元。
_SAFE = "!$&'()*+,;=:@/?%-._~[]{}|\\^`\"<>"


@dataclass(frozen=True)
class URL:
    scheme: str
    host: str  # IPv6 不含中括號
    port: int
    target: str  # path 加 query，也就是請求行上的字串
    user: Optional[str] = None
    password: Optional[str] = None

    @property
    def origin(self):
        """(協定, 主機, 連接埠)。三者都相同才算同一個來源。"""
        return (self.scheme, self.host, self.port)

    @property
    def path(self):
        return self.target.split("?", 1)[0]

    @property
    def host_header(self):
        host = f"[{self.host}]" if ":" in self.host else self.host
        if self.port == DEFAULT_PORTS[self.scheme]:
            return host
        return f"{host}:{self.port}"

    def __str__(self):
        return f"{self.scheme}://{self.host_header}{self.target}"

    def join(self, location):
        """依 Location 標頭算出下一個 URL。"""
        return parse_url(urljoin(str(self), location))


def _remove_dot_segments(path):
    """化簡 /a/../b 這類路徑（RFC 3986 5.2.4），多餘的 .. 不會超出根目錄。"""
    result = []
    segments = path.split("/")[1:]
    for index, segment in enumerate(segments):
        last = index == len(segments) - 1
        if segment == ".." and result:
            result.pop()
        if segment not in (".", ".."):
            result.append(segment)
        elif last:
            result.append("")  # 以 /. 或 /.. 結尾代表目錄，保留結尾的斜線
    return "/" + "/".join(result)


def parse_url(text):
    text = text.strip()
    if any(ord(c) < 32 or ord(c) == 127 for c in text):
        raise CurlError(errors.BAD_URL, "URL rejected: contains control characters")
    if "://" not in text:
        text = "http://" + text  # 與 curl 一樣，沒寫協定就當成 http

    try:
        parts = urlsplit(text)
        port = parts.port
        host = parts.hostname
    except ValueError as exc:
        raise CurlError(errors.BAD_URL, f"URL rejected: {exc}") from None

    scheme = parts.scheme.lower()
    if scheme not in DEFAULT_PORTS:
        raise CurlError(errors.UNSUPPORTED_PROTOCOL, f'Protocol "{scheme}" not supported')
    if not host:
        raise CurlError(errors.BAD_URL, "URL rejected: No host part in the URL")
    if " " in host:
        raise CurlError(errors.BAD_URL, "URL rejected: Malformed input to a URL function")
    if not host.isascii():
        try:
            host = host.encode("idna").decode("ascii")  # 中文網域轉 punycode
        except UnicodeError:
            raise CurlError(errors.BAD_URL, f"URL rejected: Bad hostname {host}") from None

    target = quote(_remove_dot_segments(parts.path or "/"), safe=_SAFE)
    if parts.query:
        target += "?" + quote(parts.query, safe=_SAFE)

    return URL(
        scheme=scheme,
        host=host,
        port=DEFAULT_PORTS[scheme] if port is None else port,
        target=target,
        user=unquote(parts.username) if parts.username is not None else None,
        password=unquote(parts.password) if parts.password is not None else None,
    )


def add_query(url_text, extra):
    """-G 用：把資料接到 URL 的 query 後面。"""
    base, hash_mark, fragment = url_text.partition("#")
    if "?" not in base:
        separator = "?"
    elif base.endswith(("?", "&")):
        separator = ""
    else:
        separator = "&"
    return base + separator + extra + hash_mark + fragment
