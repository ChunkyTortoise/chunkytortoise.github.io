"""Exercise anonymous link collection and HTTP failure handling."""

import importlib.util
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest import TestCase, main
from urllib.error import HTTPError

spec = importlib.util.spec_from_file_location(
    "links", Path(__file__).resolve().parents[1] / "scripts/check_public_links.py"
)
links = importlib.util.module_from_spec(spec)
spec.loader.exec_module(links)


class Response:
    status = 200

    def __init__(self, url):
        self.url = url

    def geturl(self):
        return self.url

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class PublicLinksTests(TestCase):
    def test_collects_deduplicated_external_and_existing_local(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "resume.pdf").write_bytes(b"pdf")
            (root / "index.html").write_text(
                '<a href="resume.pdf">Resume</a><a href="https://example.com">One</a><a href="https://example.com">Two</a>'
            )
            self.assertEqual(
                links.collect_links(root, ["index.html"]), (["https://example.com"], [])
            )

    def test_missing_local_file(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "index.html").write_text('<a href="missing.pdf">Resume</a>')
            self.assertEqual(
                links.collect_links(root, ["index.html"])[1],
                ["index.html: missing missing.pdf"],
            )

    def test_missing_local_image(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "case").mkdir()
            (root / "assets").mkdir()
            (root / "assets" / "ok.svg").write_text("<svg/>")
            (root / "case" / "page.html").write_text(
                '<img src="../assets/ok.svg"><img src="../assets/gone.png">'
                '<img src="https://example.com/remote.png">'
            )
            self.assertEqual(
                links.collect_links(root, ["case/page.html"]),
                ([], ["case/page.html: missing ../assets/gone.png"]),
            )

    def test_anonymous_success(self):
        def opener(request, timeout):
            self.assertNotIn("Authorization", request.headers)
            return Response(request.full_url)

        self.assertIsNone(links.check_url("https://example.com", opener))

    def serve(self, needs_cookie):
        """Start a site that sends a visitor without its cookie back to itself."""

        class Site(BaseHTTPRequestHandler):
            def do_GET(self):
                if needs_cookie and self.headers.get("Cookie") == "seen=1":
                    self.send_response(200)
                else:
                    self.send_response(303)
                    self.send_header("Location", "/")
                    if needs_cookie:
                        self.send_header("Set-Cookie", "seen=1")
                self.end_headers()

            def log_message(self, *args):
                pass

        server = HTTPServer(("127.0.0.1", 0), Site)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        Thread(target=server.serve_forever, daemon=True).start()
        return f"http://127.0.0.1:{server.server_port}/"

    def test_site_that_needs_its_own_cookie_passes(self):
        self.assertIsNone(links.check_url(self.serve(needs_cookie=True), attempts=1))

    def test_endless_redirect_still_fails(self):
        self.assertIn(
            "infinite loop",
            links.check_url(self.serve(needs_cookie=False), attempts=1),
        )

    def test_login_redirect_fails(self):
        self.assertIn(
            "redirects to login",
            links.check_url(
                "https://example.com",
                lambda *a, **k: Response("https://example.com/auth/app"),
            ),
        )

    def test_404_fails(self):
        def opener(request, timeout):
            raise HTTPError(request.full_url, 404, "Not Found", {}, None)

        self.assertIn("404", links.check_url("https://example.com", opener))

    def test_transient_503_is_retried(self):
        calls = []

        def opener(request, timeout):
            calls.append(request.full_url)
            if len(calls) < 3:
                raise HTTPError(request.full_url, 503, "Service Unavailable", {}, None)
            return Response(request.full_url)

        self.assertIsNone(links.check_url("https://example.com", opener, sleep=lambda s: None))
        self.assertEqual(len(calls), 3)

    def test_persistent_503_fails_after_retries(self):
        calls = []

        def opener(request, timeout):
            calls.append(1)
            raise HTTPError(request.full_url, 503, "Service Unavailable", {}, None)

        result = links.check_url("https://example.com", opener, sleep=lambda s: None)
        self.assertIn("503", result)
        self.assertEqual(len(calls), 3)

    def test_404_is_not_retried(self):
        calls = []

        def opener(request, timeout):
            calls.append(1)
            raise HTTPError(request.full_url, 404, "Not Found", {}, None)

        self.assertIn("404", links.check_url("https://example.com", opener, sleep=lambda s: None))
        self.assertEqual(len(calls), 1)


if __name__ == "__main__":
    main()
