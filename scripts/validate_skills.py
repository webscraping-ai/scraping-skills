#!/usr/bin/env python3
"""Lint the skills pack. Run from anywhere: python3 scripts/validate_skills.py

Checks
  1. Frontmatter follows the Agent Skills spec (agentskills.io/specification):
     name (1-64 chars, lowercase/digits/hyphens, no leading/trailing/double
     hyphen, equals the folder name), description (1-1024 chars), optional
     license, compatibility (<= 500 chars), metadata (string -> string),
     allowed-tools; no other keys.
  2. Pack conventions: description says when to use the skill, body has the
     "## Worked example", "## With WebScraping.AI" and "## Gotchas" sections,
     body stays under 500 lines, relative links resolve.
  3. Every WebScraping.AI MCP tool and CLI subcommand mentioned exists.
  4. Content guardrails: no prices or credit amounts, no search-engine-results
     or social-platform scraping, no evasion wording, no named bot-protection
     vendors.
  5. Plugin manifests are valid JSON and list every skill where they list skills.

Needs PyYAML (pip install pyyaml). Exit code 1 on any error.
"""
import json
import pathlib
import re
import sys

try:
    import yaml
except ImportError:
    sys.exit("pip install pyyaml")

ROOT = pathlib.Path(__file__).resolve().parents[1]
SKILLS = ROOT / "skills"
NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
ALLOWED_KEYS = {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}
REQUIRED_SECTIONS = ["## Worked example", "## With WebScraping.AI", "## Gotchas"]

# Verified against webscraping-ai-mcp 1.4.0 (src/index.js) and webscraping-ai-cli 1.3.0 (--help).
MCP_TOOLS = {"webscraping_ai_question", "webscraping_ai_fields", "webscraping_ai_html", "webscraping_ai_text",
             "webscraping_ai_selected", "webscraping_ai_selected_multiple", "webscraping_ai_data",
             "webscraping_ai_account"}
CLI_COMMANDS = {"html", "text", "selected", "selected-multiple", "ask", "extract", "data", "account", "auth",
                "setup"}
# serp tools exist but this pack doesn't cover search-engine scraping (pending legal sign-off)
FORBIDDEN_TOOLS = {"webscraping_ai_serp", "webscraping_ai_serp_locations"}

GUARDRAILS = [
    (re.compile(r"\$\s?\d"), "dollar amount"),
    (re.compile(r"\b\d[\d,.]*\s*(api\s+)?credits?\b", re.I), "credit amount"),
    (re.compile(r"\bcredits?\s+(per|each)\b", re.I), "credit pricing wording"),
    (re.compile(r"\bbypass|undetect|circumvent|evade|evasion|stealth\b", re.I), "evasion wording"),
    (re.compile(r"cloudflare|akamai|datadome|perimeterx|kasada|imperva|incapsula|hcaptcha|recaptcha|"
                r"turnstile|shape security", re.I), "named bot-protection vendor"),
    (re.compile(r"\bserp\b|google search|search engine results|webscraping-ai search\b", re.I),
     "search-engine results scraping"),
    (re.compile(r"linkedin|instagram|facebook|tiktok|twitter(?!:)|\bx\.com\b|reddit|youtube|indeed\.|"
                r"amazon\.|ebay\.|walmart\.", re.I), "named social platform or target site"),
]
# where guardrails apply: skill docs and the README (scripts may list API enum values like proxy tiers)
GUARDED_GLOBS = ["skills/*/SKILL.md", "README.md", "CONTRIBUTING.md"]


def parse(path):
    text = path.read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---\n(.*)$", text, re.S)
    if not m:
        return None, text, "missing or malformed YAML frontmatter"
    try:
        return yaml.safe_load(m.group(1)), m.group(2), None
    except yaml.YAMLError as e:
        return None, m.group(2), f"YAML error: {e}"


def strip_code(md):
    return re.sub(r"```.*?```", "", md, flags=re.S)


def check_skill(d, errors):
    rel = d.relative_to(ROOT)
    path = d / "SKILL.md"
    if not path.exists():
        errors.append(f"{rel}: no SKILL.md")
        return
    fm, body, err = parse(path)
    if err:
        errors.append(f"{rel}/SKILL.md: {err}")
        return
    if not isinstance(fm, dict):
        errors.append(f"{rel}/SKILL.md: frontmatter is not a mapping")
        return
    for k in set(fm) - ALLOWED_KEYS:
        errors.append(f"{rel}/SKILL.md: unknown frontmatter key '{k}'")
    name, desc = fm.get("name"), fm.get("description")
    if not isinstance(name, str) or not (1 <= len(name) <= 64) or not NAME_RE.match(name):
        errors.append(f"{rel}/SKILL.md: invalid name {name!r}")
    elif name != d.name:
        errors.append(f"{rel}/SKILL.md: name '{name}' does not match folder '{d.name}'")
    if not isinstance(desc, str) or not (1 <= len(desc) <= 1024):
        errors.append(f"{rel}/SKILL.md: description must be 1-1024 chars (got {len(desc or '')})")
    elif "use when" not in desc.lower() and "use whenever" not in desc.lower():
        errors.append(f"{rel}/SKILL.md: description should say when to use the skill ('Use when ...')")
    if "compatibility" in fm and not (isinstance(fm["compatibility"], str) and 1 <= len(fm["compatibility"]) <= 500):
        errors.append(f"{rel}/SKILL.md: compatibility must be a 1-500 char string")
    meta = fm.get("metadata", {})
    if not isinstance(meta, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in meta.items()):
        errors.append(f"{rel}/SKILL.md: metadata must map strings to strings (quote versions: \"1.0.0\")")

    for section in REQUIRED_SECTIONS:
        if not re.search(rf"^{re.escape(section)}\b", body, re.M):
            errors.append(f"{rel}/SKILL.md: missing section '{section}'")
    lines = body.count("\n")
    if lines > 500:
        errors.append(f"{rel}/SKILL.md: body is {lines} lines; keep it under 500 and move detail to references/")

    for target in re.findall(r"\]\(([^)#\s]+)\)", body):
        if not re.match(r"[a-z]+://|mailto:", target) and not (d / target).exists():
            errors.append(f"{rel}/SKILL.md: broken link {target}")
    for script in re.findall(r"python3 (scripts/[\w./-]+\.py)", body):
        if not (d / script).exists():
            errors.append(f"{rel}/SKILL.md: references missing {script}")

    for tool in set(re.findall(r"\bwebscraping_ai_[a-z_]+", body)):
        if tool in FORBIDDEN_TOOLS:
            errors.append(f"{rel}/SKILL.md: mentions {tool}; search-engine scraping is out of scope")
        elif tool not in MCP_TOOLS:
            errors.append(f"{rel}/SKILL.md: unknown MCP tool {tool}")
    for cmd in set(re.findall(r"\bwebscraping-ai (?!cli\b)([a-z][a-z-]*)", body)):
        if cmd not in CLI_COMMANDS:
            errors.append(f"{rel}/SKILL.md: unknown CLI command 'webscraping-ai {cmd}'")


def check_guardrails(errors):
    for pattern in GUARDED_GLOBS:
        for path in sorted(ROOT.glob(pattern)):
            text = path.read_text(encoding="utf-8")
            for i, line in enumerate(text.splitlines(), 1):
                for rx, why in GUARDRAILS:
                    m = rx.search(line)
                    if m:
                        errors.append(f"{path.relative_to(ROOT)}:{i}: {why}: '{m.group(0)}'")


def check_manifests(skill_names, errors):
    for rel in [".claude-plugin/marketplace.json", ".claude-plugin/plugin.json", ".codex-plugin/plugin.json",
                ".codex-plugin/marketplace.json", ".cursor-plugin/plugin.json", ".cursor-plugin/marketplace.json",
                ".mcp.json", "gemini-extension.json", "skills.sh.json"]:
        p = ROOT / rel
        if not p.exists():
            errors.append(f"{rel}: missing")
            continue
        try:
            data = json.loads(p.read_text())
        except ValueError as e:
            errors.append(f"{rel}: invalid JSON: {e}")
            continue
        if rel == "skills.sh.json":
            listed = [s for g in data.get("groupings", []) for s in g.get("skills", [])]
            if sorted(listed) != sorted(skill_names):
                errors.append(f"{rel}: groupings list {sorted(listed)}, skills/ has {sorted(skill_names)}")
        if rel.endswith("marketplace.json"):
            for plugin in data.get("plugins", []):
                if not plugin.get("name") or not plugin.get("source"):
                    errors.append(f"{rel}: every plugin needs name and source")
    versions = set()
    for rel in [".claude-plugin/plugin.json", ".codex-plugin/plugin.json", ".cursor-plugin/plugin.json",
                "gemini-extension.json"]:
        p = ROOT / rel
        if p.exists():
            try:
                versions.add(json.loads(p.read_text()).get("version"))
            except ValueError:
                pass
    if len(versions) > 1:
        errors.append(f"plugin manifests disagree on version: {sorted(map(str, versions))}")


def main():
    errors = []
    dirs = sorted(d for d in SKILLS.iterdir() if d.is_dir())
    for d in dirs:
        check_skill(d, errors)
    check_guardrails(errors)
    check_manifests([d.name for d in dirs], errors)
    for e in errors:
        print(f"ERROR {e}")
    print(f"{len(dirs)} skills checked, {len(errors)} errors")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
