#!/usr/bin/env python3
"""Turn a list of URLs into a JSONL dataset, safely and resumably.

Standard library only. One JSON line per URL, written and flushed as soon as
the URL finishes, so an interrupted run loses nothing. Re-running the same
command skips URLs that are already done (the output file is the checkpoint).

    # plain HTTP, JSON-LD extraction, 1.5 s between requests to the same host
    python3 urls_to_dataset.py urls.txt -o books.jsonl --extract jsonld --delay 1.5

    # try the first 5 URLs before committing to the whole list
    python3 urls_to_dataset.py urls.txt -o sample.jsonl --limit 5

    # WebScraping.AI fields endpoint (needs WEBSCRAPING_AI_API_KEY)
    python3 urls_to_dataset.py urls.txt -o out.jsonl --fetcher wsa --wsa-endpoint fields \
        --fields '{"title": "book title", "price": "price with currency"}'

Record: {"url", "ok", "status", "fetched_at", "attempts", "data", "error"}.
Failed records keep the API's error_code / next_step when there is one.
Export with: python3 jsonl_to_csv.py out.jsonl out.csv
"""
import argparse
import hashlib
import json
import os
import random
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
from datetime import datetime, timezone
from html.parser import HTMLParser

USER_AGENT = "scraping-skills/1.0 (+https://github.com/webscraping-ai/scraping-skills)"
WSA_BASE = os.environ.get("WEBSCRAPING_AI_API_URL", "https://api.webscraping.ai")
RETRYABLE = {429, 500, 502, 503, 504}
# WebScraping.AI error_code values where repeating the same request won't help
NO_RETRY_CODES = {"target_blocked", "target_challenge", "target_error", "target_redirect", "invalid_url",
                  "forbidden_target", "custom_proxy_error", "response_too_large", "wait_for_timeout"}


class FetchError(Exception):
    def __init__(self, status, message, retryable, detail=None, retry_after=None, body=""):
        super().__init__(message)
        self.status, self.retryable, self.detail, self.retry_after = status, retryable, detail or {}, retry_after
        self.body = body  # full response body; detail is what goes into the output record


# ---------------------------------------------------------------- extraction
class _Meta(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title, self.meta, self.jsonld = None, {}, []
        self._script, self._title, self._buf = False, False, []

    def handle_starttag(self, tag, attrs):
        a = {k: v or "" for k, v in attrs}
        if tag == "meta" and "content" in a:
            key = (a.get("property") or a.get("name") or "").lower()
            if key == "description" or key.startswith("og:"):
                self.meta.setdefault(key, " ".join(a["content"].split()))
        elif tag == "script" and a.get("type", "").lower() == "application/ld+json":
            self._script, self._buf = True, []
        elif tag == "title":
            self._title, self._buf = True, []

    def handle_endtag(self, tag):
        if tag == "script" and self._script:
            try:
                self.jsonld.append(json.loads("".join(self._buf)))
            except ValueError:
                pass
            self._script = False
        elif tag == "title" and self._title:
            self.title, self._title = "".join(self._buf).strip(), False

    def handle_data(self, data):
        if self._script or self._title:
            self._buf.append(data)


def _entities(node, out):
    if isinstance(node, list):
        for n in node:
            _entities(n, out)
    elif isinstance(node, dict):
        if "@type" in node:
            out.append(node)
        for k, v in node.items():
            if k != "@context":
                _entities(v, out)
    return out


def extract(html, mode, types=None):
    if mode == "none":
        return {"bytes": len(html)}
    p = _Meta()
    p.feed(html)
    if mode == "meta":
        return {"title": p.title, **p.meta}
    if mode == "jsonld":
        ents = _entities(p.jsonld, [])
        if types:
            ents = [e for e in ents if set(e["@type"] if isinstance(e["@type"], list) else [e["@type"]]) & types]
        return ents
    raise ValueError(mode)


# ---------------------------------------------------------------- fetchers
def http_get(url, timeout, headers=None):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            charset = resp.headers.get_content_charset() or "utf-8"
            return resp.status, resp.read().decode(charset, "replace")
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        ra = e.headers.get("Retry-After")
        raise FetchError(e.code, f"HTTP {e.code}", e.code in RETRYABLE, {"body": body[:500]},
                         float(ra) if ra and ra.isdigit() else None, body)
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise FetchError(None, f"network error: {getattr(e, 'reason', e)}", True)


def fetch_direct(url, args):
    status, html = http_get(url, args.timeout)
    return status, extract(html, args.extract, args.types)


def fetch_wsa(url, args):
    key = os.environ.get("WEBSCRAPING_AI_API_KEY")
    if not key:
        sys.exit("WEBSCRAPING_AI_API_KEY is not set")
    endpoint = {"html": "/html", "text": "/text", "fields": "/ai/fields"}[args.wsa_endpoint]
    params = {"url": url, "api_key": key, "js": str(args.js).lower(), "proxy": args.proxy}
    if args.country:
        params["country"] = args.country
    if args.wsa_endpoint == "text":
        params["text_format"] = "json"
    if args.wsa_endpoint == "fields":
        params["fields"] = args.fields
    qs = urllib.parse.urlencode(params, quote_via=urllib.parse.quote)
    try:
        # the API waits for the page itself; give it more time than a direct fetch
        status, body = http_get(f"{WSA_BASE}{endpoint}?{qs}", max(args.timeout, 60))
    except FetchError as e:
        try:
            err = json.loads(e.body)
        except ValueError:
            err = {}
        detail = {k: err[k] for k in ("message", "error_code", "status_code", "next_step") if k in err}
        # 400/401/402/403 won't get better by retrying; 429 = your concurrency limit.
        # A 500 is retried only for transient codes: a blocked or broken target
        # needs different settings (see next_step), not the same request again.
        # Exception: with js on, "Page has no text" means the page hadn't rendered yet.
        not_rendered = args.js and err.get("status_message") == "Page has no text"
        retryable = e.retryable and (not_rendered or err.get("error_code") not in NO_RETRY_CODES)
        raise FetchError(e.status, err.get("message") or str(e), retryable, detail, e.retry_after)
    if args.wsa_endpoint == "html":
        return status, extract(body, args.extract, args.types)
    data = json.loads(body)
    if args.wsa_endpoint == "fields" and isinstance(data, dict) and "result" in data:
        data = data["result"]  # the fields endpoint wraps values under "result"
    return status, data


# ---------------------------------------------------------------- runner
def read_urls(path):
    seen, urls = set(), []
    with (sys.stdin if path == "-" else open(path)) as f:
        for line in f:
            u = line.strip()
            if u and not u.startswith("#") and u not in seen:
                seen.add(u)
                urls.append(u)
    return urls


def done_urls(out_path, retry_failed):
    done = set()
    if os.path.exists(out_path):
        with open(out_path) as f:
            for line in f:
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue  # a half-written last line from a crash
                if rec.get("ok") or (not retry_failed and rec.get("final")):
                    done.add(rec["url"])
    return done


class HostPacer:
    """Minimum interval between requests to the same host, plus robots.txt rules."""

    def __init__(self, delay, respect_robots):
        self.delay, self.respect_robots = delay, respect_robots
        self.last, self.robots = {}, {}

    def _robots(self, origin):
        if origin not in self.robots:
            rp = urllib.robotparser.RobotFileParser()
            try:
                status, text = http_get(origin + "/robots.txt", 15)
                rp.parse(text.splitlines())
            except FetchError as e:
                if e.status in (401, 403):
                    rp.disallow_all = True
                else:
                    rp.allow_all = True  # 404 or unreachable robots.txt: no rules
            self.robots[origin] = rp
        return self.robots[origin]

    def allowed(self, url):
        if not self.respect_robots:
            return True
        u = urllib.parse.urlsplit(url)
        return self._robots(f"{u.scheme}://{u.netloc}").can_fetch(USER_AGENT, url)

    def wait(self, url):
        u = urllib.parse.urlsplit(url)
        host = u.netloc
        delay = self.delay
        if self.respect_robots:
            cd = self._robots(f"{u.scheme}://{host}").crawl_delay(USER_AGENT)
            delay = max(delay, float(cd or 0))
        gap = time.monotonic() - self.last.get(host, 0)
        if gap < delay:
            time.sleep(delay - gap)
        self.last[host] = time.monotonic()


def run(args):
    urls = read_urls(args.urls)
    done = done_urls(args.output, args.retry_failed)
    todo = [u for u in urls if u not in done]
    if args.limit:
        todo = todo[: args.limit]
    print(f"{len(urls)} URLs, {len(done & set(urls))} already done, {len(todo)} to fetch", file=sys.stderr)

    fetch = fetch_wsa if args.fetcher == "wsa" else fetch_direct
    pacer = HostPacer(args.delay, args.respect_robots and args.fetcher == "direct")
    ok = failed = consecutive = 0
    with open(args.output, "a") as out:
        for i, url in enumerate(todo, 1):
            rec = {"url": url, "ok": False, "status": None, "attempts": 0, "data": None, "error": None}
            if not pacer.allowed(url):
                rec.update(error="disallowed by robots.txt", final=True)
            else:
                for attempt in range(1, args.retries + 2):
                    rec["attempts"] = attempt
                    for k in ("detail", "final"):  # left over from the previous attempt
                        rec.pop(k, None)
                    pacer.wait(url) if args.fetcher == "direct" else time.sleep(args.delay)
                    try:
                        rec["status"], rec["data"] = fetch(url, args)
                        rec["ok"], rec["error"] = True, None
                        break
                    except FetchError as e:
                        rec.update(status=e.status, error=str(e), **({"detail": e.detail} if e.detail else {}))
                        rec["final"] = not e.retryable
                        if not e.retryable or attempt > args.retries:
                            break
                        backoff = e.retry_after or min(60, args.delay * 2 ** attempt) + random.uniform(0, 1)
                        print(f"  retry {url} in {backoff:.1f}s ({e})", file=sys.stderr)
                        time.sleep(backoff)
            rec["fetched_at"] = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
            out.write(json.dumps(rec, ensure_ascii=False) + "\n")
            out.flush()
            os.fsync(out.fileno())
            if rec["ok"]:
                ok, consecutive = ok + 1, 0
            else:
                failed, consecutive = failed + 1, consecutive + 1
                print(f"  FAIL {url}: {rec['error']}", file=sys.stderr)
            if i % 25 == 0:
                print(f"{i}/{len(todo)} ok={ok} failed={failed}", file=sys.stderr)
            if args.max_consecutive_errors and consecutive >= args.max_consecutive_errors:
                print(f"Stopping: {consecutive} failures in a row. Fix the cause, then re-run to resume.",
                      file=sys.stderr)
                return 3
    print(f"done: ok={ok} failed={failed} -> {args.output}", file=sys.stderr)
    return 0 if not failed else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description="URL list to JSONL dataset with checkpoints and rate limiting.")
    ap.add_argument("urls", help="file with one URL per line (# comments ok), or -")
    ap.add_argument("-o", "--output", required=True, help="JSONL output; also the resume checkpoint")
    ap.add_argument("--fetcher", choices=["direct", "wsa"], default="direct")
    ap.add_argument("--extract", choices=["jsonld", "meta", "none"], default="meta",
                    help="what to keep from HTML (direct fetcher, or --wsa-endpoint html)")
    ap.add_argument("--types", help="JSON-LD types to keep, comma-separated (with --extract jsonld)")
    ap.add_argument("--delay", type=float, default=1.0, help="seconds between requests to one host")
    ap.add_argument("--retries", type=int, default=2)
    ap.add_argument("--timeout", type=float, default=30)
    ap.add_argument("--limit", type=int, help="only fetch this many pending URLs (sample run)")
    ap.add_argument("--retry-failed", action="store_true", help="also retry URLs that failed permanently")
    ap.add_argument("--max-consecutive-errors", type=int, default=10)
    ap.add_argument("--no-robots", dest="respect_robots", action="store_false",
                    help="skip robots.txt checks (only for sites you own or have permission for)")
    g = ap.add_argument_group("WebScraping.AI fetcher")
    g.add_argument("--wsa-endpoint", choices=["html", "text", "fields"], default="html")
    g.add_argument("--js", action="store_true", help="render JavaScript (off by default: cheaper, faster)")
    g.add_argument("--proxy", choices=["datacenter", "residential", "stealth", "auto"], default="datacenter")
    g.add_argument("--country")
    g.add_argument("--fields", help='JSON object {"name": "instruction"} for --wsa-endpoint fields')
    args = ap.parse_args(argv)
    args.types = set(t.strip() for t in args.types.split(",")) if args.types else None
    if args.wsa_endpoint == "fields" and args.fetcher == "wsa" and not args.fields:
        ap.error("--fields is required with --wsa-endpoint fields")
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
