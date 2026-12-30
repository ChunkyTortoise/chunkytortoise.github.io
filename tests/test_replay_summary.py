"""The case study's sentence about the replay page must agree with that page."""

import html
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def visible(markup: str) -> str:
    markup = re.sub(r"<(script|style).*?</\1>", " ", markup, flags=re.S)
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", markup)))


class ReplaySummary(unittest.TestCase):
    def test_case_study_gives_both_studies_as_the_replay_page_does(self):
        study = (ROOT / "case-studies/agent-security.html").read_text(encoding="utf-8")
        mentions = [p for p in re.findall(r"<p\b.*?</p>", study, re.S) if "../attack-replay/" in p]
        self.assertEqual(len(mentions), 1)
        said = visible(mentions[0])
        page = visible((ROOT / "attack-replay/index.html").read_text(encoding="utf-8"))
        self.assertIn("first study", said)
        self.assertIn("second study", said)
        counts = re.findall(r"\d+ of (?:its )?\d+", said)
        self.assertGreaterEqual(len(counts), 3)
        for count in counts:
            self.assertIn(count, page)


if __name__ == "__main__":
    unittest.main()
