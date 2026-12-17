#!/usr/bin/env python3
"""Normalize extracted pricing plans and print a comparison matrix.

Standard library only. Input is JSONL, one line per pricing page:

    {"vendor": "Vendor A", "url": "https://vendor-a.example/pricing",
     "retrieved_at": "2026-12-17", "currency": "USD",
     "plans": [{"plan": "Starter", "price": "19", "period": "month",
                "unit": "seat", "included": "3 projects", "notes": ""}]}

"price" may be a number or a string ("19", "19.00", "1,299", "Free",
"Contact us"); "period" is month, year, one-time or empty. Annual prices
are converted to a per-month figure (price / 12) and flagged, so plans
compare on one basis. Non-numeric prices are kept as labels, never guessed.

    python3 pricing_matrix.py plans.jsonl              # Markdown table
    python3 pricing_matrix.py plans.jsonl --csv m.csv  # also write CSV
"""
import argparse
import csv
import json
import re
import sys

FREE = re.compile(r"^\s*(free|0([.,]0+)?)\s*$", re.I)
CUSTOM = re.compile(r"contact|custom|talk to|quote|enterprise", re.I)


def parse_price(value):
    if value is None:
        return None, "not listed"
    if isinstance(value, (int, float)):
        return float(value), None
    s = str(value).strip()
    if FREE.match(s):
        return 0.0, None
    if CUSTOM.search(s):
        return None, "custom / contact sales"
    m = re.search(r"\d[\d,]*(\.\d+)?", s)
    if not m:
        return None, s or "not listed"
    return float(m.group(0).replace(",", "")), None


def per_month(price, period):
    p = (period or "").lower()
    if price is None:
        return None, ""
    if p.startswith(("year", "annual", "yr")):
        return round(price / 12, 2), "billed yearly"
    if p.startswith(("month", "mo")) or not p:
        return price, "" if p else "period not stated"
    return price, p  # one-time, per-use, etc.: keep as-is, say so


def build(records):
    rows = []
    for rec in records:
        for plan in rec.get("plans", []):
            price, label = parse_price(plan.get("price"))
            monthly, note = per_month(price, plan.get("period"))
            rows.append({
                "vendor": rec["vendor"],
                "plan": plan.get("plan", ""),
                # not a monthly figure (one-time, per use, unknown period): say so in the cell
                "per_month": (f"{monthly:g}" + (f" ({note})" if note and note != "billed yearly" else ""))
                if monthly is not None else label,
                "currency": plan.get("currency") or rec.get("currency", ""),
                "unit": plan.get("unit", ""),
                "included": plan.get("included", ""),
                "notes": "; ".join(x for x in (note, plan.get("notes", "")) if x),
                "source": f"{rec['url']} ({rec.get('retrieved_at', 'date unknown')})",
            })
    return rows


def markdown(rows):
    cols = ["vendor", "plan", "per_month", "currency", "unit", "included", "notes", "source"]
    out = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for r in rows:
        out.append("| " + " | ".join(str(r[c]).replace("|", "\\|") for c in cols) + " |")
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Pricing pages to a comparison matrix.")
    ap.add_argument("jsonl")
    ap.add_argument("--csv", help="also write CSV here")
    args = ap.parse_args(argv)
    with open(args.jsonl) as f:
        records = [json.loads(l) for l in f if l.strip()]
    rows = build(records)
    print(markdown(rows))
    currencies = {r["currency"] for r in rows if r["currency"]}
    if len(currencies) > 1:
        print(f"\nWarning: mixed currencies {sorted(currencies)}; do not compare these numbers directly.",
              file=sys.stderr)
    if args.csv:
        with open(args.csv, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]) if rows else ["vendor"])
            w.writeheader()
            w.writerows(rows)
    return 0


if __name__ == "__main__":
    sys.exit(main())
