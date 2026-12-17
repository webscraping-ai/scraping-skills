#!/usr/bin/env python3
"""Validate and coerce extracted records against a small field schema.

Standard library only. Extraction tools (LLMs, the WebScraping.AI fields
endpoint, hand-written parsers) return strings; this turns them into typed
values and reports what is missing or malformed instead of silently passing
bad rows downstream.

Schema (JSON): {"field": {"type": "...", "required": true, ...}, ...}
  types: string, number, integer, boolean, url, date, enum (needs "values"),
         list (needs "separator"; items are strings)
  options: required (default false), pattern (regex for strings),
           min / max (numbers), values (enum)

Records: a JSON object, a JSON array, or JSONL. A {"result": {...}} wrapper
(the shape the fields endpoint returns) is unwrapped automatically.

    python3 validate_fields.py schema.json records.jsonl > clean.jsonl
    python3 validate_fields.py schema.json one.json --report

Writes one JSON line per record: {"record": {...coerced...}, "errors": [...]}.
Exit code 0 if every record is valid, 1 otherwise.
"""
import argparse
import datetime as dt
import json
import re
import sys
from decimal import Decimal, InvalidOperation
from urllib.parse import urlparse

NULLS = {"", "null", "none", "n/a", "na", "-", "not found", "not available", "unknown"}
NUMBER_RE = re.compile(r"-?\d[\d\s,.' ]*")
TRUE = {"true", "yes", "y", "1", "in stock", "available"}
FALSE = {"false", "no", "n", "0", "out of stock", "unavailable", "sold out"}
DATE_FORMATS = ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M:%SZ", "%d %B %Y", "%B %d, %Y",
                "%b %d, %Y", "%d %b %Y", "%Y/%m/%d")


def parse_number(text):
    """'1,299.00' -> 1299.00, '1.299,00' -> 1299.00, '12 in stock' -> 12."""
    m = NUMBER_RE.search(text)
    if not m:
        raise ValueError(f"no number in {text!r}")
    s = re.sub(r"[\s' ]", "", m.group(0)).rstrip(".,")
    if "," in s and "." in s:
        # whichever comes last is the decimal separator
        s = s.replace(",", "") if s.rfind(".") > s.rfind(",") else s.replace(".", "").replace(",", ".")
    elif "," in s:
        head, _, tail = s.rpartition(",")
        s = s.replace(",", "") if len(tail) == 3 and head else s.replace(",", ".")
    try:
        return Decimal(s)
    except InvalidOperation:
        raise ValueError(f"bad number {text!r}")


def coerce(value, spec):
    t = spec.get("type", "string")
    if isinstance(value, str):
        value = value.strip()
        if value.lower() in NULLS:
            return None
    if value is None:
        return None
    if t == "string":
        value = str(value)
        if "pattern" in spec and not re.fullmatch(spec["pattern"], value):
            raise ValueError(f"does not match {spec['pattern']}")
        return value
    if t in ("number", "integer"):
        n = value if isinstance(value, (int, float)) and not isinstance(value, bool) else parse_number(str(value))
        n = Decimal(str(n))
        if t == "integer":
            if n != n.to_integral_value():
                raise ValueError(f"{value!r} is not a whole number")
            n = int(n)
        else:
            n = float(n)
        if "min" in spec and n < spec["min"]:
            raise ValueError(f"{n} < min {spec['min']}")
        if "max" in spec and n > spec["max"]:
            raise ValueError(f"{n} > max {spec['max']}")
        return n
    if t == "boolean":
        if isinstance(value, bool):
            return value
        low = str(value).lower()
        if low in TRUE or any(low.startswith(w) for w in ("in stock", "available")):
            return True
        if low in FALSE:
            return False
        raise ValueError(f"not a boolean: {value!r}")
    if t == "url":
        u = urlparse(str(value))
        if u.scheme not in ("http", "https") or not u.netloc:
            raise ValueError(f"not an absolute http(s) URL: {value!r}")
        return str(value)
    if t == "date":
        s = str(value)
        for fmt in DATE_FORMATS:
            try:
                return dt.datetime.strptime(s, fmt).date().isoformat()
            except ValueError:
                pass
        raise ValueError(f"unrecognized date {value!r}")
    if t == "enum":
        allowed = spec["values"]
        match = [a for a in allowed if a.lower() == str(value).lower()]
        if not match:
            raise ValueError(f"{value!r} not in {allowed}")
        return match[0]
    if t == "list":
        if isinstance(value, list):
            return [str(v).strip() for v in value if str(v).strip()]
        return [p.strip() for p in str(value).split(spec.get("separator", ";")) if p.strip()]
    raise ValueError(f"unknown type {t}")


def validate(record, schema):
    if isinstance(record, dict) and set(record) == {"result"} and isinstance(record["result"], dict):
        record = record["result"]
    out, errors = {}, []
    for field, spec in schema.items():
        try:
            out[field] = coerce(record.get(field), spec)
        except (ValueError, KeyError) as e:
            out[field] = None
            errors.append({"field": field, "error": str(e), "raw": record.get(field)})
            continue
        if out[field] is None and spec.get("required"):
            errors.append({"field": field, "error": "required field is missing", "raw": record.get(field)})
    extra = sorted(set(record) - set(schema))
    if extra:
        errors.append({"field": None, "error": f"unexpected fields: {extra}"})
    return out, errors


def read_records(text):
    text = text.strip()
    if not text:
        return []
    try:
        data = json.loads(text)
        return data if isinstance(data, list) else [data]
    except ValueError:
        return [json.loads(line) for line in text.splitlines() if line.strip()]


def main(argv=None):
    ap = argparse.ArgumentParser(description="Validate extracted records against a field schema.")
    ap.add_argument("schema")
    ap.add_argument("records", help="JSON / JSONL file, or - for stdin")
    ap.add_argument("--report", action="store_true", help="print a per-field summary to stderr")
    args = ap.parse_args(argv)

    schema = json.load(open(args.schema))
    raw = sys.stdin.read() if args.records == "-" else open(args.records, encoding="utf-8").read()
    records = read_records(raw)

    bad, field_errors = 0, {}
    for rec in records:
        clean, errors = validate(rec, schema)
        bad += bool(errors)
        for e in errors:
            field_errors[e["field"]] = field_errors.get(e["field"], 0) + 1
        sys.stdout.write(json.dumps({"record": clean, "errors": errors}, ensure_ascii=False, default=str) + "\n")
    if args.report:
        print(f"{len(records) - bad}/{len(records)} records valid", file=sys.stderr)
        for field, n in sorted(field_errors.items(), key=lambda kv: -kv[1]):
            print(f"  {field}: {n} errors", file=sys.stderr)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
