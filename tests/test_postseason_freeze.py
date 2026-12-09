"""Postseason weeks 13+: frozen per-team odds (matchups_page.write_post) -> scoreboard games (2026-11-04)."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import matchups_page as mp  # noqa: E402
import scoreboard_data as sd  # noqa: E402


class PostseasonFreeze(unittest.TestCase):
    def test_freeze_published_games_then_add_nit_without_changing_saved_odds(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        f = str(root / "post.csv")
        row = lambda gid, rnd, l, r, seed="", bowl="": {"Round": rnd, "Stage": "", "GameID": gid, "BowlName": bowl,  # noqa: E731
                                                        "PlayoffRound": "1" if rnd == "Playoff" else "", "Seed": seed,
                                                        "LeagueID": l, "RosterID": r}
        post = {"P1": [row("P1", "Playoff", "A", "1", "32"), row("P1", "Playoff", "B", "2", "1")],
                "B1": [row("B1", "Bowl", "A", "3", bowl="Rose Bowl"), row("B1", "Bowl", "B", "4", bowl="Rose Bowl")],
                "N1": [row("N1", "NIT", "A", "5"), row("N1", "NIT", "B", "6"), row("N1", "NIT", "C", "7")]}
        rows = {(l, r): {"Best": 100 + int(r), "Current": 0, "ZeroStarters": 0, "League": l}
                for l, r in [("A", "1"), ("B", "2"), ("A", "3"), ("B", "4"), ("A", "5"), ("B", "6"), ("C", "7")]}
        week = root / "week-13.json"
        with mock.patch.object(mp, "OUT_POST", f), mock.patch.object(sd, "apply_post_records", return_value=0):
            self.assertTrue(mp.write_post(2026, 13, {k: post[k] for k in ("P1", "B1")}, rows, {}, "snap"))
            original = sd.post_games(2026, 13, f)
            self.assertEqual([g["round"] for g in original], ["Playoff", "Bowl"])
            sd.dump(week, {"event": "postseason", "games": original, "projections": {"1": {"rec": 10}}})
            before = Path(f).read_bytes()
            rows[("A", "1")]["Best"] = 300
            self.assertTrue(mp.write_post(2026, 13, post, rows, {}, "snap"))
            after = Path(f).read_bytes()
            self.assertTrue(after.startswith(before))
            self.assertTrue(mp.write_post(2026, 13, post, rows, {}, "snap"))
            self.assertEqual(Path(f).read_bytes(), after)
            complete = sd.post_games(2026, 13, f)
            with mock.patch.object(sd, "rows", return_value=[]):
                sd.restamp_labels(week, 2026, 13, complete)
                exported = week.read_bytes()
                sd.restamp_labels(week, 2026, 13, complete)
                self.assertEqual(week.read_bytes(), exported)

        games = sd.post_games(2026, 13, f)
        self.assertEqual(games[:2], original)
        self.assertEqual(json.loads(exported)["games"], games)
        self.assertEqual(json.loads(exported)["projections"], {"1": {"rec": 10}})
        self.assertEqual([g["round"] for g in games], ["Playoff", "Bowl", "NIT"])
        self.assertEqual([s["Seed"] for s in games[0]["sides"]], ["1", "32"])  # seed order
        self.assertEqual(len(games[2]["sides"]), 3)
        self.assertAlmostEqual(sum(s["WinPct"] for s in games[2]["sides"]), 100, delta=0.2)
        self.assertEqual(len(after.splitlines()), 8)  # header + 7 teams, written once


if __name__ == "__main__":
    unittest.main()
