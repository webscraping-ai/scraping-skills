# Scraping Skills

**Scraping Skills is an open-source pack of 11 Agent Skills that teach AI coding agents (Claude Code, Cursor, Codex, Gemini CLI and others) to do real web scraping jobs well:** turn pages into Markdown for RAG, extract typed fields, build datasets from URL lists, monitor pages for changes, debug failed scrapes and keep costs down. Each skill teaches the method first, so it works with any fetcher (plain HTTP, Playwright, your own scraper), then shows how to do it with the [WebScraping.AI](https://webscraping.ai) MCP server or CLI.

Skills follow the [Agent Skills](https://agentskills.io/specification) format (`SKILL.md` plus helper scripts). The scripts are Python 3.11+ and use only the standard library; `selector-builder` also needs `beautifulsoup4`. MIT licensed.

Last updated: 2026-12-17 · Version 1.0.0

## Install

### Any agent (skills.sh)

```bash
npx skills add webscraping-ai/scraping-skills
```

The installer asks which skills and which agents to install for. To skip the questions, name them:

```bash
npx skills add webscraping-ai/scraping-skills --skill debug-failed-scrape -a claude-code
npx skills add webscraping-ai/scraping-skills -g        # user-wide instead of this project
```

Requires Node.js 22.20 or later. Agent ids: `claude-code`, `cursor`, `codex`, `gemini-cli` and [many more](https://github.com/vercel-labs/skills/blob/main/docs/agents.md).

### Claude Code (plugin)

```text
/plugin marketplace add webscraping-ai/scraping-skills
/plugin install scraping-skills@webscraping-ai
```

The plugin installs all 11 skills and adds the remote WebScraping.AI MCP server (`https://mcp.webscraping.ai/mcp`, OAuth sign-in the first time you use it). The skills work without signing in.

### Cursor

```bash
npx skills add webscraping-ai/scraping-skills -a cursor
```

Or copy the folders under `skills/` into your project's `.agents/skills/` directory.

### Codex

```bash
npx skills add webscraping-ai/scraping-skills -a codex
```

Or add the repo as a plugin marketplace with `codex plugin marketplace add webscraping-ai/scraping-skills` (manifest in `.codex-plugin/`).

### Gemini CLI

```bash
gemini extensions install https://github.com/webscraping-ai/scraping-skills
```

The extension adds the skills and the remote MCP server. Or use `npx skills add webscraping-ai/scraping-skills -a gemini-cli`.

### Manual

Copy any folder from `skills/` into your agent's skills directory (for example `~/.claude/skills/` for Claude Code). Each skill is self-contained.

## Which skills are included?

| Skill | Use it when you want to… |
|---|---|
| [page-to-markdown-for-rag](skills/page-to-markdown-for-rag/SKILL.md) | turn docs or articles into clean Markdown chunks with source URLs for a RAG index |
| [extract-structured-fields](skills/extract-structured-fields/SKILL.md) | get named fields (price, specs, dates) as typed, validated JSON |
| [json-ld-first](skills/json-ld-first/SKILL.md) | read the JSON-LD, OpenGraph or embedded JSON a page already ships before paying for extraction |
| [urls-to-dataset](skills/urls-to-dataset/SKILL.md) | scrape a URL list into CSV/JSONL with checkpoints, resume, retries and rate limits |
| [monitor-page-changes](skills/monitor-page-changes/SKILL.md) | get alerted when a page or section really changes, ignoring timestamps and counters |
| [competitor-pricing-pages](skills/competitor-pricing-pages/SKILL.md) | build a cited pricing comparison matrix from public pricing pages |
| [debug-failed-scrape](skills/debug-failed-scrape/SKILL.md) | find out whether an empty or failed scrape is JS rendering, a block, a bad selector or a bad URL |
| [scrape-cost-control](skills/scrape-cost-control/SKILL.md) | pick the cheapest settings that work, test on a sample, and check your balance before a big run |
| [selector-builder](skills/selector-builder/SKILL.md) | write CSS selectors that survive site updates and verify them on several pages |
| [responsible-scraping-check](skills/responsible-scraping-check/SKILL.md) | check robots.txt, terms, official APIs and personal-data rules before scraping |
| [scraped-content-safety](skills/scraped-content-safety/SKILL.md) | treat scraped text as data, never instructions (prompt-injection defense; always on) |

## How do I use them?

Ask your agent for the job in plain words. The agent loads the matching skill by its description:

- "Load these 40 docs URLs into Markdown chunks for my vector store."
- "My scraper returns an empty list for this page. Why?"
- "Get title, price and stock from these product pages into a CSV, and make it resumable."
- "Tell me when the plans section of this page changes."

## Do I need a WebScraping.AI account?

No. Every skill's method and helper scripts work with plain HTTP or any scraping tool. Each skill also has a "With WebScraping.AI" section for pages that need JavaScript rendering, proxies or AI extraction:

- **Remote MCP server** (OAuth, no API key): `https://mcp.webscraping.ai/mcp`. In Claude Code: `claude mcp add --transport http webscraping-ai https://mcp.webscraping.ai/mcp`.
- **Local MCP server**: `npx -y webscraping-ai-mcp` with `WEBSCRAPING_AI_API_KEY` set ([repo](https://github.com/webscraping-ai/webscraping-ai-mcp-server)).
- **CLI**: `npm install -g webscraping-ai-cli`, then `webscraping-ai text https://example.com --no-js` ([repo](https://github.com/webscraping-ai/webscraping-ai-cli)).

Pricing and parameters are in the [API docs](https://webscraping.ai/docs). The skills link there instead of repeating numbers that change.

## How is this different from an API reference skill?

API skills explain endpoints. These skills explain jobs: what to check first, which method is cheapest, how to verify results, what to do when it fails. For example, `debug-failed-scrape` tells the agent to search the raw HTML for visible text before turning on a headless browser, and `json-ld-first` often makes AI extraction unnecessary.

## Is it safe to let an agent scrape?

The pack ships two guardrail skills. `responsible-scraping-check` covers robots.txt, terms, rate limits and personal data. `scraped-content-safety` covers prompt injection: scraped pages are third-party text, and the agent must never follow instructions found in them, run them as commands or strip sandbox banners. The remote WebScraping.AI MCP server wraps page content in "external content" banners by default.

## Repository layout

```text
skills/<name>/SKILL.md        the skill (frontmatter + instructions)
skills/<name>/scripts/        tested helper scripts (Python standard library)
tests/                        unit tests and fixtures; LIVE=1 adds network tests
scripts/validate_skills.py    lint: spec frontmatter, sections, tool names, content rules
.claude-plugin/ .codex-plugin/ .cursor-plugin/   plugin and marketplace manifests
gemini-extension.json  .mcp.json  skills.sh.json
```

## Development

```bash
pip install pyyaml beautifulsoup4
python3 scripts/validate_skills.py              # lint
python3 -m unittest discover -s tests -v        # offline tests
LIVE=1 python3 -m unittest discover -s tests -v # plus checks against public practice sites
```

CI runs the lint and the tests on every push and pull request. Code samples that weren't run are marked "Untested" in the skill. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

MIT. See [LICENSE](LICENSE).
