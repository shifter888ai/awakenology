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
        asset_fetch = self.worker.index("let response = await env.ASSETS.fetch(request);")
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




    def test_live_cloudflare_route_isolation_is_checked_before_each_deployment(self):
        self.assertIn("check_staging_isolation.py", self.workflow)
        self.assertIn("isolation_before_deploy", self.workflow)
        self.assertIn("isolation_before_rollback", self.workflow)
        self.assertIn("isolation_before_restore", self.workflow)
        self.assertIn("steps.isolation_before_rollback.outcome == 'success'", self.workflow)
        self.assertIn("steps.isolation_before_restore.outcome == 'success'", self.workflow)

    def test_isolated_staging_deployments_are_serialized(self):
        deploy_job = self.workflow.split("  deploy-staging:", 1)[1]
        self.assertIn("concurrency:", deploy_job)
        self.assertIn("group: awakenology-isolated-staging-deploy", deploy_job)
        self.assertIn("cancel-in-progress: false", deploy_job)

    def test_staging_rollback_rehearsal_preflights_baseline_and_restores_safely(self):
        capture_previous = self.workflow.index("id: previous")
        verify_baseline = self.workflow.index("id: verify_previous_baseline")
        preflight_previous = self.workflow.index("id: preflight_previous")
        deploy = self.workflow.index("id: deploy_staging")
        isolation_before_rollback = self.workflow.index("id: isolation_before_rollback")
        rollback = self.workflow.index("id: rollback_previous")
        verify_previous = self.workflow.index("id: verify_previous\n")
        smoke_previous = self.workflow.index("Smoke test rolled-back staging version")
        isolation_before_restore = self.workflow.index("id: isolation_before_restore")
        restore = self.workflow.index("id: restore_current")
        verify_current = self.workflow.index("id: verify_current")
        smoke_restored = self.workflow.index("Smoke test restored current staging version")

        self.assertLess(capture_previous, verify_baseline)
        self.assertLess(verify_baseline, preflight_previous)
        self.assertLess(preflight_previous, deploy)
        self.assertLess(deploy, isolation_before_rollback)
        self.assertLess(isolation_before_rollback, rollback)
        self.assertLess(rollback, verify_previous)
        self.assertLess(verify_previous, smoke_previous)
        self.assertLess(smoke_previous, isolation_before_restore)
        self.assertLess(isolation_before_restore, restore)
        self.assertLess(restore, verify_current)
        self.assertLess(verify_current, smoke_restored)

        baseline_verification = self.workflow[verify_baseline:preflight_previous]
        self.assertIn("deployments status --json", baseline_verification)
        self.assertIn("staging-preflight.json", baseline_verification)
        self.assertIn("staging_version.py verify", baseline_verification)
        self.assertIn("steps.previous.outputs.version_id", baseline_verification)

        preflight_block = self.workflow[preflight_previous:deploy]
        self.assertIn("run_staging_smoke.py", preflight_block)

        deploy_block = self.workflow[deploy:isolation_before_rollback]
        self.assertIn("if: steps.preflight_previous.outcome == 'success'", deploy_block)

        isolation_rollback_block = self.workflow[isolation_before_rollback:rollback]
        self.assertIn("steps.preflight_previous.outcome == 'success'", isolation_rollback_block)
        self.assertIn("steps.deploy_staging.outcome != 'skipped'", isolation_rollback_block)

        rollback_block = self.workflow[rollback:verify_previous]
        self.assertIn("steps.preflight_previous.outcome == 'success'", rollback_block)
        self.assertIn("steps.deploy_staging.outcome != 'skipped'", rollback_block)
        self.assertIn("steps.isolation_before_rollback.outcome == 'success'", rollback_block)

        restore_isolation_block = self.workflow[isolation_before_restore:restore]
        restore_block = self.workflow[restore:verify_current]
        self.assertIn("steps.rollback_previous.outcome != 'skipped'", restore_isolation_block)
        self.assertIn("steps.rollback_previous.outcome != 'skipped'", restore_block)
        self.assertNotIn("steps.verify_previous.outcome == 'success'", restore_block)
        self.assertNotIn("steps.smoke_previous.outcome == 'success'", restore_block)

        self.assertIn("run_staging_smoke.py", self.workflow)
        self.assertIn("deployments status --json --config wrangler.production-staging.jsonc", self.workflow)

    def test_staging_deployment_requires_manual_true_confirmation(self):
        self.assertIn("workflow_dispatch:", self.workflow)
        self.assertIn("confirm_staging_deploy:", self.workflow)
        self.assertIn("default: false", self.workflow)
        self.assertIn("inputs.confirm_staging_deploy == true", self.workflow)
        self.assertIn("deploy --config wrangler.production-staging.jsonc", self.workflow)


if __name__ == "__main__":
    unittest.main()
