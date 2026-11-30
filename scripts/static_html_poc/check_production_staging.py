#!/usr/bin/env python3
"""Read-only smoke checks for the isolated production-shaped Workers.dev staging Worker."""
import os
import sys
import urllib.error
import urllib.request
from urllib.parse import quote
from bs4 import BeautifulSoup

BASE = os.environ.get(
    "AWAKENOLOGY_STATIC_STAGING_URL",
    "https://awakenology-production-static-staging.shifter888.workers.dev",
).rstrip("/")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """Expose redirect responses to checks that need to verify status and Location."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def request(path, method="GET", headers=None, data=None, follow_redirects=True):
    request_headers = {"User-Agent": "Awakenology-Staging-SmokeCheck/1.0"}
    request_headers.update(headers or {})
    encoded_path = quote(path, safe="/%:@!def request(path, method="GET", headers=None, data=None):
    request_headers = {"User-Agent": "Awakenology-Staging-SmokeCheck/1.0"}
    request_headers.update(headers or {})
    encoded_path = quote(path, safe="/%:@!    req = urllib.request.Request(BASE + path, data=data, headers=request_headers, method=method)'()*+,;=-._~")
    req = urllib.request.Request(BASE + encoded_path, data=data, headers=request_headers, method=method)
    try:
        response = urllib.request.urlopen(req, timeout=30)
    except urllib.error.HTTPError as exc:
        response = exc
    body = response.read()
    return response.code, {k.lower(): v for k, v in response.headers.items()}, body'()*+,;=-._~")
    req = urllib.request.Request(BASE + encoded_path, data=data, headers=request_headers, method=method)
    opener = urllib.request.build_opener() if follow_redirects else urllib.request.build_opener(NoRedirect())
    try:
        response = opener.open(req, timeout=30)
    except urllib.error.HTTPError as exc:
        response = exc
    body = response.read()
    return response.code, {k.lower(): v for k, v in response.headers.items()}, body


def response_details(status, headers, body):
    details = [f"HTTP {status}", f"content-type={headers.get('content-type', '<missing>')}"]
    if headers.get("location"):
        details.append(f"location={headers['location']}")
    snippet = " ".join(body[:240].decode("utf-8", "replace").split())
    if snippet:
        details.append(f"body={snippet!r}")
    return "; ".join(details)


def require(condition, message, detail=None):
    if not condition:
        suffix = f" ({detail})" if detail else ""
        raise AssertionError(message + suffix)
    print("PASS:", message)


def main():
    # Verify the root file itself independently, so a path-resolution regression
    # can be distinguished from a missing or invalid root build artifact.
    root_index_status, root_index_headers, root_index_body = request("/index.html")
    # Cloudflare's static-assets layer may canonicalize the explicit index file
    # to the directory URL. Accept a same-origin redirect to "/" and validate
    # the canonical root route below; still reject cross-origin redirects/errors.
    root_index_location = root_index_headers.get("location", "")
    root_index_ok = (
        root_index_status == 200 and "text/html" in root_index_headers.get("content-type", "")
    ) or (
        root_index_status in (301, 302, 307, 308) and root_index_location == "/"
    )
    require(root_index_ok,
            "/index.html serves or canonically redirects to the root HTML route",
            response_details(root_index_status, root_index_headers, root_index_body))

    for path in ("/", "/Chinese/", "/大揭露6/"):
        status, headers, body = request(path)
        html = body.decode("utf-8", "replace")
        soup = BeautifulSoup(html, "html.parser")
        require(status == 200 and "text/html" in headers.get("content-type", ""),
                path + " returns HTML 200", response_details(status, headers, body))
        require(headers.get("x-awakenology-build") == "production-static-v1", path + " carries the verified build response header")
        require(len(soup.find_all("meta", attrs={"name": "awakenology-build", "content": "production-static-v1"})) == 1,
                path + " contains exactly one production build marker")
        require(len(soup.find_all("header", id="awakenology-site-header")) == 1,
                path + " has exactly one shared site header (no duplicate Worker transform)")
        require(len(soup.find_all("footer", id="awakenology-site-footer")) == 1,
                path + " has exactly one shared site footer (no duplicate Worker transform)")

    for path, expected_widget in (("/search/", "search-form"), ("/ask/", "chat-page-snippet")):
        status, headers, body = request(path)
        soup = BeautifulSoup(body.decode("utf-8", "replace"), "html.parser")
        robots = " ".join(tag.get("content", "") for tag in soup.find_all("meta", attrs={"name": "robots"})).lower()
        require(status == 200 and headers.get("x-awakenology-build") == "production-static-v1",
                path + " serves prebuilt HTML")
        if expected_widget == "search-form":
            widget_present = (
                soup.find("form", id="search-form") is not None
                and soup.find("input", id="search-query") is not None
            )
            widget_description = "dedicated search form and input"
        else:
            widget_present = soup.find(expected_widget) is not None
            widget_description = "dedicated chat widget"
        require(widget_present, path + " retains its " + widget_description)
        require("noindex" in robots, path + " remains noindex")

    for path in ("/robots.txt", "/sitemap.xml", "/css/common-bundle.css", "/gallery/favicons/favicon.png"):
        status, headers, _ = request(path)
        require(status == 200, path + " is available")
        require("x-awakenology-build" not in headers, path + " does not receive the HTML-only marker")

    status, headers, body = request("/__static_staging_missing_route_check__")
    soup = BeautifulSoup(body.decode("utf-8", "replace"), "html.parser")
    require(status == 404, "missing route returns HTTP 404")
    require("x-awakenology-build" not in headers, "custom 404 is not bypassed by the prebuilt HTML marker")
    require(len(soup.find_all("header", id="awakenology-site-header")) == 1,
            "custom 404 still receives the existing Worker header transformation")

    for path in ("/editor/", "/api/editor/create-draft-pr", "/api/editor/publish-page"):
        status, _, _ = request(path)
        require(status == 404, path + " remains unavailable on public staging")

    host = BASE.split("://", 1)[1]
    status, _, _ = request("/api/contact", method="POST",
                           headers={"Origin": "https://" + host, "Content-Type": "application/x-www-form-urlencoded"},
                           data=b"")
    require(status == 403, "contact submission is denied on the staging hostname")

    status, headers, _ = request("/ai-search/", follow_redirects=False)
    require(status == 301 and headers.get("location", "").endswith("/search/"),
            "legacy AI Search route returns its expected redirect",
            response_details(status, headers, b""))

    print("PASS: integrated production-static staging smoke checks complete")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("FAIL:", str(exc), file=sys.stderr)
        raise
