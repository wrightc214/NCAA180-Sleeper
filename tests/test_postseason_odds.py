"""postseason_odds: the fast selection rules must match the real engine (bowl_projection.project) on
the same results, and the simulation must respect the field sizes (2026-11-07)."""
import contextlib
import io
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
os.chdir(os.path.join(os.path.dirname(__file__), ".."))
import _postseason_common as ps  # noqa: E402
import bowl_projection as bp  # noqa: E402
import postseason_odds as po  # noqa: E402


def key(t):
    return (str(t["LeagueID"]), str(t["RosterID"]).replace(".0", ""))


class FastRulesMatchEngine(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.year = ps.current_season()
        # Valid only while CCG week is unplayed: once it is final, bowl_projection keeps the REAL CCG
        # outcomes, while the fast rules still pick CCG winners by season average (the odds are no
        # longer published then; Selection Watch takes over).
        if ps.ccg_week() in ps.completed_weeks(cls.year):
            raise unittest.SkipTest(f"{cls.year} CCG week is final: engine uses real CCG results")
        with contextlib.redirect_stdout(io.StringIO()):
            cls.P = bp.project(cls.year)
            cls.F = po.deterministic(cls.year)

    def test_playoff_field(self):
        self.assertEqual(self.F["Playoff"], {key(t) for t in self.P["field"]})

    def test_auto_bids(self):
        self.assertEqual(self.F["aq"], {key(t) for t in self.P["field"] if str(t["BidType"]).startswith("Auto")})

    def test_bowl_pool(self):
        self.assertEqual(self.F["Bowl"], {key(t) for t in self.P["pool"]})

    def test_prestige_and_marquee(self):
        tier = {}
        for b, x, y in self.P["games"]:
            tier.setdefault(b["tier"], set()).update({key(x), key(y)})
        self.assertEqual(self.F["Prestige"], tier.get("Prestige Bowls", set()))
        self.assertEqual(self.F["Marquee"], tier.get("Marquee Bowls", set()))


class Simulation(unittest.TestCase):
    def test_sizes_and_totals(self):
        with contextlib.redirect_stdout(io.StringIO()):
            out = po.build(ps.current_season(), sims=300, seed=1, write=False)
        t = out["teams"]
        tot = lambda c: sum(x[c] for x in t)  # noqa: E731
        self.assertAlmostEqual(tot("Playoff"), 32, delta=0.01)
        self.assertAlmostEqual(tot("Natty"), 1, delta=0.01)
        self.assertAlmostEqual(tot("Prestige"), 10, delta=0.01)
        for x in t:  # every team lands in exactly one of Playoff / Bowl / NIT
            self.assertAlmostEqual(x["Playoff"] + x["Bowl"] + x["NIT"], 1, delta=0.001)
            self.assertLessEqual(x["Prestige"] + x["Marquee"], x["Bowl"] + 2e-4)  # 3 columns each rounded to 4 dp (±0.00005)
            for c, f in x["flags"].items():  # a proof never contradicts the runs
                self.assertEqual(x[c], 1.0 if f == "clinched" else 0.0, (x["Team"], c, f))

    def test_unfiltered_team_swings_include_subthreshold_and_both_sides(self):
        teams = [
            {"Team": "Alpha", "League": "ACC", "LeagueID": "L", "RosterID": "1", "flags": {}},
            {"Team": "Beta", "League": "ACC", "LeagueID": "L", "RosterID": "2", "flags": {"Playoff": "out", "Bowl": "out"}},
        ]
        outcome = {"a_win": 500, "n": 1000,
                   "a_Playoff_w": 100, "a_Playoff_l": 90, "a_Postseason_w": 180, "a_Postseason_l": 160,
                   "b_Playoff_w": 30, "b_Playoff_l": 30, "b_Postseason_w": 60, "b_Postseason_l": 60}
        rows = po.team_swing_rows({"upcoming": [0], "lev": {0: outcome}, "games": [(11, 0, 1)]}, teams)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["outcome"], "Postseason")  # larger swing wins over playoff swing
        self.assertEqual(rows[0]["swing"], 0.04)
        self.assertEqual(rows[1]["swing"], 0.0)
        self.assertEqual(rows[1]["status"], "out")

    def test_team_swing_is_unavailable_when_conditional_sample_is_too_small(self):
        teams = [
            {"Team": "Alpha", "League": "ACC", "LeagueID": "L", "RosterID": "1", "flags": {}},
            {"Team": "Beta", "League": "ACC", "LeagueID": "L", "RosterID": "2", "flags": {}},
        ]
        row = po.team_swing_rows({"upcoming": [0], "lev": {0: {"a_win": 999, "n": 1000}},
                                 "games": [(11, 0, 1)]}, teams)[0]
        self.assertEqual(row["status"], "unavailable")
        self.assertIsNone(row["with_win"])


if __name__ == "__main__":
    unittest.main()


class NoGamesLeft(unittest.TestCase):
    def test_simulation_runs_with_no_regular_season_games_left(self):
        """After the last regular-season week, `games` is empty (regression: IndexError on Nov 24)."""
        orig = po.inputs
        def empty(year):
            r = list(orig(year))
            r[5] = []
            return tuple(r)
        po.inputs = empty
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                po.simulate(ps.current_season(), sims=50, seed=1)
        finally:
            po.inputs = orig
