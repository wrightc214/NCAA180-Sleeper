"""Conference Cup and prestige browser acceptance and PR screenshots."""
import json
import os
from pathlib import Path

import test_conference_pages_browser as helpers
import unittest


@unittest.skipUnless(os.environ.get("RUN_SCOREBOARD_BROWSER_TESTS") == "1", "opt-in Playwright")
class ConferenceCupBrowser(unittest.TestCase):
    setUpClass = classmethod(helpers.ConferencePageBrowser.setUpClass.__func__)
    tearDownClass = classmethod(helpers.ConferencePageBrowser.tearDownClass.__func__)
    open = helpers.ConferencePageBrowser.open

    def photograph(self, page, name):
        destination = os.environ.get("CONFERENCE_CUP_SCREENSHOTS")
        if destination:
            target = Path(destination)
            target.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=target / f"{name}.png", full_page=True)

    def test_cup_navigation_breakdown_and_mobile(self):
        page = self.open("reports/conference-cup.html", width=390, dev=True)
        self.assertTrue(page.locator("#cup-current tbody tr").count())
        self.assertTrue(page.locator('nav[data-row="conference"] a[href$="conference-prestige.html"]').is_visible())
        self.assertIn("All-play points", page.inner_text("#cup-detail"))
        current = page.input_value("#cup-season")
        page.select_option("#cup-season", "2019")
        self.assertIn("11 of 11 all-play weeks scored.", page.inner_text("#cup-status"))
        self.assertEqual(page.locator("#cup-current tbody tr").count(), 11)
        page.get_by_role("button", name="Show 2020 Cup standings").click()
        self.assertEqual(page.input_value("#cup-season"), "2020")
        page.select_option("#cup-season", current)
        page.emulate_media(color_scheme="dark")
        for width in (320, 390):
            page.set_viewport_size({"width": width, "height": 900})
            self.assertEqual(page.evaluate("document.documentElement.scrollWidth"), width)
        self.photograph(page, "conference-cup-mobile")

    def test_cup_winners_show_engraved_trophy(self):
        """Every completed Cup winner gets the Conference Cup trophy, engraved with the conference and year."""
        annual = json.load(open(helpers.ROOT / "reports/data/conference-cup.json"))["annual"]
        expected = [(y, r["conference"]) for y in sorted(annual, reverse=True) if not annual[y]["provisional"]
                    for r in annual[y]["rows"] if r["rank"] == 1]
        page = self.open("reports/conference-cup.html", width=1100)
        page.wait_for_function(f"document.querySelectorAll('#cup-history .cup-trophy figure').length === {len(expected)}")
        figures = page.locator("#cup-history .cup-trophy figure")
        for i, (year, conference) in enumerate(expected):
            fig = figures.nth(i)
            self.assertIn("Conference Cup", fig.get_attribute("data-art"))
            self.assertEqual(fig.locator(".tp-1").inner_text(), conference)
            self.assertIn(year, fig.locator(".tp-2").inner_text())
            self.assertGreater(fig.bounding_box()["width"], 40)

    def test_standard_image_button_on_each_block(self):
        for view, count in (("cup", 4), ("prestige", 3)):
            with self.subTest(view=view):
                page = self.open(f"reports/conference-{view}.html", width=320, dev=True)
                buttons = page.get_by_role("button", name="Save image:", exact=False)
                self.assertEqual(buttons.count(), count)
                page.evaluate("() => { window.exports = []; NCAASnap.save = opts => { window.exports.push(opts); }; }")
                for button in buttons.all():
                    button.click()
                exports = page.evaluate("window.exports")
                self.assertEqual(len({item["title"] for item in exports}), count)
                self.assertTrue(all("snap-btn" not in item["html"] for item in exports))
                if view == "cup":
                    page.select_option("#cup-season", "2019")
                    buttons.first.click()
                    self.assertIn('<option value="2019" selected="">2019</option>',
                                  page.evaluate("window.exports.at(-1).html"))

    def test_delayed_all_play_status(self):
        path = "/reports/data/conference-cup.json"
        payload = json.loads((helpers.ROOT / path.lstrip("/")).read_text(encoding="utf-8"))
        payload["rules"]["all_play"]["first_season"] = 2022
        payload["rules"]["postseason_only_through"] = 2020
        helpers.Quiet.overrides[path] = payload
        self.addCleanup(helpers.Quiet.overrides.pop, path)

        page = self.open("reports/conference-cup.html?season=2021", dev=True)
        self.assertEqual(page.inner_text("#cup-status"), "All-play scoring is disabled for this season.")
        page.select_option("#cup-season", "2020")
        self.assertEqual(page.inner_text("#cup-status"), "Postseason results only.")

    def test_prestige_history_and_grades(self):
        page = self.open("reports/conference-prestige.html", dev=True)
        self.assertTrue(page.locator("#prestige-current tbody tr .cup-grade").count())
        self.assertEqual(page.locator("th").filter(has_text="Normalized score").count(), 0)
        page.select_option("#prestige-choice", "Southland")
        self.assertEqual(page.locator("#prestige-history tbody .cup-grade").count(), 1)
        self.assertIn("2020", page.locator("#prestige-history tbody tr").filter(has_text="2020").inner_text())
        page.select_option("#prestige-choice", "Pac-12")
        for width in (320, 1280):
            page.set_viewport_size({"width": width, "height": 900})
            self.assertEqual(page.evaluate("document.documentElement.scrollWidth"), width)
        self.photograph(page, "conference-prestige-desktop")
