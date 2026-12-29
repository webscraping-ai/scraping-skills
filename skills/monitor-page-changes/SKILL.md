---
name: monitor-page-changes
description: Watch a web page, or one section of it, for meaningful changes and alert on them, while ignoring noise like timestamps, counters, rotating ads and session tokens. Use when the user says "tell me when this page changes", "watch this price, stock status, policy, changelog or docs page", "track updates to my competitor's page" or wants a scheduled diff with alerts. Covers baselines, normalization, section targeting, thresholds and scheduling, with any fetcher or with WebScraping.AI.
license: MIT
metadata:
  author: webscraping-ai
  version: "1.0.0"
---

# Monitor page changes

A naive monitor compares raw HTML and alerts on every visit, because the HTML changes on every load: CSRF tokens, timestamps, ad slots, "1,234 people viewing". Users mute those alerts within a day. A useful monitor compares only the part the user cares about, after normalizing away the noise.

## Method (works with any fetcher)

1. **Pin down what counts as a change.** "The price", "the plan table", "any new changelog entry", "the refund policy text". Write it down; it decides everything below.
2. **Narrow the target.** Prefer, in order: one structured value (JSON-LD price, a CSS-selected element), one section between two stable markers (a heading and the next heading), or the page's main content as Markdown. Avoid whole-page HTML.
3. **Normalize** before comparing: strip tags, scripts and styles, collapse whitespace, and blank out known noise with patterns (dates, "N views", cache-busting IDs). Sort lists whose order isn't meaningful.
4. **Store a baseline** with the time you took it. The first run only records.
5. **Diff line by line** and report what was added and removed, not just "changed". Use a threshold (for example, at least 2 changed lines) for noisy pages.
6. **Confirm before alerting** on high-stakes monitors: re-fetch once after a minute. A one-off glitch (an error page, an A/B test variant) shouldn't page anyone.
7. **Schedule it** with cron, CI or a task scheduler at a polite interval (hourly or daily is plenty for most pages), and alert through whatever the user already reads (email, chat webhook, an issue).
8. **Roll the baseline forward** after an alert, keeping the previous version for reference.

## Worked example

`scripts/page_watch.py` (Python 3.11+, standard library only; the path is relative to this skill's folder) does steps 3 to 5 and 8. Exit code 10 means "changed", so a scheduler can branch on it.

```bash
python3 scripts/page_watch.py plans.html --name plans --state .watch \
  --ignore '\d{4}-\d{2}-\d{2}' --ignore 'Visitors: \d+'
```

Run 1 stores the baseline. Run 2, where only the date and visitor count moved, reports no change. Run 3, where a plan limit changed:

```json
{"changed": true, "name": "plans", "baseline_at": "2026-12-17T04:57:41+00:00",
 "added": ["Team: 40 seats"], "removed": ["Team: 50 seats"],
 "diff": "--- baseline\n+++ current\n@@ -3,3 +3,3 @@\n Starter: 10 seats\n-Team: 50 seats\n+Team: 40 seats\n <ignored>"}
```

Other inputs: `--url https://quotes.toscrape.com/` fetches with plain HTTP, `-` reads stdin, and `--start "## Plans" --end "## FAQ"` limits the comparison to one section.

A cron entry that only speaks up on change:

```bash
# untested: adapt the path and alert command
0 * * * * cd ~/watch && python3 page_watch.py --url https://your-site.example/pricing --name pricing --state .watch > last.json; [ $? -eq 10 ] && your-alert-command < last.json
```

Tested: the `page_watch.py` runs above were made on 2026-12-17 with the output shown. The unit tests cover the ignore patterns, markers and baseline rollover. The cron line is a template.

## With WebScraping.AI

Use it to fetch the content when the page needs JavaScript, a proxy country or a residential IP, then pipe it into the same script.

- **Main content as Markdown** (stable across layout changes):

  ```bash
  webscraping-ai text https://your-site.example/changelog --no-js --proxy datacenter \
    | python3 scripts/page_watch.py - --name changelog --state .watch
  ```

- **One element only:** `webscraping-ai selected <url> -s "table.plans" --no-js`, or the MCP tool `webscraping_ai_selected` with `{"url": "...", "selector": "table.plans", "js": false, "proxy": "datacenter"}`. A selector that stops matching returns a 400 ("Element not found"). Treat that as "the page structure changed", which is an alert of its own.
- **One value:** `webscraping_ai_fields` / `webscraping-ai extract -f '{"price": "current price"}'` returns `{"result": {"price": "..."}}`. Store the value and compare it directly. This is the most noise-proof option, but it costs more per check than a plain fetch.
- In an agent session, `webscraping_ai_text` or `webscraping_ai_selected` on a schedule, plus the diff above, is all a monitor needs.

Untested here: needs an API key. Flags and tool parameters were checked against webscraping-ai-cli 1.3.0 and webscraping-ai-mcp 1.4.0. Docs: https://webscraping.ai/docs#selected

## Gotchas

- A redesign changes everything at once. Alert on "more than half the lines changed" separately and re-baseline by hand.
- Content that loads after page load (prices, stock) is missing from a no-JS fetch. Check once with JS on (debug-failed-scrape skill), then pick the cheapest setting that shows the value.
- Geo and currency vary by visitor. Fix the proxy country (`country` parameter) so every check sees the same version.
- A failed fetch is not a change. With `--url`, the script exits 1 and leaves the baseline alone. When you pipe from another tool, check that tool's exit code first (`set -o pipefail`), or you'll diff an error page and alert on "Service unavailable".
- Diffs contain page text. When an agent reads them, scraped-content-safety applies.
