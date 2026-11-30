"""Offline regression tests for the integrated staging smoke-check HTTP helper."""
import io
import unittest
import urllib.error
from unittest.mock import patch

from check_production_staging import BASE, NoRedirect, request


class ProductionStagingRequestTests(unittest.TestCase):
    def test_no_redirect_handler_exposes_redirect_response(self):
        handler = NoRedirect()
        result = handler.redirect_request(None, None, 301, "Moved", {}, "https://example.test/search/")
        self.assertIsNone(result)

    @patch("urllib.request.build_opener")
    def test_redirect_check_uses_no_redirect_handler_and_returns_location(self, build_opener):
        class RedirectOpener:
            def open(self, req, timeout):
                self.request = req
                raise urllib.error.HTTPError(
                    req.full_url,
                    301,
                    "Moved Permanently",
                    {"Location": "/search/"},
                    io.BytesIO(b""),
                )

        opener = RedirectOpener()
        build_opener.return_value = opener

        status, headers, body = request("/ai-search/", follow_redirects=False)

        self.assertEqual(status, 301)
        self.assertEqual(headers.get("location"), "/search/")
        self.assertEqual(body, b"")
        self.assertEqual(opener.request.full_url, BASE + "/ai-search/")
        self.assertEqual(build_opener.call_count, 1)
        self.assertEqual(len(build_opener.call_args.args), 1)
        self.assertIsInstance(build_opener.call_args.args[0], NoRedirect)

    @patch("urllib.request.build_opener")
    def test_normal_requests_keep_standard_redirect_following(self, build_opener):
        class Response:
            code = 200
            headers = {"Content-Type": "text/html"}

            def read(self):
                return b"ok"

        class Opener:
            def open(self, req, timeout):
                return Response()

        build_opener.return_value = Opener()

        status, headers, body = request("/")

        self.assertEqual(status, 200)
        self.assertEqual(headers.get("content-type"), "text/html")
        self.assertEqual(body, b"ok")
        build_opener.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
