#!/usr/bin/env python3
"""First-pass diagnosis of a scrape that came back wrong.

Standard library only. Fetches the URL once with a plain HTTP client (or
reads saved HTML) and answers: did the request succeed, is the data you
expect in the raw HTML, is it only inside <script> tags, does the page look
like a client-rendered app shell, a block page, or a login wall?

    python3 triage.py https://quotes.toscrape.com/js/ --expect "Albert Einstein"
    python3 triage.py --html saved.html --expect "In stock" --selector-hint product_main

--expect is text you can see in a real browser. --selector-hint is a class or
id you expected (checked as a plain substring; no CSS engine needed).
Prints JSON with "findings" and a "verdict" from: ok, in_script_json,
js_rendered, blocked, login_wall, http_error, not_found, unreachable,
selector_mismatch, unknown.
"""
import argparse
import json
import re
import sys
import urllib.error
import urllib.request

USER_AGENT = "scraping-skills/1.0 (+https://github.com/webscraping-ai/scraping-skills)"
BLOCK_STATUSES = {401, 403, 407, 418, 429, 503, 999}
BLOCK_WORDS = re.compile(
    r"access denied|request blocked|unusual traffic|verify you are (a )?human|are you a robot|"
    r"captcha|enable javascript and cookies|checking your browser|too many requests",
    re.I,
)
LOGIN_WORDS = re.compile(r"<input[^>]+type=[\"']?password|sign in to continue|log in to continue", re.I)
APP_ROOT = re.compile(r"<div[^>]+id=[\"'](root|app|__next|__nuxt|svelte)[\"'][^>]*>\s*</div>", re.I)
SCRIPT_RE = re.compile(r"<script\b[^>]*>(.*?)</script>", re.I | re.S)
TAG_RE = re.compile(r"<[^>]+>")


def fetch(url, timeout):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html,*/*"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read()
            return resp.status, resp.geturl(), body.decode(resp.headers.get_content_charset() or "utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, url, e.read().decode("utf-8", "replace")


def visible_text(html):
    html = SCRIPT_RE.sub(" ", html)
    html = re.sub(r"<style\b.*?</style>", " ", html, flags=re.I | re.S)
    return re.sub(r"\s+", " ", TAG_RE.sub(" ", html))


def diagnose(html, status=200, expect=None, selector_hint=None):
    findings, verdict = [], None
    scripts = SCRIPT_RE.findall(html)
    script_text = "\n".join(scripts)
    text = visible_text(html)
    findings.append(f"HTTP {status}, {len(html)} bytes of HTML, {len(text.split())} visible words, {len(scripts)} <script> tags")

    if status == 404:
        verdict = "not_found"
        findings.append("The server says the page does not exist. Check the URL; a retry with other settings will not help.")
    elif status in BLOCK_STATUSES or (status >= 400 and BLOCK_WORDS.search(text)):
        verdict = "blocked"
        findings.append(f"HTTP {status} looks like the site refusing this client (rate limit or bot filter).")
    elif status >= 400:
        verdict = "http_error"
        findings.append(f"HTTP {status} from the target.")
    elif BLOCK_WORDS.search(text) and len(text.split()) < 300:
        verdict = "blocked"
        findings.append("HTTP 200 but the page is short and reads like a block or challenge page.")
    elif LOGIN_WORDS.search(html) and len(text.split()) < 400:
        verdict = "login_wall"
        findings.append("The page asks for a login. Do not scrape behind a login without the account owner's permission.")

    if expect and verdict is None:
        in_text = expect.lower() in text.lower()
        esc = json.dumps(expect)[1:-1].lower()  # also match \u-escaped JSON strings
        in_script = expect.lower() in script_text.lower() or esc in script_text.lower()
        if in_text:
            findings.append(f"Expected text {expect!r} is in the raw HTML: no JS rendering needed.")
            verdict = "ok"
        elif in_script:
            findings.append(f"Expected text {expect!r} is only inside <script>: the data ships as embedded JSON. "
                            "Parse it from the script (json-ld-first skill) instead of rendering the page.")
            verdict = "in_script_json"
        else:
            findings.append(f"Expected text {expect!r} is not in the raw HTML at all.")
            if APP_ROOT.search(html) or len(text.split()) < 150:
                findings.append("The HTML is an app shell (empty root element or very little text): "
                                "the content is built by JavaScript or loaded from an API after page load.")
            verdict = "js_rendered"

    if selector_hint and selector_hint not in html:
        findings.append(f"{selector_hint!r} does not occur anywhere in the HTML: the selector is wrong for this "
                        "response, or that element is added by JavaScript.")
        if verdict in (None, "ok"):
            verdict = "selector_mismatch"
    elif selector_hint:
        findings.append(f"{selector_hint!r} occurs in the HTML.")

    if verdict is None:
        if APP_ROOT.search(html) and len(text.split()) < 150:
            verdict = "js_rendered"
            findings.append("App shell with little text: likely client-rendered.")
        else:
            verdict = "unknown" if not expect else "ok"
            if not expect:
                findings.append("Pass --expect with text you see in the browser to get a sharper verdict.")
    return {"verdict": verdict, "findings": findings}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Diagnose a failed or empty scrape.")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("url", nargs="?")
    src.add_argument("--html", help="saved HTML file instead of fetching")
    ap.add_argument("--expect", help="text you can see on the page in a browser")
    ap.add_argument("--selector-hint", help="class name or id your selector relies on")
    ap.add_argument("--timeout", type=float, default=20)
    args = ap.parse_args(argv)

    if args.html:
        status, final_url, html = 200, None, open(args.html, encoding="utf-8", errors="replace").read()
    else:
        try:
            status, final_url, html = fetch(args.url, args.timeout)
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            print(json.dumps({"verdict": "unreachable", "findings": [
                f"Could not connect: {getattr(e, 'reason', e)}. Check DNS/URL, then retry once; "
                "if it persists the host may be down or refusing this network."]}, indent=2))
            return 1
    result = diagnose(html, status, args.expect, args.selector_hint)
    if final_url and args.url and final_url != args.url:
        result["findings"].insert(0, f"Redirected to {final_url}")
    print(json.dumps(result, indent=2))
    return 0 if result["verdict"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
