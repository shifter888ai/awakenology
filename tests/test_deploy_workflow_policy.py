"""Offline regression tests for the production deployment approval gate."""
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "deploy.yml"
LIVE_AUDIT_WORKFLOW = ROOT / ".github" / "workflows" / "live-seo-runtime-audit.yml"
PRODUCTION_CONFIG = ROOT / "wrangler.production.jsonc"
LEGACY_CONFIG = ROOT / "wrangler.jsonc"


class ProductionDeployApprovalPolicyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = WORKFLOW.read_text(encoding="utf-8")
        cls.live_audit_source = LIVE_AUDIT_WORKFLOW.read_text(encoding="utf-8")
        cls.production_config = json.loads(PRODUCTION_CONFIG.read_text(encoding="utf-8"))
        cls.legacy_config = json.loads(LEGACY_CONFIG.read_text(encoding="utf-8"))

    def test_production_deploy_has_no_automatic_push_trigger(self):
        self.assertIn("workflow_dispatch:", self.source)
        self.assertNotIn("\\n  push:", self.source)

    def test_deploy_requires_explicit_true_confirmation(self):
        self.assertIn("confirm_production_deploy:", self.source)
        self.assertIn("default: false", self.source)
        self.assertIn("type: boolean", self.source)
        self.assertIn("if: ${{ github.event_name == 'workflow_dispatch' && inputs.confirm_production_deploy == true }}", self.source)

    def test_production_deploys_are_serialized_without_gating_policy_tests(self):
        deploy_block = self.source.split("  deploy:", 1)[1]
        self.assertIn("group: awakenology-production-deploy", deploy_block)
        self.assertIn("cancel-in-progress: false", deploy_block)
        self.assertNotIn("concurrency:", self.source.split("jobs:", 1)[0])

    def test_deployment_policy_tests_run_on_relevant_pull_requests(self):
        self.assertIn("pull_request:", self.source)
        self.assertIn(".github/workflows/live-seo-runtime-audit.yml", self.source)
        self.assertIn("wrangler.production.jsonc", self.source)
        self.assertIn("scripts/static_html_poc/**", self.source)
        self.assertIn("policy-test:", self.source)
        self.assertIn("if: github.event_name == 'pull_request'", self.source)
        self.assertIn("python -m unittest discover -s tests -p 'test_deploy_workflow_policy.py' -v", self.source)

    def test_policy_only_changes_skip_live_production_audit(self):
        self.assertIn("!tests/test_deploy_workflow_policy.py", self.live_audit_source)
        self.assertIn("!.github/workflows/live-seo-runtime-audit.yml", self.live_audit_source)

    def test_cloudflare_deploy_action_is_retained(self):
        self.assertIn("cloudflare/wrangler-action@v4", self.source)
        self.assertIn("secrets.CLOUDFLARE_API_TOKEN", self.source)
        self.assertIn("secrets.CLOUDFLARE_ACCOUNT_ID", self.source)

    def test_production_config_targets_existing_worker_and_built_static_assets(self):
        config = self.production_config
        self.assertEqual(config["name"], "awakenology")
        self.assertEqual(config["main"], "./worker.js")
        self.assertEqual(config["compatibility_date"], self.legacy_config["compatibility_date"])
        self.assertEqual(config["assets"]["directory"], "./dist-production/")
        self.assertEqual(config["assets"]["binding"], "ASSETS")
        self.assertTrue(config["assets"]["run_worker_first"])
        self.assertEqual(config["assets"]["not_found_handling"], "404-page")
        self.assertEqual(config["vars"], self.legacy_config["vars"])
        self.assertEqual(config["send_email"], self.legacy_config["send_email"])
        self.assertNotIn("routes", config)
        self.assertNotIn("workers_dev", config)

    def test_pull_request_validation_builds_and_dry_runs_production_artifact(self):
        policy_block = self.source.split("  policy-test:", 1)[1].split("  deploy:", 1)[0]
        self.assertIn("python -m unittest discover -s scripts/static_html_poc -p 'test_*.py' -v", policy_block)
        self.assertIn("python scripts/static_html_poc/build_production.py", policy_block)
        self.assertIn("npx --yes wrangler@4.159.0 deploy --dry-run --config wrangler.production.jsonc", policy_block)

    def test_production_dispatch_builds_and_dry_runs_before_deploying(self):
        deploy_block = self.source.split("  deploy:", 1)[1]
        build = deploy_block.index("Build the production static HTML artifact")
        dry_run = deploy_block.index("Validate production Worker bundle without deploying")
        deploy = deploy_block.index("Deploy the tested production static HTML artifact to Cloudflare")
        self.assertLess(build, dry_run)
        self.assertLess(dry_run, deploy)
        self.assertIn("python scripts/static_html_poc/build_production.py", deploy_block)
        self.assertIn("npx --yes wrangler@4.159.0 deploy --dry-run --config wrangler.production.jsonc", deploy_block)
        self.assertIn("command: deploy --config wrangler.production.jsonc", deploy_block)
        self.assertIn("wranglerVersion: '4.159.0'", deploy_block)
        self.assertIn("python -m unittest discover -s scripts/static_html_poc -p 'test_*.py' -v", deploy_block)


if __name__ == "__main__":
    unittest.main()
