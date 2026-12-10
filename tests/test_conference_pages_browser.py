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
        """Banner logo on a white tile; My Team tag never squeezes the name."""
        page = self.open("reports/conference.html?conference=ncaa-acc&season=2026", width=1100)
        logo = page.locator("#cf-logo")
        self.assertTrue(logo.is_visible())
        self.assertGreater(logo.evaluate("el => el.naturalWidth"), 0)
        self.assertEqual(logo.evaluate("el => getComputedStyle(el).backgroundColor"), "rgb(255, 255, 255)")
        mine = page.locator("#cf-games .cf-team-wrap")
        if mine.count():
            tag, pill = mine.first.locator(".cf-mine-tag"), mine.first.locator(".cf-team")
            self.assertGreater(tag.bounding_box()["y"], pill.bounding_box()["y"] + pill.bounding_box()["height"] - 1)
            name = pill.locator("a, span").first
            self.assertLessEqual(name.evaluate("el => el.scrollWidth - el.clientWidth"), 0, "team name is cut off")
        for slug in ("ncaa-sec", "ncaa-pioneer", "ncaa-big-10"):
            page.select_option("#cf-conference", slug)
            page.wait_for_function("document.getElementById('cf-logo').complete && document.getElementById('cf-logo').naturalWidth > 0")

    def test_active_events_grouped_by_status(self):
        """Each event lists its teams under shared status headers: Alive, newest eliminations first, then seeds."""
        page = self.open("reports/conference.html?conference=ncaa-pac-12&season=2026", width=400)
        heads = page.evaluate("""() => [...document.querySelectorAll('#cf-active-events .cf-event')].map(ev => [
            ev.querySelector('h3').textContent, [...ev.querySelectorAll('.cf-event-group h4')].map(h => h.textContent)])""")
        guillotine = dict(heads).get("The Guillotine")
        self.assertIsNotNone(guillotine)
        self.assertEqual(guillotine[0], "Alive")
        weeks = [int(h.rsplit(" ", 1)[1]) for h in guillotine[1:]]
        self.assertEqual(weeks, sorted(weeks, reverse=True))
        self.assertEqual(len(set(guillotine)), len(guillotine), "one header per status")

    def test_trophy_case_lists_conference_cup_after_national_titles(self):
        """Completed Cup wins sit right below national championships and above every other collection."""
        import json
        annual = json.load(open(ROOT / "reports/data/conference-cup.json"))["annual"]
        wins = sorted((int(y) for y, s in annual.items() if not s["provisional"]
                       and max(s["rows"], key=lambda r: r["total"])["conference"] == "Pac-12"), reverse=True)
        self.assertTrue(wins, "fixture assumption: Pac-12 has a completed Cup win")
        page = self.open("reports/conference.html?conference=ncaa-pac-12&season=2026", width=1100)
        page.wait_for_selector("#cf-national-trophies h3")
        heads = page.locator("#cf-national-trophies h3").all_inner_texts()
        self.assertEqual(heads[-1], f"Conference Cup wins · {len(wins)}")
        cup_years = page.locator("#cf-national-trophies .cf-trophy-grid").last.locator(".cf-trophy-meta").all_inner_texts()
        self.assertEqual([int(x.split("\n")[1].split(" ")[0]) for x in cup_years], wins)
        self.assertEqual(page.locator("#cf-national-trophies figure[data-art*='Conference Cup']").count(), len(wins))
        order = page.evaluate("""() => { const a = document.getElementById('cf-national-trophies'), b = document.getElementById('cf-trophy-collections');
            return !!(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING); }""")
        self.assertTrue(order)

    def test_legend_score_team_and_manager_views(self):
        page = self.open("reports/conference.html?conference=ncaa-acc&season=2026", width=1100)
        page.wait_for_selector("#cf-legend-table tbody tr")
        heads = page.locator("#cf-legend-table thead th").all_inner_texts()
        self.assertEqual([h.strip().lower() for h in heads],
                         ["conf. rank", "team", "seasons", "legend score", "national rank"])
        self.assertEqual(page.get_attribute(".cf-legend-views button[data-view='team']", "aria-pressed"), "true")
        rows = page.locator("#cf-legend-table tbody tr")
        self.assertGreaterEqual(rows.count(), 12)
        scores = [float(x.replace(",", "")) for x in page.locator("#cf-legend-table tbody td:nth-child(4)").all_inner_texts()]
        self.assertEqual(scores, sorted(scores, reverse=True))
        self.assertRegex(rows.first.locator("td").last.inner_text(), r"^\d+(st|nd|rd|th) of \d+$")
        self.assertIn("ACC total:", page.inner_text("#cf-legend-note"))
        page.click(".cf-legend-views button[data-view='manager']")
        self.assertEqual(page.inner_text("#cf-legend-subject").strip().lower(), "manager")
        self.assertEqual(page.get_attribute(".cf-legend-views button[data-view='manager']", "aria-pressed"), "true")
        # A former manager's old team never carries the My Team tag (My Team is ACC roster 12).
        former = page.locator("#cf-legend-table tbody tr", has_text="through")
        self.assertGreater(former.count(), 0)
        self.assertEqual(former.locator(".cf-mine-tag").count(), 0)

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
        self.assertEqual(page.locator(".weeks a").filter(has_text="Conferences").count(), 0,
                         "hidden-dev Conference tab is absent in public mode")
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

    def test_conference_tab_is_available_in_dev_view(self):
        page = self.open("reports/conference.html?conference=ncaa-acc&season=2026", dev=True)
        link = page.locator(".weeks a").filter(has_text="Conferences")
        self.assertEqual(link.count(), 1)
        self.assertIn("DEV", link.inner_text())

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
        self.assertEqual(page.locator(".weeks a").filter(has_text="Conferences").count(), 0)
        page.select_option("#cf-conference", "ncaa-pac-12")
        page.wait_for_function("document.querySelector('#cf-name').textContent === 'Pac-12'")
        self.assertEqual(page.locator("#cf-all-table tfoot [data-col='national']").inner_text(), "1")
        page.select_option("#cf-all-start", "")
        page.select_option("#cf-all-end", "")
        self.assertEqual(page.locator("#cf-all-table tfoot [data-col='national']").inner_text(), "2")


if __name__ == "__main__":
    unittest.main()
