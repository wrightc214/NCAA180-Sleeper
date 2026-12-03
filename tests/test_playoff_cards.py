"""Playoff card data contract, bracket routing and color rules (task 5.35)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import league_config as lcfg
import playoff_cards as cards
import postseason_page
from playoff_bracket import bracket_order


def league_id(seed):
    return str(1000 + (seed - 1) % 15)


def bracket_rows(final_through=0):
    """A deterministic complete 32-team bracket whose highest remaining seed wins."""
    order = bracket_order(32)
    teams = {seed: {"Year": "2026", "LeagueID": league_id(seed), "RosterID": str(seed),
                    "Seed": str(seed), "Team": {7: "Middle Tennessee State", 13: "Hawaii", 20: "UNLV"}.get(seed, f"Team {seed}"),
                    "LeagueName": "NCAA BIG TEN",
                    "OwnerName": "DISPLAY NAME MUST NEVER APPEAR"}
             for seed in range(1, 33)}
    out, current = [], [[teams[order[i]], teams[order[i + 1]]] for i in range(0, 32, 2)]
    for round_no in range(1, 6):
        next_teams = []
        for game_no, pair in enumerate(current, 1):
            final = round_no <= final_through
            winner = min(pair, key=lambda t: int(t["Seed"]))
            for team in pair:
                out.append({**team, "Round": "Playoff", "Stage": lcfg.cfg()["postseason"]["playoff"]["rounds"][round_no - 1],
                            "Week": str(12 + round_no), "GameID": f"2026-PO-R{round_no}-G{game_no:02d}",
                            "PlayoffRound": str(round_no), "Status": "Final" if final else "Pending",
                            "Outcome": ("Win" if team is winner else "Loss") if final else "Pending",
                            "Points": "140" if team is winner else "80" if final else ""})
            next_teams.append(winner)
        if len(next_teams) == 1:
            break
        current = [[next_teams[i], next_teams[i + 1]] for i in range(0, len(next_teams), 2)]
    return out


def input_data(final_through=0, week=13):
    postseason = bracket_rows(final_through)
    postseason += [
        {"Year": "2026", "Round": "CCG", "LeagueID": league_id(1), "RosterID": "1",
         "Status": "Final", "Outcome": "Win"},
        {"Year": "2026", "Round": "CCG", "LeagueID": league_id(2), "RosterID": "2",
         "Status": "Final", "Outcome": "Loss"},
    ]
    regular = [{"Year": "2026", "LeagueID": league_id(seed), "RosterID": str(seed),
                "Wins": "10", "Losses": "1"} for seed in range(1, 33)]
    colors = [{"Team": "Team 8", "Primary": "#8C1D40", "Secondary": "#FFC627"},
              {"Team": "Team 25", "Primary": "#70002E", "Secondary": "#ED8B00"}]
    handles = {(league_id(seed), str(seed)): f"user_{seed}" for seed in range(1, 33)}
    return cards.build_model(2026, week, postseason, regular, colors, handles,
                             team_logo=lambda team, background: f"logo/{team}.png")


def test_postseason_bracket_records_include_only_played_ccg_and_playoff_games(tmp_path, monkeypatch):
    monkeypatch.setattr(postseason_page.ps, "current_season", lambda: 2026)
    standings = tmp_path / "standings.csv"
    standings.write_text(
        "Year,LeagueID,RosterID,Wins,Losses,Ties\n"
        "2026,1001,1,10,1,0\n"
        "2026,1002,2,9,2,0\n",
        encoding="utf-8",
    )
    games = [{
        "event": "CCG", "final": True,
        "teams": [
            {"LeagueID": "1001", "RosterID": "1", "Win": True},
        ],
    }, {
        "event": "Playoff", "final": False,
        "teams": [{"LeagueID": "1002", "RosterID": "2", "Win": False}],
    }]
    records = postseason_page.bracket_record_map(2026, games, standings)
    assert records[("1001", "1")] == {"wins": 11, "losses": 1, "ties": 0}
    assert records[("1002", "2")] == {"wins": 9, "losses": 2, "ties": 0}

    games[1] = {"event": "Playoff", "final": True,
                "teams": [{"LeagueID": "1002", "RosterID": "2", "Win": True}]}
    records = postseason_page.bracket_record_map(2026, games, standings)
    assert records[("1002", "2")] == {"wins": 10, "losses": 2, "ties": 0}


def test_2026_and_2027_quarter_bowls_and_semifinal_pairing():
    q26, s26 = cards.quarter_and_semifinal_bowls(2026)
    q27, s27 = cards.quarter_and_semifinal_bowls(2027)
    assert q26 == ["Peach Bowl", "Fiesta Bowl", "Rose Bowl", "Sugar Bowl"]
    assert cards.semifinal_pairings(q26, s26) == [
        {"bowl": "Orange Bowl", "quads": ["Peach Bowl", "Fiesta Bowl"]},
        {"bowl": "Cotton Bowl", "quads": ["Rose Bowl", "Sugar Bowl"]},
    ]
    assert q27 == ["Rose Bowl", "Sugar Bowl", "Orange Bowl", "Cotton Bowl"]
    assert cards.semifinal_pairings(q27, s27) == [
        {"bowl": "Peach Bowl", "quads": ["Rose Bowl", "Sugar Bowl"]},
        {"bowl": "Fiesta Bowl", "quads": ["Orange Bowl", "Cotton Bowl"]},
    ]


def test_seed_order_and_same_league_game_are_preserved():
    model = input_data()
    expected = bracket_order(32)
    assert [[int(side["seed"]) for game in quad["first"] for side in game["sides"]]
            for quad in model["quads"]] == [expected[i:i + 8] for i in (0, 8, 16, 24)]
    rows = bracket_rows()
    h13 = next(r for r in rows if r["PlayoffRound"] == "1" and r["Seed"] == "13")
    unlv = next(r for r in rows if r["PlayoffRound"] == "1" and r["Seed"] == "20")
    h13["LeagueID"] = unlv["LeagueID"] = "same-league"
    h13["RosterID"], unlv["RosterID"] = "13", "20"
    game_rows = [r for r in rows if r["GameID"] == "2026-PO-R1-G06"]
    grouped = cards.matchup_groups(game_rows)
    assert len(grouped[1]) == 1
    assert {r["Seed"] for r in grouped[1][0]["sides"]} == {"13", "20"}
    source = bracket_rows()
    for row in source:
        if row["Seed"] in {"13", "20"}:
            row["LeagueID"] = "same-league"
    regular = [{"Year": "2026", "LeagueID": league_id(seed), "RosterID": str(seed),
                "Wins": "10", "Losses": "1"} for seed in range(1, 33)]
    handles = {(league_id(seed), str(seed)): f"user_{seed}" for seed in range(1, 33)}
    model = cards.build_model(2026, 13, source, regular, [], handles,
                              team_logo=lambda team, background: "")
    hawaii_game = next(g for g in model["quads"][1]["first"]
                       if {s["team"] for s in g["sides"]} == {"Hawaii", "UNLV"})
    assert len(hawaii_game["sides"]) == 2


def test_usernames_are_resolved_and_verified_by_sleeper_id():
    def fake_fetch(url):
        if "/rosters" in url:
            return [{"roster_id": 1, "owner_id": "123"}, {"roster_id": 2, "owner_id": "456"}]
        if url.endswith("/123"):
            return {"user_id": "123", "username": "real_handle", "display_name": "Real Name"}
        return {"user_id": "wrong-id", "username": "must_not_be_used", "display_name": "Other Name"}
    rows = [{"LeagueID": "league", "RosterID": "1", "OwnerName": "Stored Display Name"},
            {"LeagueID": "league", "RosterID": "2", "OwnerName": "Stored Display Name"}]
    result = cards.verified_usernames(rows, fetch_json=fake_fetch)
    assert result[("league", "1")] == "real_handle"
    assert result[("league", "2")] == ""


def test_record_includes_ccg_but_not_playoff_results():
    model = input_data(final_through=5, week=17)
    iowa = next(side for quad in model["quads"] for game in quad["first"]
                for side in game["sides"] if side["seed"] == 1)
    assert iowa["record"] == "11-1"
    assert iowa["conference"] == "BIG TEN"
    cornell = next(side for quad in model["quads"] for game in quad["first"]
                   for side in game["sides"] if side["seed"] == 2)
    assert cornell["record"] == "10-2"
    assert iowa["handle"] == "user_1"
    assert "DISPLAY NAME MUST NEVER APPEAR" not in str(model)


def test_published_card_source_adds_final_ccg_winner_to_week_11_record():
    postseason = bracket_rows()
    postseason.extend([
        {"Year": "2026", "Round": "CCG", "Week": "12", "LeagueID": league_id(1),
         "RosterID": "1", "Team": "Team 1", "Status": "Final", "Outcome": "Win"},
        {"Year": "2026", "Round": "Bowl", "LeagueID": league_id(1), "RosterID": "1",
         "Status": "Final", "Outcome": "Win"},
        {"Year": "2025", "Round": "CCG", "LeagueID": league_id(1), "RosterID": "1",
         "Status": "Final", "Outcome": "Win"},
    ])
    source = cards.published_card_rows(2026, postseason)
    regular = [{"Year": "2026", "LeagueID": league_id(seed), "RosterID": str(seed),
                "Wins": "11", "Losses": "0"} for seed in range(1, 33)]

    model = cards.build_model(2026, 13, source, regular, [], {},
                              team_logo=lambda team, background: "")
    winner = next(side for quad in model["quads"] for game in quad["first"]
                  for side in game["sides"] if side["seed"] == 1)
    assert winner["record"] == "12-0"


def test_advancement_and_loser_dimming_across_every_stage():
    # Round 1 winners move to Sweet 16 slots; losses remain dimmed in their original rows.
    r1 = input_data(final_through=1)
    q = r1["quads"][0]
    assert q["first"][0]["sides"][1]["dim"] is True
    assert q["sweet16"][0]["inputs"][0]["seed"] == 1
    assert q["sweet16"][0]["inputs"][1]["seed"] == 16

    # Sweet 16 winners move to the Elite 8 line; its loser is dimmed in the incoming logo slot.
    r2 = input_data(final_through=2)
    q = r2["quads"][0]
    assert q["sweet16"][0]["inputs"][0]["seed"] == 1
    assert q["sweet16"][0]["inputs"][1]["seed"] == 16
    assert q["sweet16"][0]["inputs"][1]["dim"] is True
    assert q["final"]["inputs"][0]["seed"] == 1
    assert q["final"]["inputs"][1]["seed"] == 8

    # Elite 8 winners feed their configured semifinal; losing quarterfinal logo dims.
    r3 = input_data(final_through=3, week=15)
    assert r3["semis"][0]["game"]["inputs"][0]["seed"] == 1
    assert r3["quads"][0]["final"]["sides"][1]["dim"] is True

    # Semifinal winners feed the title slot and the defeated semifinal logo dims.
    r4 = input_data(final_through=4, week=16)
    assert r4["championship"]["inputs"][0]["seed"] == 1
    assert r4["semis"][0]["game"]["inputs"][1]["dim"] is True

    # The champion logo fills the championship slot.
    r5 = input_data(final_through=5, week=17)
    assert r5["championship"]["winner"]["seed"] == 1


def test_week_15_switches_to_road_card_elite_eight_rows():
    assert input_data(week=15)["road_mode"] == "elite8"
    assert input_data(week=16)["road_mode"] == "advancement"
    assert sum(len(q["final"]["sides"]) for q in input_data(week=15)["quads"]) == 8


def test_card_manifest_exposes_weeks_and_league_targets():
    model = input_data(week=13)
    leagues = [{"Year": "2026", "LeagueID": str(1000 + i)} for i in range(15)]
    manifest = cards.card_manifest(model, leagues)
    assert len(manifest["cards"]) == 6
    field = next(card for card in manifest["cards"] if card["id"] == "playoff-field")
    assert field["weeks"] == [13]
    assert len(field["leagues"]) == 15
    road = next(card for card in manifest["cards"] if card["id"] == "road-to-the-title")
    assert road["weeks"] == [13, 14, 15, 16, 17]
    assert len(road["leagues"]) == 15
    quads = [card for card in manifest["cards"] if card["id"].startswith("quad-")]
    assert len(quads) == 4
    for quad in quads:
        assert quad["weeks"] == [13, 14]
        assert 1 <= len(quad["leagues"]) <= 8


def test_lower_seed_uses_secondary_for_similar_primary_colors():
    teams = {"Team 8": {"background": "#8C1D40", "text": "#FFC627",
                        "primary": "#8C1D40", "secondary": "#FFC627"},
             "Team 25": {"background": "#70002E", "text": "#ED8B00",
                         "primary": "#70002E", "secondary": "#ED8B00"}}
    sides = [{"seed": 8, "team": "Team 8"}, {"seed": 25, "team": "Team 25"}]
    paired = cards.apply_matchup_colors(sides, teams)
    assert paired[0]["background"] == "#8C1D40"
    assert paired[1]["background"] == "#ED8B00"


def test_light_primary_uses_dark_team_palette_text():
    southern = cards.colors_for_rows([{
        "Team": "Southern", "Primary": "#69B3E7", "Secondary": "#FFC72C",
    }])["Southern"]
    assert southern["background"] == "#69B3E7"
    assert southern["text"] == "#003049"


def test_unpublished_field_does_not_render_a_draft_card():
    assert cards.build_model(2026, 13, [], [], [], {}) is None


def test_app_export_manifest_uses_quad_then_elite_8_exports():
    leagues = [{"Year": "2026", "LeagueID": str(1000 + i)} for i in range(15)]
    week14 = cards.app_export_manifest(input_data(week=14), leagues)
    assert week14["rendered_week"] == 14
    assert len(week14["cards"]) == 4
    assert all(card["png"].startswith("app/quad-") and card["weeks"] == [14]
               for card in week14["cards"])

    week15 = cards.app_export_manifest(input_data(week=15), leagues)
    assert week15["cards"] == [{
        "id": "e8", "png": "app/elite-8-and-beyond.png", "title": "Elite 8 & Beyond",
        "weeks": [15], "leagues": [str(1000 + i) for i in range(15)],
    }]


def test_partial_published_rounds_keep_quadrant_game_numbers():
    rows = [r for r in bracket_rows(final_through=2)
            if r["PlayoffRound"] in {"1", "2"} or r["GameID"] == "2026-PO-R3-G02"]
    regular = [{"Year": "2026", "LeagueID": league_id(seed), "RosterID": str(seed),
                "Wins": "10", "Losses": "1"} for seed in range(1, 33)]
    colors = []
    handles = {(league_id(seed), str(seed)): f"user_{seed}" for seed in range(1, 33)}
    model = cards.build_model(2026, 15, rows, regular, colors, handles,
                              team_logo=lambda team, background: "")
    assert model["quads"][0]["final"]["id"] == ""
    assert model["quads"][1]["final"]["id"].endswith("G02")
