"""錯誤類別與結束代碼。代碼的意義與 curl 相同，方便 shell script 判斷。"""

UNSUPPORTED_PROTOCOL = 1
USAGE = 2
BAD_URL = 3
PROXY_RESOLVE = 5
RESOLVE = 6
CONNECT = 7
WEIRD_REPLY = 8
PARTIAL = 18
HTTP_ERROR = 22
WRITE = 23
READ = 26
TIMEOUT = 28
RANGE = 33
TLS_HANDSHAKE = 35
BAD_ARGUMENT = 43
TOO_MANY_REDIRECTS = 47
EMPTY_REPLY = 52
SEND = 55
RECV = 56
CERTIFICATE = 60
BAD_ENCODING = 61


class CurlError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message
