"""Server-side decided-game card (task 5.49): the Games overview card's own save-image render, one PNG per
game, with the site's live / final label. Network-free (Sleeper / ESPN mocked like test_games_snap_browser).
RUN_SCOREBOARD_BROWSER_TESTS=1 python3 -m pytest -q tests/test_decided_cards_browser.py
"""
import copy
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))


def hook(state):
    fixture = json.loads((ROOT / "tests/fixtures/scoreboard-week06.json").read_text())
    index = json.loads((ROOT / "data/scoreboard/index.json").read_text())
    meta = json.loads((ROOT / "data/scoreboard/2026/players.json").read_text())
    teams = sorted({p["team"] for p in meta.values() if p["team"]})

    def install(page, year, week):
        def api(route):
            u = route.request.url
            if "/matchups/" in u:
                d = copy.deepcopy(fixture["rosters"])
            elif "/stats/" in u:
                d = fixture["stats"]
            else:
                d = {"scoring_settings": fixture["scoring"]}
            route.fulfill(content_type="application/json", body=json.dumps(d))

        def espn(route):
            w = int(parse_qs(urlparse(route.request.url).query)["week"][0])
            e = {"id": "x", "date": "2026-12-06T18:00:00Z",
                 "status": {"period": 4 if state == "post" else 3, "displayClock": "6:12",
                            "type": {"state": state, "completed": state == "post"}},
                 "competitions": [{"competitors": [{"team": {"abbreviation": t}} for t in teams]}]}
            route.fulfill(content_type="application/json",
                          body=json.dumps({"season": {"year": 2026}, "week": {"number": w}, "events": [e]}))
        idx = copy.deepcopy(index)
        idx["week"] = week
        page.route("**/data/scoreboard/index.json", lambda r: r.fulfill(content_type="application/json", body=json.dumps(idx)))
        page.route("https://api.sleeper.app/**", api)
        page.route("https://site.api.espn.com/**", espn)
        page.route("https://fonts.googleapis.com/**", lambda r: r.abort())
        page.route("https://fonts.gstatic.com/**", lambda r: r.abort())
    return install


@unittest.skipUnless(os.environ.get("RUN_SCOREBOARD_BROWSER_TESTS") == "1", "opt-in browser checks")
class DecidedCardsBrowserTests(unittest.TestCase):
    def render(self, state, games):
        import decided_cards
        with tempfile.TemporaryDirectory() as d:
            r = decided_cards.Renderer(d, page_hook=hook(state))
            try:
                return {g: r.card(2026, 13, g).read_bytes() for g in games}
            finally:
                r.close()

    def test_playoff_and_nit_cards(self):
        out = self.render("in", ["2026-PO-R1-G01", "2026-NIT-GS1-A"])
        for png in out.values():
            self.assertEqual(png[:8], b"\x89PNG\r\n\x1a\n")
            self.assertGreater(len(png), 2000)
        self.assertNotEqual(*out.values())

    def test_final_card(self):
        png = self.render("post", ["2026-PO-R1-G01"])["2026-PO-R1-G01"]
        self.assertEqual(png[:8], b"\x89PNG\r\n\x1a\n")


if __name__ == "__main__":
    unittest.main()
