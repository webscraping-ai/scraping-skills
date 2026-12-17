#!/usr/bin/env python3
"""Compare a page (or one part of it) against a stored baseline.

Standard library only. Content comes from a file, stdin, or a plain HTTP
fetch. It is normalized (tags stripped, whitespace collapsed, noisy patterns
removed) before comparing, so a rotating timestamp or session token does not
count as a change.

    # first run stores the baseline; later runs diff against it
    python3 page_watch.py --url https://quotes.toscrape.com/ --state .watch
    # watch only text between two markers, ignore dates and counters
    python3 page_watch.py --file pricing.md --name pricing --state .watch \
        --start "## Plans" --end "## FAQ" --ignore '\\d{4}-\\d{2}-\\d{2}' --ignore '\\d+ views'
    # feed it Markdown from any scraper
    webscraping-ai text https://example.com/ --no-js | python3 page_watch.py - --name example --state .watch

Prints JSON {changed, name, added, removed, diff, baseline_at}. Exit code
0 = no change (or first run), 10 = changed, 1 = error. On change the new
version becomes the baseline unless --keep-baseline is given; the old one
is kept as <name>.prev.txt.
"""
import argparse
import difflib
import hashlib
import html
import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone

USER_AGENT = "scraping-skills/1.0 (+https://github.com/webscraping-ai/scraping-skills)"


def to_text(content):
    if re.search(r"<(html|body|div|p)\b", content[:5000], re.I):
        content = re.sub(r"<(script|style|noscript)\b.*?</\1>", " ", content, flags=re.I | re.S)
        content = re.sub(r"<br\s*/?>|</(p|div|li|tr|h[1-6])>", "\n", content, flags=re.I)
        content = re.sub(r"<[^>]+>", " ", content)
        content = html.unescape(content)
    return content


def normalize(content, start=None, end=None, ignore=()):
    text = to_text(content)
    if start:
        i = text.find(start)
        text = text[i:] if i >= 0 else ""
    if end:
        j = text.find(end, len(start or ""))
        text = text[:j] if j >= 0 else text
    for pattern in ignore:
        text = re.sub(pattern, "<ignored>", text)
    lines = [re.sub(r"\s+", " ", l).strip() for l in text.splitlines()]
    return [l for l in lines if l]


def compare(old_lines, new_lines, min_changed=1):
    diff = list(difflib.unified_diff(old_lines, new_lines, "baseline", "current", lineterm="", n=1))
    added = [l[1:] for l in diff if l.startswith("+") and not l.startswith("+++")]
    removed = [l[1:] for l in diff if l.startswith("-") and not l.startswith("---")]
    changed = len(added) + len(removed) >= min_changed
    return changed, added, removed, diff


def main(argv=None):
    ap = argparse.ArgumentParser(description="Noise-tolerant page change detection.")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("file", nargs="?", help="content file (HTML, Markdown or text), or - for stdin")
    src.add_argument("--url", help="fetch with plain HTTP (no JS rendering)")
    ap.add_argument("--name", help="baseline name (default: derived from URL or file)")
    ap.add_argument("--state", default=".watch", help="directory for baselines")
    ap.add_argument("--start", help="only compare text after this marker")
    ap.add_argument("--end", help="only compare text before this marker")
    ap.add_argument("--ignore", action="append", default=[], help="regex to blank out (repeatable)")
    ap.add_argument("--min-changed", type=int, default=1, help="changed lines needed to report a change")
    ap.add_argument("--keep-baseline", action="store_true", help="do not replace the baseline on change")
    args = ap.parse_args(argv)

    if args.url:
        req = urllib.request.Request(args.url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                content = r.read().decode(r.headers.get_content_charset() or "utf-8", "replace")
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            # a failed fetch is not a change: report it and leave the baseline alone
            print(json.dumps({"error": f"fetch failed: {getattr(e, 'code', '')} {getattr(e, 'reason', e)}".strip(),
                              "url": args.url}))
            return 1
    elif args.file == "-":
        content = sys.stdin.read()
    else:
        content = open(args.file, encoding="utf-8", errors="replace").read()

    name = args.name
    if not name:
        source = args.url or args.file
        if source == "-":
            print(json.dumps({"error": "--name is required when reading stdin"}))
            return 1
        slug = re.sub(r"[^A-Za-z0-9]+", "-", source).strip("-")[:60]
        name = f"{slug}-{hashlib.sha1(source.encode()).hexdigest()[:6]}"
    os.makedirs(args.state, exist_ok=True)
    base_path = os.path.join(args.state, f"{name}.txt")
    meta_path = os.path.join(args.state, f"{name}.json")
    lines = normalize(content, args.start, args.end, args.ignore)
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()

    if not lines:
        print(json.dumps({"error": "nothing left after normalization: check --start/--end or the fetch",
                          "name": name}))
        return 1
    if not os.path.exists(base_path):
        open(base_path, "w").write("\n".join(lines) + "\n")
        json.dump({"baseline_at": now}, open(meta_path, "w"))
        print(json.dumps({"changed": False, "name": name, "first_run": True, "lines": len(lines)}))
        return 0

    old = open(base_path).read().splitlines()
    baseline_at = json.load(open(meta_path)).get("baseline_at") if os.path.exists(meta_path) else None
    changed, added, removed, diff = compare(old, lines, args.min_changed)
    print(json.dumps({"changed": changed, "name": name, "baseline_at": baseline_at, "checked_at": now,
                      "added": added, "removed": removed, "diff": "\n".join(diff)}, ensure_ascii=False))
    if changed and not args.keep_baseline:
        os.replace(base_path, os.path.join(args.state, f"{name}.prev.txt"))
        open(base_path, "w").write("\n".join(lines) + "\n")
        json.dump({"baseline_at": now}, open(meta_path, "w"))
    return 10 if changed else 0


if __name__ == "__main__":
    sys.exit(main())
