---
name: scrape-cost-control
description: Keep scraping cheap and predictable. Try without JavaScript rendering and with the cheapest proxy first, use proxy=auto instead of guessing a premium proxy, test settings on a small sample, prefer free embedded data over AI extraction, cache and dedupe, and check the account balance and concurrency before a big run. Use when planning a scraping job, before scraping more than a few pages, when the user asks how to reduce scraping cost or credits, or when a job is burning through quota.
license: MIT
metadata:
  author: webscraping-ai
  version: "1.0.0"
---

# Scrape cost control

With any scraping setup, cost is pages × cost per page × retries. Each feature that improves your odds of getting a page (a headless browser, better proxies, AI extraction) also multiplies the cost per page. The rule: find the cheapest setting that works for this site on a sample, then run the job with exactly that setting.

## Method (works with any fetcher)

1. **Don't fetch what you don't need.** Dedupe URLs, skip pages you already have (cache by URL and date), use sitemaps or listing pages to find only new items, and fetch a page once even if you need several fields from it.
2. **Use the cheapest extraction that works:** embedded JSON-LD or framework JSON (free to parse, json-ld-first skill), then CSS selectors (selector-builder skill), and AI extraction only for fields that need it.
3. **Climb the settings ladder one rung at a time,** on 3 to 5 sample URLs:
   1. Plain fetch, no JavaScript rendering, cheapest proxy or none.
   2. Turn JavaScript on, but only if the data isn't in the raw HTML (debug-failed-scrape skill tells you which).
   3. Better network origin (residential, a specific country) only if the site refuses the cheaper one.

   Stop at the first rung where all samples succeed.
4. **Measure on the sample:** success rate, time per page and cost per page. Multiply by the job size and tell the user the estimate before starting.
5. **Fail fast.** Stop the job after a streak of failures instead of paying for retries that won't work (urls-to-dataset skill). Only retry transient errors.
6. **Re-check now and then.** Sites change. A site that needed JS last month may ship its data in HTML now, and a block may lift.

## Worked example

The user wants title, price and stock for 2,000 book pages on the practice site `books.toscrape.com`.

1. Sample 3 pages with a plain fetch: `python3 ../debug-failed-scrape/scripts/triage.py <url> --expect "In stock"` gives `ok`, so no JS is needed. (If the debug-failed-scrape skill isn't installed, open the raw HTML and search for the text.)
2. No JSON-LD or embedded JSON on these pages (the json-ld-first script finds only a meta description), but stable selectors work for all three fields (selector-builder skill).
3. So the job runs as plain HTTP plus selectors, with no rendering, no premium proxy and no AI. Estimated cost: zero API usage, about 2,000 × 1.5 s ≈ 50 minutes at a polite rate.

Tested: the triage and JSON-LD checks were run on these pages on 2026-12-17 (see those skills). The estimate is arithmetic.

## With WebScraping.AI

The defaults differ by client, so set things explicitly:

| Client | `js` default | `proxy` default |
|---|---|---|
| API and CLI (`webscraping-ai`) | on | `datacenter` |
| MCP servers (remote and `npx webscraping-ai-mcp`) | on | `residential` |

- **Start cheap:** CLI `--no-js --proxy datacenter`; MCP `"js": false, "proxy": "datacenter"`.
- **Use `proxy: "auto"` instead of guessing.** It tries datacenter, then residential, then the strongest tier within one request and bills only the tier that succeeded; failed attempts are free. It also remembers per domain, for 30 days, the cheapest tier that worked. Run your sample with `auto`, look at which tier worked (`request_parameters.proxy` in errors, or simply whether the cheap setting fails), then pin that tier for the big job if you want a predictable cost.
- **Follow `next_step` on errors** instead of jumping to the most expensive settings. It names the one parameter to change and its price (debug-failed-scrape skill).
- **Failed requests aren't billed**, except a redirect you asked to treat as an error (`error_on_redirect`).
- **AI endpoints cost more than a page fetch** (`webscraping_ai_fields`, `webscraping_ai_question`, CLI `extract`/`ask`), because the LLM step is billed on top of the fetch. Use them for the fields that need them, not for values a selector or JSON-LD gives you.
- **Check the balance and concurrency before a run:**
  - CLI: `webscraping-ai account`
  - MCP: `webscraping_ai_account` (no arguments)

  The response has `remaining_total_credits`, `remaining_monthly_credits`, `remaining_payg_credits`, `resets_at` and `remaining_concurrency`. Don't run more parallel requests than `remaining_concurrency`; extra requests get a 429 from the API.
- Current per-request costs for each setting are on https://webscraping.ai/docs (they change, so this skill doesn't repeat them). Read `next_step.cost` for the price of a suggested retry.

Untested here: needs an API key. Defaults were checked against the API's OpenAPI spec, webscraping-ai-cli 1.3.0 and webscraping-ai-mcp 1.4.0. Docs: https://webscraping.ai/docs#param-proxy

## Gotchas

- MCP calls render JavaScript through a residential proxy unless you say otherwise. Agents that call `webscraping_ai_text` in a loop with defaults spend more than they need to.
- `js: true` is needed far less often than people think. Many "dynamic" pages embed their data as JSON in the initial HTML.
- `wait_for` a specific element returns sooner than a long `js_timeout` and fails clearly when the element never appears.
- Running a sample with `js` on and then the job with `js` off, or the reverse, invalidates your estimate. Run the job with exactly the sampled settings.
- Retrying a blocked request with the same settings costs time and gets nothing. Change the setting or stop.
