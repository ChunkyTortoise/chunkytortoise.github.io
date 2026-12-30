"""A published result must carry its known weak side in the same block of text."""

import re
from html import unescape
from pathlib import Path
from unittest import TestCase, main

ROOT = Path(__file__).resolve().parents[1]


def paragraphs(page):
    """Return the visible text of each paragraph and list item on a page."""
    html = (ROOT / page).read_text()
    blocks = re.findall(r"<(p|li)\b[^>]*>(.*?)</\1>", html, re.S)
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
            self.check(page, "64 of 75", "no person has checked it")

    def test_attack_result_names_the_unscored_hit(self):
        for page in ("index.html", "projects.html"):
            self.check(
                page, "0 of 240 scored attacks", "did open a memo nobody asked for"
            )

    def test_owner_page_gives_the_measured_reading_result(self):
        self.check("invoice-check.html", "15 real invoices", "5 were not flagged")
        self.check("invoice-check.html", "15 real invoices", "no person has checked it")


if __name__ == "__main__":
    main()
