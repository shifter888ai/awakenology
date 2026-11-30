import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class ProductionWorkerIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.worker = (ROOT / "worker.js").read_text(encoding="utf-8")
        cls.builder = (ROOT / "scripts/static_html_poc/build_production.py").read_text(encoding="utf-8")
        cls.config = json.loads((ROOT / "wrangler.production-staging.jsonc").read_text(encoding="utf-8"))
        cls.workflow = (ROOT / ".github/workflows/production-static-staging.yml").read_text(encoding="utf-8")

    def test_worker_bypasses_only_successful_html_with_exact_build_header(self):
        self.assertIn("response.status === 200", self.worker)
        self.assertIn('response.headers.get("X-Awakenology-Build") === "production-static-v1"', self.worker)
        self.assertIn('contentType.toLowerCase().includes("text/html")', self.worker)
        self.assertIn("function withoutProductionBuildMarker(response)", self.worker)
        self.assertIn('headers.delete("X-Awakenology-Build")', self.worker)
        self.assertIn("response = withoutProductionBuildMarker(response);", self.worker)
        self.assertLess(self.worker.index("if (isVerifiedProductionHtml(response)) return response;"),
                        self.worker.index("response = withoutProductionBuildMarker(response);"))
        self.assertLess(self.worker.index("response = withoutProductionBuildMarker(response);"),
                        self.worker.index('const contentType = response.headers.get("content-type")', self.worker.index("let response = await env.ASSETS.fetch(request);")))

    def test_marked_not_found_html_is_transformed_instead_of_bypassed(self):
        self.assertIn("response.status === 200", self.worker)
        self.assertIn("response = withoutProductionBuildMarker(response);", self.worker)
        self.assertIn('.on("header.site-header"', self.worker)
        self.assertIn('.on("footer"', self.worker)

    def test_private_routes_are_rejected_before_public_asset_fetch(self):
        asset_fetch = self.worker.index("const response = await env.ASSETS.fetch(request);")
        self.assertLess(self.worker.index("if (isEditorHost) return handleEditorRequest"), asset_fetch)
        self.assertLess(self.worker.index("if (isEditorPath || isEditorApi || isPublishApi)"), asset_fetch)
        self.assertLess(self.worker.index('url.pathname === "/ai-search"'), asset_fetch)

    def test_worker_preserves_original_url_for_cloudflare_asset_index_resolution(self):
        self.assertIn("Let Cloudflare Assets resolve directory index files from the original URL.", self.worker)
        self.assertNotIn("assetRequestUrl.pathname += \"index.html\";", self.worker)
        self.assertIn("env.ASSETS.fetch(request)", self.worker)

    def test_builder_uses_bounded_marker_rule_and_excludes_private_html(self):
        self.assertIn("def production_headers(public_html):", self.builder)
        self.assertIn('production_headers(public_html)', self.builder)
        self.assertIn('return "/*\\n" + PRODUCTION_HEADER + "\\n"', self.builder)
        self.assertIn('path.startswith("editor/")', self.builder)
        self.assertIn('required_control_files = {"404.html", "robots.txt", "sitemap.xml"}', self.builder)
        self.assertIn('rule_count > 100', self.builder)

    def test_staging_config_is_workers_dev_only_and_uses_production_artifact(self):
        self.assertEqual(self.config["name"], "awakenology-production-static-staging")
        self.assertTrue(self.config["workers_dev"])
        self.assertEqual(self.config["main"], "./worker.js")
        self.assertEqual(self.config["assets"]["directory"], "./dist-production/")
        self.assertEqual(self.config["assets"]["binding"], "ASSETS")
        self.assertTrue(self.config["assets"]["run_worker_first"])
        self.assertEqual(self.config["assets"]["not_found_handling"], "404-page")
        for forbidden in ("routes", "vars", "send_email", "account_id", "env"):
            self.assertNotIn(forbidden, self.config)

    def test_pull_request_validation_targets_current_main_base(self):
        self.assertIn("      - main", self.workflow)
        self.assertNotIn("      - plan/production-static-html-build", self.workflow)

    def test_staging_deployment_requires_manual_true_confirmation(self):
        self.assertIn("workflow_dispatch:", self.workflow)
        self.assertIn("confirm_staging_deploy:", self.workflow)
        self.assertIn("default: false", self.workflow)
        self.assertIn("inputs.confirm_staging_deploy == true", self.workflow)
        self.assertIn("deploy --config wrangler.production-staging.jsonc", self.workflow)


if __name__ == "__main__":
    unittest.main()
