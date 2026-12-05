"""Task 5.31: the Awards week picker's active item is the page's own week, in a real browser.

Opt-in like the other browser suites: RUN_SCOREBOARD_BROWSER_TESTS=1. Uses report_png.picker_problem,
the same check the weekly job runs before it writes reports/latest.png."""
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUN = os.environ.get("RUN_SCOREBOARD_BROWSER_TESTS") == "1"
sys.path.insert(0, os.path.join(ROOT, "scripts"))


def latest_week():
    weeks = [int(m.group(1)) for f in os.listdir(os.path.join(ROOT, "reports", "data"))
             if (m := re.fullmatch(r"week-(\d+)\.json", f))]
    return max(weeks)


@unittest.skipUnless(RUN, "browser test (set RUN_SCOREBOARD_BROWSER_TESTS=1)")
class WeekPicker(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from playwright.sync_api import sync_playwright
        import report_png
        cls.check = staticmethod(report_png.picker_problem)
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def open(self, name, menu_fix=None):
        pg = self.browser.new_page()
        if menu_fix:  # serve a modified menu.js (e.g. last week's) to prove the check catches it
            path = os.path.join(ROOT, "reports", "assets", "menu.js")
            body = menu_fix(open(path, encoding="utf-8").read())
            pg.route("**/assets/menu.js", lambda r: r.fulfill(body=body, content_type="application/javascript"))
        pg.goto("file://" + os.path.join(ROOT, "reports", name), wait_until="networkidle")
        self.addCleanup(pg.close)
        return pg

    def test_index_highlights_the_latest_week(self):
        pg = self.open("index.html")
        self.assertIsNone(self.check(pg))
        self.assertIn(f"Week {latest_week()} Awards", pg.title())

    def test_each_current_season_week_page_highlights_itself(self):
        for w in (1, latest_week() - 1, latest_week()):
            with self.subTest(week=w):
                self.assertIsNone(self.check(self.open(f"week-{w:02d}.html")))

    def test_postseason_label_carries_the_round(self):
        pg = self.open(f"week-{latest_week():02d}.html")
        active = pg.eval_on_selector_all('nav[data-row^="awards-weeks"] [aria-current="page"]',
                                         "els => els.map(e => e.textContent.trim())")
        import site_common
        os.chdir(ROOT)
        self.assertEqual(active, [site_common.awards_week_label(2026, latest_week())])

    def test_stale_menu_is_caught(self):
        w = latest_week()
        # last week's menu.js: the home page still points at the previous week's awards page
        stale = lambda js: js.replace(f'"awards":"week-{w:02d}.html"', f'"awards":"week-{w - 1:02d}.html"')  # noqa: E731
        problem = self.check(self.open("index.html", stale))
        self.assertIsNotNone(problem)
        self.assertIn(f"Week {w} page", problem)


if __name__ == "__main__":
    unittest.main()
