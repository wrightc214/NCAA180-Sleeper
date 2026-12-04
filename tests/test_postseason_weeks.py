"""Task 5.40: a postseason week freezes only when every round scheduled for it is published, and the
scoreboard build alarms when a fully published week has no frozen games."""
import csv
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import postseason_weeks as pw  # noqa: E402

CFG = json.loads((ROOT / "config" / "league.json").read_text())
COLS = ["Year", "Round", "Stage", "Week", "GameID", "LeagueID", "RosterID"]


def season_file(rows):
    f = os.path.join(tempfile.mkdtemp(), "Postseason_Season.csv")
    with open(f, "w", newline="") as h:
        w = csv.writer(h)
        w.writerow(COLS)
        for yr, rnd, wk in rows:
            w.writerow([yr, rnd, "", wk, f"{yr}-{rnd}-{wk}", "L", "1"])
    return f


class ExpectedRounds(unittest.TestCase):
    def test_configured_weeks_come_from_config(self):
        w = pw.configured_weeks(CFG)
        self.assertEqual(w["Playoff"], {13, 14, 15, 16, 17})
        self.assertEqual(w["NIT"], {13, 14, 15, 16, 17})
        self.assertEqual(w["Bowl"], {13, 14, 15, 16})

    def test_playoff_only_week_waits_for_bowls_and_nit(self):
        f = season_file([(2026, "CCG", 12), (2026, "Playoff", 13)])
        self.assertEqual(pw.missing(2026, 13, CFG, f), {"Bowl", "NIT"})

    def test_complete_week_has_nothing_missing(self):
        f = season_file([(2026, "Playoff", 13), (2026, "Bowl", 13), (2026, "NIT", 13), (2026, "Bowl", 14)])
        self.assertEqual(pw.missing(2026, 13, CFG, f), set())
        # week 14: bowls are out; the next playoff round and NIT stage are still to come
        self.assertEqual(pw.missing(2026, 14, CFG, f), {"Playoff", "NIT"})

    def test_bowl_count_is_flexible_once_bowls_publish(self):
        # bowls published for 13-15 only: week 16 no longer expects bowls
        f = season_file([(2026, "Bowl", 13), (2026, "Bowl", 14), (2026, "Bowl", 15),
                         (2026, "Playoff", 16), (2026, "NIT", 16)])
        self.assertEqual(pw.missing(2026, 16, CFG, f), set())

    def test_other_seasons_ignored(self):
        f = season_file([(2025, "Playoff", 13), (2025, "Bowl", 13), (2025, "NIT", 13)])
        self.assertFalse(pw.has_any(2026, 13, f))
        self.assertEqual(pw.missing(2026, 13, CFG, f), {"Playoff", "Bowl", "NIT"})


class FreezeWaits(unittest.TestCase):
    def test_matchups_page_freezes_nothing_until_complete(self):
        import matchups_page as mp
        out = os.path.join(tempfile.mkdtemp(), "post.csv")
        with mock.patch.object(mp, "OUT_POST", out), \
                mock.patch.object(mp, "baseline_snapshot", return_value=(13, "p.csv", "l.csv")), \
                mock.patch.object(mp.pc, "seasons", return_value=[2026]), \
                mock.patch.object(mp, "post_games", return_value={"P1": [{}]}), \
                mock.patch.object(mp.postseason_weeks, "missing", return_value={"NIT"}):
            self.assertFalse(mp.build())
        self.assertFalse(os.path.exists(out))


class ScoreboardAlarm(unittest.TestCase):
    """Fully published + no frozen games -> alarm; partly published is normal waiting."""

    def test_stuck_only_when_complete(self):
        import scoreboard_data as sd
        f = season_file([(2026, "Playoff", 13), (2026, "Bowl", 13)])
        with mock.patch.object(pw, "SEASON_FILE", f):
            self.assertFalse(sd.stuck(2026, 13, CFG))  # NIT not out yet: waiting, no alarm
            self.assertFalse(sd.stuck(2026, 15, CFG))  # nothing published for week 15
        f = season_file([(2026, "Playoff", 13), (2026, "Bowl", 13), (2026, "NIT", 13)])
        with mock.patch.object(pw, "SEASON_FILE", f):
            self.assertTrue(sd.stuck(2026, 13, CFG))

    def test_alarm_raises_only_with_stuck_weeks(self):
        import scoreboard_data as sd
        sd.alarm([])
        with self.assertRaises(SystemExit) as cm:
            sd.alarm([13])
        self.assertIn("[13]", str(cm.exception))

    def test_build_writes_index_before_alarm(self):
        src = (ROOT / "scripts" / "scoreboard_data.py").read_text()
        body = src[src.index("def build("):]
        self.assertLess(body.index('dump("data/scoreboard/index.json"'), body.index("alarm(unfrozen)"))


if __name__ == "__main__":
    unittest.main()
