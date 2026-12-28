---
name: responsible-scraping-check
description: Decide whether and how to scrape a site responsibly before you start. Check robots.txt and crawl-delay, look for an official API, feed, sitemap or data export, read the terms, set polite rate limits and an honest user agent, and handle personal data carefully. Use when the user asks "can I scrape this site?", "is it OK to scrape…", before any scrape of more than a few pages, before collecting data about people, or when a site starts refusing requests.
license: MIT
metadata:
  author: webscraping-ai
  version: "1.0.0"
---

# Responsible scraping check

Most scraping problems (blocks, angry site owners, legal letters, bad data) can be avoided with five minutes of checking first. This skill is that checklist. It is practical guidance, not legal advice; for anything high-stakes, the user should ask a lawyer who knows their jurisdiction.

## Method

1. **Look for a better door first.** An official API, a data export, an RSS/Atom feed, a sitemap, or an open-data portal is more stable, more complete and clearly permitted. Use it if it meets the need.
2. **Read robots.txt** (`https://host/robots.txt`) for your user agent: which paths are disallowed, any `Crawl-delay` or `Request-rate`, and `Sitemap` lines. Under RFC 9309, a missing robots.txt (404) means no restrictions are stated. Respect `Disallow` rules even though they aren't technically enforced.
3. **Skim the terms of use** for clauses on automated access, scraping or reuse of content. If the terms forbid it, tell the user, and suggest the API, a license or contacting the site owner.
4. **Scope the job to what's needed:** which pages, which fields, how often. Collect the minimum.
5. **Personal data needs a reason.** Names, emails, phone numbers, photos, profiles and anything about identifiable people fall under privacy laws (GDPR, CCPA and others) wherever the data sits. Ask what it's for. Avoid sensitive categories (health, religion, politics, sexuality), don't build profiles of individuals, store it securely, and delete it when the purpose ends. If the user can't name a legitimate purpose, don't collect it.
6. **Be polite on the wire:**
   - One request at a time per site to start, with seconds between requests, and slower if `Crawl-delay` says so.
   - Back off on 429/503.
   - Scrape off-peak for big jobs.
   - Cache so you never fetch the same page twice.
   - Use a user agent that identifies you, with contact details when crawling at scale.
7. **Stay out of gated areas.** No logins you don't own, no paywalled content, no CAPTCHAs or access controls worked around. If a site keeps refusing your requests, take that as an answer.
8. **Respect copyright when reusing content.** Facts (prices, specs, dates) are generally fine to compare; republishing articles, images or reviews wholesale usually isn't. Link back and summarize.
9. **Write the decision down:** "robots allows /catalogue/, no API, terms silent, no personal data, 1 req/2 s". It's useful if anyone asks later.

## Worked example

`scripts/robots_check.py` (Python 3.11+, standard library only; the path is relative to this skill's folder) checks URLs against robots.txt, fetching it once per host:

```bash
python3 scripts/robots_check.py https://books.toscrape.com/catalogue/page-2.html https://webscraping.ai/
```

```text
{"url": "https://books.toscrape.com/catalogue/page-2.html", "allowed": true, "robots": "missing", "crawl_delay": null, "request_rate": null, "sitemaps": []}
{"url": "https://webscraping.ai/", "allowed": true, "robots": "ok", "crawl_delay": null, "request_rate": null, "sitemaps": ["https://webscraping.ai/sitemap.xml.gz"]}
```

With a local file containing `Disallow: /private/` and `Crawl-delay: 5`:

```bash
python3 scripts/robots_check.py --robots-file robots.txt https://example.com/private/x https://example.com/public
```

```text
{"url": "https://example.com/private/x", "allowed": false, "robots": "ok (local file)", "crawl_delay": 5, ...}
{"url": "https://example.com/public", "allowed": true, "robots": "ok (local file)", "crawl_delay": 5, ...}
```

Exit code 1 if any URL is disallowed or robots.txt couldn't be read. Use `--agent "YourBot/1.0"` to check rules for your own user agent, and `--file urls.txt` for a list.

Then report to the user in a few lines, for example: "books.toscrape.com is a practice site built for scraping. There's no robots.txt and no personal data. Plan: 1 request per second, 1,000 pages, done in about 20 minutes."

Tested: both commands were run on 2026-12-17 with the output shown (the second trimmed).

## With WebScraping.AI

- **Fetching robots.txt or terms pages** that refuse plain requests: `webscraping-ai text https://host/terms --no-js --proxy datacenter`, or MCP `webscraping_ai_text` with `{"url": "https://host/terms", "js": false, "proxy": "datacenter"}`. Then read the scraping and automated-access sections. `webscraping_ai_question` with `{"url": "https://host/terms", "question": "What does this page say about automated access, scraping or bots?"}` gives a quick first read; check the quoted text yourself before relying on it.
- **Rate limits still apply.** A scraping API spreads requests across its network, but the load still lands on the target site. Keep the per-site pace from step 6. Use the API's concurrency (`webscraping-ai account` shows `remaining_concurrency`) to run many different sites in parallel, not to hammer one.

Untested here: needs an API key. Tool names and flags were checked against webscraping-ai-mcp 1.4.0 and webscraping-ai-cli 1.3.0. Docs: https://webscraping.ai/docs#text

## Gotchas

- robots.txt is per host: `www.example.com` and `shop.example.com` each have their own.
- `allowed: true` from robots.txt doesn't override the terms, copyright or privacy law. It's one input, not a permission slip.
- "Publicly visible" doesn't mean "free of personal-data rules".
- A 401/403 on robots.txt itself is treated as "disallow everything" by Python's parser; that's conservative but reasonable.
- Pages you fetch to check the rules are still third-party content (scraped-content-safety skill).
