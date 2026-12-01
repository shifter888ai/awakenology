#!/usr/bin/env python3
"""Retry read-only staging smoke checks while Cloudflare propagates a deployment."""
import argparse
import subprocess
import sys
import time


def run_with_retries(command, attempts=6, delay_seconds=10, runner=None, sleeper=None):
    runner = runner or subprocess.run
    sleeper = sleeper or time.sleep
    last_code = 1

    for attempt in range(1, attempts + 1):
        result = runner(command, check=False)
        last_code = result.returncode
        if last_code == 0:
            return 0
        if attempt < attempts:
            print(
                f"Staging smoke attempt {attempt}/{attempts} did not pass; "
                f"retrying in {delay_seconds}s",
                flush=True,
            )
            sleeper(delay_seconds)

    print(f"Staging smoke failed after {attempts} attempts", file=sys.stderr)
    return last_code or 1


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--attempts", type=int, default=6)
    parser.add_argument("--delay-seconds", type=int, default=10)
    args = parser.parse_args()
    if args.attempts < 1 or args.delay_seconds < 0:
        parser.error("attempts must be positive and delay-seconds cannot be negative")

    command = [sys.executable, "scripts/static_html_poc/check_production_staging.py"]
    raise SystemExit(run_with_retries(command, args.attempts, args.delay_seconds))


if __name__ == "__main__":
    main()
