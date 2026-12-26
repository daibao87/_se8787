"""輸出：檔案或標準輸出、進度顯示、-w 格式字串。"""

import os
import re
import sys
import time

from . import errors
from .errors import CurlError


class Output:
    """收到第一筆資料時才開檔，連線失敗就不會留下空檔案或蓋掉舊檔。"""

    def __init__(self, path=None, resume=False):
        self.path = path  # None 代表標準輸出
        self.resume = resume
        self.base = self._current_size() if resume else 0
        self.written = 0
        self._file = None

    def _current_size(self):
        if self.path is None:
            return 0
        try:
            with open(self.path, "rb") as file:
                return file.seek(0, 2)
        except FileNotFoundError:
            return 0
        except OSError as exc:
            raise CurlError(errors.WRITE, f"Can't open '{self.path}': {exc.strerror}") from None

    def open(self):
        if self._file is not None:
            return
        if self.path is None:
            self._file = sys.stdout.buffer
            return
        try:
            if self.resume and self.base:
                self._file = open(self.path, "r+b")
                self._file.seek(self.base)
                self._file.truncate()  # 重試時丟掉上一次寫到一半的部分
            else:
                self._file = open(self.path, "wb")
        except OSError as exc:
            raise CurlError(errors.WRITE, f"Failed to open the file {self.path}: {exc.strerror}") from None

    def write(self, data):
        self.open()
        try:
            self._file.write(data)
            if self.path is None:
                self._file.flush()  # 串流回應要立刻看得到
        except OSError as exc:
            if self.path is None:  # 例如 mycurl ... | head：避免結束時 Python 再次 flush 又出錯
                os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
            raise CurlError(errors.WRITE, f"Failure writing output: {exc.strerror}") from None
        self.written += len(data)

    def reset(self):
        """重試前呼叫，下次 open() 會重新開檔。"""
        self.close()
        self.written = 0

    def close(self):
        if self._file is not None and self.path is not None:
            try:
                self._file.close()
            except OSError as exc:
                raise CurlError(errors.WRITE, f"Failure writing output: {exc.strerror}") from None
        self._file = None


def _human(size):
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024:
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TB"


class Progress:
    def __init__(self, enabled, total=None, done=0):
        self.enabled = enabled
        self.total = total
        self.done = self.first = done
        self.start = time.monotonic()
        self._last = 0.0

    def update(self, count):
        self.done += count
        if self.enabled and time.monotonic() - self._last > 0.1:
            self._draw()

    def _draw(self):
        self._last = time.monotonic()
        speed = (self.done - self.first) / max(self._last - self.start, 1e-6)
        if self.total:
            ratio = min(self.done / self.total, 1)
            bar = "#" * int(ratio * 30)
            text = f"[{bar:<30}] {ratio:4.0%}  {_human(self.done)} / {_human(self.total)}  {_human(speed)}/s"
        else:
            text = f"{_human(self.done)}  {_human(speed)}/s"
        sys.stderr.write(f"\r{text:<78}")
        sys.stderr.flush()

    def finish(self):
        if self.enabled:
            self._draw()
            sys.stderr.write("\n")


def write_out(template, variables):
    """處理 -w：%{name} 變數、%% 以及 \\n \\r \\t。未知的變數輸出空字串。"""
    escapes = {"n": "\n", "r": "\r", "t": "\t"}

    def replace(match):
        token = match[0]
        if token == "%%":
            return "%"
        if token[0] == "\\":
            return escapes.get(token[1], token)
        return str(variables.get(match[1], ""))

    return re.sub(r"%%|%\{([^}]*)\}|\\.", replace, template)
