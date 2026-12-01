#!/usr/bin/env python3
"""Read-only Cloudflare API guard: ensure the staging Worker has no custom routes/domains."""
import json
import os
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

API = "https://api.cloudflare.com/client/v4"
PER_PAGE = 1000


def api_get(path, params, token):
    url = f"{API}{path}?{urlencode(params)}"
    request = Request(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
            "User-Agent": "Awakenology-Staging-Isolation-Preflight/1.0",
        },
        method="GET",
    )
    try:
        with urlopen(request, timeout=30) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        raise RuntimeError(f"Cloudflare isolation API returned HTTP {exc.code}") from exc
    except URLError as exc:
        raise RuntimeError(f"Cloudflare isolation API request failed: {exc.reason}") from exc
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError("Cloudflare isolation API returned invalid JSON") from exc

    if not isinstance(payload, dict) or payload.get("success") is not True:
        raise RuntimeError("Cloudflare isolation API did not confirm success")
    return payload


def list_all(path, token, **filters):
    items = []
    page = 1
    while page <= 100:
        payload = api_get(
            path,
            {**filters, "page": page, "per_page": PER_PAGE},
            token,
        )
        result = payload.get("result")
        if not isinstance(result, list):
            raise RuntimeError("Cloudflare isolation API returned a malformed collection")
        items.extend(result)
        info = payload.get("result_info") or {}
        total_pages = info.get("total_pages")
        if total_pages is not None:
            try:
                if page >= int(total_pages):
                    return items
            except (TypeError, ValueError) as exc:
                raise RuntimeError("Cloudflare pagination metadata is malformed") from exc
        elif len(result) < PER_PAGE:
            return items
        page += 1
    raise RuntimeError("Cloudflare isolation API pagination exceeded 100 pages")


def validate_isolation(scripts_payload, domains_payload, worker_name):
    if not isinstance(worker_name, str) or not worker_name:
        raise ValueError("Staging Worker name is missing")
    if not isinstance(scripts_payload, dict) or scripts_payload.get("success") is not True:
        raise ValueError("Worker scripts response is not successful")
    if not isinstance(domains_payload, dict) or domains_payload.get("success") is not True:
        raise ValueError("Worker domains response is not successful")

    scripts = scripts_payload.get("result")
    domains = domains_payload.get("result")
    if not isinstance(scripts, list) or not isinstance(domains, list):
        raise ValueError("Worker scripts/domains response has an invalid result collection")

    matches = [
        script for script in scripts
        if isinstance(script, dict) and script.get("id") == worker_name
    ]
    if len(matches) != 1:
        raise ValueError("Expected exactly one matching staging Worker script")

    routes = matches[0].get("routes", [])
    if routes is None:
        routes = []
    if not isinstance(routes, list):
        raise ValueError("Staging Worker route metadata is malformed")
    if routes:
        raise ValueError(f"Staging Worker has {len(routes)} custom route(s) attached")

    attached_domains = [
        domain for domain in domains
        if isinstance(domain, dict) and domain.get("service") == worker_name
    ]
    if attached_domains:
        raise ValueError(
            f"Staging Worker has {len(attached_domains)} custom domain(s) attached"
        )

    return {"worker": worker_name, "custom_routes": 0, "custom_domains": 0}


def main():
    token = os.environ.get("CLOUDFLARE_API_TOKEN", "")
    account_id = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "")
    worker_name = os.environ.get(
        "AWAKENOLOGY_STAGING_WORKER",
        "awakenology-production-static-staging",
    )
    if not token or not account_id:
        raise SystemExit("Cloudflare API token/account ID is required for isolation preflight")

    try:
        scripts = list_all(
            f"/accounts/{account_id}/workers/scripts",
            token,
        )
        domains = list_all(
            f"/accounts/{account_id}/workers/domains",
            token,
            service=worker_name,
        )
        result = validate_isolation(
            {"success": True, "result": scripts},
            {"success": True, "result": domains},
            worker_name,
        )
    except (RuntimeError, ValueError) as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc

    print(
        "PASS: "
        f"{result['worker']} has no custom routes and no custom domains; "
        "the isolated workers.dev endpoint is the only permitted entry point"
    )


if __name__ == "__main__":
    main()
