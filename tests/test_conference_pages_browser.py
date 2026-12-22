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

    def test_interconference_postseason_records(self):
        """CP-10: opponent-conference W-L with filters, totals and links; group pods are not counted."""
        data = json.loads((ROOT / "reports/data/conferences/ncaa-acc.json").read_text())
        games = [g for s in data["seasons"] for g in (s["interconferencePostseason"] or []) if g["status"] == "Final"]
        self.assertTrue(games, "fixture assumption: the ACC has published interconference games")
        page = self.open("reports/conference.html?conference=ncaa-acc&season=2026", width=390)
        section = page.locator("#cf-interconference")
        self.assertEqual(section.locator(":scope > .snap-btn").count(), 1)
        total = section.locator("tfoot tr.cf-total td")
        self.assertEqual(total.nth(1).inner_text(), str(len(games)))
        wins = sum(g["result"] == "win" for g in games)
        self.assertEqual(total.nth(2).inner_text(), f"{wins}-{len(games) - wins}")
        page.select_option("#cf-ic-kind", "nit")
        nit = [g for g in games if g["category"] == "nit"]
        self.assertTrue(nit, "fixture assumption: the ACC has interconference NIT games")
        self.assertEqual(total.nth(1).inner_text(), str(len(nit)))
        page.select_option("#cf-ic-kind", "all")
        first = section.locator("tbody tr").first.locator("a")
        href = first.get_attribute("href")
        self.assertIn("conference=ncaa-", href)
        self.assertIn("season=2026", href)
        self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth - innerWidth"), 0, "page overflows")

    def test_season_history_table_and_charts(self):
        """CP-11: one row per season, champions as in Championship history, five charts, live season pending."""
        data = json.loads((ROOT / "reports/data/conferences/ncaa-sec.json").read_text())
        page = self.open("reports/conference.html?conference=ncaa-sec&season=2026", width=390)
        page.wait_for_function("document.querySelectorAll('#cf-history-charts .tm-chart').length === 5")
        rows = page.locator("#cf-history-table tbody tr")
        self.assertEqual(rows.count(), len(data["seasons"]))
        current = rows.first.locator("td")
        self.assertEqual(rows.first.locator("th").inner_text(), "2026")
        self.assertEqual(current.nth(3).inner_text(), "—")  # live postseason: not a misleading 0-0
        # Champion = that season's name for the CCG winner's roster (Championship history shows the current name).
        champs = dict(page.evaluate("""() => [...document.querySelectorAll('#cf-history-table tbody tr')]
            .map(tr => [tr.querySelector('th').textContent.trim(), tr.cells[2].textContent.trim()])"""))
        checked = 0
        for season in data["seasons"]:
            names = {t["roster"]: t["team"] for t in season["teams"]}
            for g in season["matchups"]:
                if g.get("kind") == "postseason" and g.get("event") == "CCG" and g.get("winner"):
                    side = g["a"] if g["winner"] == g["a"]["team"] else g["b"]
                    self.assertIn(names.get(side["roster"], side["team"]), champs[str(season["year"])])
                    checked += 1
        self.assertGreater(checked, 3)
        self.assertEqual(page.locator("#cf-history > .snap-btn").count(), 1)
        self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth - innerWidth"), 0)

    def test_record_book_matches_the_records_page_filter(self):
        """CP-12: the conference view equals the Records page with its conference filter set."""
        conf = self.open("reports/conference.html?conference=ncaa-sec&season=2026", width=1100)
        conf.wait_for_selector("#cf-records-lists article")
        card = conf.locator("#cf-records-lists article", has=conf.locator("h3", has_text="Highest score")).first
        mine = card.locator("li .v").all_inner_texts()
        records = self.browser.new_page(viewport={"width": 1100, "height": 900})
        self.addCleanup(records.close)
        records.goto(self.base + "reports/records.html")
        records.select_option("#lgf", "SEC")
        theirs = records.locator(".card", has=records.locator("h3", has_text="Highest score")).first \
            .locator("li:not(.none):visible .v").all_inner_texts()
        self.assertTrue(mine)
        self.assertEqual(mine, theirs)
        conf.click("[data-records='national']")
        ranks = [int(k) for k in conf.locator("#cf-records-lists li .k").all_inner_texts() if k.strip().isdigit() and len(k.strip()) < 3]
        self.assertTrue(all(1 <= k <= 10 for k in ranks))
        self.assertEqual(conf.locator("#cf-records > .snap-btn").count(), 1)

    def test_draft_history_board_and_future_picks(self):
        """CP-14: the season's board in pick order with round headers; future picks mark trades."""
        data = json.loads((ROOT / "reports/data/conferences/ncaa-big-10.json").read_text())
        season = next(s for s in data["seasons"] if s["year"] == 2026)
        board = season["drafts"][0]
        page = self.open("reports/conference.html?conference=ncaa-big-10&season=2026", width=390)
        rows = page.locator("#cf-draft-table tbody tr:not(.cf-draft-round)")
        self.assertEqual(rows.count(), len(board["picks"]))
        self.assertEqual(page.locator("#cf-draft-table tbody tr.cf-draft-round").count(), board["rounds"])
        self.assertFalse(page.locator("#cf-draft-pick").is_visible())  # one draft: no picker
        traded = [f for f in season["futurePicks"] if f["original"] != f["owner"]]
        self.assertEqual(page.locator("#cf-future-picks tbody tr").count(), len(traded))
        self.assertEqual(page.locator("#cf-drafts > .snap-btn").count(), 1)
        self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth - innerWidth"), 0)
        page.select_option("#cf-season", "2020")
        page.wait_for_function("document.getElementById('cf-draft-summary').textContent.includes('2020')")
        self.assertIn("draft sheets", page.locator("#cf-draft-summary").inner_text())

    def test_conference_comparison_hub(self):
        """CP-15: one row per conference, titles add up, the rate view relabels counts, links go to Conference pages."""
        index = json.loads((ROOT / "reports/data/conferences/index.json").read_text())
        page = self.open("reports/conference-comparison.html", width=390)
        rows = page.locator("#cc-table tbody tr")
        self.assertEqual(rows.count(), len(index["comparison"]))
        col = page.evaluate("[...document.querySelectorAll('#cc-table thead th')].findIndex(th => th.dataset.sort === 'nationalTitles')")
        titles = page.evaluate(f"[...document.querySelectorAll('#cc-table tbody tr')].map(tr => parseFloat(tr.cells[{col}].textContent) || 0)")
        done = {y for c in index["comparison"] for y, s in c["seasons"].items() if "nationalTitles" in s and not s["inProgress"]}
        self.assertEqual(sum(titles), len(done))
        self.assertIn("conference.html?conference=", rows.first.locator("a").get_attribute("href"))
        page.click(".cc-views button[data-view='rate']")
        self.assertIn("per 100 team-seasons", page.locator("#cc-table thead").inner_text())
        self.assertNotIn("Points\n", page.locator("#cc-table thead").inner_text())
        page.uncheck("#cc-retired")
        self.assertEqual(rows.count(), sum(1 for c in index["comparison"] if c["active"]))
        self.assertEqual(page.locator("#cc-compare > .snap-btn").count(), 1)
        self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth - innerWidth"), 0)

    def test_matrix_logos_follow_the_header_background(self):
        index_url = "/reports/data/conferences/index.json"
        index = json.loads((ROOT / index_url.lstrip("/")).read_text())
        logos = index["teamLogos"]
        self.assertTrue(logos["Duke"]["dark"])
        logos["Wake Forest"]["dark"] = ""  # Exercise the tile when dark artwork is unavailable.
        Quiet.overrides[index_url] = index
        self.addCleanup(Quiet.overrides.pop, index_url)
        page = self.open("reports/conference.html?conference=ncaa-acc&season=2026", width=390, dev=True)
        matrix = page.locator("#cf-h2h-table")
        for theme in ("light", "dark"):
            # Test the in-app theme override against the opposite OS setting.
            page.emulate_media(color_scheme="dark" if theme == "light" else "light")
            page.evaluate("(theme) => { document.documentElement.dataset.theme = theme; }", theme)
            for role in ("columnheader", "rowheader"):
                duke = matrix.get_by_role(role, name="Duke", exact=True).locator("img:visible")
                self.assertEqual(duke.count(), 1)
                self.assertEqual(duke.get_attribute("src"), logos["Duke"][theme])
                wake = matrix.get_by_role(role, name="Wake Forest", exact=True).locator("img:visible")
                self.assertEqual(wake.get_attribute("src"), logos["Wake Forest"]["light"])
                self.assertEqual(wake.evaluate("el => getComputedStyle(el).backgroundColor"),
                                 "rgb(255, 255, 255)" if theme == "dark" else "rgba(0, 0, 0, 0)")

    def test_head_to_head_filters_reciprocity_details_and_mobile_export(self):
        path = "/reports/data/conferences/ncaa-acc.json"
        data = json.loads((ROOT / path.lstrip("/")).read_text())
        current = next(s for s in data["seasons"] if s["year"] == 2026)
        teams = current["teams"]
        a = next(t for t in teams if t["roster"] == "12")
        b, c = [t for t in teams if t is not a][:2]

        def meeting(first, second, kind, week, winner=None, status="Final"):
            return {"week": week, "kind": kind, "label": f"Week {week}", "status": status,
                    "winner": winner,
                    "a": dict(first, score=100), "b": dict(second, score=100)}

        regular = [meeting(a, b, "regular", 1, a["team"]),
                   meeting(a, c, "regular", 2),
                   meeting(b, c, "regular", 3, b["team"])]
        older = dict(a, team="Historic Team Name")
        data["seasons"] = [
            dict(current, year=2025, teams=[older, *[t for t in teams if t is not a]],
                 matchups=[meeting(older, b, "regular", 1, older["team"])], headToHeadPostseason=None),
            dict(current, matchups=regular, headToHeadPostseason=[
                meeting(b, a, "postseason", 12, b["team"]),
                meeting(b, c, "postseason", 15, status="Pending"),
            ]),
        ]
        data["conference"]["knownSeasons"] = [2025, 2026]
        Quiet.overrides[path] = data
        self.addCleanup(Quiet.overrides.pop, path)
        page = self.open("reports/conference.html?conference=ncaa-acc&season=2026", width=390, dev=True)
        matrix = page.locator("#cf-h2h-table")
        ab = matrix.get_by_role("button", name=f"{a['team']} vs. {b['team']}", exact=False)
        ba = matrix.get_by_role("button", name=f"{b['team']} vs. {a['team']}", exact=False)
        self.assertEqual(ab.inner_text(), "2–1*")
        self.assertEqual(ba.inner_text(), "1–2*")
        self.assertEqual(matrix.locator("th .cf-mine-tag").count(), 2)
        ab.focus()
        page.keyboard.press("Enter")
        detail = page.get_by_role("dialog")
        self.assertTrue(detail.is_visible())
        self.assertIn("Historic Team Name", detail.inner_text())
        self.assertIn("Some results", detail.inner_text())
        page.keyboard.press("Escape")
        self.assertFalse(detail.is_visible())
        self.assertTrue(ab.evaluate("el => document.activeElement === el"))

        page.select_option("#cf-h2h-start", "2026")
        page.select_option("#cf-h2h-end", "2026")
        self.assertEqual(ab.inner_text(), "1–1")
        self.assertIn("1 win, 1 loss, 50.0%", ab.get_attribute("aria-label"))
        page.select_option("#cf-h2h-kind", "regular")
        self.assertEqual(ab.inner_text(), "1–0")
        ac = matrix.get_by_role("button", name=f"{a['team']} vs. {c['team']}", exact=False)
        self.assertEqual(ac.inner_text(), "0–0–1")
        self.assertIn("0 wins, 0 losses, 1 tie", ac.get_attribute("aria-label"))
        page.select_option("#cf-h2h-kind", "postseason")
        self.assertEqual(ab.inner_text(), "0–1")
        ab.click()
        self.assertIn("0 wins, 1 loss, 0.0%", detail.inner_text())
        detail.get_by_role("button", name="Close").click()
        self.assertTrue(matrix.get_by_text("No games", exact=True).count())
        self.assertEqual(matrix.get_by_text("Pending", exact=True).count(), 2)
        scroll = page.locator(".cf-h2h-scroll")
        self.assertGreater(scroll.evaluate("el => el.scrollWidth - el.clientWidth"), 0)
        self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 390)
        row_header = matrix.locator('tbody th').first
        before = row_header.bounding_box()["x"]
        scroll.evaluate("el => { el.scrollLeft = el.scrollWidth; }")
        self.assertAlmostEqual(before, row_header.bounding_box()["x"], delta=1)

        with page.expect_download(timeout=30000) as export:
            page.locator("#cf-h2h > .snap-btn").click()
        from PIL import Image
        with Image.open(export.value.path()) as png:
            self.assertEqual(png.format, "PNG")
            self.assertGreaterEqual(png.width, 2 * matrix.evaluate("el => el.scrollWidth"))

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
