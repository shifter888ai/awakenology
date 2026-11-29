"""Build the production-shaped static asset tree without deploying or changing Wrangler config.

Unlike build_preview.py, this output is indexable and retains authenticated Editor
assets, production robots.txt, and sitemap.xml. The Worker must explicitly recognize
the production build marker before this artifact can be used in production.
"""
import hashlib
import re
import shutil
import subprocess
from pathlib import Path

from build_staging import local_asset_references
from check_full_inventory import public_sources, ROOT
from html_transformer import transform
from page_rules import rules_for
from parity_validator import validate, validate_metadata

DIST = ROOT / "dist-production"
PRIVATE_PREFIXES = (
    ".github/", "docs/", "scripts/", "tests/", "Internal/", "New-Article/",
    "github-editor/", "node_modules/", ".wrangler/", "src/",
)
ASSET_EXTENSIONS = {
    ".css", ".js", ".mjs", ".svg", ".png", ".jpg", ".jpeg", ".gif", ".webp",
    ".ico", ".eot", ".ttf", ".woff", ".woff2", ".mp4", ".webm", ".mp3",
    ".wav", ".pdf", ".xlsx", ".csv", ".zip", ".wasm",
}
REQUIRED_EDITOR_FILES = {
    "editor/index.html",
    "editor/generator.html",
    "editor/html-generator.html",
    "editor/shared-editing-core.js",
}
PRODUCTION_MARKER = '<meta name="awakenology-build" content="production-static-v1">'
PRODUCTION_HEADER = "  X-Awakenology-Build: production-static-v1"


def tracked_files():
    raw = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT)
    return {path for path in raw.decode("utf-8").split("\0") if path}


def is_public_asset(path):
    """Return whether a tracked non-HTML file belongs in the public asset tree."""
    if path.startswith(PRIVATE_PREFIXES) or path.startswith("editor/"):
        return False
    if path in {
        "worker.js", "editor-worker.js", "wrangler.jsonc",
        "wrangler.preview.jsonc", "wrangler.editor.jsonc",
    }:
        return False
    return Path(path).suffix.lower() in ASSET_EXTENSIONS


def add_production_marker(html, source_path):
    """Add a unique build marker without reparsing/serializing article HTML."""
    if PRODUCTION_MARKER in html or re.search(
        r'<meta\s+name=["\']awakenology-build["\']', html, re.I
    ):
        raise AssertionError(f"Production build marker already exists: {source_path}")
    matches = list(re.finditer(r"</head\s*>", html, re.I))
    if len(matches) != 1:
        raise AssertionError(f"Expected one closing head tag: {source_path}")
    match = matches[0]
    return html[:match.start()] + PRODUCTION_MARKER + html[match.start():]


def production_headers(public_html):
    """Mark generated public HTML using one bounded wildcard rule.

    The Worker additionally requires text/html and the marker. The public HTML
    inventory excludes the custom 404 and authenticated Editor files.
    """
    if not public_html or "index.html" not in public_html:
        raise AssertionError("Production headers require the public root HTML route")
    return "/*\\n" + PRODUCTION_HEADER + "\\n"

def copy_file(source_root, output_root, relative_path):
    source = source_root / relative_path
    target = output_root / relative_path
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)


def main():
    if DIST.exists():
        shutil.rmtree(DIST)
    DIST.mkdir(parents=True)

    tracked = tracked_files()
    public_html, _excluded_html = public_sources()
    required_control_files = {"404.html", "robots.txt", "sitemap.xml"}
    missing_control = sorted(required_control_files - tracked)
    if missing_control:
        raise AssertionError(f"Required production control files are missing: {missing_control}")
    missing_editor = sorted(REQUIRED_EDITOR_FILES - tracked)
    if missing_editor:
        raise AssertionError(f"Required authenticated Editor assets are missing: {missing_editor}")

    built_html = []
    for source_path in public_html:
        route = "/" if source_path == "index.html" else "/" + source_path[:-len("index.html")]
        source = (ROOT / source_path).read_text(encoding="utf-8")
        transformed = transform(source, route)
        built = add_production_marker(transformed, source_path)
        validate(source, built)
        rules = rules_for(route)
        validate_metadata(built, canonical=rules.canonical, noindex=rules.noindex)
        target = DIST / source_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(built, encoding="utf-8", newline="")
        if target.read_text(encoding="utf-8") != built:
            raise AssertionError(f"Production HTML changed after write/read: {source_path}")
        if add_production_marker(transform(source, route), source_path) != built:
            raise AssertionError(f"Non-deterministic production HTML build: {source_path}")
        built_html.append(source_path)

    copy_file(ROOT, DIST, "404.html")

    copied_assets = []
    for path in sorted(tracked):
        if path in required_control_files:
            copy_file(ROOT, DIST, path)
            copied_assets.append(path)
        elif is_public_asset(path):
            copy_file(ROOT, DIST, path)
            copied_assets.append(path)

    # The Worker can use this explicit response header to bypass duplicate HTMLRewriter
    # injection later. No noindex or cache policy is introduced by this build.
    (DIST / "_headers").write_text(production_headers(public_html), encoding="utf-8", newline="")

    # These files are served only after the existing editor-host/session checks.
    editor_files = sorted(path for path in tracked if path.startswith("editor/"))
    for path in editor_files:
        copy_file(ROOT, DIST, path)

    copied = {
        path.relative_to(DIST).as_posix()
        for path in DIST.rglob("*") if path.is_file()
    }
    expected_files = set(public_html) | {"404.html", "_headers"} | set(editor_files) | required_control_files
    missing = sorted(expected_files - copied)
    forbidden = sorted(path for path in copied if path.startswith(PRIVATE_PREFIXES))
    if missing:
        raise AssertionError(f"Production output is missing required files: {missing[:25]}")
    if forbidden:
        raise AssertionError(f"Private tooling entered production output: {forbidden[:25]}")

    for path in required_control_files:
        if (DIST / path).read_bytes() != (ROOT / path).read_bytes():
            raise AssertionError(f"Production control file changed during build: {path}")
    headers_content = (DIST / "_headers").read_text(encoding="utf-8")
    if headers_content != production_headers(public_html):
        raise AssertionError("Production _headers does not match the bounded public HTML marker rule")
    rule_count = len([line for line in headers_content.splitlines() if line and not line.startswith(" ")])
    if rule_count > 100:
        raise AssertionError("Production _headers exceeds Cloudflare's 100-rule limit")
    if "X-Awakenology-Build: production-static-v1" not in headers_content or "X-Robots-Tag" in headers_content:
        raise AssertionError("Production _headers marker is missing or contains an unintended robots policy")

    failures = []
    for source_path in public_html:
        route = "/" if source_path == "index.html" else "/" + source_path[:-len("index.html")]
        failures.extend(local_asset_references((DIST / source_path).read_text(encoding="utf-8"), copied, route))
    not_found_html = (DIST / "404.html").read_text(encoding="utf-8")
    failures.extend(local_asset_references(not_found_html, copied, "/404.html"))
    for source_path in editor_files:
        if source_path.lower().endswith((".html", ".htm")):
            html = (DIST / source_path).read_text(encoding="utf-8")
            editor_route = "/" + Path(source_path).parent.as_posix().rstrip("/") + "/"
            failures.extend(local_asset_references(html, copied, editor_route))
    if failures:
        raise AssertionError(
            f"{len(failures)} local HTML asset references are missing: {failures[:25]}"
        )

    digest = hashlib.sha256()
    for path in sorted(copied):
        digest.update(path.encode("utf-8"))
        digest.update((DIST / path).read_bytes())
    print(
        "PRODUCTION BUILD PASS: "
        f"{len(built_html)} transformed public HTML pages, "
        f"{len(editor_files)} authenticated Editor files, "
        f"{len(copied_assets)} public/control assets, "
        "custom 404, robots.txt, sitemap.xml, marker, and local HTML references verified. "
        f"Files: {len(copied)}; SHA-256: {digest.hexdigest()}"
    )
    print("NOT DEPLOYED: Worker integration and production activation remain separate phases.")


if __name__ == "__main__":
    main()
