"""On a phone, a menu link that stays on the page must not leave the menu over its target."""

import re
from pathlib import Path
from unittest import TestCase, main

ROOT = Path(__file__).resolve().parents[1]
CLOSES_ON_LINK = re.compile(
    r"getElementById\('mobile-menu'\)\.addEventListener\('click'.*?"
    r"classList\.add\('hidden'\).*?setAttribute\('aria-expanded', 'false'\)",
    re.S,
)


class MobileMenuTests(TestCase):
    def test_menu_closes_when_an_in_page_link_is_tapped(self):
        pages = []
        for path in [*ROOT.glob("*.html"), *ROOT.glob("case-studies/*.html")]:
            html = path.read_text()
            menu = re.search(r'<div id="mobile-menu".*?</div>', html, re.S)
            if menu and 'href="#' in menu.group():
                pages.append(path.name)
                with self.subTest(page=path.name):
                    self.assertRegex(html, CLOSES_ON_LINK)
        self.assertGreaterEqual(len(pages), 7)


if __name__ == "__main__":
    main()
