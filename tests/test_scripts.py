"""Offline tests for the helper scripts shipped inside the skills.

Run: python3 -m unittest discover -s tests -v
Live checks against public practice sites: LIVE=1 python3 -m unittest discover -s tests -v
"""
import contextlib
import http.server
import importlib.util
import io
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
FIX = ROOT / "tests" / "fixtures"
SKILLS = ROOT / "skills"


def load(skill, script):
    path = SKILLS / skill / "scripts" / f"{script}.py"
    spec = importlib.util.spec_from_file_location(script, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run(skill, script, *args, stdin=None):
    path = SKILLS / skill / "scripts" / f"{script}.py"
    return subprocess.run([sys.executable, str(path), *map(str, args)], input=stdin,
                          capture_output=True, text=True, timeout=120)


class EmbeddedData(unittest.TestCase):
    mod = load("json-ld-first", "embedded_data")

    def test_product_jsonld_graph_and_meta(self):
        r = self.mod.extract((FIX / "product_jsonld.html").read_text())
        products = [e for e in r["jsonld"] if e["@type"] == "Product"]
        self.assertEqual(products[0]["offers"]["price"], "24.90")
        self.assertEqual(r["meta"]["og:title"], "Trail Mug 350 ml")
        self.assertEqual(r["canonical"], "https://shop.example.com/p/trail-mug")
        # the second block has a trailing comma: reported, not crashed on
        self.assertEqual(len(r["jsonld_errors"]), 1)
        nxt = [e for e in r["embedded_json"] if e["id"] == "__NEXT_DATA__"][0]
        self.assertEqual(nxt["value"]["props"]["pageProps"]["product"]["stock"], 17)

    def test_type_filter(self):
        r = self.mod.extract((FIX / "product_jsonld.html").read_text(), {"Offer"})
        self.assertEqual([e["@type"] for e in r["jsonld"]], ["Offer"])

    def test_inline_js_array(self):
        r = self.mod.extract((FIX / "quotes_js.html").read_text())
        data = [e for e in r["embedded_json"] if e["id"] == "data"][0]["value"]
        self.assertEqual(len(data), 10)
        self.assertEqual(data[0]["author"]["name"], "Albert Einstein")

    def test_cli_exit_code_when_nothing_found(self):
        p = run("json-ld-first", "embedded_data", "-", stdin="<html><body><p>hi</p></body></html>")
        self.assertEqual(p.returncode, 2)


class ChunkMarkdown(unittest.TestCase):
    mod = load("page-to-markdown-for-rag", "chunk_markdown")

    def test_chunks_have_citations_and_dedupe(self):
        md = (FIX / "docs_page.md").read_text()
        recs = self.mod.chunk(md, "https://example.com/docs/widgets", max_chars=200, overlap=0,
                              retrieved_at="2026-12-17T00:00:00+00:00")
        self.assertTrue(all(r["source_url"] == "https://example.com/docs/widgets" for r in recs))
        self.assertEqual(recs[0]["title"], "Widget Guide")
        # duplicate "Install" section is emitted once
        installs = [r for r in recs if r["text"].startswith("## Install")]
        self.assertEqual(len(installs), 1)
        # the comment inside the code fence is not treated as a heading
        self.assertFalse(any("this line is a comment" in h for r in recs for h in r["heading_path"]))
        self.assertTrue(all(r["char_count"] <= 200 for r in recs))
        self.assertEqual(len({r["id"] for r in recs}), len(recs))
        paths = [r["heading_path"] for r in recs]
        self.assertIn(["Widget Guide", "Configure", "Colors"], paths)

    def test_no_heading_only_chunks(self):
        recs = self.mod.chunk("# Title\n\n## Section\n\nBody text here.\n", "https://example.com/")
        self.assertEqual(len(recs), 1)
        self.assertIn("Body text here.", recs[0]["text"])

    def test_cross_page_seen_file(self):
        with tempfile.TemporaryDirectory() as d:
            src = pathlib.Path(d, "a.md")
            src.write_text("# A\n\nShared footer text that repeats on every page.\n")
            seen = pathlib.Path(d, "seen.txt")
            p1 = run("page-to-markdown-for-rag", "chunk_markdown", src, "--url", "https://example.com/a",
                     "--seen", seen)
            p2 = run("page-to-markdown-for-rag", "chunk_markdown", src, "--url", "https://example.com/b",
                     "--seen", seen)
            self.assertEqual(len(p1.stdout.splitlines()), 1)
            self.assertEqual(len(p2.stdout.splitlines()), 0)

    def test_wsa_json_input(self):
        doc = json.dumps({"title": "Doc", "description": "d", "content": "Para one.\n\nPara two."})
        p = run("page-to-markdown-for-rag", "chunk_markdown", "-", "--url", "https://example.com/",
                "--wsa-json", stdin=doc)
        rec = json.loads(p.stdout.splitlines()[0])
        self.assertEqual(rec["title"], "Doc")


class ValidateFields(unittest.TestCase):
    mod = load("extract-structured-fields", "validate_fields")

    def test_records(self):
        schema = json.loads((FIX / "fields_schema.json").read_text())
        recs = self.mod.read_records((FIX / "fields_records.jsonl").read_text())
        good, errs = self.mod.validate(recs[0], schema)
        self.assertEqual(errs, [])
        self.assertEqual(good["price"], 51.77)
        self.assertEqual(good["currency"], "GBP")
        self.assertIs(good["in_stock"], True)
        self.assertEqual(good["stock_count"], 22)
        self.assertEqual(good["published"], "2021-03-03")
        self.assertEqual(good["tags"], ["poetry", "classics"])

        bad, errs = self.mod.validate(recs[1], schema)
        fields = {e["field"] for e in errs}
        self.assertTrue({"price", "currency", "in_stock", "stock_count", "url", "published", None} <= fields)

        euro, errs = self.mod.validate(recs[2], schema)
        self.assertEqual(errs, [])
        self.assertEqual(euro["price"], 1299.5)

    def test_number_formats(self):
        pn = self.mod.parse_number
        self.assertEqual(float(pn("1,299.00")), 1299.0)
        self.assertEqual(float(pn("1.299,00")), 1299.0)
        self.assertEqual(float(pn("12,5")), 12.5)
        self.assertEqual(float(pn("1 234")), 1234.0)

    def test_cli_exit_code(self):
        p = run("extract-structured-fields", "validate_fields", FIX / "fields_schema.json",
                FIX / "fields_records.jsonl", "--report")
        self.assertEqual(p.returncode, 1)
        self.assertIn("2/3 records valid", p.stderr)


class RobotsCheck(unittest.TestCase):
    def test_local_robots_file(self):
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as f:
            f.write("User-agent: *\nDisallow: /private/\nCrawl-delay: 5\nSitemap: https://example.com/s.xml\n")
        try:
            p = run("responsible-scraping-check", "robots_check", "--robots-file", f.name,
                    "https://example.com/private/a", "https://example.com/public")
        finally:
            os.unlink(f.name)
        rows = [json.loads(l) for l in p.stdout.splitlines()]
        self.assertEqual([r["allowed"] for r in rows], [False, True])
        self.assertEqual(rows[0]["crawl_delay"], 5)
        self.assertEqual(p.returncode, 1)


class Triage(unittest.TestCase):
    mod = load("debug-failed-scrape", "triage")

    def test_in_script_json(self):
        r = self.mod.diagnose((FIX / "quotes_js.html").read_text(), 200, expect="Albert Einstein",
                              selector_hint='class="quote"')
        self.assertEqual(r["verdict"], "in_script_json")

    def test_app_shell(self):
        r = self.mod.diagnose((FIX / "app_shell.html").read_text(), 200, expect="Monthly revenue")
        self.assertEqual(r["verdict"], "js_rendered")

    def test_block_page(self):
        self.assertEqual(self.mod.diagnose((FIX / "block_page.html").read_text(), 403)["verdict"], "blocked")
        self.assertEqual(self.mod.diagnose((FIX / "block_page.html").read_text(), 200)["verdict"], "blocked")

    def test_block_status_without_block_words(self):
        self.assertEqual(self.mod.diagnose("<h1>I'm a teapot</h1>", 418)["verdict"], "blocked")

    def test_ok_and_selector_mismatch(self):
        html = (FIX / "book_page.html").read_text()
        self.assertEqual(self.mod.diagnose(html, 200, expect="A Light in the Attic")["verdict"], "ok")
        r = self.mod.diagnose(html, 200, expect="A Light in the Attic", selector_hint="product-title")
        self.assertEqual(r["verdict"], "selector_mismatch")

    def test_not_found(self):
        self.assertEqual(self.mod.diagnose("<h1>404 Not Found</h1>", 404)["verdict"], "not_found")


class PageWatch(unittest.TestCase):
    def test_baseline_noise_and_change(self):
        with tempfile.TemporaryDirectory() as d:
            state = pathlib.Path(d, "state")
            page = pathlib.Path(d, "page.html")
            base = "<html><body><p>Updated {date}</p><ul><li>Starter: 10 seats</li><li>Team: {team} seats</li></ul></body></html>"
            args = ["--name", "plans", "--state", state, "--ignore", r"\d{4}-\d{2}-\d{2}"]

            page.write_text(base.format(date="2026-12-01", team=50))
            first = run("monitor-page-changes", "page_watch", page, *args)
            self.assertEqual(first.returncode, 0)
            self.assertTrue(json.loads(first.stdout)["first_run"])

            page.write_text(base.format(date="2026-12-17", team=50))  # only the ignored date moved
            self.assertEqual(run("monitor-page-changes", "page_watch", page, *args).returncode, 0)

            page.write_text(base.format(date="2026-12-17", team=40))
            changed = run("monitor-page-changes", "page_watch", page, *args)
            self.assertEqual(changed.returncode, 10)
            out = json.loads(changed.stdout)
            self.assertEqual(out["added"], ["Team: 40 seats"])
            self.assertEqual(out["removed"], ["Team: 50 seats"])
            self.assertTrue(pathlib.Path(state, "plans.prev.txt").exists())

    def test_markers(self):
        mod = load("monitor-page-changes", "page_watch")
        lines = mod.normalize("intro\n## Plans\nA\nB\n## FAQ\nq", start="## Plans", end="## FAQ")
        self.assertEqual(lines, ["## Plans", "A", "B"])


class PricingMatrix(unittest.TestCase):
    mod = load("competitor-pricing-pages", "pricing_matrix")

    def test_normalization(self):
        recs = [json.loads(l) for l in (FIX / "pricing.jsonl").read_text().splitlines()]
        rows = {(r["vendor"], r["plan"]): r for r in self.mod.build(recs)}
        self.assertEqual(rows[("Vendor A", "Free")]["per_month"], "0")
        self.assertEqual(rows[("Vendor A", "Pro")]["per_month"], "20")
        self.assertIn("billed yearly", rows[("Vendor A", "Pro")]["notes"])
        self.assertEqual(rows[("Vendor A", "Enterprise")]["per_month"], "custom / contact sales")
        self.assertEqual(rows[("Vendor B", "Basic")]["per_month"], "1299 (one-time)")
        self.assertIn("one-time", rows[("Vendor B", "Basic")]["notes"])
        self.assertIn("vendor-b.example/plans (2026-12-17)", rows[("Vendor B", "Team")]["source"])


class UrlsToDataset(unittest.TestCase):
    mod = load("urls-to-dataset", "urls_to_dataset")

    def test_extract_modes(self):
        html = (FIX / "product_jsonld.html").read_text()
        self.assertEqual(self.mod.extract(html, "meta")["og:title"], "Trail Mug 350 ml")
        ents = self.mod.extract(html, "jsonld", {"Product"})
        self.assertEqual(ents[0]["sku"], "TM-350")

    def test_resume_reads_checkpoint(self):
        with tempfile.TemporaryDirectory() as d:
            out = pathlib.Path(d, "out.jsonl")
            out.write_text(
                json.dumps({"url": "https://a.example/1", "ok": True}) + "\n"
                + json.dumps({"url": "https://a.example/2", "ok": False, "final": True}) + "\n"
                + json.dumps({"url": "https://a.example/3", "ok": False, "final": False}) + "\n"
                + '{"url": "https://a.example/4", "ok": tr'  # torn last line from a crash
            )
            self.assertEqual(self.mod.done_urls(str(out), False), {"https://a.example/1", "https://a.example/2"})
            self.assertEqual(self.mod.done_urls(str(out), True), {"https://a.example/1"})

    def fetch_one(self, responses, *flags):
        """Run the script on one URL against a local server that sends the (status, body) responses in order,
        repeating the last one. Returns (requests made, record)."""
        requests = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                status, body = responses[min(len(requests), len(responses) - 1)]
                body = body if isinstance(body, bytes) else json.dumps(body).encode()
                requests.append(self.path)
                self.send_response(status)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        self.addCleanup(server.shutdown)
        base = f"http://127.0.0.1:{server.server_port}"
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.dict(os.environ, {"WEBSCRAPING_AI_API_KEY": "test", "no_proxy": "127.0.0.1"}), \
                mock.patch.object(self.mod, "WSA_BASE", base), mock.patch.object(self.mod.time, "sleep"), \
                contextlib.redirect_stderr(io.StringIO()):
            urls, out = pathlib.Path(d, "urls.txt"), pathlib.Path(d, "out.jsonl")
            urls.write_text(f"{base}/page\n")
            code = self.mod.main([str(urls), "-o", str(out), "--no-robots", *flags])
            rec = json.loads(out.read_text())
            self.assertEqual(code, 0 if rec["ok"] else 1)
            return len(requests), rec

    def test_wsa_long_block_error_keeps_next_step_and_is_not_retried(self):
        next_step = {"params": {"proxy": "residential"}, "message": "Retry with proxy=residential"}
        error = {"message": "The target website returned HTTP 403", "status_code": 403, "body": "x" * 600,
                 "error_code": "target_blocked", "next_step": next_step}
        count, rec = self.fetch_one([(500, error)], "--fetcher", "wsa")
        self.assertEqual((count, rec["attempts"], rec["final"]), (1, 1, True))
        self.assertEqual(rec["detail"]["error_code"], "target_blocked")
        self.assertEqual(rec["detail"]["next_step"], next_step)
        self.assertEqual(rec["error"], error["message"])
        self.assertNotIn("body", rec["detail"])

    def test_wsa_page_has_no_text_is_retried_only_with_js(self):
        error = {"message": "The page had no text when it was captured", "error_code": "target_error",
                 "status_code": 200, "status_message": "Page has no text"}
        flags = ["--fetcher", "wsa", "--wsa-endpoint", "text"]
        count, rec = self.fetch_one([(500, error)], *flags, "--js")
        self.assertEqual((count, rec["final"]), (3, False))
        count, rec = self.fetch_one([(500, error)], *flags)
        self.assertEqual((count, rec["final"]), (1, True))

    def test_success_after_retry_drops_the_failed_attempt_fields(self):
        error = {"message": "no text", "error_code": "target_error", "status_message": "Page has no text"}
        count, rec = self.fetch_one([(500, error), (200, {"text": "hello"})],
                                    "--fetcher", "wsa", "--wsa-endpoint", "text", "--js")
        self.assertEqual((count, rec["ok"], rec["data"]), (2, True, {"text": "hello"}))
        self.assertNotIn("detail", rec)
        self.assertNotIn("final", rec)

    def test_direct_error_body_is_truncated_in_the_record(self):
        _, rec = self.fetch_one([(404, b"x" * 600)])
        self.assertEqual(rec["detail"], {"body": "x" * 500})

    def test_csv_export(self):
        csvmod = load("urls-to-dataset", "jsonl_to_csv")
        with tempfile.TemporaryDirectory() as d:
            src = pathlib.Path(d, "in.jsonl")
            src.write_text("\n".join(json.dumps(r) for r in [
                {"url": "u1", "ok": False, "data": None},
                {"url": "u1", "ok": True, "data": {"name": "x", "offers": {"price": "1"}}},
                {"url": "u2", "ok": True, "data": [{"name": "a"}, {"name": "b"}]},
            ]))
            rows = list(csvmod.rows(str(src)))
            self.assertEqual([r["name"] for r in rows], ["x", "a", "b"])
            self.assertEqual(rows[0]["offers.price"], "1")
            self.assertEqual(csvmod.safe_cell("=HYPERLINK(1)"), "'=HYPERLINK(1)")
            self.assertEqual(csvmod.safe_cell(-5), -5)


@unittest.skipUnless(importlib.util.find_spec("bs4"), "beautifulsoup4 not installed")
class CheckSelectors(unittest.TestCase):
    def test_book_page(self):
        mod = load("selector-builder", "check_selectors")
        html = (FIX / "book_page.html").read_text()
        rows, verdicts, warnings = mod.check({
            "title": "div.product_main h1",
            "rating": {"css": "p.star-rating", "attr": "class"},
            "upc": {"css": "table tr:nth-child(1) td"},
            "missing": {"css": "span.does-not-exist"},
            "styled": {"css": "div.css-1a2b3c4"},
        }, [("book", html)])
        by = {r["field"]: r for r in rows}
        self.assertEqual(by["title"]["sample"], "A Light in the Attic")
        self.assertEqual(by["rating"]["sample"], "star-rating Three")
        self.assertFalse(verdicts["missing"])
        self.assertIn("upc", warnings)
        self.assertIn("styled", warnings)


@unittest.skipUnless(os.environ.get("LIVE") == "1", "set LIVE=1 for network tests")
class Live(unittest.TestCase):
    """Hits public practice sites built for scraping exercises."""

    def test_triage_js_page(self):
        p = run("debug-failed-scrape", "triage", "https://quotes.toscrape.com/js/", "--expect", "Albert Einstein")
        self.assertEqual(json.loads(p.stdout)["verdict"], "in_script_json")

    def test_robots_missing_means_allowed(self):
        p = run("responsible-scraping-check", "robots_check", "https://books.toscrape.com/")
        self.assertEqual(json.loads(p.stdout)["robots"], "missing")
        self.assertEqual(p.returncode, 0)

    def test_dataset_run_and_resume(self):
        with tempfile.TemporaryDirectory() as d:
            urls = pathlib.Path(d, "urls.txt")
            urls.write_text("https://books.toscrape.com/catalogue/a-light-in-the-attic_1000/index.html\n"
                            "https://books.toscrape.com/catalogue/missing-page/index.html\n")
            out = pathlib.Path(d, "out.jsonl")
            p = run("urls-to-dataset", "urls_to_dataset", urls, "-o", out, "--delay", "0.5")
            self.assertEqual(p.returncode, 1)  # one 404
            recs = [json.loads(l) for l in out.read_text().splitlines()]
            self.assertEqual([r["ok"] for r in recs], [True, False])
            self.assertEqual(recs[1]["status"], 404)
            again = run("urls-to-dataset", "urls_to_dataset", urls, "-o", out)
            self.assertIn("2 already done, 0 to fetch", again.stderr)

    def test_embedded_data_url(self):
        p = run("json-ld-first", "embedded_data", "--url", "https://quotes.toscrape.com/js/", "--no-values")
        self.assertIn('"summary": "array of 10"', p.stdout)

    def test_page_watch_url(self):
        with tempfile.TemporaryDirectory() as d:
            a = run("monitor-page-changes", "page_watch", "--url", "https://quotes.toscrape.com/", "--state", d)
            b = run("monitor-page-changes", "page_watch", "--url", "https://quotes.toscrape.com/", "--state", d)
            self.assertEqual((a.returncode, b.returncode), (0, 0))


if __name__ == "__main__":
    unittest.main()
