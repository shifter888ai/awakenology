#!/usr/bin/env python3
"""Extract or verify the active version of the isolated staging Worker."""
import argparse
import json
import re
from pathlib import Path


_UUID = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
    r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)


def _deployment_list(payload):
    """Normalize Wrangler's JSON array and Cloudflare API envelope shapes."""
    if isinstance(payload, list):
        deployments = payload
    elif isinstance(payload, dict):
        result = payload.get("result")
        if isinstance(result, (dict, list)):
            payload = result
        if isinstance(payload, list):
            deployments = payload
        elif isinstance(payload, dict) and isinstance(payload.get("versions"), list):
            # `wrangler deployments status --json` returns the live deployment
            # directly, unlike `deployments list --json`, which returns history.
            deployments = [payload]
        elif isinstance(payload, dict):
            deployments = payload.get("deployments")
        else:
            deployments = None
    else:
        raise ValueError("Deployment status must be a JSON object or array")

    if not isinstance(deployments, list) or not deployments:
        raise ValueError("No staging deployment status was returned")
    return deployments


def active_version_id(payload):
    """Return the sole 100%-traffic version in the newest deployment.

    Wrangler v4 --json emits a deployment array. Cloudflare API envelopes and
    the older object form are also accepted. Fail closed for ambiguous state.
    """
    deployments = _deployment_list(payload)

    latest = deployments[0]
    if not isinstance(latest, dict):
        raise ValueError("Latest staging deployment is malformed")

    versions = latest.get("versions")
    if not isinstance(versions, list) or not versions:
        raise ValueError("Latest staging deployment has no version list")

    active = []
    for version in versions:
        if not isinstance(version, dict):
            raise ValueError("Staging deployment contains a malformed version")
        try:
            percentage = float(version.get("percentage", 0))
        except (TypeError, ValueError) as exc:
            raise ValueError("Staging version has an invalid traffic percentage") from exc
        if percentage > 0:
            active.append((version, percentage))

    if len(active) != 1 or active[0][1] != 100:
        raise ValueError("Expected exactly one active staging version at 100% traffic")

    version_id = active[0][0].get("version_id")
    if not isinstance(version_id, str) or not _UUID.fullmatch(version_id):
        raise ValueError("Active staging version has an invalid version_id")
    return version_id


def verify_active_version(payload, expected_version_id):
    actual = active_version_id(payload)
    if actual != expected_version_id:
        raise ValueError(
            f"Expected staging version {expected_version_id}, found {actual}"
        )
    return actual


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("capture", "verify"))
    parser.add_argument("deployment_json", type=Path)
    parser.add_argument("expected_version_id", nargs="?")
    args = parser.parse_args()

    payload = json.loads(args.deployment_json.read_text(encoding="utf-8"))
    if args.mode == "capture":
        print(f"version_id={active_version_id(payload)}")
        return

    if not args.expected_version_id:
        parser.error("verify mode requires an expected version ID")
    actual = verify_active_version(payload, args.expected_version_id)
    print(f"PASS: isolated staging is serving version {actual}")


if __name__ == "__main__":
    main()
