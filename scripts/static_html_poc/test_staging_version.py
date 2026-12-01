import unittest

from staging_version import active_version_id, verify_active_version


PREVIOUS = "b0893e22-f351-41a0-bdbc-d50033096aae"
CURRENT = "c3ce8a80-3f79-462f-8d9f-5248ad43396e"


def deployment(version_id, percentage=100):
    return {
        "deployments": [
            {
                "id": "182bd5e5-6e1a-4fe4-a799-aa6d9a6ab26e",
                "versions": [{"version_id": version_id, "percentage": percentage}],
            }
        ]
    }


class StagingVersionTests(unittest.TestCase):
    def test_extracts_unwrapped_wrangler_json(self):
        self.assertEqual(active_version_id(deployment(PREVIOUS)), PREVIOUS)

    def test_extracts_cloudflare_api_envelope(self):
        self.assertEqual(
            active_version_id({"success": True, "result": deployment(CURRENT)}),
            CURRENT,
        )

    def test_ignores_zero_traffic_versions(self):
        payload = deployment(PREVIOUS)
        payload["deployments"][0]["versions"].append(
            {"version_id": CURRENT, "percentage": 0}
        )
        self.assertEqual(active_version_id(payload), PREVIOUS)

    def test_rejects_split_deployment(self):
        payload = deployment(PREVIOUS, 50)
        payload["deployments"][0]["versions"].append(
            {"version_id": CURRENT, "percentage": 50}
        )
        with self.assertRaisesRegex(ValueError, "exactly one active"):
            active_version_id(payload)

    def test_rejects_empty_deployment_list(self):
        with self.assertRaisesRegex(ValueError, "No staging deployments"):
            active_version_id({"deployments": []})

    def test_rejects_missing_version_list(self):
        with self.assertRaisesRegex(ValueError, "no version list"):
            active_version_id({"deployments": [{"versions": []}]})

    def test_rejects_invalid_version_id(self):
        with self.assertRaisesRegex(ValueError, "invalid version_id"):
            active_version_id(deployment("not-a-version-id"))

    def test_verifies_expected_version(self):
        self.assertEqual(verify_active_version(deployment(CURRENT), CURRENT), CURRENT)

    def test_rejects_unexpected_version(self):
        with self.assertRaisesRegex(ValueError, "Expected staging version"):
            verify_active_version(deployment(PREVIOUS), CURRENT)


if __name__ == "__main__":
    unittest.main()
