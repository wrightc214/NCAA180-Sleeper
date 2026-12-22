import sys
import unittest
import contextlib
import io
import json
import tempfile
from unittest.mock import patch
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

    def test_head_to_head_postseason_keeps_only_same_conference_pairs(self):
        def side(team, roster, score, won=False, league="NCAA ACC"):
            return {"Team": team, "RosterID": roster, "LeagueName": league,
                    "Points": score, "Win": won}

        group = {"event": "NIT", "name": "Opening Groups", "bowl": "", "group": "A",
                 "week": 13, "final": True, "teams": [
                     side("First", "1", 110), side("Second", "2", 100),
                     side("Qualifier", "1", 130, True, "NCAA SEC"),
                 ]}
        missing_score = dict(group, group="B", teams=[
            side("First", "1", None), side("Third", "3", 100),
            side("Qualifier", "1", 130, True, "NCAA SEC")])
        cup = {"event": "CCG", "name": "Conference Championship", "bowl": "", "group": "",
               "week": 12, "final": True, "id": "championship",
               "teams": [side("First", "1", 160), side("Second", "2", 150, True)]}
        with patch("postseason_page.history_games", return_value=[group, group, missing_score]), \
                patch("postseason_page.season_games", return_value=[cup]):
            lookup = C._head_to_head_postseason({2025}, [{"Year": "2026"}], 2026)
        acc = norm_league("NCAA ACC")
        self.assertEqual(set(lookup[2025]), {acc})
        pair, missing = lookup[2025][acc]
        self.assertEqual((pair["status"], pair["winner"], pair["a"]["score"], pair["b"]["score"]),
                         ("Final", None, 110, 100))
        self.assertEqual(missing["status"], "Unavailable")
        final, = lookup[2026][acc]
        self.assertEqual((final["status"], final["winner"]), ("Final", "Second"))

    def test_active_event_feed_is_team_attributed_and_conference_filtered(self):
        lookup = C._active_event_lookup()
        acc = lookup.get((2026, norm_league("NCAA ACC")), [])
        self.assertTrue(any(event["name"] == "The Guillotine" for event in acc))
        self.assertFalse(any(event["name"] == "Triad Cup" for events in lookup.values() for event in events))
        self.assertFalse(any(event["name"] == "Champions League" for events in lookup.values() for event in events))
        self.assertTrue(all("team" in event and "roster" in event for event in acc))
        self.assertTrue(all("manager" not in event and "owner" not in event for event in acc))

    def _write_event_fixture(self, root, filename, payload):
        folder = Path(root) / "2026"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / filename
        path.write_text(json.dumps(payload), encoding="utf-8")
        return str(Path(root) / "*" / "*.json")

    def test_active_event_visibility_uses_each_matching_nav_item(self):
        with tempfile.TemporaryDirectory() as root:
            feed_glob = self._write_event_fixture(root, "guillotine.json", {
                "season": 2026, "teams": [{"league": "NCAA ACC", "r": "1", "team": "ACC Team"}],
            })
            self._write_event_fixture(root, "dwight.json", {
                "season": 2026, "entrants": [{"league": "NCAA ACC", "roster_id": "2", "team": "ACC Team 2"}],
            })
            self._write_event_fixture(root, "champions-league.json", {
                "season": 2026, "cup_name": "Triad Cup", "teams": [{"league": "NCAA ACC", "roster": "3", "team": "ACC Team 3"}],
            })
            nav_path = Path(root) / "nav.json"
            nav_path.write_text(json.dumps({"rows": {"special": {"items": [
                {"href": "special.html"},
                {"href": "dwight-fight.html", "state": "hidden-dev"},
                {"href": "cl-standings.html", "state": "visible"},
            ]}}}), encoding="utf-8")

            lookup = C._active_event_lookup(str(nav_path), feed_glob)

        events = [event for rows in lookup.values() for event in rows]
        self.assertEqual({event["name"] for event in events}, {"The Guillotine", "Triad Cup"})
        self.assertFalse(any(event["name"] == "Dwight Fight" for event in events))

    def test_active_event_feed_without_nav_item_fails_closed_and_warns(self):
        with tempfile.TemporaryDirectory() as root:
            feed_glob = self._write_event_fixture(root, "dwight.json", {
                "season": 2026, "entrants": [{"league": "NCAA ACC", "roster_id": "2", "team": "ACC Team 2"}],
            })
            nav_path = Path(root) / "nav.json"
            nav_path.write_text(json.dumps({"rows": {"special": {"items": []}}}), encoding="utf-8")
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                lookup = C._active_event_lookup(str(nav_path), feed_glob)

        self.assertEqual(lookup, {})
        self.assertIn("dwight.json", output.getvalue())

    def test_active_events_are_attached_to_their_season_payload(self):
        acc = norm_league("NCAA ACC")
        marker = [{"name":"Example event", "status":"active", "roster":"1", "team":"ACC team", "detail":"Alive"}]
        _, pages = C.build_payload(self.rows, current_year=2026, active_events={(2025,acc):marker})
        season = next(s for s in pages["ncaa-acc"]["seasons"] if s["year"] == 2025)
        self.assertEqual(season["activeEvents"], marker)

    def test_regular_matchup_results_override_legacy_full_season_standings(self):
        acc = norm_league("NCAA ACC")
        games = [{"kind":"regular", "winner":"A", "a":{"conferenceKey":acc,"roster":"1","team":"A","score":120},
                  "b":{"conferenceKey":acc,"roster":"2","team":"B","score":110}},
                 {"kind":"regular", "winner":"B", "a":{"conferenceKey":acc,"roster":"1","team":"A","score":100},
                  "b":{"conferenceKey":acc,"roster":"2","team":"B","score":130}}]
        _, pages = C.build_payload(self.rows, current_year=2026, matchups={(2025,acc):games})
        teams = next(s for s in pages["ncaa-acc"]["seasons"] if s["year"]==2025)["teams"]
        first = next(t for t in teams if t["roster"]=="1")
        self.assertEqual((first["wins"],first["losses"],first["record"]),(1,1,"1–1"))
        self.assertEqual((first["pf"],first["pa"]),(220.0,240.0))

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

    def test_activity_payload_ranks_only_conferences_with_data_and_preserves_unavailable(self):
        acc, big10 = norm_league("NCAA ACC"), norm_league("NCAA BIG TEN")
        activity = ({(2026, acc, "1"): {"trades": 0, "transactions": 0,
                    "transactionCoverage": "available", "lineupChanges": None,
                    "lineupCoverage": "unavailable"}}, {2026},
                    {(2026, acc): {"trades": 0, "transactions": 0, "waiverAdds": 0, "freeAgentAdds": 0},
                     (2026, big10): {"trades": 3, "transactions": 8, "waiverAdds": 4, "freeAgentAdds": 5}})
        _, pages = C.build_payload(self.rows, current_year=2026, activity=activity)
        season = pages["ncaa-acc"]["seasons"][-1]
        team = next(t for t in season["teams"] if t["roster"] == "1")
        self.assertEqual(season["activity"]["tradesRank"], {"rank": 2, "denominator": 2})
        self.assertEqual(team["activity"]["trades"], 0)
        self.assertIsNone(team["activity"]["lineupChanges"])

    def test_activity_counts_ordered_slot_changes_and_dedupes_conference_trade(self):
        league_rows = pd.DataFrame([{"Year":"2025", "LeagueID":"lg", "LeagueName":"NCAA ACC",
                                    "RosterPositions":"QB,WR,BN"}])
        transactions = pd.DataFrame([
            {"Year":"2025", "LeagueName":"NCAA ACC", "Status":"complete", "Type":"free_agent",
             "RosterIDs":"[1]", "Adds":"{'p3': 1}", "Week":"4", "Created":"100"},
            {"Year":"2025", "LeagueName":"NCAA ACC", "Status":"complete", "Type":"trade",
             "RosterIDs":"[1, 2]", "Adds":"{}", "Week":"5", "Created":"200"},
        ])
        scores = pd.DataFrame([
            {"LeagueYear":"2025", "league_id":"lg", "weekNum":str(w), "roster_id":"1",
             "array_index":str(slot), "starter":player}
            for w, players in ((1, ("a", "b")), (2, ("b", "a")), (3, ("b",)) )
            for slot, player in enumerate(players, 1)
        ])
        with patch.object(C, "_read_many", side_effect=[league_rows, transactions, scores]), \
             patch.object(C, "_read", return_value=pd.DataFrame()):
            teams, years, conferences = C._activity_lookup()
        team = teams[(2025, norm_league("NCAA ACC"), "1")]
        other = teams[(2025, norm_league("NCAA ACC"), "2")]
        conf = conferences[(2025, norm_league("NCAA ACC"))]
        self.assertEqual(team["lineupChanges"], 2)
        self.assertEqual(team["lastLineupChangeWeek"], 2)
        self.assertEqual(team["freeAgentAdds"], 1)
        self.assertEqual(team["lastTransactionWeek"], 5)
        self.assertEqual(other["trades"], 1)
        self.assertEqual(conf["trades"], 1)
        self.assertEqual(conf["transactions"], 2)
        self.assertEqual(conf["freeAgentAdds"], 1)
        self.assertIn(2025, years)


if __name__ == "__main__":
    unittest.main()


class ConferenceLegendTests(unittest.TestCase):
    """Task 5.29.5 (CP-08): Conference Legend Score from the Managers page's manager-season points."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        d = Path(self.dir.name)
        cols = "Year,OwnerID,Manager,LeagueName,RosterID,Team,W,L,T,G,PF,Legend,Finish,LineupSkill"
        rows = [
            "2024,100,alpha,NCAA ACC,1,Clemson,9,2,0,11,1,30,,",   # alpha runs Clemson, then leaves
            "2025,200,bravo,NCAA ACC,1,Clemson,8,3,0,11,1,20,,",   # bravo takes over Clemson
            "2025,300,charlie,NCAA ACC,2,Duke,6,5,0,11,1,50,,",
            "2026,300,charlie,NCAA ACC,2,Duke,6,5,0,11,1,0,,",
            "2025,100,alpha,NCAA SEC,4,Alabama,10,1,0,11,1,40,,",  # alpha's SEC points never count for the ACC
        ]
        (d / "seasons.csv").write_text(cols + "\n" + "\n".join(rows) + "\n")
        (d / "managers.csv").write_text("OwnerID,Manager,Legend\n100,alpha,70\n300,charlie,50\n200,bravo,20\n")
        self.L = C.legend_lookup(d / "seasons.csv", d / "managers.csv")
        self.acc = self.L[norm_league("NCAA ACC")]

    def test_team_score_follows_the_franchise_through_manager_changes(self):
        teams = {t["roster"]: t for t in self.acc["teams"]}
        self.assertEqual(teams["1"]["score"], 50.0)          # alpha 30 + bravo 20
        self.assertEqual(teams["1"]["seasons"], 2)
        # Tied franchises share a rank (1, 1); national rank counts every franchise, SEC included.
        self.assertEqual((teams["1"]["conferenceRank"], teams["2"]["conferenceRank"]), (1, 1))
        self.assertEqual(teams["1"]["nationalRank"], 1)
        self.assertEqual(self.acc["nationalTeams"], 3)

    def test_manager_score_counts_only_this_conference_with_career_national_rank(self):
        managers = {m["manager"]: m for m in self.acc["managers"]}
        self.assertEqual(managers["alpha"]["score"], 30.0)   # SEC's 40 left out
        self.assertEqual(managers["alpha"]["nationalRank"], 1)  # career 70 is first nationally
        self.assertEqual(managers["alpha"]["lastSeason"], 2024)
        self.assertEqual([m["manager"] for m in self.acc["managers"]], ["charlie", "alpha", "bravo"])
        self.assertEqual([m["conferenceRank"] for m in self.acc["managers"]], [1, 2, 3])

    def test_conference_totals_for_the_comparison_hub(self):
        self.assertEqual(self.acc["total"], 100.0)
        self.assertEqual(self.acc["totalRank"], 1)
        self.assertEqual(self.L[norm_league("NCAA SEC")]["totalRank"], 2)
        self.assertEqual(self.acc["throughSeason"], 2026)

    def test_missing_source_gives_no_legend(self):
        self.assertEqual(C.legend_lookup(Path(self.dir.name) / "nope.csv"), {})


class InterconferencePostseasonTests(unittest.TestCase):
    """CP-10 (5.29.7): interconference postseason records reuse the Conference Cup's game set."""

    def test_classification_matches_the_cup_head_to_head_set(self):
        import conference_cup as cup
        game = lambda event, stage, teams, group=False: cup.Game(event, 14, stage, tuple(sorted(teams)), None, group)
        self.assertTrue(cup.interconference(game("Bowl", "Bowl", [("a", "1"), ("b", "2")])))
        self.assertFalse(cup.interconference(game("Bowl", "Bowl", [("a", "1"), ("a", "2")])))  # same conference
        self.assertFalse(cup.interconference(game("NIT", "Group Stage 1", [("a", "1"), ("b", "2"), ("c", "3")], True)))
        # 2020's four-team NIT semifinals are not group-flagged but have no single opponent.
        self.assertFalse(cup.interconference(game("NIT", "Semifinals", [("a", "1"), ("b", "2"), ("c", "3"), ("d", "4")])))
        self.assertEqual(C._postseason_category(game("Playoff", "Third Place Game", [("a", "1"), ("b", "2")])), "bowl")
        self.assertEqual(C._postseason_category(game("Playoff", "Sweet 16", [("a", "1"), ("b", "2")])), "cfp")
        self.assertEqual(C._postseason_category(game("NIT", "Final", [("a", "1"), ("b", "2")])), "nit")

    def test_payload_links_opponents_and_keeps_unpublished_seasons_unavailable(self):
        rows = pd.DataFrame([
            {"Year": 2025, "LeagueID": "acc", "LeagueName": "NCAA ACC", "RosterID": "1", "Wins": "8", "Losses": "3",
             "Ties": "0", "PointsFor": "1300", "PointsAgainst": "1200"},
            {"Year": 2026, "LeagueID": "acc", "LeagueName": "NCAA ACC", "RosterID": "1", "Wins": "8", "Losses": "3",
             "Ties": "0", "PointsFor": "1300", "PointsAgainst": "1200"},
            {"Year": 2025, "LeagueID": "sec", "LeagueName": "NCAA SEC", "RosterID": "4", "Wins": "9", "Losses": "2",
             "Ties": "0", "PointsFor": "1400", "PointsAgainst": "1100"},
        ])
        acc, sec, gone = norm_league("NCAA ACC"), norm_league("NCAA SEC"), norm_league("NCAA GONE")
        game = {"week": 14, "event": "Bowl", "stage": "Bowl", "category": "bowl", "status": "Final", "result": "win",
                "roster": "1", "team": "Clemson", "opponentKey": sec, "opponentLeagueName": "NCAA SEC",
                "opponentRoster": "4", "opponentTeam": "Alabama", "pf": 150.5, "pa": 120.0}
        orphan = game | {"opponentKey": gone, "opponentLeagueName": "NCAA GONE", "result": "loss", "pf": None}
        index, pages = C.build_payload(rows, current_year=2026, display={acc: "ACC", sec: "SEC"},
                                       interconference={2025: {acc: [game, orphan]}})
        by_year = {s["year"]: s for s in pages["ncaa-acc"]["seasons"]}
        linked, unlinked = by_year[2025]["interconferencePostseason"]
        self.assertEqual((linked["opponentSlug"], linked["opponentName"]), ("ncaa-sec", "SEC"))
        self.assertNotIn("opponentKey", linked)
        self.assertEqual((unlinked["opponentSlug"], unlinked["opponentName"]), (None, "Gone"))
        self.assertIsNone(unlinked["pf"])  # missing score stays missing, never zero
        self.assertIsNone(by_year[2026]["interconferencePostseason"])  # unpublished season: unavailable
        sec_2025 = pages["ncaa-sec"]["seasons"][0]
        self.assertEqual(sec_2025["interconferencePostseason"], [])  # covered season, no games

    def test_published_records_match_cup_postseason_wins(self):
        import conference_cup as cup
        import league_config as lcfg
        archive = sorted(int(p.stem) for p in Path("data/postseason").glob("20*.json"))
        self.assertTrue(archive, "needs the published postseason archive")
        games = C._interconference_postseason(max(archive) + 1)
        cfg = cup.settings()
        result = cup.calculate(cfg)
        key_for = {v: k for k, v in lcfg.league_display().items()}
        for year in archive:
            rows = [r for conf in games[year].values() for r in conf]
            final = [r for r in rows if r["status"] == "Final"]
            self.assertEqual(sum(r["result"] == "win" for r in final), sum(r["result"] == "loss" for r in final))
            for side in final:  # every game is listed once for each conference, mirrored
                mirror = [r for r in games[year][side["opponentKey"]]
                          if (r["week"], r["roster"], r["opponentRoster"]) == (side["week"], side["opponentRoster"], side["roster"])]
                self.assertEqual(len(mirror), 1, (year, side))
                self.assertNotEqual(mirror[0]["result"], side["result"])
                self.assertEqual((mirror[0]["pf"], mirror[0]["pa"]), (side["pa"], side["pf"]))
            if year == 2020:
                continue  # the Cup also credits 2020's four-team NIT semifinals; they have no head-to-head record
            for cup_row in result["annual"][year]["rows"]:
                conf = norm_league(key_for.get(cup_row["conference"], cup_row["conference"]))
                wins = sum(r["result"] == "win" for r in games[year].get(conf, []))
                self.assertEqual(wins * cfg["points"]["postseason_win"], cup_row["points"]["postseason_win"],
                                 (year, cup_row["conference"]))


class SeasonHistoryAndRecordBookTests(unittest.TestCase):
    """CP-11 (5.29.8) season history data and CP-12 (5.29.9) record book filter."""

    def test_record_book_applies_the_records_page_filter(self):
        def row(rank, value, lgs, shown, n=2, cat="Highest score", scope=""):
            return {"Category": cat, "Rank": rank, "Value": value, "Year": 2025, "Team": "T" + value, "Owner": "u",
                    "League": lgs.split("|")[0], "Detail": "", "Dagger": False, "Live": False, "Lgs": lgs,
                    "Shown": shown, "N": n, "Scope": scope}
        data = {"season": 2026, "sections": [
            {"id": "single", "title": "Single game", "lists": [{"title": "Highest score", "rows": [
                row(1, "200", "SEC", True), row(2, "190", "ACC", True), row("", "180", "ACC", False),
                row("", "170", "SEC", False), row("", "160", "SEC", False)]}]},
            {"id": "milestones", "title": "First to the mark", "lists": [{"title": "Milestones", "rows": [
                row("25 wins", "25 wins", "", True, 0, "Milestone"), row("25 wins", "25 wins", "", False, 0, "Milestone", "SEC")]}]},
        ]}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "lists.json"
            path.write_text(json.dumps(data))
            book = C.record_book(path)
        sec = book["SEC"]
        highest = sec["conference"][0]
        self.assertEqual([r["Value"] for r in highest["rows"]], ["200", "170"])  # first N=2 of the same ranking
        self.assertEqual([r["Rank"] for r in highest["rows"]], [1, 2])  # renumbered as the Records page does
        self.assertEqual(sec["conference"][1]["title"], "Milestones")  # scoped milestone list
        self.assertEqual(len(sec["conference"][1]["rows"]), 1)
        self.assertEqual([(r["Value"], r["Rank"]) for l in sec["national"] for r in l["rows"]], [("200", 1)])
        self.assertEqual(book["ACC"]["national"][0]["rows"][0]["Rank"], 2)  # national rank kept
        self.assertEqual(C.record_book(Path(tmp) / "missing.json"), {})

    def test_top25_counts_use_the_final_poll(self):
        top = C._top25_lookup()
        if not top:
            self.skipTest("no poll data")
        by_year = {}
        for (year, _norm), value in top.items():
            by_year.setdefault(year, []).append(value)
        for year, values in by_year.items():
            self.assertEqual(len({v["poll"] for v in values}), 1, year)
            self.assertLessEqual(sum(v["count"] for v in values), 30, year)  # 25 ranked, plus any ties
            self.assertGreaterEqual(sum(v["count"] for v in values), 25, year)
        self.assertEqual(by_year[2025][0]["poll"], "Final")

    def test_legend_by_season_sums_to_the_total(self):
        legend = C.legend_lookup()
        if not legend:
            self.skipTest("no Legend data")
        for norm, conf in legend.items():
            self.assertAlmostEqual(sum(conf["bySeason"].values()), conf["total"], delta=0.5, msg=norm)

    def test_national_baseline_and_shared_chart_css(self):
        rows = pd.DataFrame([
            {"Year": 2025, "LeagueID": "a", "LeagueName": "NCAA ACC", "RosterID": "1", "Wins": "8", "Losses": "3",
             "Ties": "0", "PointsFor": "1100", "PointsAgainst": "1000"},
            {"Year": 2025, "LeagueID": "s", "LeagueName": "NCAA SEC", "RosterID": "1", "Wins": "5", "Losses": "6",
             "Ties": "0", "PointsFor": "1320", "PointsAgainst": "1000"},
        ])
        index, _ = C.build_payload(rows, current_year=2025)
        self.assertEqual(index["national"][2025]["ppg"], 110.0)  # 2,420 points over 22 games
        self.assertIsNone(index["national"][2025]["transactionsPerTeam"])  # no coverage: unavailable, not zero
        from team_pages import chart_css
        css = chart_css()
        self.assertIn(".tm-chart .series-line.s2", css)
        self.assertIn("--s1", css)
        self.assertNotIn("body:is", css)


class DraftsAndComparisonTests(unittest.TestCase):
    """CP-14 (5.29.11) draft boards and CP-15 (5.29.12) Comparison hub data."""

    def test_postseason_achievements_add_up_each_completed_season(self):
        archive = sorted(int(p.stem) for p in Path("data/postseason").glob("20*.json"))
        if not archive:
            self.skipTest("needs the published postseason archive")
        out = C._postseason_achievements(max(archive) + 1)
        for year in archive:
            rows = out[year].values()
            total = lambda key: sum(r[key] for r in rows)  # noqa: E731
            self.assertEqual(total("nationalTitles"), 1, year)
            self.assertEqual(total("nitTitles"), 1, year)
            self.assertEqual(total("titleGame"), 2, year)
            self.assertEqual(total("finalFour"), 4, year)

    def test_draft_boards_follow_the_team_page_loader(self):
        boards = C._draft_boards()
        if not boards:
            self.skipTest("no draft data")
        for (year, norm), items in boards.items():
            for board in items:
                overall = [p["overall"] for p in board["picks"]]
                self.assertEqual(overall, sorted(overall), (year, norm))
                self.assertTrue(all(p["roster"] for p in board["picks"]))
            self.assertEqual([b["label"] for b in items], sorted((b["label"] for b in items), key=lambda l: l != "Rookie draft"))
        sheets = [b for items in boards.values() for b in items if b["source"] == "sheet"]
        self.assertTrue(sheets and all(b["label"] == "Rookie draft" for b in sheets))

    def test_future_picks_and_roster_map_counts_are_not_hard_coded(self):
        picks = C._future_picks()
        for rows in picks.values():
            self.assertEqual(len({(r["season"], r["round"], r["original"]) for r in rows}), len(rows))
        import roster_map
        self.assertNotIn("15 conferences", roster_map.MAP_BODY)
        self.assertIn("{{CONFERENCES}} conferences · {{TEAMS}} teams", roster_map.MAP_BODY)

    def test_comparison_uses_the_page_payloads(self):
        rows = pd.DataFrame([
            {"Year": 2025, "LeagueID": "a", "LeagueName": "NCAA ACC", "RosterID": "1", "Wins": "8", "Losses": "3",
             "Ties": "0", "PointsFor": "1100", "PointsAgainst": "1000"},
        ])
        index, pages = C.build_payload(rows, current_year=2025)
        hub = C._comparison(pages, {2025: {norm_league("NCAA ACC"): {"nationalTitles": 1, "nitTitles": 0, "bowlWins": 2,
                                                                      "playoffTeams": 3, "finalFour": 1, "titleGame": 1}}}, 2026)
        season = hub[0]["seasons"][2025]
        self.assertEqual((season["members"], season["pf"], season["games"], season["nationalTitles"]), (1, 1100.0, 11, 1))
        self.assertIsNone(season["icWins"])  # no published interconference data: unavailable, not zero
        hub = C._comparison(pages, {}, 2026)
        self.assertNotIn("nationalTitles", hub[0]["seasons"][2025])  # season without results: no zeros
