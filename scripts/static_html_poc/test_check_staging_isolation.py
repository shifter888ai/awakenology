import unittest

from check_staging_isolation import validate_isolation


WORKER = "awakenology-production-static-staging"


def payload(result):
    return {"success": True, "result": result}


def script(routes_marker=None):
    value = {"id": WORKER}
    if routes_marker is not None:
        value["routes"] = routes_marker
    return value


class StagingIsolationTests(unittest.TestCase):
    def test_workers_dev_only_worker_passes_with_empty_route_and_domain_lists(self):
        result = validate_isolation(payload([script([])]), payload([]), WORKER)
        self.assertEqual(result, {
            "worker": WORKER,
            "custom_routes": 0,
            "custom_domains": 0,
        })

    def test_omitted_optional_routes_field_means_no_custom_routes(self):
        self.assertEqual(
            validate_isolation(payload([script()]), payload([]), WORKER)["custom_routes"],
            0,
        )

    def test_rejects_custom_route(self):
        route = {"id": "route-1", "pattern": "awakenology.space/*", "script": WORKER}
        with self.assertRaisesRegex(ValueError, "custom route"):
            validate_isolation(payload([script([route])]), payload([]), WORKER)

    def test_rejects_custom_domain(self):
        domain = {"hostname": "awakenology.space", "service": WORKER, "enabled": True}
        with self.assertRaisesRegex(ValueError, "custom domain"):
            validate_isolation(payload([script([])]), payload([domain]), WORKER)

    def test_ignores_routes_and_domains_for_other_workers(self):
        other_route = {"id": "route-2", "pattern": "other.example/*", "script": "other-worker"}
        other_domain = {"hostname": "other.example", "service": "other-worker", "enabled": True}
        self.assertEqual(
            validate_isolation(
                payload([script([]), {"id": "other-worker", "routes": [other_route]}]),
                payload([other_domain]),
                WORKER,
            )["custom_domains"],
            0,
        )

    def test_rejects_missing_staging_worker(self):
        with self.assertRaisesRegex(ValueError, "exactly one"):
            validate_isolation(payload([{"id": "another-worker"}]), payload([]), WORKER)

    def test_rejects_duplicate_staging_worker_entries(self):
        with self.assertRaisesRegex(ValueError, "exactly one"):
            validate_isolation(payload([script([]), script([])]), payload([]), WORKER)

    def test_rejects_malformed_routes(self):
        with self.assertRaisesRegex(ValueError, "route metadata is malformed"):
            validate_isolation(payload([script("not-a-list")]), payload([]), WORKER)

    def test_rejects_failed_api_response(self):
        with self.assertRaisesRegex(ValueError, "scripts response is not successful"):
            validate_isolation({"success": False, "result": []}, payload([]), WORKER)


    def test_list_all_follows_cloudflare_pagination_metadata(self):
        from unittest.mock import call, patch
        from check_staging_isolation import list_all

        first = {"id": "first"}
        second = {"id": "second"}
        with patch("check_staging_isolation.api_get", side_effect=[
            {"success": True, "result": [first], "result_info": {"total_pages": 2}},
            {"success": True, "result": [second], "result_info": {"total_pages": 2}},
        ]) as api:
            self.assertEqual(list_all("/scripts", "token"), [first, second])
        self.assertEqual(api.call_args_list, [
            call("/scripts", {"page": 1, "per_page": 1000}, "token"),
            call("/scripts", {"page": 2, "per_page": 1000}, "token"),
        ])

    def test_list_all_stops_on_short_page_without_pagination_metadata(self):
        from unittest.mock import patch
        from check_staging_isolation import list_all

        with patch("check_staging_isolation.api_get", return_value={
            "success": True,
            "result": [{"id": "only"}],
        }) as api:
            self.assertEqual(list_all("/domains", "token", service=WORKER), [{"id": "only"}])
        api.assert_called_once()

    def test_list_all_rejects_malformed_cloudflare_collection(self):
        from unittest.mock import patch
        from check_staging_isolation import list_all

        with patch("check_staging_isolation.api_get", return_value={
            "success": True,
            "result": {},
        }):
            with self.assertRaisesRegex(RuntimeError, "malformed collection"):
                list_all("/scripts", "token")

    def test_rejects_malformed_collection(self):
        with self.assertRaisesRegex(ValueError, "invalid result collection"):
            validate_isolation(payload({}), payload([]), WORKER)


if __name__ == "__main__":
    unittest.main()
