"""Task 5.39: bowls, NIT and CCG games drawn as bracket-style cards (bracket.game_card), on the
Postseason page and in the published / draft images, with the Playoff bracket left byte-identical."""
import copy
import hashlib
import os
import re
import sys

import pandas as pd
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "tests"))
os.chdir(ROOT)

import bracket as BK  # noqa: E402
import _postseason_common as ps  # noqa: E402
import postseason_page as pp  # noqa: E402
import postseason_preview as preview  # noqa: E402

SHORT = {v: k for k, v in ps.league_short().items()}


def team(name, pts=None, win=False, lid="1", rid="1"):
    return {"Team": name, "LeagueID": lid, "LeagueName": "NCAA SEC", "RosterID": rid, "Seed": "",
            "Points": pts, "Outcome": "Win" if win else "Pending", "Win": win, "Rec": "8"}


def bowl(state):
    a, b = team("Alabama", rid="1"), team("Auburn", rid="2")
    final = state == "final"
    if state != "upcoming":
        a["Points"], b["Points"] = 131.5, 99.25
    if final:
        a["Win"], a["Outcome"], b["Outcome"] = True, "Win", "Loss"
    return {"year": 2026, "event": "Bowl", "round": 0, "name": "Bowl", "week": 16, "bowl": "Rose Bowl", "group": "",
            "teams": [a, b], "final": final, "note": "", "id": "2026-BOWL-RoseBowl"}


def rows(h):
    return re.findall(r'<div class="(bk-row[^"]*)"[^>]*>.*?<b>([^<]*)</b>.*?<span class="bk-pt"><b>([^<]*)</b>', h, re.S)


# ------------------------------------------------------------------ bowl card states
@pytest.mark.parametrize("state", ["upcoming", "live", "final"])
def test_bowl_card_states(state):
    h = pp.game_card(bowl(state), {}, SHORT, {}, title="Rose Bowl", sub="Pasadena, CA")
    assert f'class="bk-card bk-gc st-{state}"' in h
    assert 'href="scoreboard.html?season=2026&amp;week=16&amp;post=2026-BOWL-RoseBowl"' in h
    assert "<b>Rose Bowl</b><small>Pasadena, CA</small>" in h and "Week 16" in h
    r = rows(h)
    assert [n for _, n, _ in r] == ["Alabama", "Auburn"]
    assert ("LIVE" in h) == (state == "live")
    if state == "upcoming":
        assert [p for _, _, p in r] == ["", ""] and "Upcoming" in h
    else:
        assert [p for _, _, p in r] == ["131.50", "99.25"]
    # the loser is dimmed only once the game is final
    assert ("lose" in r[1][0]) == (state == "final")
    assert "lose" not in r[0][0] and ("win" in r[0][0]) == (state == "final")
    assert ("data-final=1" in h) == (state == "final")


def test_bowl_card_uses_team_colour_logo_not_white_tile():
    h = pp.game_card(bowl("final"), {}, SHORT, {}, title="Rose Bowl")
    assert 'class="tm"' not in h and "bk-row" in h


# ------------------------------------------------------------------ NIT groups
def nit_groups(final_a, final_b):
    def g(letter, pts, final):
        ts = [team(f"{letter}{i}", p, lid="1", rid=f"{letter}{i}") for i, p in enumerate(pts)]
        if final:
            top = max(ts, key=lambda t: t["Points"])
            top["Win"] = True
        return {"year": 2026, "event": "NIT", "round": 0, "name": "Opening Groups", "week": 13, "bowl": "",
                "group": letter, "teams": ts, "final": final, "note": "", "id": f"2026-NIT-GS1-{letter}"}
    return [g("A", [120, 140, 100, 90], final_a), g("B", [80, 70, 60, 50], final_b)]


def card_for(G, i, monkeypatch, dogs=1):
    monkeypatch.setattr(ps, "nit_lucky_dogs", lambda *a: dogs)
    m = pp.nit_stage_marks(G, 2026)
    g = G[i]
    return pp.game_card(g, {}, SHORT, {}, title=f'Opening Groups · Group {g["group"]}', marks=m[id(g)])


def test_nit_group_winner_and_dimming_once_its_group_is_final(monkeypatch):
    G = nit_groups(True, False)
    h = card_for(G, 0, monkeypatch)
    assert "<b>Opening Groups · Group A</b>" in h and 'data-sort="score"' in h
    r = rows(h)
    assert [n for _, n, _ in r] == ["A1", "A0", "A2", "A3"]  # sorted by score
    assert '<span class="bk-tag">Winner</span>' in h
    # A0 (120) holds the one lucky-dog spot for now: provisional, not dimmed
    assert '<span class="bk-tag prov">LD</span>' in h and "Lucky dog" not in h
    assert "lose" not in r[1][0]
    assert "lose" in r[2][0] and "lose" in r[3][0]  # out: group final, no advancing spot
    # the other group is still live: nothing dimmed or tagged there
    hb = card_for(G, 1, monkeypatch)
    assert "lose" not in hb and "bk-tag" not in hb and "st-live" in hb


def test_nit_lucky_dog_final_only_when_every_group_is_final(monkeypatch):
    G = nit_groups(True, True)
    h = card_for(G, 0, monkeypatch)
    assert '<span class="bk-tag">Lucky dog</span>' in h and "prov" not in h
    hb = card_for(G, 1, monkeypatch)
    assert '<span class="bk-tag">Winner</span>' in hb and len([c for c, _, _ in rows(hb) if "lose" in c]) == 3


def test_nit_next_round_decides_who_advanced():
    m = ps.nit_marks([("A", True, [("x", 10, True), ("y", 9, False), ("z", 8, False)])], dogs=1, advanced={"x", "z"})
    assert m[("A", "x")][0] == "Winner" and m[("A", "z")] == ("Lucky dog", False, False) and m[("A", "y")][2]


# ------------------------------------------------------------------ one card function everywhere
def test_page_and_images_draw_with_the_same_card(monkeypatch):
    calls = []
    real = BK.game_card

    def spy(*a, **k):
        out = real(*a, **k)
        calls.append(out)
        return out
    monkeypatch.setattr(BK, "game_card", spy)
    page = pp.build_season(2025, [2025])
    n_page = len(calls)
    assert n_page >= 30 + 24 + 8 + 15  # bowls + NIT groups + qualifier groups + CCG at least
    for c in calls:
        assert c in page

    # images: the published bowls card for one game
    _, cfg = ps.config()
    tier = cfg["bowls"]["tiers"][0]
    teams = [{"LeagueID": "1", "RosterID": str(i), "Team": f"Team {i}", "LeagueName": "League", "Wins": 7, "Losses": 4}
             for i in (1, 2)]
    monkeypatch.setattr(preview.ps, "standings", lambda year: pd.DataFrame(teams))
    monkeypatch.setattr(preview.ps, "league_short", lambda: {})
    rows_ = [dict(t, Year="2026", Round="Bowl", Stage="Bowl", Week=str(tier["week"]), GameID="g1",
                  BowlName=tier["bowls"][0]["name"], Status="Final", Points=p, Outcome=o, DrawSeed="1")
             for t, p, o in zip(teams, ("110.5", "90"), ("Win", "Loss"))]
    secs, _ = preview.cards(2026, {"bowls": pd.DataFrame(rows_, columns=ps.COLUMNS).fillna("")}, draft=False, manifest=[])
    img = calls[n_page:]
    assert len(img) == 1 and img[0] in secs[0]
    assert re.search(r'class="bk-row lose"[^>]*>.*?<b>Team 2</b>', img[0], re.S)


# ------------------------------------------------------------------ same look as the bracket
def test_cards_use_the_bracket_pair_and_fade():
    """CW, Dec 7: fade everywhere. A card row carries the team pair as-is (site_common.team_colors,
    3.0 borderline pairs included) and the bracket's loser dim from config."""
    from poll_page import colors
    col = colors()
    h = pp.game_card(bowl("final"), col, SHORT, {}, title="Rose Bowl")
    for name in ("Alabama", "Auburn"):
        bg, fg = col[name]
        assert f'style="background:{bg};color:{fg}' in h
    d = pp.ps.config()[1]["display"]["bracket"]
    assert (f'--bk-dim:{float(d["loser_opacity"])};--bk-gray:{float(d["loser_grayscale"])};'
            f'--bk-lop:{float(d["loser_logo_opacity"])};--bk-lgray:{float(d["loser_logo_grayscale"])}') in h
    assert re.search(r'class="bk-row lose"[^>]*data-xbg=', h)  # export colours, like the bracket
    assert "opacity" not in BK.CSS_CARD and "filter" not in BK.CSS_CARD  # the fade comes from BK.CSS only


def test_loser_logo_dims_on_its_own():
    """CW, Dec 7 (C2): the losing row fades toward its surface; its logo has its own opacity / grey."""
    assert ".bk-row.lose img{opacity:var(--bk-lop,.6);filter:grayscale(var(--bk-lgray,.3))}" in BK.CSS
    lose_rule = re.search(r"\.bk-row\.lose\{[^}]*\}", BK.CSS).group(0)
    assert "opacity" not in lose_rule and "filter" not in lose_rule and "color-mix" in lose_rule
    d = pp.ps.config()[1]["display"]["bracket"]
    assert (d["loser_logo_opacity"], d["loser_logo_grayscale"]) == (0.6, 0.3)


# ------------------------------------------------------------------ Playoff unchanged
# sha256 of the Playoff bracket markup (fixed colours and clock, so data edits to team colours don't
# trip it). A deliberate Playoff change updates these with the reason in the PR. Last updated by task
# 5.39 (CW, Dec 7): the loser's logo dims on its own; the row's fade moved from opacity to colour mixing.
PLAYOFF_SHA = {
    "final": "fadc3c5e4c2526a65308a071712ff2b7ab01187d55c48a9d50d57e09dcc09312",
    "e8-live": "c51fbefa364126cd4eb6ebf713537a707ccb2aa30ed557edb89eb656e3f64e03",
    "s16-live": "f96a64ca601be24db982ae0aa2c072f7816e0398bbbb9f470734c9233fa886f5",
}
CSS_SHA = "0ce83eda839669910f1095552d2e8a3478e44adc5a6a964896549213d8864e35"


@pytest.mark.parametrize("state", sorted(PLAYOFF_SHA))
def test_playoff_bracket_output_pinned(state, monkeypatch):
    import bracket_fixture as F
    monkeypatch.setattr(BK, "now_et", lambda: "Mon Dec 7, 12:00 PM ET")
    po = F.playoff_2025(state, state != "final")
    col = {t["Team"]: ("#123456", "#ffffff") for g in po for t in g["teams"]}
    h = pp.bracket_html(copy.deepcopy(po), col, 2025, SHORT, current=state != "final")
    assert hashlib.sha256(h.encode()).hexdigest() == PLAYOFF_SHA[state]
    assert "bk-gc" not in h and "bk-tag" not in h


def test_bracket_css_unchanged():
    assert hashlib.sha256(BK.CSS.encode()).hexdigest() == CSS_SHA


# ------------------------------------------------------------------ past NIT formats
def test_past_nits_have_no_lucky_dogs_and_2020_top_two_both_win():
    """Lucky dogs start with the realigned NIT (2026). 2020's Opening Groups advanced the top 2 of each
    group: both are winners, the rest are dimmed."""
    for y in range(2019, 2026):
        nit = [g for g in pp.history_games(y) if g["event"] == "NIT"]
        marks = pp.nit_stage_marks(nit, y)
        tags = {m[0] for g in nit if len(g["teams"]) > 2 for m in marks[id(g)].values()}
        assert tags <= {"Winner", None}, (y, tags)
    g20 = [g for g in pp.history_games(2020) if g["event"] == "NIT" and g["name"] == "Opening Groups"]
    m = pp.nit_stage_marks(g20, 2020)
    for g in g20:
        assert g["final"]
        v = m[id(g)]
        assert sum(1 for x in v.values() if x[0] == "Winner") == 2
        assert sum(1 for x in v.values() if x[2]) == len(g["teams"]) - 2
