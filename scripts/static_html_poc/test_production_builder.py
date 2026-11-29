import unittest

from build_production import (
    PRODUCTION_MARKER,
    PRODUCTION_HEADER,
    production_headers,
    add_production_marker,
    is_public_asset,
)


class ProductionStaticBuilderTests(unittest.TestCase):
    def test_marker_is_inserted_before_head_close_without_rewriting_body(self):
        source = "<!doctype html><html><head><title>Example</title></head><body><article>Keep  text</article></body></html>"
        result = add_production_marker(source, "index.html")
        self.assertEqual(result.count(PRODUCTION_MARKER), 1)
        self.assertIn("</title>" + PRODUCTION_MARKER + "</head>", result)
        self.assertTrue(result.endswith("<body><article>Keep  text</article></body></html>"))

    def test_production_headers_mark_only_prebuilt_public_html_routes(self):
        headers = production_headers(["index.html", "English/index.html", "Chinese/index.html"])
        self.assertIn("/\n" + PRODUCTION_HEADER, headers)
        self.assertIn("/index.html\n" + PRODUCTION_HEADER, headers)
        self.assertIn("/English/\n" + PRODUCTION_HEADER, headers)
        self.assertIn("/English/index.html\n" + PRODUCTION_HEADER, headers)
        self.assertNotIn("/404.html", headers)
        self.assertNotIn("editor/", headers)
        self.assertNotIn("X-Robots-Tag", headers)
        self.assertNotIn("noindex", headers.lower())

    def test_production_headers_use_one_wildcard_rule(self):
        headers = production_headers(["index.html", "English/index.html", "Chinese/index.html"])
        self.assertEqual(headers, "/*\n" + PRODUCTION_HEADER + "\n")
        self.assertEqual(len([line for line in headers.splitlines() if line and not line.startswith(" ")]), 1)
        self.assertNotIn("X-Robots-Tag", headers)

    def test_production_headers_rule_applies_to_public_html_routes(self):
        headers = production_headers(["index.html", "English/index.html", "Chinese/index.html"])
        self.assertIn("/*", headers)
        self.assertIn(PRODUCTION_HEADER.strip(), headers)

    def test_production_headers_fail_closed_without_root_route(self):
        with self.assertRaisesRegex(AssertionError, "public root HTML route"):
            production_headers(["English/index.html"])

    def test_marker_detection_is_case_insensitive(self):
        source = '<html><head><META NAME="AWAKENOLOGY-BUILD" content="other"></head><body></body></html>'
        with self.assertRaisesRegex(AssertionError, "already exists"):
            add_production_marker(source, "index.html")

    def test_missing_or_ambiguous_head_close_fails_closed(self):
        for source in (
            "<html><head><title>Broken</title><body></body></html>",
            "<html><head></head></html></head>",
        ):
            with self.subTest(source=source):
                with self.assertRaises(AssertionError):
                    add_production_marker(source, "index.html")

    def test_public_asset_filter_excludes_runtime_and_private_paths(self):
        self.assertTrue(is_public_asset("assets/site.css"))
        self.assertTrue(is_public_asset("gallery/cover.webp"))
        self.assertTrue(is_public_asset("search/client.js"))
        for path in (
            "worker.js",
            "editor-worker.js",
            "wrangler.jsonc",
            "migration-manifest.json",
            "scripts/build.js",
            "tests/fixture.json",
            "Internal/notes.txt",
            "New-Article/draft.html",
            "github-editor/index.html",
            "editor/index.html",
            "src/editor-runtime.js",
        ):
            with self.subTest(path=path):
                self.assertFalse(is_public_asset(path))


if __name__ == "__main__":
    unittest.main()
