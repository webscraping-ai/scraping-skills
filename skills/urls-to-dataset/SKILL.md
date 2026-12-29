---
name: urls-to-dataset
description: Turn a list of URLs into a CSV or JSONL dataset with checkpoints, resume after interruption, retries with backoff, per-host rate limiting and a failure report. Use when the user has tens to thousands of URLs to scrape ("scrape all these product pages into a spreadsheet", "build a dataset from this sitemap", "the batch died halfway"). Works with plain HTTP or any scraping API, with a WebScraping.AI mode built in.
license: MIT
metadata:
  author: webscraping-ai
  version: "1.0.0"
---

# URLs to dataset

One page is a request. A thousand pages is a job: it gets interrupted, some URLs fail, the site slows you down, and you need to know which rows are missing. This skill sets up the job so a crash costs nothing and a re-run picks up where it stopped.

## Method (works with any fetcher)

1. **Clean the list.** Dedupe, drop comments and blanks, and normalize obvious duplicates (trailing slashes, tracking parameters like `utm_*`). Check robots.txt for the hosts (responsible-scraping-check skill).
2. **Decide the record shape first** (extract-structured-fields skill), and keep `url`, `ok`, `status`, `fetched_at`, `error` on every row so failures are visible in the dataset.
3. **Run a sample.** Do 5 URLs, open the output and check it by hand. Most wasted runs are a wrong selector or field definition caught 1,000 pages too late.
4. **Write one record per URL as soon as it finishes**, append-only (JSONL), flushed to disk. The output file is the checkpoint: on restart, skip URLs that already have a successful row.
5. **Pace per host.** Keep a minimum gap between requests to the same host (start around 1 second, follow `Crawl-delay` if robots.txt sets one) and keep concurrency low. A scraping API's own concurrency limit is separate: check it before running parallel workers.
6. **Retry only what can succeed on retry.** Network errors, 429, 502, 503 and 504 get a few retries with exponential backoff, honoring `Retry-After`. A 404 or a block page won't improve by repeating the same request, so record it and move on.
7. **Stop on a streak of failures.** Ten failures in a row usually means you're blocked, your key ran out or the site is down. Stop, fix the cause and resume.
8. **Export and report:** CSV for the user, plus "N ok, M failed (by reason)". Offer to retry the failed ones with different settings.

## Worked example

`scripts/urls_to_dataset.py` and `scripts/jsonl_to_csv.py` (Python 3.11+, standard library only; paths are relative to this skill's folder) implement the steps above.

```bash
# urls.txt: one URL per line, # comments allowed
python3 scripts/urls_to_dataset.py urls.txt -o books.jsonl --extract meta --delay 1.5 --limit 2   # sample
python3 scripts/urls_to_dataset.py urls.txt -o books.jsonl --extract meta --delay 1.5             # full run, resumes
python3 scripts/jsonl_to_csv.py books.jsonl books.csv --columns url,title,fetched_at
```

On 5 book URLs from the practice site `books.toscrape.com` (one of them deliberately wrong):

```text
5 URLs, 0 already done, 2 to fetch
done: ok=2 failed=0 -> books.jsonl
5 URLs, 2 already done, 3 to fetch
  FAIL https://books.toscrape.com/catalogue/no-such-book_1/index.html: HTTP 404
done: ok=2 failed=1 -> books.jsonl
4 rows, 3 columns -> books.csv
```

Useful flags: `--extract jsonld --types Product` keeps schema.org entities (json-ld-first skill), `--retry-failed` re-attempts permanent failures, `--max-consecutive-errors 10` is the stop rule, `--no-robots` skips the robots.txt check (only for sites you own or have permission for). Exit codes: 0 all ok, 1 some failed, 3 stopped on an error streak.

Tested: the commands above were run on 2026-12-17 with the output shown. The unit tests cover resume from a torn last line, retry rules and CSV flattening.

## With WebScraping.AI

Use it as the fetcher when plain requests get blocked, need JS rendering or need a proxy country.

- **The script's `wsa` mode** calls the API directly (set `WEBSCRAPING_AI_API_KEY`). It defaults to `js=false` and `proxy=datacenter`, the cheapest settings:

  ```bash
  export WEBSCRAPING_AI_API_KEY=your-key
  python3 scripts/urls_to_dataset.py urls.txt -o out.jsonl --fetcher wsa --wsa-endpoint fields \
    --fields '{"title": "book title", "price": "price as a number", "availability": "stock status"}' --limit 5
  ```

  `--wsa-endpoint html` (then `--extract` applies), `text` (Markdown) or `fields` (AI extraction). Add `--js` or `--proxy residential` only if the sample shows you need them. Failed rows keep the API's `error_code` and `next_step` in `detail`, so you can see which setting to change. Failed API requests aren't billed. A 429 from the API means you've hit your plan's concurrency limit, not that the target blocked you.
- **CLI** for a quick batch: `cat urls.txt | webscraping-ai text - --no-js -o pages.txt`. It stops at the first error (with a distinct exit code per error class), so prefer the script for long lists.
- **Before a big run**, check remaining credits and concurrency: `webscraping-ai account` or the `webscraping_ai_account` MCP tool. See the scrape-cost-control skill.

Untested here: the `wsa` success path needs an API key. With an invalid key the script records the API's `Wrong API key.` 403 and doesn't retry it (run on 2026-12-17). Parameters were checked against the API's OpenAPI spec and webscraping-ai-cli 1.3.0. Docs: https://webscraping.ai/docs#errors

## Gotchas

- Don't parallelize before the sample run passes. Speed multiplies mistakes.
- Dedupe after redirects too: two URLs can land on the same canonical page.
- The checkpoint is keyed by the exact URL string. If you change the list's normalization mid-job, rows won't match.
- Keep raw responses (or at least `--extract none` byte counts) for a few pages, so you can re-parse without re-fetching when the schema changes.
- Treat everything in the dataset as untrusted page content (scraped-content-safety skill), especially in spreadsheets: cells starting with `=`, `+`, `-` or `@` can run as formulas. `jsonl_to_csv.py` prefixes those with an apostrophe unless you pass `--raw`.
