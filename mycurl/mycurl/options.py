"""命令列選項。

沒有用 argparse，因為 curl 的語法有它處理不了的地方，例如 `-d -5`、`-C -`，
以及 `-d a --data-raw b` 這種不同選項之間仍要保留順序的情況。
"""

import re
from types import SimpleNamespace

from . import errors
from .errors import CurlError

# (短選項, 長選項, 類型, 參數名稱, 說明)
# flag：開關；text/int/float：單一值；其他類型由 _apply 個別處理
OPTIONS = [
    ("常用", None, None, None, None),
    ("X", "request", "text", "METHOD", "指定請求方法"),
    ("H", "header", "list", "LINE", "自訂標頭；'Name:' 表示移除，@file 從檔案讀取"),
    ("I", "head", "flag", None, "只取得標頭（HEAD 請求）"),
    ("i", "include", "flag", None, "輸出包含回應標頭"),
    ("L", "location", "flag", None, "跟隨轉址"),
    (None, "max-redirs", "int", "N", "轉址次數上限，預設 50，-1 為不限"),
    ("A", "user-agent", "text", "NAME", "設定 User-Agent"),
    ("e", "referer", "text", "URL", "設定 Referer"),
    ("r", "range", "text", "RANGE", "只取部分內容，例如 0-499"),
    (None, "compressed", "flag", None, "要求壓縮並自動解壓縮（gzip、deflate）"),
    (None, "url", "url", "URL", "指定 URL，可重複"),
    ("傳送資料", None, None, None, None),
    ("d", "data", "data", "DATA", "POST 資料；@file 從檔案讀取並去除換行"),
    (None, "data-raw", "data", "DATA", "同 -d，但 @ 沒有特殊意義"),
    (None, "data-binary", "data", "DATA", "同 -d，但保留換行"),
    (None, "data-urlencode", "data", "DATA", "同 -d，並做 URL 編碼"),
    (None, "json", "data", "DATA", "POST JSON，並設定 Content-Type 與 Accept"),
    ("G", "get", "flag", None, "把 -d 的資料放到 URL query，改用 GET"),
    ("F", "form", "form", "NAME=VALUE", "multipart 表單；@file 上傳檔案，<file 讀取內容"),
    (None, "form-string", "form", "NAME=VALUE", "同 -F，但 @ 與 < 沒有特殊意義"),
    ("T", "upload-file", "text", "FILE", "用 PUT 上傳檔案；- 代表標準輸入"),
    ("輸出", None, None, None, None),
    ("o", "output", "output", "FILE", "寫入檔案；多個 URL 時依序對應"),
    ("O", "remote-name", "remote", None, "以 URL 最後一段當檔名"),
    ("C", "continue-at", "text", "OFFSET", "續傳；- 代表依現有檔案大小自動判斷"),
    ("D", "dump-header", "text", "FILE", "把回應標頭另存到檔案"),
    ("w", "write-out", "text", "FORMAT", "完成後輸出資訊，例如 '%{http_code}\\n'"),
    ("v", "verbose", "flag", None, "在 stderr 顯示連線過程與標頭"),
    ("s", "silent", "flag", None, "不顯示進度與錯誤訊息"),
    ("S", "show-error", "flag", None, "搭配 -s，仍顯示錯誤訊息"),
    ("f", "fail", "flag", None, "HTTP 400 以上視為失敗，結束代碼 22，不輸出內容"),
    (None, "fail-with-body", "flag", None, "同 -f，但仍輸出內容"),
    ("認證與 Cookie", None, None, None, None),
    ("u", "user", "text", "USER:PASS", "Basic 認證；省略密碼時會提示輸入"),
    (None, "oauth2-bearer", "text", "TOKEN", "Bearer token 認證"),
    ("b", "cookie", "list", "DATA|FILE", "送出 cookie；含 = 為字串，否則為檔名"),
    ("c", "cookie-jar", "text", "FILE", "結束時把 cookie 存到檔案；- 代表標準輸出"),
    ("連線", None, None, None, None),
    ("k", "insecure", "flag", None, "不驗證 TLS 憑證（僅供測試）"),
    (None, "cacert", "text", "FILE", "指定 CA 憑證檔（PEM）"),
    ("x", "proxy", "text", "URL", "使用 HTTP proxy；空字串代表不使用"),
    (None, "noproxy", "text", "LIST", "不經 proxy 的主機清單，以逗號分隔"),
    (None, "resolve", "list", "HOST:PORT:ADDR", "指定主機的 IP 位址"),
    ("4", "ipv4", "flag", None, "只用 IPv4"),
    ("6", "ipv6", "flag", None, "只用 IPv6"),
    (None, "connect-timeout", "float", "SECONDS", "連線階段的時間上限"),
    ("m", "max-time", "float", "SECONDS", "每次傳輸的時間上限"),
    (None, "retry", "int", "N", "逾時或 408、429、5xx 暫時性錯誤時重試"),
    (None, "retry-delay", "float", "SECONDS", "重試間隔，預設 1、2、4 秒遞增"),
    ("說明", None, None, None, None),
    ("h", "help", "flag", None, "顯示說明"),
    ("V", "version", "flag", None, "顯示版本"),
]

_LONG = {o[1]: o for o in OPTIONS if o[1]}
_SHORT = {o[0]: o for o in OPTIONS if o[1] and o[0]}


def _dest(name):
    return name.replace("-", "_")


def help_text():
    lines = ["用法：mycurl [選項...] <url> [url...]"]
    for short, name, _, metavar, text in OPTIONS:
        if name is None:
            lines += ["", f"{short}："]
            continue
        left = (f"-{short}, " if short else "    ") + f"--{name}" + (f" <{metavar}>" if metavar else "")
        lines.append(f"  {left:<34} {text}" if len(left) <= 34 else f"  {left}\n{'':37}{text}")
    return "\n".join(lines)


def _usage(message):
    return CurlError(errors.USAGE, message + "\n用 mycurl --help 查看所有選項")


def parse_args(argv):
    options = SimpleNamespace(urls=[], outputs=[], data=[], form=[])
    for _, name, kind, _, _ in OPTIONS:
        if kind == "flag":
            setattr(options, _dest(name), False)
        elif kind == "list":
            setattr(options, _dest(name), [])
        elif kind in ("text", "int", "float"):
            setattr(options, _dest(name), None)

    args = list(argv)
    while args:
        arg = args.pop(0)
        if arg == "--":
            options.urls += args
            break
        if arg.startswith("--"):
            name = arg[2:]
            if name.startswith("no-") and _LONG.get(name[3:], (None,) * 3)[2] == "flag":
                setattr(options, _dest(name[3:]), False)
                continue
            if name not in _LONG:
                raise _usage(f"option {arg}: is unknown")
            _take(options, _LONG[name], None, args, arg)
        elif arg.startswith("-") and len(arg) > 1:
            letters = arg[1:]
            while letters:  # 支援 -sSL 與 -XPOST 這兩種連寫
                letter, letters = letters[0], letters[1:]
                if letter not in _SHORT:
                    raise _usage(f"option -{letter}: is unknown")
                if _take(options, _SHORT[letter], letters or None, args, f"-{letter}"):
                    break
        else:
            options.urls.append(arg)
    return options


def _take(options, spec, attached, args, shown):
    """套用一個選項；如果用掉了緊接在後的文字（-XPOST）就回傳 True。"""
    _, name, kind, _, _ = spec
    if kind == "flag":
        setattr(options, _dest(name), True)
        return False
    if kind == "remote":
        options.outputs.append(("remote", None))
        return False
    if attached is not None:
        value = attached
    elif args:
        value = args.pop(0)
    else:
        raise _usage(f"option {shown}: requires parameter")
    _apply(options, name, kind, value, shown)
    return attached is not None


def _apply(options, name, kind, value, shown):
    if kind == "text":
        setattr(options, _dest(name), value)
    elif kind == "int":
        if not re.fullmatch(r"-?[0-9]+", value):
            raise _usage(f"option {shown}: expected a proper numerical parameter")
        setattr(options, _dest(name), int(value))
    elif kind == "float":
        if not re.fullmatch(r"[0-9]+(\.[0-9]*)?|\.[0-9]+", value):
            raise _usage(f"option {shown}: expected a positive numerical parameter")
        setattr(options, _dest(name), float(value))
    elif kind == "list":
        getattr(options, _dest(name)).append(value)
    elif kind == "data":
        options.data.append((name, value))
    elif kind == "form":
        options.form.append((name, value))
    elif kind == "output":
        options.outputs.append(("file", value))
    elif kind == "url":
        options.urls.append(value)
