import unittest

from staging_version import active_version_id, verify_active_version


PREVIOUS = "b0893e22-f351-41a0-bdbc-d50033096aae"
CURRENT = "c3ce8a80-3f79-462f-8d9f-5248ad43396e"


def deployment(version_id, percentage=100):
    return {
        "id": "182bd5e5-6e1a-4fe4-a799-aa6d9a6ab26e",
        "versions": [{"version_id": version_id, "percentage": percentage}],
    }


class StagingVersionTests(unittest.TestCase):
    def test_extracts_wrangler_json_array(self):
        self.assertEqual(active_version_id([deployment(PREVIOUS)]), PREVIOUS)

    def test_extracts_direct_deployments_status_response(self):
        self.assertEqual(active_version_id(deployment(CURRENT)), CURRENT)

    def test_extracts_cloudflare_envelope_with_direct_status_result(self):
        self.assertEqual(
            active_version_id({"success": True, "result": deployment(PREVIOUS)}),
            PREVIOUS,
        )

    def test_extracts_cloudflare_api_envelope_with_array_result(self):
        self.assertEqual(
            active_version_id({"success": True, "result": [deployment(CURRENT)]}),
            CURRENT,
        )

    def test_extracts_legacy_unwrapped_object(self):
        self.assertEqual(
            active_version_id({"deployments": [deployment(PREVIOUS)]}), PREVIOUS
        )

    def test_extracts_legacy_cloudflare_api_envelope(self):
        self.assertEqual(
            active_version_id(
                {"success": True, "result": {"deployments": [deployment(CURRENT)]}}
            ),
            CURRENT,
        )

    def test_ignores_zero_traffic_versions(self):
        item = deployment(PREVIOUS)
        item["versions"].append({"version_id": CURRENT, "percentage": 0})
        self.assertEqual(active_version_id([item]), PREVIOUS)

    def test_rejects_split_deployment(self):
        item = deployment(PREVIOUS, 50)
        item["versions"].append({"version_id": CURRENT, "percentage": 50})
        with self.assertRaisesRegex(ValueError, "exactly one active"):
            active_version_id([item])

    def test_rejects_empty_deployment_list(self):
        with self.assertRaisesRegex(ValueError, "No staging deployments"):
            active_version_id([])

    def test_rejects_empty_object_deployment_list(self):
        with self.assertRaisesRegex(ValueError, "No staging deployments"):
            active_version_id({"deployments": []})

    def test_rejects_missing_version_list(self):
        with self.assertRaisesRegex(ValueError, "no version list"):
            active_version_id([{"versions": []}])

    def test_rejects_invalid_version_id(self):
        with self.assertRaisesRegex(ValueError, "invalid version_id"):
            active_version_id([deployment("not-a-version-id")])

    def test_rejects_non_object_or_array_payload(self):
        with self.assertRaisesRegex(ValueError, "object or array"):
            active_version_id("not-json-shape")

    def test_verifies_expected_version(self):
        self.assertEqual(verify_active_version([deployment(CURRENT)], CURRENT), CURRENT)

    def test_rejects_unexpected_version(self):
        with self.assertRaisesRegex(ValueError, "Expected staging version"):
            verify_active_version([deployment(PREVIOUS)], CURRENT)


if __name__ == "__main__":
    unittest.main()
