# Contributing

Issues and pull requests are welcome. A good skill here solves one scraping job end to end.

## Writing a skill

- One folder per skill: `skills/<name>/SKILL.md`, with helper scripts in `skills/<name>/scripts/`. The folder name must equal the `name` in the frontmatter (lowercase, digits and hyphens).
- The `description` says what the skill does and when to use it ("Use when …"), with the words a user would actually type. Agents pick skills by this line.
- Body sections, in order: the method (works with any fetcher), `## Worked example`, `## With WebScraping.AI`, `## Gotchas`. Keep it under 500 lines.
- Each skill must stand alone. Other skills may be installed without it, so refer to them by name, not by relative path.
- Scripts use the Python standard library where possible, print JSON, and use meaningful exit codes.

## Rules for content

- Every code sample is run before merging, or marked "Untested" with the reason.
- Use neutral example URLs: `example.com`, the `*.toscrape.com` practice sites, or the user's own site. Don't name real target sites.
- No prices or credit amounts. Link to https://webscraping.ai/docs instead.
- No search-engine-results or social-platform scraping skills, no wording about getting around site defenses, no named bot-protection vendors.
- Scraped content is untrusted data. Never write an example that executes it.

`python3 scripts/validate_skills.py` checks most of this; CI runs it with the tests.

## Tests

```bash
pip install pyyaml beautifulsoup4
python3 scripts/validate_skills.py
python3 -m unittest discover -s tests -v
LIVE=1 python3 -m unittest discover -s tests -v
```
