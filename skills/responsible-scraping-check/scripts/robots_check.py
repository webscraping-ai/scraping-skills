#!/usr/bin/env python3
"""Check robots.txt for a set of URLs before you scrape them.

Standard library only (urllib.robotparser). Reports, per URL, whether your
user agent may fetch it, plus the site's Crawl-delay, Request-rate and
Sitemap lines. Fetches robots.txt once per host.

    python3 robots_check.py https://books.toscrape.com/catalogue/page-2.html
    python3 robots_check.py --agent MyResearchBot/1.0 --file urls.txt
    python3 robots_check.py --robots-file robots.txt https://example.com/private/x

Per RFC 9309: robots.txt that returns 404 (or another 4xx) means no rules,
so everything is allowed; 401/403 is treated as "disallow all" by Python's
parser, and a network or 5xx error means "assume disallowed" here. Exit
code 0 if every URL is allowed, 1 if any is disallowed or unknown.
"""
import argparse
import json
import sys
import urllib.error
import urllib.request
import urllib.robotparser
from urllib.parse import urlparse

DEFAULT_AGENT = "scraping-skills/1.0 (+https://github.com/webscraping-ai/scraping-skills)"


def load_robots(origin, agent, timeout=15):
    """Return (parser, status) where status is 'ok', 'missing', 'forbidden' or 'error: ...'."""
    rp = urllib.robotparser.RobotFileParser()
    req = urllib.request.Request(f"{origin}/robots.txt", headers={"User-Agent": agent})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            rp.parse(resp.read().decode("utf-8", errors="replace").splitlines())
            return rp, "ok"
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            rp.disallow_all = True
            return rp, "forbidden"
        if 400 <= e.code < 500:
            rp.allow_all = True
            return rp, "missing"
        return None, f"error: HTTP {e.code}"
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        return None, f"error: {getattr(e, 'reason', e)}"


def check(urls, agent, robots_text=None):
    cache, results = {}, []
    for url in urls:
        u = urlparse(url)
        origin = f"{u.scheme}://{u.netloc}"
        if origin not in cache:
            if robots_text is not None:
                rp = urllib.robotparser.RobotFileParser()
                rp.parse(robots_text.splitlines())
                cache[origin] = (rp, "ok (local file)")
            else:
                cache[origin] = load_robots(origin, agent)
        rp, status = cache[origin]
        if rp is None:
            results.append({"url": url, "allowed": None, "robots": status})
            continue
        rate = rp.request_rate(agent)
        results.append({
            "url": url,
            "allowed": rp.can_fetch(agent, url),
            "robots": status,
            "crawl_delay": rp.crawl_delay(agent),
            "request_rate": f"{rate.requests}/{rate.seconds}s" if rate else None,
            "sitemaps": rp.site_maps() or [],
        })
    return results


def main(argv=None):
    ap = argparse.ArgumentParser(description="Check robots.txt rules for URLs.")
    ap.add_argument("urls", nargs="*")
    ap.add_argument("--file", help="file with one URL per line (# comments allowed)")
    ap.add_argument("--agent", default=DEFAULT_AGENT, help="user agent to check rules for")
    ap.add_argument("--robots-file", help="use this local robots.txt instead of fetching")
    args = ap.parse_args(argv)

    urls = list(args.urls)
    if args.file:
        with open(args.file) as f:
            urls += [l.strip() for l in f if l.strip() and not l.startswith("#")]
    if not urls:
        ap.error("give at least one URL")
    robots_text = open(args.robots_file).read() if args.robots_file else None

    results = check(urls, args.agent, robots_text)
    for r in results:
        print(json.dumps(r))
    return 0 if all(r["allowed"] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
