#!/usr/bin/env python3
"""Split a Markdown document into heading-aware chunks with citation metadata.

Standard library only. Input is Markdown (from any converter, or from the
WebScraping.AI text endpoint). Output is JSONL, one chunk per line:

    {"id", "source_url", "title", "heading_path", "chunk_index",
     "text", "char_count", "content_sha256", "retrieved_at"}

    python3 chunk_markdown.py page.md --url https://example.com/docs/intro
    python3 chunk_markdown.py page.md --url ... --max-chars 1500 --overlap 150 >> chunks.jsonl
    python3 chunk_markdown.py page.json --wsa-json --url ...   # text_format=json response

Chunks never cross a heading of level <= --split-level. Long sections are
split on blank lines, then on sentences, so a chunk never cuts a word.
Identical chunks (same normalized text) are emitted once; pass --seen FILE
to dedupe across many pages (the file stores hashes, one per line).
"""
import argparse
import datetime as dt
import hashlib
import json
import re
import sys

HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
FENCE_RE = re.compile(r"^\s*(```|~~~)")
SENTENCE_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(\[])")


def normalize(text):
    return re.sub(r"\s+", " ", text).strip().lower()


def _has_content(lines):
    """True if the section has text besides its own heading line."""
    return any(l.strip() and not HEADING_RE.match(l) for l in lines)


def sections(markdown, split_level):
    """Yield (heading_path, body) pairs. Headings inside code fences are ignored.
    A heading with no text of its own (e.g. an H1 straight before an H2) is not
    emitted; it stays in the heading_path of the sections under it."""
    path, body, in_fence = [], [], False
    for line in markdown.splitlines():
        if FENCE_RE.match(line):
            in_fence = not in_fence
        m = None if in_fence else HEADING_RE.match(line)
        if m and len(m.group(1)) <= split_level:
            if _has_content(body):
                yield list(path), "\n".join(body).strip()
            level = len(m.group(1))
            path = [p for p in path if p[0] < level] + [(level, m.group(2).strip())]
            body = [line]
        else:
            body.append(line)
    if _has_content(body):
        yield list(path), "\n".join(body).strip()


def pack(pieces, max_chars, sep):
    out, cur = [], ""
    for piece in pieces:
        candidate = f"{cur}{sep}{piece}" if cur else piece
        if len(candidate) <= max_chars:
            cur = candidate
        else:
            if cur:
                out.append(cur)
            cur = piece
    if cur:
        out.append(cur)
    return out


def split_body(body, max_chars):
    if len(body) <= max_chars:
        return [body]
    pieces, paras = [], []
    for para in re.split(r"\n\s*\n", body):
        # keep a heading line glued to the paragraph after it
        if paras and HEADING_RE.match(paras[-1]) and "\n" not in paras[-1]:
            paras[-1] = f"{paras[-1]}\n\n{para}"
        else:
            paras.append(para)
    for para in paras:
        if len(para) <= max_chars:
            pieces.append(para)
            continue
        for sent in pack(SENTENCE_RE.split(para), max_chars, " "):
            # a single sentence longer than max_chars: cut on whitespace
            while len(sent) > max_chars:
                cut = sent.rfind(" ", 0, max_chars)
                cut = cut if cut > 0 else max_chars
                pieces.append(sent[:cut])
                sent = sent[cut:].lstrip()
            if sent:
                pieces.append(sent)
    return pack(pieces, max_chars, "\n\n")


def with_overlap(chunks, overlap):
    if overlap <= 0:
        return chunks
    out = [chunks[0]] if chunks else []
    for prev, cur in zip(chunks, chunks[1:]):
        tail = prev[-overlap:]
        space = tail.find(" ")
        tail = tail[space + 1:] if 0 <= space < len(tail) - 1 else tail
        out.append(f"{tail} {cur}")
    return out


def chunk(markdown, url, title=None, max_chars=1200, overlap=100, split_level=3,
          retrieved_at=None, seen=None):
    retrieved_at = retrieved_at or dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()
    seen = seen if seen is not None else set()
    records, index = [], 0
    for path, body in sections(markdown, split_level):
        heading_path = [h for _, h in path]
        if title is None and path and path[0][0] == 1:
            title = path[0][1]
        for text in with_overlap(split_body(body, max_chars), overlap):
            digest = hashlib.sha256(normalize(text).encode()).hexdigest()
            if digest in seen:
                continue
            seen.add(digest)
            records.append({
                "id": f"{hashlib.sha1(url.encode()).hexdigest()[:12]}-{index:04d}",
                "source_url": url,
                "title": title,
                "heading_path": heading_path,
                "chunk_index": index,
                "text": text,
                "char_count": len(text),
                "content_sha256": digest,
                "retrieved_at": retrieved_at,
            })
            index += 1
    return records


def main(argv=None):
    ap = argparse.ArgumentParser(description="Chunk Markdown for RAG with citation metadata.")
    ap.add_argument("path", help="Markdown file, or - for stdin")
    ap.add_argument("--url", required=True, help="canonical source URL to cite")
    ap.add_argument("--title", help="document title (default: first H1)")
    ap.add_argument("--max-chars", type=int, default=1200)
    ap.add_argument("--overlap", type=int, default=100, help="characters repeated from the previous chunk")
    ap.add_argument("--split-level", type=int, default=3, help="split at headings up to this level")
    ap.add_argument("--wsa-json", action="store_true",
                    help="input is a text_format=json response: {title, description, content}")
    ap.add_argument("--retrieved-at", help="ISO timestamp (default: now, UTC)")
    ap.add_argument("--seen", help="file of content hashes for cross-page dedupe (read and appended)")
    args = ap.parse_args(argv)

    raw = sys.stdin.read() if args.path == "-" else open(args.path, encoding="utf-8").read()
    title = args.title
    if args.wsa_json:
        doc = json.loads(raw)
        raw, title = doc.get("content") or "", title or doc.get("title")

    seen = set()
    if args.seen:
        try:
            with open(args.seen) as f:
                seen = {line.strip() for line in f if line.strip()}
        except FileNotFoundError:
            pass
    before = set(seen)
    records = chunk(raw, args.url, title, args.max_chars, args.overlap, args.split_level,
                    args.retrieved_at, seen)
    for r in records:
        sys.stdout.write(json.dumps(r, ensure_ascii=False) + "\n")
    if args.seen:
        with open(args.seen, "a") as f:
            for h in seen - before:
                f.write(h + "\n")
    print(f"{len(records)} chunks from {args.url}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
