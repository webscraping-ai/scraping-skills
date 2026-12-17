#!/usr/bin/env python3
"""Test CSS selectors against several pages before you trust them.

Needs BeautifulSoup (pip install beautifulsoup4), which brings the soupsieve
CSS engine. Pages come from files or URLs (plain HTTP, no JS rendering).

selectors.json:
    {"title": {"css": "div.product_main h1", "expect": "one"},
     "price": {"css": "div.product_main p.price_color", "expect": "one"},
     "rating": {"css": "div.product_main p.star-rating", "attr": "class"},
     "links": {"css": "ul.breadcrumb a", "expect": "many", "attr": "href"}}
  "expect": one (exactly 1 match), many (>= 1), optional (0 or more).
  "attr": read this attribute instead of the text (e.g. "class", "href", "content").
  A plain string value means {"css": value, "expect": "one"}.

    python3 check_selectors.py selectors.json page1.html page2.html
    python3 check_selectors.py selectors.json --url URL1 --url URL2 --url URL3

Prints a table of match counts and the first match's text per page, then a
verdict per selector. Exit code 0 if every selector met its expectation on
every page, 1 otherwise.
"""
import argparse
import json
import re
import sys
import urllib.request

try:
    from bs4 import BeautifulSoup
except ImportError:
    sys.exit("This script needs BeautifulSoup: pip install beautifulsoup4")

USER_AGENT = "scraping-skills/1.0 (+https://github.com/webscraping-ai/scraping-skills)"
FRAGILE_HINTS = (
    (":nth-child", "position-based: breaks when items are added or reordered"),
    (":nth-of-type", "position-based: breaks when items are added or reordered"),
    (" > div > div", "deep anonymous div chain: breaks on any layout change"),
)


def load(source, is_url):
    if not is_url:
        return open(source, encoding="utf-8", errors="replace").read()
    req = urllib.request.Request(source, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode(r.headers.get_content_charset() or "utf-8", "replace")


def looks_generated(css):
    """Class names like css-1x2y3z or sc-AbCdE are build artifacts; they change on redeploy."""
    return bool(re.search(r"\.(css|sc|jsx|emotion|styled)-[A-Za-z0-9]{4,}|\.[a-z]+_[A-Za-z0-9]{5,}__", css))


def check(selectors, pages):
    spec = {k: (v if isinstance(v, dict) else {"css": v, "expect": "one"}) for k, v in selectors.items()}
    rows, verdicts = [], {}
    for label, html in pages:
        soup = BeautifulSoup(html, "html.parser")
        for name, s in spec.items():
            matches = soup.select(s["css"])
            if not matches:
                sample = ""
            elif s.get("attr"):
                value = matches[0].get(s["attr"], "")
                sample = " ".join(value) if isinstance(value, list) else value
            else:
                sample = matches[0].get_text(" ", strip=True)[:60]
            n = len(matches)
            ok = {"one": n == 1, "many": n >= 1, "optional": True}[s.get("expect", "one")]
            rows.append({"page": label, "field": name, "matches": n, "ok": ok, "sample": sample})
            verdicts.setdefault(name, []).append(ok)
    warnings = {}
    for name, s in spec.items():
        notes = [why for hint, why in FRAGILE_HINTS if hint in s["css"]]
        if looks_generated(s["css"]):
            notes.append("generated class name: changes when the site is rebuilt")
        if notes:
            warnings[name] = notes
    return rows, {k: all(v) for k, v in verdicts.items()}, warnings


def main(argv=None):
    ap = argparse.ArgumentParser(description="Check CSS selectors on several pages.")
    ap.add_argument("selectors", help="JSON file: {field: css or {css, expect}}")
    ap.add_argument("pages", nargs="*", help="saved HTML files")
    ap.add_argument("--url", action="append", default=[], help="page URL (repeatable)")
    ap.add_argument("--json", action="store_true", help="print JSON instead of a table")
    args = ap.parse_args(argv)
    if not args.pages and not args.url:
        ap.error("give HTML files or --url")

    selectors = json.load(open(args.selectors))
    pages = [(p, load(p, False)) for p in args.pages] + [(u, load(u, True)) for u in args.url]
    rows, verdicts, warnings = check(selectors, pages)

    if args.json:
        print(json.dumps({"rows": rows, "verdicts": verdicts, "warnings": warnings}, indent=2))
    else:
        for r in rows:
            mark = "ok " if r["ok"] else "BAD"
            print(f"{mark} {r['field']:<14} {r['matches']:>3}  {r['sample']!r:<64} {r['page'][-50:]}")
        print()
        for name, ok in verdicts.items():
            line = f"{name}: {'stable on all pages' if ok else 'FAILS on some pages'}"
            if name in warnings:
                line += " (warning: " + "; ".join(warnings[name]) + ")"
            print(line)
    return 0 if all(verdicts.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
