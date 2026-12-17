#!/usr/bin/env python3
"""Flatten a urls_to_dataset.py JSONL file into CSV.

Standard library only. Keeps successful rows, keeps the last record per URL
(a resumed run may have retried it), and flattens "data":
  - an object becomes columns (nested values are JSON-encoded),
  - a list becomes one row per item (e.g. several JSON-LD entities).

    python3 jsonl_to_csv.py out.jsonl out.csv
    python3 jsonl_to_csv.py out.jsonl out.csv --columns url,name,offers.price

Text cells that start with = + - @ (or a tab / carriage return) get a leading
apostrophe so spreadsheet apps show them as text instead of running them as
formulas. Pass --raw to turn that off.
"""
import argparse
import csv
import json
import sys


def flatten(obj, prefix="", out=None):
    out = {} if out is None else out
    for k, v in obj.items():
        key = f"{prefix}{k}"
        if isinstance(v, dict):
            flatten(v, key + ".", out)
        elif isinstance(v, list):
            out[key] = json.dumps(v, ensure_ascii=False)
        else:
            out[key] = v
    return out


FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def safe_cell(value):
    if isinstance(value, str) and value.startswith(FORMULA_START):
        return "'" + value
    return value


def rows(path):
    latest = {}
    with open(path) as f:
        for line in f:
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            latest[rec["url"]] = rec
    for rec in latest.values():
        if not rec.get("ok"):
            continue
        data = rec.get("data")
        items = data if isinstance(data, list) else [data]
        for item in items:
            row = {"url": rec["url"], "fetched_at": rec.get("fetched_at")}
            if isinstance(item, dict):
                row.update(flatten(item))
            elif item is not None:
                row["value"] = item
            yield row


def main(argv=None):
    ap = argparse.ArgumentParser(description="JSONL dataset to CSV.")
    ap.add_argument("jsonl")
    ap.add_argument("csv")
    ap.add_argument("--columns", help="comma-separated columns to keep, in order")
    ap.add_argument("--raw", action="store_true", help="don't neutralize formula-like cells")
    args = ap.parse_args(argv)

    all_rows = list(rows(args.jsonl))
    if not args.raw:
        all_rows = [{k: safe_cell(v) for k, v in r.items()} for r in all_rows]
    if args.columns:
        cols = args.columns.split(",")
    else:
        cols = []
        for r in all_rows:
            cols += [c for c in r if c not in cols]
    with open(args.csv, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(all_rows)
    print(f"{len(all_rows)} rows, {len(cols)} columns -> {args.csv}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
