"""Scoring and archive regression tests. Synthetic fixtures stay in memory."""
import json
import sys
from fractions import Fraction
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import conference_cup as cup


def test_game_scoring_deduplication_and_format(monkeypatch):
    monkeypatch.chdir(ROOT)
    a, b, c = ("1", "1"), ("1", "2"), ("2", "1")
    events = [
        cup.Game("Playoff", 13, "First Round", (a, b), a),
        cup.Game("Playoff", 17, "National Championship", (a, c), c),
        cup.Game("Bowl", 14, "Bowl", (a, b), b),
        cup.Game("NIT", 13, "Pod Stage", (b, c), c, group=True),
        cup.Game("NIT", 14, "Final", (b, c), b),
        cup.Game("NIT", 15, "Semifinal", (a, c), None, final=False),
    ]
    points = cup.settings()["points"]
    totals, distinct, invalid = cup.scoring_events(events + [events[0]], {"1": "A", "2": "B"}, points)
    assert len(distinct) == 6 and invalid == 0
    assert totals["A"] == {"playoff_advance": 1, "bowl_victory": 1, "nit_wildcard": 1,
                            "postseason_win": 2, "nit_title": 1}
    assert totals["B"] == {"national_title": 3, "postseason_win": 2, "nit_advance": 1, "nit_group_win": 1}


def test_historical_group_awards_and_conference_membership(monkeypatch):
    monkeypatch.chdir(ROOT)
    membership = cup.index_membership()
    assert len(membership[2019]) == 11
    assert "American" in membership[2019].values()
    assert "Southland" in membership[2020].values()
    assert "Southland" not in membership[2021].values()
    assert "Ohio Valley" not in membership[2020].values()
    assert "Ohio Valley" in membership[2021].values()
    games = cup.archive_games(2020)
    qualifiers = [game for game in games if game.other_qualifiers]
    assert len(qualifiers) == 15
    assert all(game.group and game.final and len(game.other_qualifiers) == 1 for game in qualifiers)
    assert len([game for game in games if game.event == "NIT" and game.stage == "Semifinal"
                and not game.group and len(game.teams) == 4]) == 2
    assert len([game for game in cup.archive_games(2021) if game.group and len(game.teams) == 2]) == 4


def test_regular_winners_uses_season_league_ids_and_deduplicates_both_sides():
    first = dict(Year="2031", Week="1", LeagueID="10", RosterID="1", OpponentLeagueID="20",
                 OpponentRosterID="1", Outcome="Win")
    second = dict(first, LeagueID="20", OpponentLeagueID="10", Outcome="Loss")
    fixtures = [
        first, first, second,
        dict(first, Week="2", Outcome="Tie"),
        dict(first, Week="3", OpponentLeagueID="10", OpponentRosterID="2"),
        dict(first, Week="12"),
        dict(first, Year="2030"),
    ]
    assert list(cup.regular_winners(2031, 11, 11, {"10": "Old A", "20": "Old B"}, fixtures)) == ["Old A"]
    assert list(cup.regular_winners(2031, 11, 0, {"10": "Old A", "20": "Old B"}, fixtures)) == []


def test_delayed_all_play_keeps_regular_interleague_points(monkeypatch):
    monkeypatch.chdir(ROOT)
    config = cup.settings()
    config["postseason_only_through"] = 2020
    config["all_play"]["first_season"] = 2021
    membership = cup.index_membership()
    extra_matchups = []
    for year in (2019, 2020, 2021):
        league, opponent = sorted(membership[year])[:2]
        extra_matchups.append(dict(Year=str(year), Week="1", LeagueID=league, RosterID="1",
                                   OpponentLeagueID=opponent, OpponentRosterID="1", Outcome="Win"))

    original = cup.read_rows

    def with_interleague_results(path):
        yield from original(path)
        if path.name == "Matchups_Historic.csv":
            yield from extra_matchups

    monkeypatch.setattr(cup, "read_rows", with_interleague_results)
    baseline = cup.calculate(config)["annual"]
    config["all_play"]["first_season"] = 2022
    delayed = cup.calculate(config)["annual"]

    winner = membership[2021][extra_matchups[2]["LeagueID"]]
    row = next(row for row in delayed[2021]["rows"] if row["conference"] == winner)
    original_row = next(row for row in baseline[2021]["rows"] if row["conference"] == winner)
    assert row["points"]["regular_win"] == original_row["points"]["regular_win"] == config["points"]["regular_win"]
    assert original_row["all_play"] is not None
    assert row["ap_points"] == 0
    assert row["all_play"] is None
    assert not delayed[2021]["provisional"]
    for year in (2019, 2020):
        assert delayed[year] == baseline[year]
        assert delayed[year]["ap_weeks"] == 0
        assert all(row["points"]["regular_win"] == row["ap_points"] == 0 for row in delayed[year]["rows"])


def test_all_play_ties_signed_points_and_missing_week():
    a, b, c, d = ("1", "1"), ("1", "2"), ("2", "1"), ("2", "2")
    scores = {a: 10, b: 11, c: 11, d: 12}
    rate, weeks = cup.all_play([scores, {a: 12}], {"1": "A", "2": "B"}, set(scores))
    assert weeks == 1
    assert rate == {"A": Fraction(1, 8), "B": Fraction(7, 8)}
    signed = [12 * 15 * (p - Fraction(1, 2)) for p in rate.values()]
    assert signed[0] < 0 < signed[1] and sum(signed) == 0


def test_prestige_normalizes_weights_and_excludes_provisional_seasons(monkeypatch):
    monkeypatch.chdir(ROOT)
    config = cup.settings()["prestige"]

    def fixture(provisional, **values):
        return {"provisional": provisional, "rows": [
            {"conference": conference, "coefficient": value} for conference, value in values.items()
        ]}

    annual = {2019: fixture(False, A=2), 2020: fixture(True, A=900, B=100),
              2022: fixture(False, A=5, B=6), 2023: fixture(True, A=-99)}
    snapshots = cup.prestige(annual, config)
    assert list(snapshots) == [2019, 2022]
    assert snapshots[2019][0]["grade"] == "B−"  # Equal anchors use the midpoint.
    assert cup.season_weight(2022, 2019, 3) == 0.5
    by_name = {row["conference"]: row for row in snapshots[2022]}
    assert by_name["A"]["coefficient"] == 4
    assert by_name["A"]["previous_grade"] == "B−"
    assert by_name["A"]["change"] == 2
    assert by_name["B"]["coefficient"] == 6
    assert by_name["B"]["previous_grade"] is None
    assert "score" not in by_name["B"]


def test_linear_interpolation_and_grade_boundaries(monkeypatch):
    monkeypatch.chdir(ROOT)
    config = cup.settings()["prestige"]
    assert cup.percentile([0, 10, 20, 30], 0.10) == pytest.approx(3)
    assert cup.percentile([0, 10, 20, 30], 0.90) == pytest.approx(27)
    thresholds = list(config["grades"].items())
    for index, (letter, minimum) in enumerate(thresholds):
        assert cup.grade(minimum, thresholds) == letter
        below = thresholds[index + 1][0] if index + 1 < len(thresholds) else "F"
        assert cup.grade(minimum - 0.0001, thresholds) == below
    assert cup.grade(130, thresholds) == "A+"
    assert cup.grade(-8, thresholds) == "F"


def test_backfill_matches_reference_and_repeats(monkeypatch):
    monkeypatch.chdir(ROOT)
    config = cup.settings()
    # Backfill the archived years independently of the current week and current club membership.
    output = cup.calculate(config)
    assert json.dumps(output) == json.dumps(cup.calculate(config))
    reference = {
        2019: ("Big East", 3.027462),
        2020: ("ACC", 2.098011),
        2021: ("Ohio Valley", 3.234167),
        2022: ("Pac-12", 2.616667),
        2023: ("Ohio Valley", 2.711667),
        2024: ("Pac-12", 3.655833),
        2025: ("Wild", 2.920833),
    }
    for year, (winner, coefficient) in reference.items():
        season = output["annual"][year]
        assert not season["provisional"]
        assert season["ap_weeks"] == 11
        assert sum(row["ap_points"] for row in season["rows"]) == pytest.approx(0, abs=1e-12)
        leader = season["rows"][0]
        assert leader["conference"] == winner
        assert leader["coefficient"] == pytest.approx(coefficient, abs=0.000417)
    assert [(row["conference"], row["grade"]) for row in output["prestige"][2025][:3]] == [
        ("Pac-12", "A+"), ("Wild", "A−"), ("Ohio Valley", "B+"),
    ]
    grades_2025 = {row["conference"]: row["grade"] for row in output["prestige"][2025]}
    assert grades_2025["Big Ten"] == "B"
    assert grades_2025["Mountain West"] == "C+"
    # When an archive is missing, its year still appears with provisional Cup results.
    original = cup.archive_games
    monkeypatch.setattr(cup, "archive_games", lambda year: [] if year == 2021 else original(year))
    missing = cup.calculate(config)
    assert missing["annual"][2021]["provisional"]
    assert 2021 not in missing["prestige"]
