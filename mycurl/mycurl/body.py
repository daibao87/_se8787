"""請求本體：-d 系列、-F 表單、-T 上傳檔案。"""

import mimetypes
import os
import secrets
import sys
from urllib.parse import quote_from_bytes

from . import errors
from .errors import CurlError

CHUNK_SIZE = 64 * 1024


class FilePart:
    """尚未讀進記憶體的檔案，上傳時才分段讀取。"""

    def __init__(self, path):
        self.path = path
        try:
            with open(path, "rb"):
                pass
            self.size = os.path.getsize(path)
        except OSError as exc:
            raise CurlError(errors.READ, f"Can't open '{path}': {exc.strerror}") from None


class Body:
    """由 bytes 與 FilePart 組成。可以重複讀取，所以轉址與重試時能重送。"""

    def __init__(self, parts, content_type=None):
        self.parts = parts
        self.content_type = content_type
        self.length = sum(p.size if isinstance(p, FilePart) else len(p) for p in parts)

    def chunks(self):
        for part in self.parts:
            if not isinstance(part, FilePart):
                if part:
                    yield part
                continue
            left = part.size
            try:
                with open(part.path, "rb") as file:
                    while left:
                        data = file.read(min(CHUNK_SIZE, left))
                        if not data:
                            raise CurlError(errors.READ, f"'{part.path}' shrank during upload")
                        left -= len(data)
                        yield data
            except OSError as exc:
                raise CurlError(errors.READ, f"Can't read '{part.path}': {exc.strerror}") from None


def read_file(path):
    """讀整個檔案；"-" 代表標準輸入。"""
    if path == "-":
        return sys.stdin.buffer.read()
    try:
        with open(path, "rb") as file:
            return file.read()
    except OSError as exc:
        raise CurlError(errors.READ, f"Failed to open {path}: {exc.strerror}") from None


# ---- -d / --data-* / --json ----


def data_value(kind, text):
    """把單一個 -d 類參數轉成 bytes。kind 是選項名稱。"""
    if kind == "data-urlencode":
        return _urlencode_value(text)
    if kind == "data-raw" or not text.startswith("@"):
        return os.fsencode(text)
    data = read_file(text[1:])
    if kind == "data":  # -d @file 會去掉換行；--data-binary 與 --json 保留原樣
        data = data.translate(None, b"\r\n\0")
    return data


def _urlencode_value(text):
    """支援 content、=content、name=content、@file、name@file 五種寫法。"""
    positions = [i for i in (text.find("="), text.find("@")) if i >= 0]
    if not positions:
        name, content = "", os.fsencode(text)
    else:
        i = min(positions)
        name = text[:i]
        content = os.fsencode(text[i + 1 :]) if text[i] == "=" else read_file(text[i + 1 :])
    encoded = quote_from_bytes(content, safe=" ").replace(" ", "+").encode()
    return os.fsencode(name) + b"=" + encoded if name else encoded


def join_data(items):
    """多個 -d 以 & 相接；--json 則直接相接。items 是 [(kind, text)]。"""
    result = b""
    for index, (kind, text) in enumerate(items):
        if index and kind != "json":
            result += b"&"
        result += data_value(kind, text)
    return result


# ---- -F ----


def _escape(text):
    return text.replace('"', "%22").replace("\r", "%0D").replace("\n", "%0A")


def _clean_type(text):
    if any(c in text for c in "\r\n\0"):
        raise CurlError(errors.BAD_ARGUMENT, "Invalid character in form content type")
    return text


def _form_options(text):
    """拆出 `path;type=...;filename=...`。"""
    value, *extras = text.split(";")
    options = {}
    for extra in extras:
        key, equals, option = extra.strip().partition("=")
        if equals and key in ("type", "filename"):
            options[key] = option.strip('"')
        else:
            value += ";" + extra  # 不是已知選項，視為檔名的一部分
    return value, options


def multipart(fields):
    """fields 是 [(kind, text)]，kind 為 "form" 或 "form-string"。"""
    boundary = "------------------------" + secrets.token_hex(11)
    parts = []
    for kind, text in fields:
        name, equals, value = text.partition("=")
        if not equals:
            raise CurlError(errors.USAGE, f"Illegally formatted input field: {text}")
        filename = ctype = None
        if kind == "form" and value.startswith("@"):
            path, options = _form_options(value[1:])
            content = read_file(path) if path == "-" else FilePart(path)
            filename = options.get("filename", os.path.basename(path))
            ctype = options.get("type") or mimetypes.guess_type(filename)[0] or "application/octet-stream"
        elif kind == "form" and value.startswith("<"):
            path, options = _form_options(value[1:])
            content = read_file(path)
            ctype = options.get("type")
        else:
            if kind == "form" and ";type=" in value:
                value, _, ctype = value.rpartition(";type=")
            content = os.fsencode(value)

        head = f'--{boundary}\r\nContent-Disposition: form-data; name="{_escape(name)}"'
        if filename is not None:
            head += f'; filename="{_escape(filename)}"'
        if ctype:
            head += f"\r\nContent-Type: {_clean_type(ctype)}"
        parts += [(head + "\r\n\r\n").encode("utf-8", "surrogateescape"), content, b"\r\n"]
    parts.append(f"--{boundary}--\r\n".encode())
    return Body(parts, f"multipart/form-data; boundary={boundary}")
