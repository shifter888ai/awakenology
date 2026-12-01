#!/usr/bin/env python3
"""Browser smoke audit for the published sitemap using Playwright.

Informational production checks only; this script never changes website content.
"""
import argparse
import asyncio
import csv
import re
import urllib.request
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path
from urllib.parse import unquote, urlparse

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[1]
DOMAIN = "https://awakenology.space"
UTILITY_ROUTES = [DOMAIN + "/search/", DOMAIN + "/ask/"]  # Standalone noindex routes; not present in sitemap.
SITEMAP = DOMAIN + "/sitemap.xml"
REPORT = ROOT / "browser-smoke-report.csv"
SCREENSHOT_DIR = ROOT / "browser-smoke-screenshots"
UA = "Awakenology-Browser-Smoke-Audit/1.0 (+https://awakenology.space/)"
MOBILE_VIEWPORT = {"width": 390, "height": 844}
DESKTOP_VIEWPORT = {"width": 1365, "height": 900}

def get_routes():
    request = urllib.request.Request(SITEMAP, headers={"User-Agent": UA})
    with urllib.request.urlopen(request, timeout=20) as response:
        data = response.read()
    root = ET.fromstring(data)
    routes = []
    for node in root.iter():
        if node.tag.rsplit("}", 1)[-1] == "loc" and node.text:
            url = node.text.strip()
            parts = urlparse(url)
            if parts.scheme == "https" and parts.netloc.lower() == "awakenology.space":
                routes.append(url)
    return sorted(set(routes))

def route_language(url):
    path = unquote(urlparse(url).path).lower()
    if path == "/":
        return "home"
    if any(token in path for token in ("/english/", "/en/", "/en-", "/en_")):
        return "en"
    if any(token in path for token in ("/japanese/", "/日本語/", "/ja/", "/ja-", "/ja_")):
        return "ja"
    if any(token in path for token in ("/chinese/", "/中文/", "/繁體中文/", "/简体中文/", "/zh/", "/zh-", "/zh_")):
        return "zh"
    return "other"

def source_language(url):
    """Read the checked-out page language so Han-only Japanese titles are not misclassified."""
    path = unquote(urlparse(url).path or "/")
    if path == "/":
        relative = "index.html"
    elif path.lower().endswith(".html"):
        relative = path.lstrip("/")
    else:
        relative = path.lstrip("/") + "index.html"
    source_path = ROOT / relative
    try:
        source = source_path.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return ""
    match = re.search(r"<html\b[^>]*\blang\s*=\s*['\"]?([a-zA-Z0-9-]+)", source, re.I)
    return match.group(1).lower() if match else ""

def is_chinese_content_route(url):
    """Use source language first; fall back only to an explicit Chinese URL bucket."""
    language = source_language(url)
    if language:
        return language == "zh" or language.startswith("zh-")
    return route_language(url) == "zh"

def select_chinese_interaction_routes(routes, limit=2):
    """Select a small, source-language-confirmed Chinese sample, preferring its index."""
    candidates = sorted(url for url in set(routes) if is_chinese_content_route(url))
    if not candidates or limit <= 0:
        return []
    preferred = next((u for u in candidates if urlparse(u).path == "/Chinese/"), None)
    selected = [preferred] if preferred else []
    remaining = [u for u in candidates if u not in selected]
    slots = min(limit - len(selected), len(remaining))
    if slots > 0:
        for i in range(slots):
            selected.append(remaining[min(len(remaining)-1, int((i + 0.5) * len(remaining) / slots))])
    return selected[:limit]

def select_mobile_routes(routes, limit=12):
    """Choose the homepage and spread the remaining sample across language buckets."""
    routes = sorted(set(routes))
    if not routes or limit <= 0:
        return []
    selected = []
    home = next((url for url in routes if urlparse(url).path == "/"), None)
    if home:
        selected.append(home)
    buckets = defaultdict(list)
    for url in routes:
        if url != home:
            buckets[route_language(url)].append(url)
    preferred = ["en", "ja", "zh", "other", "home"]
    for language in preferred:
        bucket = buckets.get(language, [])
        if bucket and len(selected) < limit:
            selected.append(bucket[len(bucket) // 2])
    # Spread remaining slots across remaining routes instead of taking the first alphabetically.
    remaining = [u for u in routes if u not in selected]
    slots = limit - len(selected)
    if slots > 0 and remaining:
        for i in range(min(slots, len(remaining))):
            selected.append(remaining[min(len(remaining)-1, int((i + 0.5) * len(remaining) / min(slots, len(remaining))))])
    return list(dict.fromkeys(selected))[:limit]

def finding(url, viewport, check, status="warning", detail=""):
    return {"url":url, "viewport":f'{viewport["width"]}x{viewport["height"]}',
            "check":check, "status":status, "detail":str(detail)[:500]}

async def inspect_route(browser, url, semaphore, viewport, screenshot=False, interactions=False):
    async with semaphore:
        context = await browser.new_context(viewport=viewport, device_scale_factor=1)
        page = await context.new_page()
        rows, console_errors, page_errors, failed_requests, service_failures = [], [], [], [], []
        host = urlparse(url).netloc.lower()
        page.on("console", lambda msg: console_errors.append(msg.text[:400]) if msg.type == "error" else None)
        page.on("pageerror", lambda exc: page_errors.append(str(exc)[:400]))
        page.on("requestfailed", lambda req: failed_requests.append(req.url) if urlparse(req.url).netloc.lower() == host else (service_failures.append("request failed: " + req.url) if "search.ai.cloudflare.com" in urlparse(req.url).netloc.lower() else None))
        page.on("response", lambda response: rows.append(finding(url, viewport, "same-host-http-error", str(response.status), response.url)) if urlparse(response.url).netloc.lower() == host and response.status >= 400 else (service_failures.append(f"HTTP {response.status}: {response.url}") if "search.ai.cloudflare.com" in urlparse(response.url).netloc.lower() and response.status >= 400 else None))
        try:
            response = await page.goto(url, wait_until="domcontentloaded", timeout=30000)
            await page.wait_for_timeout(500)
            facts = await page.evaluate("""() => ({
              title: document.title || '',
              lang: document.documentElement.getAttribute('lang') || '',
              horizontalOverflow: document.documentElement.scrollWidth > window.innerWidth + 2,
              overflowCandidates: Array.from(document.querySelectorAll("body *")).map(el => {
                const r = el.getBoundingClientRect();
                const css = getComputedStyle(el);
                return {tag: el.tagName.toLowerCase(), id: el.id || "", className: typeof el.className === "string" ? el.className.slice(0,120) : "", left: Math.round(r.left), right: Math.round(r.right), width: Math.round(r.width), scrollWidth: el.scrollWidth, clientWidth: el.clientWidth, position: css.position, minWidth: css.minWidth};
              }).filter(el => el.width > 0 && (el.left < -2 || el.right > window.innerWidth + 2 || el.scrollWidth > el.clientWidth + 2)).sort((a,b) => Math.max(b.right-window.innerWidth,-b.left) - Math.max(a.right-window.innerWidth,-a.left)).slice(0,8),
              images: Array.from(document.images).map(i => ({src:i.currentSrc||i.src, complete:i.complete, width:i.naturalWidth})),
              themeButton: !!document.querySelector('#awakenology-theme-toggle'),
              theme: document.documentElement.getAttribute('data-aw-theme') || '',
              returnTopButton: !!document.querySelector('#awakenology-return-top'),
              chineseButton: !!document.querySelector('#awakenology-cn-toggle')
            })""")
            if response is None:
                rows.append(finding(url, viewport, "navigation", "error", "No main-document response"))
            elif response.status >= 400:
                rows.append(finding(url, viewport, "page-http-status", str(response.status), "Main document response"))
            if not facts["title"].strip():
                rows.append(finding(url, viewport, "missing-document-title", "warning", "Rendered document has no title"))
            if not facts["lang"].strip():
                rows.append(finding(url, viewport, "missing-document-lang", "warning", "Rendered html element has no lang"))
            if facts["horizontalOverflow"]:
                rows.append(finding(url, viewport, "horizontal-overflow", "warning", "Document width=" + str(await page.evaluate("document.documentElement.scrollWidth")) + "; candidates=" + str(facts["overflowCandidates"])))
            for img in facts["images"]:
                if img["complete"] and img["src"] and img["width"] == 0:
                    rows.append(finding(url, viewport, "broken-rendered-image", "warning", img["src"]))
            for err in sorted(set(failed_requests)):
                rows.append(finding(url, viewport, "same-host-request-failed", "warning", err))
            for err in sorted(set(page_errors)):
                rows.append(finding(url, viewport, "javascript-exception", "warning", err))
            for err in sorted(set(console_errors)):
                rows.append(finding(url, viewport, "console-error", "info", err))
            # Search and Ask are standalone noindex routes, so sitemap sampling never reaches them.
            # Exercise their actual client boot paths on both desktop and mobile.
            utility_path = urlparse(url).path.rstrip("/")
            if interactions and utility_path == "/search":
                search_input = page.locator("#search-query")
                search_form = page.locator("#search-form")
                if not await search_input.is_visible() or not await search_form.is_visible():
                    rows.append(finding(url, viewport, "search-form-not-visible", "warning", "Search form/input is missing or not visible"))
                else:
                    await search_input.fill("Awakenology")
                    await search_form.evaluate("(form) => form.requestSubmit()")
                    try:
                        await page.wait_for_function("""() => {
                          const s = document.querySelector('#search-status');
                          return s && s.textContent.trim() && s.textContent.trim() !== 'Searching…';
                        }""", timeout=25000)
                        search_status = (await page.locator("#search-status").inner_text()).strip()
                        result_count = await page.locator("#search-results .result").count()
                        rows.append(finding(url, viewport, "search-submit-result", "ok" if result_count > 0 else "info",
                                            f"status={search_status!r}; rendered_results={result_count}"))
                        if "could not be completed" in search_status.lower():
                            rows.append(finding(url, viewport, "search-service-request-failed", "warning", search_status))
                    except Exception as exc:
                        rows.append(finding(url, viewport, "search-submit-timeout", "warning", str(exc)))
            elif interactions and utility_path == "/ask":
                try:
                    await page.wait_for_function("customElements.get('chat-page-snippet') !== undefined", timeout=20000)
                    await page.wait_for_timeout(1200)
                    ask_facts = await page.locator("chat-page-snippet").evaluate("""el => {
                      const root = el.shadowRoot;
                      const rect = el.getBoundingClientRect();
                      const controls = root ? Array.from(root.querySelectorAll('button,textarea,input,[contenteditable="true"],[role="textbox"]')).map(x => ({
                        tag:x.tagName.toLowerCase(), type:x.getAttribute('type') || '',
                        className:typeof x.className === 'string' ? x.className : '',
                        disabled:!!x.disabled, visible:!!(x.getClientRects().length)
                      })) : [];
                      const inputs = controls.filter(x => ['textarea','input'].includes(x.tag) || x.className.includes('input') || x.className.includes('textbox'));
                      return {defined:true,shadowRoot:!!root,width:Math.round(rect.width),height:Math.round(rect.height),
                        scrollWidth:el.scrollWidth,clientWidth:el.clientWidth,controls,inputs,
                        sendButton:!!(root && root.querySelector('.chat-send-button')),
                        text:(root ? root.textContent : el.textContent || '').trim().slice(0,200)};
                    }""")
                    if ask_facts["width"] < 100 or ask_facts["height"] < 100:
                        rows.append(finding(url, viewport, "ask-chat-frame-collapsed", "warning", str(ask_facts)))
                    if ask_facts["shadowRoot"] and not any(c["visible"] and not c["disabled"] for c in ask_facts["controls"]):
                        rows.append(finding(url, viewport, "ask-no-usable-controls", "warning", str(ask_facts)))
                    elif ask_facts["shadowRoot"]:
                        rows.append(finding(url, viewport, "ask-component-ready", "ok",
                                            f"frame={ask_facts['width']}x{ask_facts['height']}; inputs={ask_facts['inputs']}; send_button={ask_facts['sendButton']}"))
                        ask_input = page.locator("chat-page-snippet").locator('textarea, input:not([type="hidden"]), [contenteditable="true"], [role="textbox"]').last
                        send_button = page.locator("chat-page-snippet").locator(".chat-send-button")
                        if await ask_input.count() == 0 or not await ask_input.is_visible():
                            rows.append(finding(url, viewport, "ask-message-input-missing", "warning", str(ask_facts["inputs"])))
                        elif await send_button.count() == 0 or not await send_button.is_visible() or not await send_button.is_enabled():
                            rows.append(finding(url, viewport, "ask-send-control-unusable", "warning", "Send button missing, hidden, or disabled"))
                        else:
                            prompt = "Reply briefly: mobile chat diagnostic passed."
                            before_text = await page.locator("chat-page-snippet").evaluate("el => el.shadowRoot.textContent || ''")
                            baseline = len(before_text)
                            await ask_input.fill(prompt)
                            await send_button.click()
                            try:
                                await page.wait_for_function("""({prompt, baseline}) => {
                                  const el = document.querySelector('chat-page-snippet');
                                  const text = el && el.shadowRoot ? el.shadowRoot.textContent || '' : '';
                                  return text.includes(prompt) && text.length > baseline + prompt.length + 5;
                                }""", arg={"prompt": prompt, "baseline": baseline}, timeout=45000)
                                rows.append(finding(url, viewport, "ask-message-response", "ok", "Prompt appeared and additional assistant text was rendered."))
                            except Exception as exc:
                                current_text = await page.locator("chat-page-snippet").evaluate("el => el.shadowRoot ? el.shadowRoot.textContent.slice(-500) : ''")
                                rows.append(finding(url, viewport, "ask-message-response-timeout", "warning", f"{exc}; latest chat text={current_text!r}"))
                            toggle = page.locator("chat-page-snippet").locator(".toggle-sidebar-button")
                            sidebar = page.locator("chat-page-snippet").locator(".chat-sidebar")
                            if await toggle.count() and await sidebar.count():
                                before_class = await sidebar.get_attribute("class") or ""
                                await toggle.click()
                                after_class = await sidebar.get_attribute("class") or ""
                                rows.append(finding(url, viewport, "ask-history-toggle", "ok" if before_class != after_class else "warning",
                                                    f"before={before_class!r}; after={after_class!r}"))
                            new_chat = page.locator("chat-page-snippet").locator(".new-chat-button")
                            if await new_chat.count() and await new_chat.is_visible():
                                await new_chat.click()
                                try:
                                    await page.wait_for_function("""prompt => {
                                      const el = document.querySelector('chat-page-snippet');
                                      const text = el && el.shadowRoot ? el.shadowRoot.textContent || '' : '';
                                      return !text.includes(prompt);
                                    }""", arg=prompt, timeout=5000)
                                    rows.append(finding(url, viewport, "ask-new-chat", "ok", "New Chat cleared the test conversation."))
                                except Exception:
                                    rows.append(finding(url, viewport, "ask-new-chat", "warning", "New Chat did not clear the test conversation."))
                    else:
                        rows.append(finding(url, viewport, "ask-component-ready-shadow-closed", "info",
                                            "Custom element registered; shadow DOM is closed, so internal controls cannot be inspected by this audit."))
                except Exception as exc:
                    rows.append(finding(url, viewport, "ask-component-not-ready", "warning", str(exc)))
            for failure in sorted(set(service_failures)):
                rows.append(finding(url, viewport, "cloudflare-ai-search-service-error", "warning", failure))
            if screenshot:
                SCREENSHOT_DIR.mkdir(exist_ok=True)
                slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", urlparse(url).path.strip("/") or "home")[:70]
                await page.screenshot(path=str(SCREENSHOT_DIR / f"{slug}-{viewport['width']}.png"), full_page=True, animations="disabled")
            if interactions and viewport["width"] <= 430:
                theme_locator = page.locator("#awakenology-theme-toggle")
                if await theme_locator.count():
                    before = await page.locator("html").get_attribute("data-aw-theme")
                    await theme_locator.click(timeout=3000)
                    await page.wait_for_timeout(100)
                    after = await page.locator("html").get_attribute("data-aw-theme")
                    if before not in ("dark", "light") or after not in ("dark", "light") or before == after:
                        rows.append(finding(url, viewport, "theme-toggle-no-state-change", "warning", f"before={before!r}; after={after!r}"))
                    else:
                        await page.reload(wait_until="domcontentloaded", timeout=30000)
                        persisted = await page.locator("html").get_attribute("data-aw-theme")
                        if persisted != after:
                            rows.append(finding(url, viewport, "theme-preference-not-persisted", "warning", f"expected={after!r}; got={persisted!r}"))
                else:
                    rows.append(finding(url, viewport, "theme-toggle-missing", "warning", "Global theme toggle was not found in the mobile DOM"))
                top_locator = page.locator("#awakenology-return-top")
                if await top_locator.count():
                    scrollable = await page.evaluate("document.documentElement.scrollHeight > window.innerHeight + 100")
                    if scrollable:
                        await page.evaluate("window.scrollTo(0, document.documentElement.scrollHeight)")
                        await page.wait_for_function("window.scrollY > 80", timeout=3000)
                    visible = await top_locator.is_visible() if scrollable else False
                    if not scrollable:
                        pass  # Short pages cannot meaningfully exercise return-to-top.
                    elif not visible:
                        rows.append(finding(url, viewport, "return-top-not-visible-after-scroll", "warning", "Return-to-top control did not become visible after scrolling"))
                    else:
                        await top_locator.click(timeout=3000)
                        try:
                            await page.wait_for_function("window.scrollY <= 80", timeout=3000)
                        except Exception:
                            pass
                        scroll_y = await page.evaluate("window.scrollY")
                        if scroll_y > 80:
                            rows.append(finding(url, viewport, "return-top-click-failed", "warning", f"Scroll position after click: {scroll_y}"))
                if is_chinese_content_route(url):
                    await page.wait_for_timeout(1200)
                    cn_locator = page.locator("#awakenology-cn-toggle")
                    if not await cn_locator.count():
                        rows.append(finding(url, viewport, "chinese-variant-toggle-missing", "warning", "Chinese variant toggle not found after waiting for initialization"))
                    else:
                        original_variant = await page.evaluate("localStorage.getItem('awakenology-cn-variant')") or "tw"
                        for direction in ("first", "reverse"):
                            before_lang = await page.locator("html").get_attribute("lang")
                            before_variant = await page.evaluate("localStorage.getItem('awakenology-cn-variant')") or "tw"
                            await cn_locator.click(timeout=3000)
                            await page.wait_for_timeout(150)
                            after_lang = await page.locator("html").get_attribute("lang")
                            saved_variant = await page.evaluate("localStorage.getItem('awakenology-cn-variant')")
                            expected_variant = "cn" if before_variant == "tw" else "tw"
                            expected_lang = "zh-CN" if expected_variant == "cn" else "zh-Hant"
                            if before_lang == after_lang:
                                rows.append(finding(url, viewport, "chinese-variant-toggle-no-change", "warning",
                                    f"{direction}: language remained {after_lang!r}"))
                            if saved_variant != expected_variant:
                                rows.append(finding(url, viewport, "chinese-variant-preference-not-saved", "warning",
                                    f"{direction}: expected={expected_variant!r}; got={saved_variant!r}"))
                            if after_lang != expected_lang:
                                rows.append(finding(url, viewport, "chinese-variant-language-mismatch", "warning",
                                    f"{direction}: expected={expected_lang!r}; got={after_lang!r}"))
                            theme_after_variant = page.locator("#awakenology-theme-toggle")
                            if await theme_after_variant.count() != 1:
                                rows.append(finding(url, viewport, "theme-toggle-missing-after-chinese-variant", "warning",
                                    f"{direction}: expected exactly one shared theme toggle"))
                            else:
                                before_theme = await page.locator("html").get_attribute("data-aw-theme")
                                await theme_after_variant.click(timeout=3000)
                                await page.wait_for_timeout(100)
                                after_theme = await page.locator("html").get_attribute("data-aw-theme")
                                saved_theme = await page.evaluate("localStorage.getItem('awakenology-theme')")
                                await theme_after_variant.click(timeout=3000)
                                await page.wait_for_timeout(100)
                                restored_theme = await page.locator("html").get_attribute("data-aw-theme")
                                if (before_theme not in ("dark", "light") or after_theme == before_theme or
                                        saved_theme != after_theme or restored_theme != before_theme):
                                    rows.append(finding(url, viewport, "theme-toggle-fails-after-chinese-variant", "warning",
                                        f"{direction}: before={before_theme!r}; after={after_theme!r}; saved={saved_theme!r}; restored={restored_theme!r}"))
                        final_variant = await page.evaluate("localStorage.getItem('awakenology-cn-variant')")
                        final_lang = await page.locator("html").get_attribute("lang")
                        expected_lang = "zh-CN" if original_variant == "cn" else "zh-Hant"
                        if final_variant != original_variant or final_lang != expected_lang:
                            rows.append(finding(url, viewport, "chinese-variant-round-trip-failed", "warning",
                                f"expected variant={original_variant!r} and lang={expected_lang!r}; got variant={final_variant!r} and lang={final_lang!r}"))
        except Exception as exc:
            rows.append(finding(url, viewport, "browser-navigation-error", "error", exc))
        finally:
            await context.close()
        return rows

async def run(routes, workers, max_routes, screenshots, browser_name='chromium'):
    async with async_playwright() as p:
        browser_type = getattr(p, browser_name)
        browser = await browser_type.launch()
        semaphore = asyncio.Semaphore(max(1, min(workers, 8)))
        targets = select_mobile_routes(routes, max_routes) if max_routes else routes
        desktop_targets = list(dict.fromkeys(targets + UTILITY_ROUTES))
        mobile_targets = list(dict.fromkeys(select_mobile_routes(targets, 12) + select_chinese_interaction_routes(routes, 2) + UTILITY_ROUTES))
        tasks = [inspect_route(browser, url, semaphore, DESKTOP_VIEWPORT,
                               screenshot=screenshots and url == DOMAIN + "/", interactions=url in UTILITY_ROUTES)
                 for url in desktop_targets]
        tasks.extend(inspect_route(browser, url, semaphore, MOBILE_VIEWPORT,
                                   screenshot=screenshots and (url == DOMAIN + "/" or route_language(url) in {"en","ja","zh"}),
                                   interactions=True)
                     for url in mobile_targets)
        results = await asyncio.gather(*tasks)
        await browser.close()
    return [row for group in results for row in group], len(desktop_targets), len(mobile_targets)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--max-routes", type=int, default=0, help="optional route cap for local smoke tests")
    parser.add_argument("--screenshots", action="store_true", help="save homepage and representative mobile screenshots")
    parser.add_argument("--browser", choices=("chromium", "webkit"), default="chromium", help="browser engine for runtime checks")
    parser.add_argument("--report", default="browser-smoke-report.csv", help="CSV report filename")
    args = parser.parse_args()
    routes = get_routes()
    if args.max_routes > 0 and args.max_routes < len(routes):
        print(f"Bounded browser sample: {args.max_routes} of {len(routes)} published routes; representative language sampling enabled")
    findings, desktop_count, mobile_count = asyncio.run(run(routes, args.workers, args.max_routes, args.screenshots, args.browser))
    fields = ["url","viewport","check","status","detail"]
    report_path = ROOT / args.report
    with report_path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(findings)
    counts = {}
    for row in findings:
        counts[row["check"]] = counts.get(row["check"], 0) + 1
    print(f"Sitemap routes: {len(routes)}; desktop checked: {desktop_count}; representative mobile checked: {mobile_count}")
    print(f"Browser findings: {len(findings)}; report: {report_path.name}")
    for check, count in sorted(counts.items()):
        print(f"  {check}: {count}")
    return 0

if __name__ == "__main__":
    main()
