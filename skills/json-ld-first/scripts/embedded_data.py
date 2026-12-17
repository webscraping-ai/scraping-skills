#!/usr/bin/env python3
"""Pull the structured data a page already ships: JSON-LD, OpenGraph/meta tags,
and JSON embedded in <script> tags (framework state, inline data arrays).

Standard library only. Reads HTML from a file, from stdin ("-"), or fetches a
URL directly (no JS rendering, no proxy). Prints one JSON object.

    python3 embedded_data.py page.html
    curl -s https://example.com/ | python3 embedded_data.py -
    python3 embedded_data.py --url https://example.com/ --types Product,Offer

Exit code 0 if anything structured was found, 2 if nothing was.
"""
import argparse
import json
import re
import sys
import urllib.request
from html.parser import HTMLParser

USER_AGENT = "scraping-skills/1.0 (+https://github.com/webscraping-ai/scraping-skills)"
MAX_SCRIPT_PREVIEW = 300

# `var data = [...]` / `window.__STATE__ = {...}` style assignments
ASSIGN_RE = re.compile(r"(?:var|let|const|window\.)\s*([A-Za-z_$][\w$]*)\s*=\s*([\[{])")


class _Collector(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.meta = {}
        self.title = None
        self.canonical = None
        self.scripts = []  # (attrs, text)
        self._in_script = None
        self._buf = []
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "meta":
            key = a.get("property") or a.get("name") or a.get("itemprop")
            if key and "content" in a:
                key = key.lower()
                if key.startswith(("og:", "twitter:", "article:", "product:")) or key in (
                    "description", "author", "keywords", "price", "pricecurrency",
                ):
                    self.meta.setdefault(key, a["content"])
        elif tag == "link" and "canonical" in a.get("rel", "").lower().split():
            self.canonical = a.get("href")
        elif tag == "script":
            self._in_script = a
            self._buf = []
        elif tag == "title":
            self._in_title = True
            self._buf = []

    def handle_endtag(self, tag):
        if tag == "script" and self._in_script is not None:
            self.scripts.append((self._in_script, "".join(self._buf)))
            self._in_script = None
        elif tag == "title" and self._in_title:
            self.title = "".join(self._buf).strip()
            self._in_title = False

    def handle_data(self, data):
        if self._in_script is not None or self._in_title:
            self._buf.append(data)


def _balanced_json(text, start):
    """Return the JSON value that starts at text[start] ('[' or '{'), or None."""
    try:
        value, _ = json.JSONDecoder().raw_decode(text[start:])
        return value
    except ValueError:
        return None


def _flatten_jsonld(node, out):
    """Collect every object with an @type, walking @graph and nested values."""
    if isinstance(node, list):
        for item in node:
            _flatten_jsonld(item, out)
    elif isinstance(node, dict):
        if "@type" in node:
            out.append(node)
        for key, value in node.items():
            if key != "@context":
                _flatten_jsonld(value, out)


def _types(obj):
    t = obj.get("@type")
    return set(t if isinstance(t, list) else [t])


def extract(html, want_types=None):
    p = _Collector()
    p.feed(html)
    p.close()

    jsonld_blocks, jsonld_errors, embedded = [], [], []
    for attrs, text in p.scripts:
        stype = attrs.get("type", "").lower()
        body = text.strip()
        if not body:
            continue
        if stype == "application/ld+json":
            try:
                jsonld_blocks.append(json.loads(body))
            except ValueError as e:
                # Sites often ship JSON-LD with trailing commas or raw newlines.
                jsonld_errors.append({"error": str(e), "preview": body[:MAX_SCRIPT_PREVIEW]})
        elif stype == "application/json" or attrs.get("id") == "__NEXT_DATA__":
            try:
                embedded.append({"id": attrs.get("id"), "kind": "json-script", "value": json.loads(body)})
            except ValueError:
                pass
        elif stype in ("", "text/javascript", "module"):
            for m in ASSIGN_RE.finditer(body):
                value = _balanced_json(body, m.end() - 1)
                if value is not None:
                    embedded.append({"id": m.group(1), "kind": "js-assignment", "value": value})

    entities = []
    for block in jsonld_blocks:
        _flatten_jsonld(block, entities)
    if want_types:
        entities = [e for e in entities if _types(e) & want_types]

    return {
        "title": p.title,
        "canonical": p.canonical,
        "meta": p.meta,
        "jsonld": entities,
        "jsonld_errors": jsonld_errors,
        "embedded_json": [
            {"id": e["id"], "kind": e["kind"], "summary": _summary(e["value"]), "value": e["value"]}
            for e in embedded
        ],
    }


def _summary(value):
    if isinstance(value, list):
        return f"array of {len(value)}"
    if isinstance(value, dict):
        return "object with keys: " + ", ".join(list(value)[:10])
    return type(value).__name__


def fetch(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        charset = resp.headers.get_content_charset() or "utf-8"
        return resp.read().decode(charset, errors="replace")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("path", nargs="?", help="HTML file, or - for stdin")
    src.add_argument("--url", help="fetch this URL directly (no JS rendering)")
    ap.add_argument("--types", help="comma-separated schema.org types to keep, e.g. Product,Offer")
    ap.add_argument("--no-values", action="store_true", help="omit embedded JSON values, keep summaries")
    args = ap.parse_args(argv)

    if args.url:
        html = fetch(args.url)
    elif args.path == "-":
        html = sys.stdin.read()
    else:
        with open(args.path, encoding="utf-8", errors="replace") as f:
            html = f.read()

    want = set(t.strip() for t in args.types.split(",")) if args.types else None
    result = extract(html, want)
    if args.no_values:
        for e in result["embedded_json"]:
            e.pop("value")
    json.dump(result, sys.stdout, indent=2, ensure_ascii=False)
    sys.stdout.write("\n")
    found = result["jsonld"] or result["embedded_json"] or result["meta"]
    return 0 if found else 2


if __name__ == "__main__":
    sys.exit(main())
