"""Checks that the lint's content guardrails catch what they should and pass what they should."""
import importlib.util
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("validate_skills", ROOT / "scripts" / "validate_skills.py")
try:
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
except SystemExit:  # PyYAML missing
    mod = None


def hits(line):
    return [why for rx, why in mod.GUARDRAILS if rx.search(line)]


@unittest.skipIf(mod is None, "pyyaml not installed")
class Guardrails(unittest.TestCase):
    def test_flags(self):
        for line in ["Costs $49 per month", "each call uses 10 credits", "5 API credits per page",
                     "bypass the block", "undetectable scraping", "use proxy=stealth",
                     "works on Cloudflare sites", "scrape SERP results", "Google search results",
                     "scrape LinkedIn profiles", "amazon.com product pages"]:
            self.assertTrue(hits(line), line)

    def test_allows(self):
        for line in ["Read `twitter:title` meta tags", "Failed requests aren't billed",
                     "check remaining credits", "a residential proxy", "books.toscrape.com"]:
            self.assertEqual(hits(line), [], line)

    def test_repo_is_clean(self):
        errors = []
        mod.check_guardrails(errors)
        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()
