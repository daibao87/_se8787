"""端對端測試：每個測試都真的執行 `python -m mycurl`，再檢查輸出與結束代碼。"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from mycurl.connection import bypass_proxy  # noqa: E402
from mycurl.cookies import CookieJar  # noqa: E402
from mycurl.errors import CurlError  # noqa: E402
from mycurl.url import parse_url  # noqa: E402
from server import FILE, Handler, RawServer, Server  # noqa: E402


class Case(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = Server()
        cls.addClassCleanup(cls.server.close)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)

    def run_curl(self, *args, code=0, stdin=b"", env=None):
        environ = {k: v for k, v in os.environ.items() if not k.lower().endswith("_proxy")}
        environ.update(PYTHONPATH=str(ROOT), PYTHONIOENCODING="utf-8", **(env or {}))
        result = subprocess.run(
            [sys.executable, "-m", "mycurl", *map(str, args)],
            input=stdin,
            capture_output=True,
            cwd=self.dir,
            env=environ,
            timeout=30,
        )
        self.assertEqual(result.returncode, code, result.stderr.decode("utf-8", "replace"))
        self.stderr = result.stderr.decode("utf-8", "replace")
        return result.stdout

    def echo(self, *args, path="/echo", **kwargs):
        return json.loads(self.run_curl(*args, self.server.url(path), **kwargs))

    def raw(self, reply):
        server = RawServer(reply)
        self.addCleanup(server.close)
        return server


class RequestTests(Case):
    def test_plain_get(self):
        got = self.echo()
        self.assertEqual(got["method"], "GET")
        self.assertEqual(got["headers"]["host"], f"127.0.0.1:{self.server.port}")
        self.assertTrue(got["headers"]["user-agent"].startswith("mycurl/"))

    def test_custom_headers(self):
        got = self.echo("-H", "X-Test: 1", "-H", "Accept:", "-H", "X-Empty;", "-A", "agent", "-e", "http://r/")
        self.assertEqual(got["headers"]["x-test"], "1")
        self.assertNotIn("accept", got["headers"])
        self.assertEqual(got["headers"]["x-empty"], "")
        self.assertEqual(got["headers"]["user-agent"], "agent")
        self.assertEqual(got["headers"]["referer"], "http://r/")

    def test_header_injection_is_rejected(self):
        self.run_curl("-H", "X: a\r\nEvil: 1", self.server.url("/echo"), code=43)

    def test_data(self):
        got = self.echo("-d", "a=1", "-d", "-5")
        self.assertEqual(got["method"], "POST")
        self.assertEqual(got["body"], "a=1&-5")
        self.assertEqual(got["headers"]["content-type"], "application/x-www-form-urlencoded")

    def test_data_from_file(self):
        (self.dir / "in.txt").write_bytes(b"x\r\ny\n")
        self.assertEqual(self.echo("-d", "@in.txt")["body"], "xy")
        self.assertEqual(self.echo("--data-binary", "@in.txt")["body"], "x\r\ny\n")
        self.assertEqual(self.echo("--data-raw", "@in.txt")["body"], "@in.txt")
        self.assertEqual(self.echo("-d", "@-", stdin=b"from stdin")["body"], "from stdin")

    def test_urlencode_and_get(self):
        got = self.echo("-G", "--data-urlencode", "q=a b&中", "-d", "n=1", path="/echo?z=0")
        self.assertEqual(got["method"], "GET")
        self.assertEqual(got["path"], "/echo?z=0&q=a+b%26%E4%B8%AD&n=1")

    def test_json(self):
        got = self.echo("--json", '{"a":', "--json", "1}")
        self.assertEqual(got["body"], '{"a":1}')
        self.assertEqual(got["headers"]["content-type"], "application/json")
        self.assertEqual(got["headers"]["accept"], "application/json")

    def test_multipart(self):
        (self.dir / "pic.png").write_bytes(b"\x89PNG\x00")
        got = self.echo("-F", "name=小明", "-F", "file=@pic.png", "-F", "t=@pic.png;type=a/b;filename=q.x")
        self.assertIn("multipart/form-data; boundary=", got["headers"]["content-type"])
        body = got["body"].encode("latin-1").decode("utf-8", "replace")
        self.assertIn('name="name"\r\n\r\n小明\r\n', body)
        self.assertIn('name="file"; filename="pic.png"\r\nContent-Type: image/png', body)
        self.assertIn('name="t"; filename="q.x"\r\nContent-Type: a/b', body)

    def test_upload(self):
        (self.dir / "up.txt").write_bytes(b"payload")
        got = self.echo("-T", "up.txt", path="/upload/")
        self.assertEqual((got["method"], got["path"], got["body"]), ("PUT", "/upload/up.txt", "payload"))

    def test_chunked_upload(self):
        got = self.echo("-H", "Transfer-Encoding: chunked", "-d", "abc")
        self.assertEqual(got["body"], "abc")
        self.assertNotIn("content-length", got["headers"])

    def test_auth(self):
        self.assertEqual(self.echo("-u", "me:pw")["headers"]["authorization"], "Basic bWU6cHc=")
        self.assertEqual(self.echo("--oauth2-bearer", "tok")["headers"]["authorization"], "Bearer tok")
        url = f"http://me:pw@127.0.0.1:{self.server.port}/echo"
        self.assertEqual(json.loads(self.run_curl(url))["headers"]["authorization"], "Basic bWU6cHc=")

    def test_method_and_attached_value(self):
        self.assertEqual(self.echo("-XDELETE")["method"], "DELETE")


class ResponseTests(Case):
    def test_head_and_include(self):
        self.assertTrue(self.run_curl("-I", self.server.url("/file.bin")).startswith(b"HTTP/1.1 200"))
        out = self.run_curl("-i", self.server.url("/status/404"))
        self.assertTrue(out.startswith(b"HTTP/1.1 404"))
        self.assertTrue(out.endswith(b"\r\n\r\nstatus body"))

    def test_fail(self):
        self.assertEqual(self.run_curl("-f", self.server.url("/status/404"), code=22), b"")
        self.assertIn("404", self.stderr)
        out = self.run_curl("--fail-with-body", self.server.url("/status/500"), code=22)
        self.assertEqual(out, b"status body")

    def test_compressed(self):
        self.assertEqual(self.run_curl("--compressed", self.server.url("/gzip")), b"hello gzip")
        self.assertEqual(self.run_curl("--compressed", self.server.url("/deflate")), b"hello deflate")
        self.assertEqual(self.run_curl("--compressed", self.server.url("/deflate?raw=1")), b"hello deflate")
        self.assertNotEqual(self.run_curl(self.server.url("/gzip")), b"hello gzip")

    def test_chunked_with_extension_and_trailer(self):
        server = self.raw(
            b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\nContent-Length: 1\r\n\r\n"
            b"5;x=y\r\nhello\r\n6\r\n world\r\n0\r\nX-T: 1\r\n\r\n"
        )
        self.assertEqual(self.run_curl(server.url()), b"hello world")

    def test_interim_response_and_read_until_close(self):
        server = self.raw(b"HTTP/1.1 103 Early Hints\r\nLink: x\r\n\r\nHTTP/1.0 200 OK\r\n\r\nbody")
        self.assertEqual(self.run_curl(server.url()), b"body")

    def test_bad_responses(self):
        for reply, code in [
            (b"", 52),
            (b"garbage\r\n", 1),
            (b"HTTP/1.1 200 OK\r\nContent-Length: 10\r\n\r\nabc", 18),
            (b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n5\r\nab", 18),
            (b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n-5\r\nab", 56),
            (b"HTTP/1.1 200 OK\r\nContent-Length: 1\r\nContent-Length: 2\r\n\r\nab", 8),
        ]:
            with self.subTest(reply=reply):
                self.run_curl(self.raw(reply).url(), code=code)

    def test_write_out_and_dump_header(self):
        out = self.run_curl(
            "-s", "-o", "f", "-D", "h", "-w", r"%{http_code} %{size_download} 100%%\n%{nope}",
            self.server.url("/file.bin"),
        )
        self.assertEqual(out, b"200 102400 100%\n")
        self.assertEqual((self.dir / "f").read_bytes(), FILE)
        self.assertTrue((self.dir / "h").read_bytes().startswith(b"HTTP/1.1 200"))

    def test_verbose_goes_to_stderr(self):
        out = self.run_curl("-v", self.server.url("/status/200"))
        self.assertEqual(out, b"status body")
        self.assertIn("> GET /status/200 HTTP/1.1", self.stderr)
        self.assertIn("< HTTP/1.1 200", self.stderr)


class FileTests(Case):
    def test_remote_name_and_multiple_urls(self):
        out = self.run_curl(
            "-O", self.server.url("/file.bin?x=1"), "-o", "two", self.server.url("/status/200"),
            self.server.url("/status/200"),
        )
        self.assertEqual((self.dir / "file.bin").read_bytes(), FILE)
        self.assertEqual((self.dir / "two").read_bytes(), b"status body")
        self.assertEqual(out, b"status body")
        self.run_curl("-O", self.server.url("/"), code=23)

    def test_range(self):
        self.assertEqual(self.run_curl("-r", "10-19", self.server.url("/file.bin")), FILE[10:20])

    def test_resume(self):
        target = self.dir / "part"
        target.write_bytes(FILE[:5000])
        for _ in range(2):  # 第二次檔案已完整，內容不應改變
            self.run_curl("-C", "-", "-o", "part", self.server.url("/file.bin"))
            self.assertEqual(target.read_bytes(), FILE)

    def test_resume_never_corrupts_file(self):
        target = self.dir / "part"
        target.write_bytes(b"keep")
        self.run_curl("-C", "-", "-o", "part", self.server.url("/status/200"), code=33)
        self.run_curl("-C", "-", "-o", "part", self.server.url("/status/404"), code=22)
        self.assertEqual(target.read_bytes(), b"keep")

    def test_failed_connection_keeps_existing_file(self):
        (self.dir / "f").write_bytes(b"old")
        self.run_curl("-o", "f", "http://127.0.0.1:1/", code=7)
        self.assertEqual((self.dir / "f").read_bytes(), b"old")


class RedirectTests(Case):
    def follow(self, code, *args, to="/echo"):
        return self.echo("-L", *args, path=f"/redirect?code={code}&to={to}")

    def test_not_followed_by_default(self):
        out = self.run_curl("-w", " %{redirect_url}", self.server.url("/redirect?to=/echo"))
        self.assertEqual(out.decode(), "moved " + self.server.url("/echo"))
        self.run_curl(self.server.url("/redirect?to=ftp://x/"))

    def test_method_rules(self):
        for code, method, body in [(301, "GET", ""), (302, "GET", ""), (303, "GET", ""), (307, "POST", "a=1"), (308, "POST", "a=1")]:
            with self.subTest(code=code):
                got = self.follow(code, "-d", "a=1")
                self.assertEqual((got["method"], got["body"]), (method, body))

    def test_limits_and_protocols(self):
        self.run_curl("-L", "--max-redirs", "3", self.server.url("/loop"), code=47)
        self.run_curl("-L", self.server.url("/redirect?to=file:///etc/passwd"), code=1)

    def test_credentials_stay_on_same_origin(self):
        secrets = ["-u", "me:pw", "-H", "Cookie: a=1", "-b", "b=2"]
        same = self.follow(302, *secrets)["headers"]
        self.assertIn("authorization", same)
        self.assertIn("cookie", same)

        other = Server()
        self.addCleanup(other.close)
        for args in (secrets, ["-H", "Authorization: Bearer t"], ["--oauth2-bearer", "t"]):
            headers = self.follow(302, *args, to=other.url("/echo"))["headers"]
            self.assertNotIn("authorization", headers)
            self.assertNotIn("cookie", headers)


class CookieTests(Case):
    def test_save_and_send(self):
        self.run_curl("-c", "jar", self.server.url("/set-cookie"))
        text = (self.dir / "jar").read_text()
        self.assertIn("#HttpOnly_127.0.0.1\tFALSE\t/\tFALSE\t0\tsid\tabc", text)
        self.assertNotIn("gone", text)
        self.assertNotIn("evil", text)
        self.assertEqual(self.echo("-b", "jar", "-b", "x=1")["headers"]["cookie"], "sid=abc; x=1")

    def test_cookies_apply_during_redirect(self):
        got = self.run_curl("-L", "-b", "", self.server.url("/set-cookie"), self.server.url("/echo"))
        self.assertEqual(json.loads(got)["headers"]["cookie"], "sid=abc")

    def test_scope(self):
        jar = CookieJar()
        jar.set_from_header("a=1; Domain=example.com; Path=/x; Secure", parse_url("https://www.example.com/"))
        self.assertEqual(jar.header_for(parse_url("https://api.example.com/x/y")), "a=1")
        for url in ("http://api.example.com/x", "https://api.example.com/xy", "https://badexample.com/x"):
            self.assertEqual(jar.header_for(parse_url(url)), "")

    def test_old_expires_format_deletes(self):
        jar, url = CookieJar(), parse_url("http://h.test/")
        jar.set_from_header("a=1", url)
        jar.set_from_header("a=1; Expires=Thu, 01-Jan-1970 00:00:00 GMT", url)
        self.assertEqual(jar.header_for(url), "")


class NetworkTests(Case):
    def test_error_codes(self):
        self.run_curl("http://no-such-host.invalid/", code=6)
        self.run_curl("http://127.0.0.1:1/", code=7)
        self.run_curl("ftp://127.0.0.1/", code=1)
        self.run_curl("http://", code=3)
        self.run_curl("--nope", code=2)
        self.run_curl("-o", code=2)
        self.run_curl(code=2)

    def test_silent(self):
        self.run_curl("-s", "http://127.0.0.1:1/", code=7)
        self.assertEqual(self.stderr, "")
        self.run_curl("-sS", "http://127.0.0.1:1/", code=7)
        self.assertIn("(7)", self.stderr)

    def test_timeout(self):
        self.run_curl("-m", "0.3", self.server.url("/slow"), code=28)

    def test_retry(self):
        Handler.flaky_hits = 0
        out = self.run_curl("--retry", "3", "--retry-delay", "0", self.server.url("/flaky"))
        self.assertEqual(out, b"finally")
        self.assertEqual(Handler.flaky_hits, 3)

    def test_resolve(self):
        port = self.server.port
        out = self.run_curl("--resolve", f"fake.test:{port}:127.0.0.1", self.server.url("/echo", "fake.test"))
        self.assertEqual(json.loads(out)["headers"]["host"], f"fake.test:{port}")

    def test_http_proxy(self):
        proxy = self.raw(b"HTTP/1.1 200 OK\r\nContent-Length: 3\r\n\r\nvia")
        address = f"http://u:p@127.0.0.1:{proxy.port}"
        self.assertEqual(self.run_curl("-x", address, "http://site.test/a?b"), b"via")
        self.assertTrue(proxy.requests[0].startswith(b"GET http://site.test/a?b HTTP/1.1\r\n"))
        self.assertIn(b"Proxy-Authorization: Basic dTpw", proxy.requests[0])
        self.assertEqual(self.run_curl("http://site.test/", env={"http_proxy": address}), b"via")
        self.echo(env={"http_proxy": address, "no_proxy": "127.0.0.0/8"})
        self.assertEqual(len(proxy.requests), 2)

    def test_proxy_refuses_tunnel(self):
        proxy = self.raw(b"HTTP/1.1 403 Forbidden\r\n\r\n")
        self.run_curl("-x", f"127.0.0.1:{proxy.port}", "https://site.test/", code=56)
        self.assertTrue(proxy.requests[0].startswith(b"CONNECT site.test:443 HTTP/1.1"))

    def test_no_proxy_rules(self):
        self.assertTrue(bypass_proxy("a.example.com", "x, .example.com"))
        self.assertTrue(bypass_proxy("10.1.2.3", "10.0.0.0/8"))
        self.assertFalse(bypass_proxy("badexample.com", "example.com"))


@unittest.skipUnless(shutil.which("openssl"), "需要 openssl 指令來產生測試憑證")
class TlsTests(Case):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.cert, key = Path(temp.name, "cert.pem"), Path(temp.name, "key.pem")
        subprocess.run(
            ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2",
             "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost",
             "-addext", "keyUsage=critical,digitalSignature,keyCertSign",
             "-keyout", str(key), "-out", str(cls.cert)],
            check=True, capture_output=True,
        )  # fmt: skip
        cls.tls = Server(cls.cert, key)
        cls.addClassCleanup(cls.tls.close)

    def test_certificate_checks(self):
        url = self.tls.url("/status/200", "localhost")
        self.run_curl(url, code=60)  # 不受信任
        self.assertEqual(self.run_curl("--cacert", self.cert, url), b"status body")
        self.run_curl("--cacert", self.cert, self.tls.url("/status/200"), code=60)  # 主機名稱不符
        self.assertEqual(self.run_curl("-k", url), b"status body")

    def test_plain_server_is_not_tls(self):
        self.run_curl(self.server.url("/").replace("http:", "https:"), code=35)


class UrlTests(unittest.TestCase):
    def test_parse(self):
        url = parse_url("Example.com:8080/中 文?q=%20#frag")
        self.assertEqual(str(url), "http://example.com:8080/%E4%B8%AD%20%E6%96%87?q=%20")
        self.assertEqual(parse_url("https://[::1]/").host_header, "[::1]")
        self.assertEqual(parse_url("http://中文.tw/").host, "xn--fiq228c.tw")
        self.assertEqual(parse_url("http://h?x=1").target, "/?x=1")

    def test_dot_segments(self):
        for path, expected in [
            ("/a/../b", "/b"), ("/a/./b/..", "/a/"), ("/../../x", "/x"), ("/a//b/", "/a//b/"),
            ("/a/.", "/a/"), ("/..a/.b", "/..a/.b"), ("", "/"),
        ]:  # fmt: skip
            with self.subTest(path=path):
                self.assertEqual(parse_url("http://h" + path).target, expected)

    def test_invalid(self):
        for text in ("http://h:99999/", "http://h:abc/", "http://a\r\nb/", "http://a b/"):
            with self.subTest(text=text), self.assertRaises(CurlError) as caught:
                parse_url(text)
            self.assertEqual(caught.exception.code, 3)

    def test_join(self):
        base = parse_url("http://h/a/b?x")
        self.assertEqual(str(base.join("../c")), "http://h/c")
        self.assertEqual(str(base.join("//other/z")), "http://other/z")


if __name__ == "__main__":
    unittest.main()
