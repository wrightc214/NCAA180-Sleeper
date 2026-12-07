import re
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import postseason_preview as preview  # noqa: E402


def test_draft_card_headers_show_source_weeks(monkeypatch):
    _, cfg = preview.ps.config()
    team = {"LeagueID": "1", "RosterID": "1", "Team": "Team 1", "LeagueName": "League", "Wins": 9, "Losses": 2, "BidType": "At-Large"}
    standings = pd.DataFrame([team])
    monkeypatch.setattr(preview.ps, "standings", lambda year: standings)
    monkeypatch.setattr(preview.ps, "league_short", lambda: {})
    monkeypatch.setattr(preview.ps, "rank_ties", lambda rows: (rows, None, None))
    monkeypatch.setattr(preview, "colors", lambda: {})
    monkeypatch.setattr(preview.bp, "team", lambda *args: "")
    monkeypatch.setattr(preview.bp, "bowl_logo", lambda name: "")

    tiers = cfg["bowls"]["tiers"]
    assert {tier["week"] for tier in tiers} == {13, 14, 15, 16}
    drafts = {
        "field": standings,
        "bowls": pd.DataFrame([
            dict(team, GameID=f"bowl-{i}", BowlName=tier["bowls"][0]["name"], Week="99", DrawSeed="1")
            for i, tier in enumerate(tiers)
        ]),
    }
    nit = [("nit_GS1", "Opening Groups", "13"), ("nit_GS2", "Qualifier Groups", "14")]
    for tag, stage, week in nit:
        drafts[tag] = pd.DataFrame([dict(team, Stage=stage, Week=week, GameID="nit-A", DrawSeed="1")])

    sections, _ = preview.cards(2026, drafts)
    headers = [
        f'<h2>Playoff field <small>DRAFT · week {cfg["playoff"]["first_week"]} · 1 teams</small></h2>',
        *[
            f'<h2>{tier["name"]} <small>DRAFT · week {tier["week"]}</small></h2>'
            for tier in tiers
        ],
        *[f'<h2>NIT · {stage} <small>DRAFT · week {week}</small></h2>' for _, stage, week in nit],
    ]
    assert len(sections) == len(headers)
    for section, header in zip(sections, headers):
        assert header in section


def test_published_cards_use_locked_pairings_and_fill_final_scores(monkeypatch, tmp_path):
    import postseason_published_cards as published

    _, cfg = preview.ps.config()
    tier = next(tier for tier in cfg["bowls"]["tiers"] if tier["week"] == 13)
    stage = cfg["nit"]["group_stage_1"]["name"]
    teams = [
        {"LeagueID": "1", "RosterID": str(i), "Team": f"Team {i}", "LeagueName": "League",
         "Wins": 7, "Losses": 4, "PointsFor": 1000}
        for i in (1, 2)
    ]
    rows = []
    for rnd, name, week, games in [
        ("Bowl", "Bowl", "13", [("2026-BOWL-X", tier["bowls"][0]["name"])]),
        ("NIT", stage, "13", [(f"2026-NIT-GS1-{letter}", f"Group {letter}") for letter in "ABCDEFGHIJKLMNOPQRSTUVW"]),
    ]:
        for gid, label in games:
            rows.extend(dict(team, Year="2026", Round=rnd, Stage=name, Week=week, GameID=gid,
                             BowlName=label, Status="Pending", Points="", DrawSeed="1") for team in teams)

    season = pd.DataFrame(rows, columns=preview.ps.COLUMNS, dtype=object).fillna("")
    path = tmp_path / "Postseason_Season.csv"
    season.to_csv(path, index=False)
    original = path.read_bytes()
    monkeypatch.setattr(preview.ps, "SEASON_FILE", str(path))
    monkeypatch.setattr(preview.ps, "standings", lambda year: pd.DataFrame(teams))
    monkeypatch.setattr(preview.ps, "completed_weeks", lambda year: [13])
    monkeypatch.setattr(preview.ps, "week_points", lambda year, week: {("1", "1"): (127.5, 128), ("1", "2"): (103, 104)})
    monkeypatch.setattr(published.nit, "weekly", lambda year: {})
    monkeypatch.setattr(preview.ps, "league_short", lambda: {})
    monkeypatch.setattr(preview, "colors", lambda: {})
    monkeypatch.setattr(preview.bp, "team", lambda team, *args: team["Team"])
    monkeypatch.setattr(preview.bp, "bowl_logo", lambda name: "")

    pairings = published.published(2026)
    draft, _ = preview.cards(2026, {"nit_GS1": pairings["nit_opening-groups"]})
    assert "<b>Opening Groups · Group A</b>" in draft[0]
    assert "DRAFT · week 13" in draft[0]
    assert "bk-row lose" not in draft[0] and "<b>127.50</b>" not in draft[0]  # drafts: pairings only

    published.fill_results(2026, pairings)
    manifest = []
    sections, actions = preview.cards(2026, pairings, draft=False, manifest=manifest)
    assert not actions
    assert len(sections) == 3
    for section in sections:
        assert "DRAFT" not in section
        assert "<small>week 13</small>" in section
        # same card as the Postseason page (bracket.game_card, task 5.39): winner full colour, loser dimmed
        assert re.search(r'class="bk-row win"[^>]*>.*?<b>Team 1</b>.*?<span class="bk-pt"><b>127.50</b>', section, re.S)
        assert re.search(r'class="bk-row lose"[^>]*>.*?<b>Team 2</b>.*?<span class="bk-pt"><b>103.00</b>', section, re.S)
    assert 'id="bowls-opening"' in sections[0]
    assert 'id="nit-opening-groups-1"' in sections[1]
    assert "<b>Opening Groups · Group A</b>" in sections[1]
    assert 'Groups A–L' in sections[1]
    assert 'id="nit-opening-groups-2"' in sections[2]
    assert 'Groups M–W' in sections[2]
    assert [(entry["png"], entry["weeks"], entry["leagues"]) for entry in manifest] == [
        ("bowls-opening.png", [13], ["1"]),
        ("nit-opening-groups-1.png", [13], ["1"]),
        ("nit-opening-groups-2.png", [13], ["1"]),
    ]
    assert path.read_bytes() == original
