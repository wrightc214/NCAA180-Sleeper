"""Task 5.40: Postseason page live layer on the real page with mocked Sleeper/ESPN, plus the
Conference Championships save (no silent failure). Opt-in like the other browser checks.
Local runs without Playwright's Chromium: PW_CHROMIUM=/path/to/chrome."""
from collections import defaultdict
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import sys
import threading
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


def fixture_pages(fixture):
    """Both pages use the production renderer with in-memory postseason rows."""
    sys.path.insert(0, str(ROOT / "scripts"))
    import postseason_page as renderer

    season = fixture["season"]
    pages = {}
    with (patch.object(renderer.ps, "current_season", return_value=season),
          patch.object(renderer, "trophy_index", return_value={}),
          patch.object(renderer, "bracket_record_map", return_value={})):
        for year, past in ((season, False), (season - 1, True)):
            rows = []
            for game in fixture["games"]:
                winner = game.get("winner") or (game["teams"][0] if past else None)
                for name, seed in zip(game["teams"], game.get("seeds", [""] * len(game["teams"]))):
                    team = fixture["teams"][name]
                    rows.append({
                        "Year": year, "Week": game["week"], "GameID": game["id"],
                        "Round": game["event"], "Stage": game.get("stage", ""),
                        "BowlName": game.get("bowl", ""), "PlayoffRound": game.get("round", ""),
                        "Team": name, "LeagueID": team["league"], "LeagueName": team["conference"],
                        "RosterID": str(team["roster"]), "Seed": str(seed), "RegularSeasonWins": 8,
                        "Points": team["points"] if winner else "",
                        "Outcome": ("Win" if name == winner else "Loss") if winner else "Pending",
                        "Status": "Final" if winner else "Pending",
                    })
            games = renderer.season_games(year, rows=rows)
            pages[year] = renderer.build_season(year, [season - 1, season], games=games)
    return pages



@unittest.skipUnless(os.environ.get('RUN_SCOREBOARD_BROWSER_TESTS') == '1', 'opt-in browser checks')
class PostseasonLiveBrowser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from playwright.sync_api import sync_playwright

        fixture = json.loads((ROOT / "tests/fixtures/postseason-live.json").read_text())
        cls.season, cls.week = fixture["season"], fixture["week"]
        cls.pages = fixture_pages(fixture)

        class Quiet(SimpleHTTPRequestHandler):
            def log_message(self, *a): pass
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), partial(Quiet, directory=str(ROOT)))
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.pw = sync_playwright().start()
        exe = os.environ.get('PW_CHROMIUM')
        cls.browser = cls.pw.chromium.launch(args=['--no-sandbox', '--disable-dev-shm-usage', '--disable-gpu'],
                                             **({'executable_path': exe} if exe else {}))
        cls.scoring = {"rush_yd": 0.1}
        cls.metadata, cls.stats, projections = {}, {}, {}
        cls.rosters = defaultdict(list)
        teams = fixture["teams"]
        for i, team in enumerate(teams.values(), 1):
            player = str(i)
            cls.metadata[player] = {"team": "KC", "position": "RB"}
            cls.stats[player] = {"rush_yd": team["points"] * 10}
            projections[player] = {"rush_yd": team["projection"] * 10}
            cls.rosters[team["league"]].append({
                "roster_id": team["roster"], "starters": [player], "points": team["points"],
                "players_points": {player: team["points"]},
            })

        games = []
        for game in fixture["games"]:
            if game["week"] != cls.week:
                continue
            sides = [{"LeagueID": teams[name]["league"], "RosterID": str(teams[name]["roster"]),
                      "Team": name, "Proj": teams[name]["projection"], "WinPct": 100 / len(game["teams"])}
                     for name in game["teams"]]
            games.append({"id": game["id"], "round": game["event"], "sides": sides})
        cls.base = {"season": cls.season, "week": cls.week, "event": "postseason",
                    "games": games, "scoring": cls.scoring, "projections": projections}

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        cls.server.shutdown()
        cls.server.server_close()

    def open(self, width, state=None, probability=None):
        page = self.browser.new_page(viewport={"width": width, "height": 1200},
                                     service_workers="block", accept_downloads=True)
        self.addCleanup(page.close)
        page.add_init_script("try{sessionStorage.setItem('ncaa180.push.snooze','1')}catch(e){}")
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))

        def api(route):
            url = route.request.url
            if "/matchups/" in url:
                league = url.split("/league/")[1].split("/")[0]
                rows = self.rosters[league]
                data = ([dict(row, points=0, players_points={}) for row in rows]
                        if state == "pre" else rows)
            elif "/stats/" in url:
                data = {} if state == "pre" else self.stats
            else:
                data = {"scoring_settings": self.scoring}
            route.fulfill(json=data)

        def espn(route):
            score_state, period, clock = {"pre": ("pre", 0, "0:00"),
                                          "live": ("in", 2, "7:30"),
                                          "done": ("post", 4, "0:00")}[state]
            route.fulfill(json={
                "season": {"year": self.season}, "week": {"number": self.week},
                "events": [{"id": "fixture", "date": "2026-12-06T18:00:00Z",
                            "status": {"period": period, "displayClock": clock,
                                       "type": {"state": score_state, "completed": score_state == "post"}},
                            "competitions": [{"competitors": [{"team": {"abbreviation": "KC"}}]}]}],
            })

        page.route("https://api.sleeper.app/**", api)
        page.route("https://site.api.espn.com/**", espn)
        page.route("https://fonts.googleapis.com/**", lambda r: r.abort())
        page.route("https://fonts.gstatic.com/**", lambda r: r.abort())
        page.route("**/scoreboard/index.json", lambda r: r.fulfill(
            json={"season": self.season, "week": self.week, "weeks": [self.week]}))
        page.route(f"**/scoreboard/{self.season}/week-{self.week:02d}.json", lambda r: r.fulfill(json=self.base))
        page.route(f"**/scoreboard/{self.season}/players.json", lambda r: r.fulfill(json=self.metadata))
        year = self.season if state else self.season - 1
        page.route("**/reports/postseason.html", lambda r: r.fulfill(
            content_type="text/html; charset=utf-8", body=self.pages[year]))
        if probability is not None:
            page.route("**/assets/scoreboard-overview-model.js", lambda r: r.fulfill(
                content_type="application/javascript",
                body=(ROOT / "reports/assets/scoreboard-overview-model.js").read_text() + f"""
                const originalSummary = window.ScoreboardOverview.summarize;
                window.ScoreboardOverview.summarize = (...args) => ({{...originalSummary(...args), probability: {probability}}});
                """))
        page.goto(f"http://127.0.0.1:{self.server.server_port}/reports/postseason.html")
        if state:
            page.wait_for_function("/updated|as of/.test(document.querySelector('.lv-status')?.textContent||'')", timeout=30000)
        return page, errors

    def playoff_rows(self, page, width, game):
        layout = ".bk-g" if width >= 700 else ".bk-card"
        return self.rows(page, f'#bracket {layout}[data-gid="{game}"] .bk-row[data-side]')

    def rows(self, page, sel):
        return page.eval_on_selector_all(sel, """els => els.map(r => ({side: r.dataset.side,
            top: r.querySelector('.bk-pt b, .pts b')?.textContent, bottom: r.querySelector('.bk-pt small, .pts small')?.textContent,
            fade: r.classList.contains('lv-fade'), op: parseFloat(getComputedStyle(r).getPropertyValue('--lv-op') || 1),
            lop: parseFloat(getComputedStyle(r.querySelector('img') || r).opacity)}))""")

    def test_playoff_list_hidden_on_current_season(self):
        page, errors = self.open(1300, 'pre')
        self.assertEqual(page.locator('section#playoff').count(), 0)
        self.assertEqual(page.locator('section#bracket').count(), 1)
        self.assertEqual(errors, [])
        page.close()

    def test_pregame_shows_projections(self):
        for width in (1300, 400):
            with self.subTest(width=width):
                page, errors = self.open(width, 'pre')
                rows = self.playoff_rows(page, width, "fixture-playoff-a")
                self.assertEqual([(r["side"], r["top"], r["bottom"]) for r in rows],
                                 [("101|1", "120.5", "PROJ"), ("102|1", "109.0", "PROJ")])
                self.assertFalse(any(r["fade"] for r in rows))
                self.assertIn('projections until kickoff', page.locator('.lv-status').inner_text())
                self.assertEqual(errors, [])
                page.close()

    def test_live_scores_and_fading(self):
        for width in (1300, 400):
            with self.subTest(width=width):
                page, errors = self.open(width, 'live')
                rows = self.playoff_rows(page, width, "fixture-playoff-a")
                self.assertEqual([(r["side"], r["top"]) for r in rows],
                                 [("101|1", "93.25"), ("102|1", "19.50")])
                self.assertTrue(all(r["bottom"].startswith("PROJ ") for r in rows))
                self.assertFalse(rows[0]["fade"])
                self.assertEqual(rows[0]["lop"], 1)
                self.assertTrue(rows[1]["fade"])
                self.assertLess(rows[1]["lop"], 1)
                self.assertGreaterEqual(rows[1]["op"], 0.35 - 1e-6)
                self.assertGreaterEqual(rows[1]["lop"], 0.6 - 1e-6)
                second = {r["side"]: r["top"] for r in self.playoff_rows(page, width, "fixture-playoff-b")}
                self.assertEqual(second, {"101|2": "74.10", "102|2": "83.25"})
                self.assertIn('Live scores', page.locator('.lv-status').inner_text())
                self.assertEqual(errors, [])
                page.close()

    def test_live_team_colour(self):
        for probability in (54, 70):
            page, errors = self.open(1300, 'live', probability)
            row = page.locator('#bracket .bk-g[data-gid="fixture-playoff-a"] [data-side="102|1"]')
            original, painted, export_bg = row.evaluate("""r => [
                r.style.backgroundColor, getComputedStyle(r).backgroundColor, r.dataset.xbg]""")
            self.assertTrue(original)
            self.assertNotEqual(painted, 'rgba(0, 0, 0, 0)')
            if probability == 54:
                self.assertEqual(painted, original)
                self.assertIsNone(export_bg)
                self.assertFalse(row.evaluate("r => r.classList.contains('lv-fade')"))
            else:
                self.assertNotEqual(painted, original)
                self.assertRegex(export_bg, r'^#[0-9a-f]{6}$')
            self.assertEqual(errors, [])
            page.close()

    def test_done_unsettled_says_unofficial(self):
        page, errors = self.open(400, 'done')
        gids = [g['id'] for g in self.base['games'] if g['round'] == 'Bowl']
        texts = page.eval_on_selector_all('#bowls .bk-gc[data-gid] .bk-fs', 'els => els.map(e => [e.closest("[data-gid]").dataset.gid, e.textContent])')
        wk13 = [t for g, t in texts if g in gids]
        self.assertTrue(wk13 and all(t.startswith('Unofficial') for t in wk13), wk13)
        self.assertTrue(all(t == 'Upcoming' for g, t in texts if g not in gids))  # later weeks untouched
        rows = self.rows(page, '#bowls .bk-gc[data-gid]:not([data-final]) .bk-row[data-side]')
        self.assertTrue(any(r['bottom'] == '' and re.fullmatch(r'-?\d+\.\d\d', r['top'] or '') for r in rows))
        self.assertEqual(errors, [])
        page.close()

    def test_ccg_save_image_finishes(self):
        page, errors = self.open(400, 'pre')
        dialogs = []
        page.on('dialog', lambda d: (dialogs.append(d.message), d.dismiss()))
        page.evaluate("document.getElementById('ccg').classList.remove('closed')")
        with page.expect_download(timeout=60000) as dl:
            page.locator('#ccg > .snap-btn').click()
        self.assertTrue(dl.value.suggested_filename.endswith('.png'))
        self.assertEqual(dialogs, [])  # no error alert
        self.assertEqual(errors, [])
        page.close()

    # ---------------------------------------------------------------- game cards (task 5.39)
    def test_cards_fit_390_and_nit_rows_follow_live_scores(self):
        page, errors = self.open(390, 'live')
        self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth'), 390)
        for sec in ('bowls', 'nit', 'ccg'):
            over = page.evaluate(f"""[...document.querySelectorAll('#{sec} .bk-gc')].filter(c => c.scrollWidth > c.clientWidth + 1).length""")
            self.assertEqual(over, 0, sec)
        group = '#nit .bk-gc[data-gid="fixture-nit-A"]'
        rows = self.rows(page, f"{group} > .bk-row")
        self.assertEqual([(r["side"], r["top"]) for r in rows],
                         [("101|4", "96.85"), ("102|3", "69.10"), ("101|3", "28.35")])
        self.assertTrue(all(r["bottom"].startswith("PROJ ") for r in rows))
        self.assertEqual(page.locator(f"{group} .lv-lead").get_attribute("data-side"), "101|4")
        self.assertTrue(rows[-1]["fade"])
        self.assertGreaterEqual(rows[-1]["op"], 0.35 - 1e-6)
        self.assertEqual(errors, [])
        page.close()

    def test_bowl_tier_save_image(self):
        page, errors = self.open(390, 'live')
        dialogs = []
        page.on('dialog', lambda d: (dialogs.append(d.message), d.dismiss()))
        tier = page.locator('#bowls details.bk-set').first
        tier.locator('summary').press('Enter')
        self.assertFalse(tier.locator('.bk-gc').first.is_visible())
        with page.expect_download(timeout=60000) as dl:
            tier.locator('.bk-setbtn').click()
        self.assertTrue(dl.value.suggested_filename.endswith('.png'))
        self.assertFalse(tier.locator('.bk-gc').first.is_visible())
        self.assertEqual(dialogs, [])
        self.assertEqual(errors, [])
        page.close()

    def test_bowl_weeks_and_nit_rounds_fold_independently(self):
        page, errors = self.open(390, 'live')
        for section in ('bowls', 'nit'):
            groups = page.locator(f'#{section} details.bk-set')
            self.assertEqual(groups.count(), 2)
            first, second = groups.first, groups.last
            first.locator('summary').press('Space')
            self.assertFalse(first.locator('.bk-gc').first.is_visible())
            self.assertTrue(second.locator('.bk-gc').first.is_visible())
            first.locator('summary').press('Enter')
            self.assertTrue(first.locator('.bk-gc').first.is_visible())
        self.assertEqual(errors, [])

    def test_section_exports_expand_collapsed_bowl_weeks_and_nit_rounds(self):
        page, errors = self.open(390, 'live')
        page.evaluate("""() => {
            window.NCAASnap.save = ({html}) => {
                const doc = new DOMParser().parseFromString(html, 'text/html');
                window.exportedGroups = [...doc.querySelectorAll('details.bk-set')].map(d => d.open);
            };
        }""")
        for section in ('bowls', 'nit'):
            card = page.locator(f'#{section}')
            group = card.locator('details.bk-set').first
            group.locator('summary').press('Enter')
            card.locator(':scope > .snap-btn').click()
            self.assertEqual(page.evaluate('window.exportedGroups'), [True, True])
            self.assertFalse(group.locator('.bk-gc').first.is_visible())
        self.assertEqual(errors, [])

    def test_past_season_cards_fit_390(self):
        page, errors = self.open(390)
        self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 390)
        self.assertEqual(page.locator("#bowls .bk-row.lose").count(), 2)
        self.assertEqual(page.locator(".wrap[data-live-season]").count(), 0)
        self.assertEqual(errors, [])



if __name__ == '__main__':
    unittest.main()
