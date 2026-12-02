import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import postseason_preview as preview  # noqa: E402


def test_draft_card_headers_show_source_weeks(monkeypatch):
    _, cfg = preview.ps.config()
    team = {"LeagueID": "1", "RosterID": "1", "Wins": 9, "BidType": "At-Large"}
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
