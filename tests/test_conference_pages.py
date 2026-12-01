import sys
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import conference_pages as C
from team_pages import norm_league


class ConferencePayloadTests(unittest.TestCase):
    def setUp(self):
        self.rows = pd.DataFrame([
            {"Year": 2025, "LeagueID": "old-acc", "LeagueName": "NCAA ACC", "RosterID": "1", "Wins": "8", "Losses": "3", "Ties": "0", "PointsFor": "0", "PointsAgainst": "1400"},
            {"Year": 2025, "LeagueID": "old-acc", "LeagueName": "NCAA ACC", "RosterID": "2", "Wins": "4", "Losses": "7", "Ties": "0", "PointsFor": "1200", "PointsAgainst": "1300"},
            {"Year": 2026, "LeagueID": "new-acc", "LeagueName": "NCAA ACC", "RosterID": "1", "Wins": "7", "Losses": "4", "Ties": "0", "PointsFor": "1500", "PointsAgainst": "1450"},
            {"Year": 2026, "LeagueID": "new-acc", "LeagueName": "NCAA ACC", "RosterID": "2", "Wins": "3", "Losses": "8", "Ties": "0", "PointsFor": "1000", "PointsAgainst": "1400"},
            {"Year": 2024, "LeagueID": "retired", "LeagueName": "NCAA SOUTHERN TEST", "RosterID": "1", "Wins": "6", "Losses": "5", "Ties": "0", "PointsFor": "1250", "PointsAgainst": "1220"},
        ])

    def test_variable_membership_and_retired_conference_are_preserved(self):
        index, pages = C.build_payload(
            self.rows, current_year=2026,
            display={norm_league("NCAA ACC"): "ACC", norm_league("NCAA SOUTHERN TEST"): "Southern Test"},
        )
        self.assertEqual(index["currentSeason"], 2026)
        self.assertEqual(index["seasons"], [2024, 2025, 2026])
        self.assertEqual(len(index["conferences"]), 2)
        acc = pages["ncaa-acc"]
        self.assertEqual([s["members"] for s in acc["seasons"]], [2, 2])
        self.assertEqual(acc["seasons"][0]["teams"][0]["record"], "8–3")
        retired = pages["ncaa-southern-test"]
        self.assertFalse(retired["conference"]["active"])
        self.assertEqual(retired["seasons"][0]["members"], 1)

    def test_zero_and_unavailable_metrics_remain_distinct(self):
        index, pages = C.build_payload(
            self.rows, current_year=2026,
            max_points={(2025, norm_league("NCAA ACC"), "1"): 1000},
        )
        acc_2025 = pages["ncaa-acc"]["seasons"][0]["teams"]
        first = next(team for team in acc_2025 if team["roster"] == "1")
        self.assertEqual(first["pf"], 0.0)
        self.assertEqual(first["efficiency"], 0.0)
        second = next(team for team in acc_2025 if team["roster"] == "2")
        self.assertIsNone(second["maxPf"])
        self.assertIsNone(second["efficiency"])

    def test_standings_ranks_and_titles_are_keyed_to_conference_and_franchise(self):
        key = (2026, norm_league("NCAA ACC"), "1")
        index, pages = C.build_payload(
            self.rows, current_year=2026,
            ranks={key: 14},
            trophy_counts={norm_league("NCAA ACC"): 2},
        )
        acc = pages["ncaa-acc"]
        team = acc["seasons"][-1]["teams"][0]
        self.assertEqual(team["rank"], 14)
        self.assertEqual(acc["conference"]["nationalTitles"], 2)

    def test_postseason_status_distinguishes_completed_no_bid_and_unassigned(self):
        key = (2026, norm_league("NCAA ACC"), "1")
        _, pages = C.build_payload(
            self.rows, current_year=2026,
            postseason={key: {"label": "Conference champion", "ccgChampion": True}},
            complete_postseason_years={2025},
        )
        acc = pages["ncaa-acc"]
        current = next(t for t in acc["seasons"][-1]["teams"] if t["roster"] == "1")
        self.assertEqual(current["postseason"], "Conference champion")
        self.assertTrue(current["ccgChampion"])
        historic = next(t for t in acc["seasons"][0]["teams"] if t["roster"] == "2")
        self.assertEqual(historic["postseason"], "No postseason appearance recorded")
        current_without_result = next(t for t in acc["seasons"][-1]["teams"] if t["roster"] == "2")
        self.assertEqual(current_without_result["postseason"], "Not yet assigned")

    def test_historical_matchups_keep_franchise_identity_and_cross_conference_opponents(self):
        games = C._matchup_history()[(2025, norm_league("NCAA ACC"))]
        regular = [g for g in games if g["kind"] == "regular"]
        postseason = [g for g in games if g["kind"] == "postseason"]
        self.assertEqual(len(regular), 66)
        cross_conference = next(g for g in postseason if g["a"]["conferenceKey"] != g["b"]["conferenceKey"])
        self.assertEqual(cross_conference["a"]["team"], "Clemson")
        self.assertEqual(cross_conference["b"]["team"], "Kansas State")

    def test_current_season_and_membership_do_not_depend_on_standings_existing(self):
        acc_key = norm_league("NCAA ACC")
        new_key = norm_league("NCAA NEW CONFERENCE")
        index, pages = C.build_payload(
            self.rows, current_year=2027,
            conference_meta={
                acc_key: {"leagueName": "NCAA ACC", "name": "ACC", "seasons": [2025, 2026, 2027]},
                new_key: {"leagueName": "NCAA NEW CONFERENCE", "name": "New Conference", "seasons": [2027]},
            },
            current_members={acc_key: 12, new_key: 8},
            all_seasons=[2019, 2025, 2026, 2027],
        )
        acc = pages["ncaa-acc"]["conference"]
        new = pages["ncaa-new-conference"]["conference"]
        self.assertEqual(index["currentSeason"], 2027)
        self.assertIn(2027, index["seasons"])
        self.assertTrue(acc["active"])
        self.assertEqual(acc["currentMembers"], 12)
        self.assertTrue(new["active"])
        self.assertEqual(new["currentMembers"], 8)
        self.assertEqual(pages["ncaa-new-conference"]["seasons"], [])


if __name__ == "__main__":
    unittest.main()
