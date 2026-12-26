"""測試用的本機伺服器，不需要網路。

Server 是一般的 HTTP 伺服器；RawServer 原封不動送出指定的位元組，用來模擬不正常的回應。
"""

import gzip
import json
import socket
import ssl
import threading
import time
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

FILE = bytes(range(256)) * 400  # 102400 位元組


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    flaky_hits = 0

    def log_message(self, *args):
        pass

    def _reply(self, status=200, body=b"", headers=()):
        self.send_response(status)
        for name, value in headers:
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _read_body(self):
        if self.headers.get("Transfer-Encoding") == "chunked":
            data = b""
            while size := int(self.rfile.readline(), 16):
                data += self.rfile.read(size)
                self.rfile.readline()
            self.rfile.readline()
            return data
        return self.rfile.read(int(self.headers.get("Content-Length", 0)))

    def _handle(self):
        body = self._read_body()
        parts = urlsplit(self.path)
        query = {k: v[0] for k, v in parse_qs(parts.query).items()}
        route = parts.path

        if route == "/echo" or route.startswith("/upload/"):
            info = {
                "method": self.command,
                "path": self.path,
                "headers": {k.lower(): v for k, v in self.headers.items()},
                "body": body.decode("latin-1"),
            }
            self._reply(body=json.dumps(info).encode(), headers=[("Content-Type", "application/json")])
        elif route == "/redirect":
            self._reply(int(query.get("code", 302)), b"moved", [("Location", query["to"])])
        elif route == "/loop":
            self._reply(302, headers=[("Location", "/loop")])
        elif route.startswith("/status/"):
            self._reply(int(route[8:]), b"status body")
        elif route == "/gzip":
            self._reply(body=gzip.compress(b"hello gzip"), headers=[("Content-Encoding", "gzip")])
        elif route == "/deflate":
            raw = zlib.compress(b"hello deflate")
            if "raw" in query:
                raw = raw[2:-4]
            self._reply(body=raw, headers=[("Content-Encoding", "deflate")])
        elif route == "/set-cookie":
            self._reply(
                headers=[
                    ("Set-Cookie", "sid=abc; Path=/; HttpOnly"),
                    ("Set-Cookie", "deep=1; Path=/only-here"),
                    ("Set-Cookie", "gone=1; Max-Age=0"),
                    ("Set-Cookie", "evil=1; Domain=example.com"),
                ]
            )
        elif route == "/file.bin":
            start = 0
            requested = self.headers.get("Range", "")
            if requested.startswith("bytes="):
                first, _, last = requested[6:].partition("-")
                start, end = int(first), int(last) if last else len(FILE) - 1
                if start >= len(FILE):
                    self._reply(416, headers=[("Content-Range", f"bytes */{len(FILE)}")])
                    return
                content_range = f"bytes {start}-{end}/{len(FILE)}"
                self._reply(206, FILE[start : end + 1], [("Content-Range", content_range)])
            else:
                self._reply(body=FILE)
        elif route == "/flaky":
            Handler.flaky_hits += 1
            if Handler.flaky_hits < 3:
                self._reply(503, b"busy")
            else:
                self._reply(body=b"finally")
        elif route == "/slow":
            time.sleep(1.5)
            self._reply(body=b"slow")
        else:
            self._reply(404, b"not found")

    do_GET = do_POST = do_PUT = do_HEAD = do_DELETE = do_PATCH = _handle


class _QuietServer(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        pass


class Server:
    def __init__(self, cert=None, key=None):
        self.httpd = _QuietServer(("127.0.0.1", 0), Handler)
        self.port = self.httpd.server_address[1]
        self.scheme = "http"
        if cert:
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(cert, key)
            self.httpd.socket = context.wrap_socket(self.httpd.socket, server_side=True)
            self.scheme = "https"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def url(self, path, host="127.0.0.1"):
        return f"{self.scheme}://{host}:{self.port}{path}"

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class RawServer:
    """每次連線都讀完請求標頭、送出 reply，然後關閉；requests 會記錄收到的標頭。"""

    def __init__(self, reply):
        self.reply = reply
        self.requests = []
        self.sock = socket.create_server(("127.0.0.1", 0))
        self.port = self.sock.getsockname()[1]
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            with conn:
                data = b""
                while b"\r\n\r\n" not in data:
                    received = conn.recv(65536)
                    if not received:
                        break
                    data += received
                self.requests.append(data)
                conn.sendall(self.reply)

    def url(self, path="/"):
        return f"http://127.0.0.1:{self.port}{path}"

    def close(self):
        self.sock.close()
