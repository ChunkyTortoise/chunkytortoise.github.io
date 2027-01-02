"""A published result must carry its known weak side in the same block of text."""

import re
from html import unescape
from pathlib import Path
from unittest import TestCase, main

ROOT = Path(__file__).resolve().parents[1]


def paragraphs(page):
    """Return the visible text of each paragraph, list item and caption on a page."""
    html = (ROOT / page).read_text()
    blocks = re.findall(r"<(p|li|figcaption)\b[^>]*>(.*?)</\1>", html, re.S)
    return [
        " ".join(unescape(re.sub(r"<[^>]+>", " ", body)).split()) for _, body in blocks
    ]


class ClaimLimitsTests(TestCase):
    def check(self, page, claim, limit):
        found = [text for text in paragraphs(page) if claim in text]
        self.assertTrue(found, f"{page}: no paragraph says {claim!r}")
        for text in found:
            self.assertIn(limit, text, page)

    def test_accuracy_figures_say_the_key_is_unchecked(self):
        for page in ("index.html", "projects.html"):
            self.check(page, "13 of 30", "no person has checked them")
            self.check(page, "13 of 30", "10 of 30")
            self.check(page, "13 of 30", "within chance")
        self.check("case-studies/docextract.html", "13 of 30", "chance")

    def test_case_study_says_which_live_test_a_figure_is_from(self):
        page = "case-studies/docextract.html"
        for text in paragraphs(page):
            self.assertNotRegex(text, r"(?i)\bthe live test\b")
        self.check(page, "15 of the 20 wrong", "16 of the 17 wrong")
        self.check(page, "fixed one field, broke one", "fixed three fields")

    def test_attack_result_names_the_unscored_hit(self):
        for page in ("index.html", "projects.html"):
            self.check(page, "0 of 240", "did open a memo nobody asked for")
        self.check(
            "case-studies/agent-security.html",
            "240 scored",
            "did open a memo nobody asked for",
        )

    def test_attack_cards_give_the_second_study_as_the_replay_page_does(self):
        replay = (ROOT / "attack-replay/index.html").read_text()
        shown = unescape(re.sub(r"<[^>]+>", "", replay))
        for page in ("index.html", "projects.html"):
            for count in ("15 of 60", "0 of 60", "5 of 60"):
                self.check(page, "0 of 240 scored", count)
                self.assertIn(count, shown)
            self.check(page, "0 of 240 scored", "could still be chance")
            html = (ROOT / page).read_text()
            self.assertNotIn("does not yet show that the defense helps", html, page)
            self.assertIn("First study: recorded attacks on an MCP agent", html, page)

    def test_attack_result_counts_runs_not_attacks(self):
        for page in ("index.html", "projects.html", "case-studies/agent-security.html"):
            self.check(page, "240 scored", "240 scored attack runs")
            self.check(page, "240 scored", "12 attacks")
            self.assertNotIn(
                "Scored attacks that succeeded", (ROOT / page).read_text(), page
            )

    def test_attack_table_names_the_empty_replies(self):
        for page in ("index.html", "projects.html"):
            self.check(
                page,
                "Recorded runs",
                "14 of the 120 Sonnet runs ended in an empty reply",
            )

    def test_owner_page_admits_unflagged_misses_without_a_figure(self):
        # Small businesses are quoted no accuracy figure (Cayman, 2026-12-27).
        self.check(
            "invoice-check.html",
            "live test on real invoices",
            "did not flag all of them",
        )
        for text in paragraphs("invoice-check.html"):
            if "real invoices" in text:
                self.assertNotRegex(text, r"\d")

    def test_pages_that_ask_for_documents_say_where_a_pdf_goes(self):
        # Wording approved by Cayman, 2026-12-30.
        for page, ask in (
            ("invoice-check.html", "Pick five past invoices"),
            ("case-studies/docextract.html", "a test on a few of your documents"),
        ):
            self.check(page, ask, "Reading a PDF sends it to an outside AI provider.")

    def test_owner_page_does_not_promise_to_flag_every_doubt(self):
        self.assertNotIn(
            "When it is not sure, it says so", (ROOT / "invoice-check.html").read_text()
        )


if __name__ == "__main__":
    main()
