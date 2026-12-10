"""Conference page integration tests in Chromium. Opt in with RUN_SCOREBOARD_BROWSER_TESTS=1."""
import os
import json
import threading
import unittest
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class Quiet(SimpleHTTPRequestHandler):
    overrides = {}

    def do_GET(self):
        payload = self.overrides.get(self.path.split("?", 1)[0])
        if payload is not None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        try:
            super().do_GET()
        except (BrokenPipeError, ConnectionResetError):
            pass

    def log_message(self, *args):
        pass

    def handle_error(self, request, client_address):
        pass


@unittest.skipUnless(os.environ.get("RUN_SCOREBOARD_BROWSER_TESTS") == "1", "opt-in Playwright")
class ConferencePageBrowser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from playwright.sync_api import sync_playwright
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Quiet, directory=str(ROOT)))
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}/"
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch(executable_path=os.environ.get("CHROMIUM_EXECUTABLE") or None,
                                              args=["--no-sandbox", "--disable-dev-shm-usage"])

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        cls.server.shutdown()
        cls.server.server_close()

    def open(self, path, width=1280, dev=False):
        page = self.browser.new_page(viewport={"width": width, "height": 900})
        self.addCleanup(page.close)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        self.addCleanup(lambda: self.assertEqual(errors, []))
        page.add_init_script("localStorage.setItem('ncaa180.push', JSON.stringify({myTeam:'ncaa180|ACC:12'}));"
                             + ("localStorage.setItem('ncaa180.dev','1');" if dev else ""))
        page.route("https://fonts.googleapis.com/**", lambda route: route.abort())
        page.route("https://fonts.gstatic.com/**", lambda route: route.abort())
        page.goto(self.base + path)
        page.wait_for_selector("body[data-ready='1']", timeout=20000)
        return page

    def test_public_view_fixes_from_pr_221_review(self):
        """Banner logo on a white tile, standings fit at desktop width, My Team tag never squeezes the name."""
        page = self.open("reports/conference.html?conference=ncaa-acc&season=2026", width=1100)
        logo = page.locator("#cf-logo")
        self.assertTrue(logo.is_visible())
        self.assertGreater(logo.evaluate("el => el.naturalWidth"), 0)
        self.assertEqual(logo.evaluate("el => getComputedStyle(el).backgroundColor"), "rgb(255, 255, 255)")
        table = page.locator("#cf-standings .cf-table")
        self.assertLessEqual(table.evaluate("el => el.scrollWidth - el.clientWidth"), 0, "standings overflow at 1100 px")
        self.assertEqual(page.locator("#cf-standings th[data-sort='pa'] button").get_attribute("aria-label"), "Points against")
        mine = page.locator("#cf-games .cf-team-wrap")
        if mine.count():
            tag, pill = mine.first.locator(".cf-mine-tag"), mine.first.locator(".cf-team")
            self.assertGreater(tag.bounding_box()["y"], pill.bounding_box()["y"] + pill.bounding_box()["height"] - 1)
            name = pill.locator("a, span").first
            self.assertLessEqual(name.evaluate("el => el.scrollWidth - el.clientWidth"), 0, "team name is cut off")
        for slug in ("ncaa-sec", "ncaa-pioneer", "ncaa-big-10"):
            page.select_option("#cf-conference", slug)
            page.wait_for_function("document.getElementById('cf-logo').complete && document.getElementById('cf-logo').naturalWidth > 0")

    def test_my_team_default_hidden_dev_gate_and_season_navigation(self):
        page = self.open("reports/conference.html", width=390)
        self.assertEqual(page.input_value("#cf-conference"), "ncaa-acc")
        self.assertEqual(page.input_value("#cf-season"), "2026")
        self.assertEqual(page.locator("#cf-table tbody tr").count(), 12)
        self.assertEqual(page.locator("#cf-standings .cf-team.is-mine").count(), 1)
        self.assertEqual(page.locator("#cf-activity-table tbody tr").count(), 12)
        self.assertEqual(page.locator("#cf-activity-table .cf-team.is-mine").count(), 1)
        self.assertIn("/15", page.inner_text("#cf-activity-summary"))
        page.locator('#cf-activity-table th[data-sort="trades"] button').click()
        self.assertEqual(page.locator('#cf-activity-table th[data-sort="trades"]').get_attribute("aria-sort"), "descending")
        # This week's games come from the live data, so the expectation follows the default week
        # (CCG week: the one title game; postseason weeks: every published game with an ACC team).
        idx = json.loads((ROOT / "data/scoreboard/index.json").read_text())
        cfg = json.loads((ROOT / "config/league.json").read_text())
        acc = next(i for i, l in idx["leagues"].items() if (l.get("label") or "") == "ACC")
        if int(idx["week"]) == int(cfg["schedule"]["ccg_week"]):
            self.assertEqual(page.locator("#cf-games .cf-game").count(), 1)
            self.assertIn("Conference Championship", page.inner_text("#cf-games"))
        else:
            wk = json.loads((ROOT / f"data/scoreboard/{idx['season']}/week-{int(idx['week']):02d}.json").read_text())
            mine = [g for g in wk.get("games", []) if any(str(x["LeagueID"]) == acc for x in g["sides"])]
            # two-team games (playoff, bowls) are listed; NIT groups aren't on this page today
            self.assertEqual(page.locator("#cf-games .cf-game").count(), len([g for g in mine if len(g["sides"]) == 2]))
        self.assertIn("Conditional postseason swings are unavailable", page.inner_text("#cf-matchups-note"))
        self.assertIn("fold", page.get_attribute("#cf-standings", "class"))
        self.assertGreaterEqual(page.locator("#cf-standings > .snap-btn").count(), 1)
        self.assertIn("BotConsensus", page.inner_text("#cf-standings"))
        self.assertEqual(page.locator(".weeks a").filter(has_text="Conferences").count(), 1,
                         "public Conference tab shows in public mode")
        self.assertEqual(page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth"), 0)

        page.select_option("#cf-season", "2025")
        page.wait_for_function("new URL(location.href).searchParams.get('season') === '2025'")
        self.assertEqual(page.locator("#cf-table tbody tr").count(), 12)
        page.wait_for_function("document.querySelector('#cf-matchups-note').textContent.includes('Completed 2025')")
        self.assertGreater(page.locator("#cf-games .cf-game").count(), 0)

        page.select_option("#cf-conference", "ncaa-american")
        page.wait_for_function("document.querySelector('#cf-name').textContent === 'American'")
        self.assertEqual(page.locator("#cf-table tbody tr").count(), 0)
        self.assertIn("was not an NCAA 180 conference", page.inner_text("#cf-standings-note"))
        page.select_option("#cf-season", "2019")
        page.wait_for_function("document.querySelector('#cf-standings-note').textContent.includes('2019')")
        self.assertEqual(page.locator("#cf-table tbody tr").count(), 12)

    def test_conference_tab_is_public(self):
        page = self.open("reports/conference.html?conference=ncaa-acc&season=2026")
        link = page.locator(".weeks a").filter(has_text="Conferences")
        self.assertEqual(link.count(), 1)
        self.assertNotIn("DEV", link.inner_text())
        for href in ("conference.html", "conference-cup.html", "conference-prestige.html"):
            self.assertEqual(page.locator(f'nav[data-row="conference"] a[href$="{href}"]').count(), 1, href)

    def test_regular_season_card_shows_a_swing_below_the_public_five_point_floor(self):
        page = self.browser.new_page(viewport={"width": 900, "height": 900})
        self.addCleanup(page.close)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        self.addCleanup(lambda: self.assertEqual(errors, []))
        page.add_init_script("localStorage.setItem('ncaa180.push', JSON.stringify({myTeam:'ncaa180|ACC:12'}));")
        page.route("https://fonts.googleapis.com/**", lambda route: route.abort())
        page.route("https://fonts.gstatic.com/**", lambda route: route.abort())
        index = json.loads((ROOT / "data/scoreboard/index.json").read_text())
        index["week"] = 11
        league_id = next(k for k, v in index["leagues"].items() if v["label"] == "ACC")
        odds = {"year": 2026, "after_week": 10, "team_swings": [{
            "week": 11, "LeagueID": league_id, "RosterID": "5", "team": "FSU", "opp": "Virginia",
            "status": "available", "outcome": "Postseason", "label": "go bowling",
            "with_loss": 0.63, "with_win": 0.67, "swing": 0.04, "pwin": 0.684,
        }]}
        Quiet.overrides = {"/data/scoreboard/index.json": index, "/reports/postseason/odds.json": odds}
        self.addCleanup(lambda: setattr(Quiet, "overrides", {}))
        page.goto(self.base + "reports/conference.html?conference=ncaa-acc&season=2026")
        page.wait_for_selector("body[data-ready='1']", timeout=20000)
        page.wait_for_function("document.querySelector('#cf-matchups-note').textContent.includes('Week 11')")
        self.assertIn("go bowling: 63.0% with a loss → 67.0% with a win · +4 pts", page.inner_text("#cf-games"))

    def test_all_time_records_events_and_championship_trophies_render(self):
        page = self.open("reports/conference.html?conference=ncaa-acc&season=2026", width=390)
        self.assertEqual(page.locator("#cf-all-table tbody tr").count(), 12)
        self.assertGreater(page.locator("#cf-active-events .cf-event").count(), 0)
        page.wait_for_function("document.querySelectorAll('#cf-ccg-season option').length > 0")
        self.assertGreater(page.locator("#cf-ccg-table tbody tr").count(), 0)
        self.assertIn("conference championship history", page.inner_text("#cf-ccg-history").lower())
        page.select_option("#cf-all-start", "2025")
        page.select_option("#cf-all-end", "2025")
        self.assertIn("2025 through 2025", page.inner_text("#cf-all-time-note"))
        self.assertEqual(page.locator("#cf-all-table tbody tr").count(), 12)
        page.locator(".cf-all-columns summary").click()
        page.locator("#cf-all-column-options input[data-column='pf']").check()
        self.assertFalse(page.locator("#cf-all-table th[data-col='pf']").evaluate("el => el.hidden"))
        self.assertIn("fold", page.get_attribute("#cf-all-time", "class"))
        self.assertGreaterEqual(page.locator("#cf-all-time > .snap-btn").count(), 1)
        self.assertEqual(page.locator(".weeks a").filter(has_text="Conferences").count(), 1)
        page.select_option("#cf-conference", "ncaa-pac-12")
        page.wait_for_function("document.querySelector('#cf-name').textContent === 'Pac-12'")
        self.assertEqual(page.locator("#cf-all-table tfoot [data-col='national']").inner_text(), "1")
        page.select_option("#cf-all-start", "")
        page.select_option("#cf-all-end", "")
        self.assertEqual(page.locator("#cf-all-table tfoot [data-col='national']").inner_text(), "2")


if __name__ == "__main__":
    unittest.main()
