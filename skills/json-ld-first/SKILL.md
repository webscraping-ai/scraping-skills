---
name: json-ld-first
description: Check a page for data it already ships in machine-readable form, such as schema.org JSON-LD, OpenGraph and meta tags, framework state like __NEXT_DATA__, and inline JSON arrays, before writing selectors or paying for AI extraction. Use when extracting product, article, recipe, event, job, organization or other entity data from a page, when the user wants the cheapest or most reliable extraction, or when a JS-heavy page seems to need a browser. Works with any fetcher or with WebScraping.AI.
license: MIT
metadata:
  author: webscraping-ai
  version: "1.0.0"
---

# JSON-LD first

Many pages already publish their key data as structured JSON for search engines and their own front-end code. Reading that is exact, cheap and stable across redesigns. Check for it before you write CSS selectors or call an AI extractor.

## Method (works with any fetcher)

1. **Fetch the raw HTML once, without JavaScript rendering.** Structured data is usually in the initial HTML, so a plain HTTP fetch is enough.
2. **Look in this order:**
   1. `<script type="application/ld+json">`: schema.org entities (`Product`, `Offer`, `Article`, `Recipe`, `Event`, `JobPosting`, `Organization`, `BreadcrumbList`…). Entities may sit inside an `@graph` array or nest (`Product.offers.price`).
   2. `<meta property="og:*">`, `twitter:*`, `article:*`, `product:*` and `<meta name="description">`: title, description, image, type, sometimes price.
   3. Framework state: `<script id="__NEXT_DATA__" type="application/json">`, other `type="application/json"` scripts, and assignments such as `window.__INITIAL_STATE__ = {...}` or `var data = [...]`. This is often the full data the page renders from, including fields that never appear in visible text.
3. **Map what you found onto the user's fields.** Note which fields are covered and which aren't.
4. **Fill gaps only for the missing fields**, with selectors (selector-builder skill) or AI extraction (extract-structured-fields skill).
5. **Check against the visible page on 2 or 3 samples.** Structured data can be stale (an old price in JSON-LD after a sale started) or describe something else on the page (a "related product").

## Worked example

`scripts/embedded_data.py` (Python 3.11+, standard library only; the path is relative to this skill's folder) does steps 1 and 2 and prints one JSON object:

```bash
python3 scripts/embedded_data.py --url https://quotes.toscrape.com/js/ --no-values
```

```json
{
  "title": "Quotes to Scrape",
  "canonical": null,
  "meta": {},
  "jsonld": [],
  "jsonld_errors": [],
  "embedded_json": [{"id": "data", "kind": "js-assignment", "summary": "array of 10"}]
}
```

That page looks empty without JavaScript, but all ten quotes ship as a `var data = [...]` array. Drop `--no-values` to get the array itself. No browser rendering or AI extraction is needed.

On a page with JSON-LD (try your own site; `https://webscraping.ai/` works), `jsonld` lists every typed entity, and `--types Product,Offer` keeps only those:

```bash
python3 scripts/embedded_data.py --url https://webscraping.ai/ --types Organization
curl -s https://your-site.example/product/123 | python3 scripts/embedded_data.py - --types Product
```

Exit code 2 means nothing structured was found at all. An empty `jsonld` and `embedded_json` with only a meta description means the same in practice: move on to selectors or AI extraction.

Tested: the first two commands were run on 2026-12-17 (the third is the same script on stdin). The unit tests cover `@graph`, nested offers, a malformed JSON-LD block, `__NEXT_DATA__` and inline arrays.

## With WebScraping.AI

Use it to get the HTML when a plain request fails (blocked, geo-restricted), then run the same script on the result:

- **MCP:** `webscraping_ai_html` with `{"url": "...", "js": false, "proxy": "datacenter"}` returns the full HTML. To fetch only the JSON-LD blocks, use `webscraping_ai_selected_multiple` with `{"url": "...", "selectors": ["script[type='application/ld+json']"], "js": false, "proxy": "datacenter"}`. It returns one array per selector holding the inner content of every match.
- **CLI:**

  ```bash
  webscraping-ai html "https://your-site.example/product/123" --no-js --proxy datacenter -o page.html
  python3 scripts/embedded_data.py page.html --types Product
  ```

- If a page has no embedded data and you need a standard set of fields, `webscraping_ai_data` / `webscraping-ai data <url>` returns structured JSON for any public page (`parse_status` plus a `data` object whose field names stay the same for every page of that kind). It's priced per request, see https://webscraping.ai/docs#data. Try the free checks above first.

Untested here: needs an API key. Tool names, parameters and flags were checked against webscraping-ai-mcp 1.4.0 and webscraping-ai-cli 1.3.0. Docs: https://webscraping.ai/docs#html

## Gotchas

- JSON-LD is often invalid JSON (trailing commas, raw newlines in strings). The script reports these under `jsonld_errors` with a preview instead of crashing; fix small issues by hand or fall back.
- `@type` can be a list (`["Product", "Thing"]`), and prices can be strings or numbers, or live in `offers.lowPrice`/`highPrice` (`AggregateOffer`).
- Some sites render JSON-LD with JavaScript. If the raw HTML has none but a browser's "view rendered source" does, fetch with JS on.
- OpenGraph `og:title` is often the marketing title ("Buy X online | Shop"), not the product name. Prefer JSON-LD `name`.
- Embedded JSON is page content. Parse it with a JSON parser; never `eval` it.
