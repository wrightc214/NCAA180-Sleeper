"""Playoff card layout in Chromium (task 5.35). Opt-in with RUN_SCOREBOARD_BROWSER_TESTS=1."""
import os
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import playoff_cards as cards


@unittest.skipUnless(os.environ.get("RUN_SCOREBOARD_BROWSER_TESTS") == "1", "opt-in Playwright")
class PlayoffCardBrowser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from playwright.sync_api import sync_playwright
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch(args=["--no-sandbox", "--disable-dev-shm-usage"])

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def page(self, template):
        source = (ROOT / "templates" / template).read_text(encoding="utf-8")
        css = re.search(r"<style>(.*?)</style>", source, re.S).group(1)
        page = self.browser.new_page(viewport={"width": 1080, "height": 1350})
        page.set_content(f'<style>{css}</style><main id="poster" class="poster"></main>')
        page.add_script_tag(content=(ROOT / "templates" / "playoff_cards_render.js").read_text(encoding="utf-8"))
        self.addCleanup(page.close)
        return page

    @staticmethod
    def team(seed, name):
        return {"seed": seed, "team": name, "handle": "coach_1", "record": "11-1",
                "background": "#c28c19", "text": "#130c0e", "logo": "", "dim": False,
                "points": ""}

    def test_long_team_name_fits_on_phone_poster(self):
        long_name = "Middle Tennessee State"
        game = {"sides": [self.team(13, long_name), self.team(20, "UNLV")]}
        model = {"status": "2026 · First Round · Week 13", "active_quad": {
            "badge": "", "first": [game] * 4, "sweet16": [{"inputs": []}, {"inputs": []}],
            "final": {"inputs": [], "winner": None}, "bowl_logo": "", "bowl": "Peach Bowl"}}
        page = self.page("playoff_quad_card.html")
        page.evaluate("data => renderQuadCard(data)", model)
        name = page.locator(".team .name").filter(has_text=long_name).first
        dimensions = name.evaluate("el => ({width:el.clientWidth, scroll:el.scrollWidth, font:parseFloat(getComputedStyle(el).fontSize)})")
        self.assertGreater(dimensions["width"], 0)
        self.assertLessEqual(dimensions["scroll"], dimensions["width"] + 1)
        self.assertLessEqual(dimensions["font"], 30)
        box = page.locator(".poster").bounding_box()
        self.assertEqual((box["width"], box["height"]), (1080, 1350))
        self.assertEqual(page.locator(".footer").count(), 0)

    def test_sweet16_logos_stack_and_matching_bowl_replaces_final_slot(self):
        winner = {**self.team(1, "Iowa"), "logo": "iowa.png"}
        loser = {**self.team(16, "Southern Miss"), "logo": "southern-miss.png", "dim": True}
        model = {"status": "2026 · Sweet 16 · Week 14", "active_quad": {
            "badge": "", "first": [],
            "sweet16": [{"inputs": [winner, loser]}, {"inputs": [winner, loser]}],
            "final": {"inputs": [winner, winner], "winner": None},
            "bowl_logo": "fiesta.png", "bowl": "Fiesta Bowl"}}
        page = self.page("playoff_quad_card.html")
        page.evaluate("data => renderQuadCard(data)", model)
        node = page.locator(".sweet16-node").first
        self.assertEqual(node.locator(".logo-slot").count(), 2)
        self.assertEqual(node.locator(".slot").count(), 0)
        self.assertEqual(node.locator(".participants").evaluate(
            "el => getComputedStyle(el).flexDirection"), "column")
        loser_opacity = node.locator(".logo-slot").nth(1).evaluate(
            "el => getComputedStyle(el).opacity")
        self.assertEqual(loser_opacity, "0.36")
        bowl = page.locator(".bowl-target img")
        self.assertEqual(bowl.get_attribute("alt"), "Fiesta Bowl")
        self.assertEqual(bowl.get_attribute("src"), "fiesta.png")

    def test_week_15_preserves_quad_rows_and_uses_bowl_marks_for_later_rounds(self):
        quads = []
        for i in range(4):
            quads.append({"name": f"Quad {i}", "bowl": f"Bowl {i}", "mark": "mark.png",
                          "bowl_logo": f"bowl-{i}.png", "final": {
                "sides": [self.team(1+i, f"Team {i} A"), self.team(8+i, f"Team {i} B")],
                "inputs": [None, None], "winner": None}})
        model = {"year": 2026, "week": 15, "status": "2026 · Elite 8 · Week 15", "city": "Las Vegas",
                 "quad_logo": "nc.png", "quads": quads,
                 "semis": [{"bowl": "Orange", "logo": "orange.png", "game": {"inputs": [None, None], "sides": [], "winner": None}},
                           {"bowl": "Cotton", "logo": "cotton.png", "game": {"inputs": [None, None], "sides": [], "winner": None}}],
                 "championship": {"inputs": [None, None], "winner": None}}
        page = self.page("playoff_road_card.html")
        model["week"] = 13
        page.evaluate("data => renderRoadCard(data)", model)
        self.assertEqual(page.locator(".single-label").count(), 4)
        self.assertEqual(page.locator(".single-label").first.inner_text(), "Quad 0 Quad Final")
        self.assertEqual(page.locator(".single .slot").count(), 0)
        self.assertEqual(page.locator(".semi .slot").count(), 0)
        self.assertEqual(page.locator(".semi .bowl").first.evaluate(
            "el => getComputedStyle(el).width"), "190px")
        self.assertEqual(page.locator(".title-node .title-logo").evaluate(
            "el => getComputedStyle(el).height"), "190px")
        model["week"] = 15
        page.evaluate("data => renderRoadCard(data)", model)
        self.assertEqual(page.locator(".quad-node .team").count(), 8)
        self.assertEqual(page.locator(".quad-node .quad-mark").first.get_attribute("src"), "bowl-0.png")
        self.assertEqual(page.locator(".quad-node .qrows").count(), 4)
        self.assertEqual(page.locator(".quad-node").first.evaluate(
            "el => getComputedStyle(el).flexDirection"), "row")
        self.assertEqual(page.locator(".semi .slot").count(), 0)
        self.assertEqual(page.locator(".semi .bowl").count(), 2)
        self.assertEqual(page.locator(".title-node .slot").count(), 0)
        self.assertEqual(page.locator(".semi-out").count(), 0)
        self.assertEqual(page.locator(".footer").count(), 0)
        model["week"] = 16
        for i, quad in enumerate(model["quads"]):
            winner = self.team(1 + i, f"Quad winner {i + 1}")
            loser = {**self.team(8 + i, f"Quad runner-up {i + 1}"), "dim": True}
            quad["final"]["winner"] = winner
            quad["final"]["sides"] = [winner, loser]
        model["semis"][0]["game"]["inputs"] = [
            self.team(1, "Semi 1A"), self.team(4, "Semi 1B")]
        model["semis"][1]["game"]["inputs"] = [
            self.team(2, "Semi 2A"), self.team(3, "Semi 2B")]
        page.evaluate("data => renderRoadCard(data)", model)
        self.assertEqual(page.locator(".quad-node .team").count(), 0)
        self.assertEqual(page.locator(".single").count(), 4)
        self.assertEqual(page.locator(".single .team").count(), 8)
        self.assertEqual(page.locator(".single .team.loser").count(), 4)
        self.assertEqual(page.locator(".single .team.loser").first.evaluate(
            "el => getComputedStyle(el).opacity"), "0.38")
        self.assertEqual(page.locator(".semi .team").count(), 4)
        self.assertEqual(page.locator(".semi .slot").count(), 0)
        self.assertEqual(page.locator(".semi-out").count(), 0)
        # Final results are shown by fading the runner-up in both bowl games.
        semifinal_winner = {**self.team(1, "Semi winner"), "logo": "semi-winner.png"}
        semifinal_loser = {**self.team(4, "Semi loser"), "logo": "semi-loser.png", "dim": True}
        title_loser = {**self.team(2, "Title runner-up"), "logo": "title-runner-up.png", "dim": True}
        model["week"] = 17
        model["semis"][0]["game"] = {"inputs": [semifinal_winner, semifinal_loser],
                                       "sides": [{"outcome": "Win"}, {"outcome": "Loss"}],
                                       "winner": semifinal_winner}
        model["championship"] = {"inputs": [semifinal_winner, title_loser],
                                 "winner": semifinal_winner}
        page.evaluate("data => renderRoadCard(data)", model)
        self.assertEqual(page.locator(".semi-out, .champion").count(), 0)
        semi_rows = page.locator(".semi").first.locator(".team")
        self.assertEqual(semi_rows.count(), 2)
        self.assertEqual(semi_rows.nth(1).evaluate(
            "el => getComputedStyle(el).opacity"), "0.38")
        title_rows = page.locator(".title-node .team")
        self.assertEqual(title_rows.count(), 2)
        self.assertEqual(title_rows.nth(1).evaluate(
            "el => getComputedStyle(el).opacity"), "0.38")

    def test_full_field_places_four_quads_and_semifinal_paths(self):
        quads = []
        for i, name in enumerate(("Peach", "Fiesta", "Rose", "Sugar")):
            games = []
            for j in range(4):
                games.append({"id": f"R1-G{i*4+j+1}", "sides": [
                    {**self.team(i*8+j*2+1, f"Team {i}-{j}A"), "logo": f"{i}-{j}a.png",
                     "handle": "user_a", "record": "12-0", "conference": "Big Ten"},
                    {**self.team(i*8+j*2+2, f"Team {i}-{j}B"), "logo": f"{i}-{j}b.png"}]})
            quads.append({"name": name, "badge": f"{name}-quad.png", "bowl_logo": f"{name.lower()}-bowl.png",
                          "bowl": f"{name} Bowl", "first": games})
        model = {"year": 2026, "quads": quads, "semis": [
            {"bowl": "Orange Bowl", "logo": "orange.png", "quads": ["Peach", "Fiesta"]},
            {"bowl": "Cotton Bowl", "logo": "cotton.png", "quads": ["Rose", "Sugar"]}], "quad_logo": "nc.png"}
        page = self.page("playoff_field_card.html")
        page.evaluate("data => renderFieldCard(data)", model)
        self.assertEqual(page.locator(".field-quad").count(), 4)
        self.assertEqual(page.locator(".field-badge").count(), 4)
        self.assertEqual(page.locator(".field-game").count(), 16)
        self.assertEqual(page.locator(".field-team").count(), 32)
        self.assertEqual(page.locator(".field-logo").count(), 32)
        self.assertEqual(page.locator(".field-team-meta").first.inner_text(), "@user_a · 12-0 · Big Ten")
        self.assertEqual(page.locator(".field-quad-bowl .field-round-logo").count(), 4)
        self.assertEqual(page.locator(".field-quad-bowl .field-round-logo").evaluate_all(
            "els => els.map(el => el.getAttribute('src'))"),
            ["peach-bowl.png", "fiesta-bowl.png", "rose-bowl.png", "sugar-bowl.png"])
        self.assertEqual(page.locator(".field-semi .field-round-logo").count(), 2)
        self.assertEqual(page.locator(".field-championship .field-round-logo").count(), 1)
        self.assertEqual(page.locator(".semi-band-title").nth(0).inner_text(), "Peach Quad + Fiesta Quad → Orange Bowl")
        self.assertEqual(page.locator(".semi-band-title").nth(1).inner_text(), "Rose Quad + Sugar Quad → Cotton Bowl")
        self.assertEqual(page.locator(".field-wires .wire").count(), 30)
        championship = page.locator(".field-championship").bounding_box()
        lower_pairing = page.locator(".semi-band-title").nth(1).bounding_box()
        self.assertLessEqual(championship["y"] + championship["height"], lower_pairing["y"])
        cards = page.locator(".field-quad").evaluate_all(
            "els => els.map(el => ({name:el.dataset.quad, x:el.offsetLeft, y:el.offsetTop}))")
        self.assertEqual([(x["name"], x["x"]) for x in cards[:2]], [("Peach", 32), ("Fiesta", 658)])

    def test_title_game_uses_final_scores_and_dims_loser(self):
        winner = {**self.team(1, "Iowa"), "logo": "iowa.png", "points": "31"}
        loser = {**self.team(3, "Brown"), "logo": "brown.png", "points": "24", "dim": True}
        model = {"status": "2026 · Final Four · Week 16", "year": 2026, "city": "Las Vegas",
                 "quad_logo": "nc.png", "championship": {"final": True, "sides": [winner, loser],
                    "inputs": [winner, loser]}}
        page = self.page("playoff_title_card.html")
        page.evaluate("data => renderTitleCard(data)", model)
        self.assertIn("2026 · National Championship · Week 17", page.locator(".title-status").inner_text())
        self.assertEqual(page.locator(".title-team").count(), 2)
        self.assertEqual(page.locator(".title-team-logo").count(), 2)
        self.assertEqual(page.locator(".title-score").all_inner_texts(), ["31", "24"])
        self.assertEqual(page.locator(".title-team.loser").count(), 1)
        self.assertIn("Iowa", page.locator(".title-matchup").inner_text())
        model["championship"]["final"] = False
        page.evaluate("data => renderTitleCard(data)", model)
        self.assertEqual(page.locator(".title-score").all_inner_texts(), ["", ""])

    def test_production_renderer_writes_nonblank_previews_outside_output_root(self):
        from PIL import Image
        import hashlib

        quad_rows = []
        for index, name in enumerate(("Peach", "Fiesta", "Rose", "Sugar")):
            game = {"sides": [self.team(1 + index, f"Team {name}"), self.team(32, "Army")]}
            quad_rows.append({"name": name, "badge": "", "bowl_logo": "", "first": [game] * 4,
                              "sweet16": [{"inputs": []}, {"inputs": []}],
                              "final": {"inputs": [], "winner": None}, "mark": ""})
        model = {"year": 2026, "week": 13, "status": "2026 · First Round · Week 13",
                 "quads": quad_rows,
                 "semis": [{"bowl": "Orange", "logo": "", "game": {"inputs": [], "winner": None}},
                           {"bowl": "Cotton", "logo": "", "game": {"inputs": [], "winner": None}}],
                 "championship": {"inputs": [], "winner": None}, "quad_logo": "", "city": "Las Vegas"}
        with tempfile.TemporaryDirectory() as tmp:
            # Run the synchronous Playwright renderer in a fresh process. The pytest
            # suite may own an asyncio loop, which Playwright's sync API rejects.
            script = ("import json, sys; from pathlib import Path; "
                      "sys.path.insert(0, 'scripts'); import playoff_cards as cards; "
                      "cards.render(json.loads(sys.argv[1]), out_dir=Path(sys.argv[2]))")
            subprocess.run([sys.executable, "-c", script, json.dumps(model), tmp],
                           cwd=ROOT, check=True, capture_output=True, text=True)
            outputs = list(Path(tmp).glob("*.png"))
            self.assertEqual(len(outputs), 6)
            hashes = []
            for output in outputs:
                with Image.open(output) as image:
                    self.assertEqual(image.size, (1080, 1350))
                    self.assertGreater(len(set(image.convert("RGB").getdata())), 1)
                hashes.append(hashlib.sha256(output.read_bytes()).hexdigest())
            self.assertEqual(len(set(hashes)), 6)

