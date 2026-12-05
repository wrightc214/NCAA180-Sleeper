"""Task 5.31: the weekly awards post is always the week that just finished (postseason included)."""
import json
import os
from pathlib import Path
import sys

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
os.chdir(ROOT)  # both scripts read repo-relative paths at import

import discord_post as dp  # noqa: E402
import weekly_report as wr  # noqa: E402

LEAGUE = "https://discord.com/api/webhooks/1/league"
ALERT = "https://discord.com/api/webhooks/2/alert"


# ---------------------------------------------------------------- discord_post
@pytest.fixture
def post(tmp_path, monkeypatch):
    """Run discord_post.main() in an empty site; returns (run(finished, built, png_week), sent)."""
    for d in ("reports/data", "work", "data"):
        (tmp_path / d).mkdir(parents=True)
    (tmp_path / "reports/latest.png").write_bytes(b"png")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(dp.lcfg, "season", lambda: 2026)
    for k, v in {"DISCORD_WEBHOOK_TEAM_STATS": LEAGUE, "DISCORD_WEBHOOK_LM_PRIVATE_DATA": ALERT,
                 "DISCORD_CONTACT_ID": "42", "FAILED": "", "PNG_STATUS": "success", "RUN_URL": ""}.items():
        monkeypatch.setenv(k, v)
    sent = []
    monkeypatch.setattr(dp, "send", lambda url, content, ids, png: sent.append((url, content, png)))

    def run(finished, built=(), png_week=None):
        monkeypatch.setenv("FINISHED_WEEK", str(finished))
        for w in built:
            (tmp_path / f"reports/data/week-{w:02d}.json").write_text("{}")
        if png_week is not None:
            (tmp_path / "work/latest_png_week.txt").write_text(str(png_week))
        dp.main()
    return run, sent, tmp_path


def ledger(tmp_path):
    return pd.read_csv(tmp_path / "data/DiscordWeeklyPosts.csv", dtype=str)


def test_posts_the_finished_week(post):
    run, sent, tmp = post
    run(13, built=(11, 12, 13), png_week=13)
    assert [s[0] for s in sent] == [LEAGUE]
    assert "Week 13 Awards" in sent[0][1]
    assert ledger(tmp)[["Week", "Status"]].values.tolist() == [["13", "posted"]]


def test_finished_week_not_built_is_held_and_never_falls_back(post):
    run, sent, tmp = post
    run(13, built=(11, 12), png_week=12)
    assert [s[0] for s in sent] == [ALERT]  # nothing to the league
    alert = sent[0][1]
    assert "Week 13 awards not built" in alert and "Week 13 Awards" in alert and "Week 12 Awards" not in alert
    assert sent[0][2] is False  # last week's image isn't attached to the alert
    assert not (tmp / "data/DiscordWeeklyPosts.csv").exists()
    print(alert)  # the held-post alert text (PR description)


def test_image_from_an_older_week_is_held(post):
    run, sent, _ = post
    run(13, built=(12, 13), png_week=12)
    assert [s[0] for s in sent] == [ALERT]
    assert "Week 13 awards not built" in sent[0][1]


def test_rerun_after_posting_posts_nothing(post):
    run, sent, tmp = post
    run(13, built=(13,), png_week=13)
    run(13, built=(13,), png_week=13)
    assert [s[0] for s in sent] == [LEAGUE]
    assert len(ledger(tmp)) == 1


def test_never_posts_below_the_ledger(post):
    run, sent, tmp = post
    (tmp / "data/DiscordWeeklyPosts.csv").write_text("Year,Week,PostedAt,Status\n2026,14,x,posted\n")
    run(13, built=(13,), png_week=13)
    assert [s[0] for s in sent] == [ALERT]
    assert "older than week 14" in sent[0][1]


def test_week_skipped_late_is_never_posted(post):
    run, sent, tmp = post
    (tmp / "data/DiscordWeeklyPosts.csv").write_text("Year,Week,PostedAt,Status\n2026,12,x,skipped (late)\n")
    run(12, built=(12,), png_week=12)
    assert sent == []


def test_repo_ledger_skips_week_12():
    d = pd.read_csv(ROOT / "data/DiscordWeeklyPosts.csv", dtype=str)
    assert d[(d["Year"] == "2026") & (d["Week"] == "12")]["Status"].tolist() == ["skipped (late)"]


# ---------------------------------------------------------------- weekly_report
@pytest.fixture(scope="module")
def season():
    m = wr.load()
    return m, wr.inputs(m)


def test_week_12_builds_from_real_games_only(season):
    m, (sc, mx, pos, gp) = season
    d = wr.week_data(m, sc, mx, pos, 12, gp)
    assert d["phase"] == "ccg" and "top32" not in d and "unbeaten" not in d
    a = d["awards"]
    for k in ("blowout", "closest", "badbeat", "lucky"):
        assert a[k]["Game"].endswith("Championship"), (k, a[k])
    aw = pd.read_csv(ROOT / "data/WeeklyAwards_Season.csv")
    aw = aw[(aw["Year"] == 2026) & (aw["Week"] == 12)].set_index("Award")["Value"]
    assert a["high"]["P"] == aw["HighestScore"] and a["low"]["P"] == aw["LowestScore"]
    assert a["closest"]["Margin"] == aw["ClosestGame"] and a["blowout"]["Margin"] == aw["BiggestBlowout"]
    assert a["badbeat"]["P"] == aw["BadBeat"] and a["lucky"]["P"] == aw["LuckyWin"]
    assert a["bench"]["Bench"] == aw["BenchTragedy"]


def _row(lid, rid, p, opp=None, olid=None, pa=None, outcome=None, team=None):
    return {"Year": "2026", "LeagueID": lid, "LeagueName": f"L{lid}", "Week": 13, "RosterID": rid,
            "OwnerID": "o", "OwnerName": f"own{lid}{rid}", "OpponentRosterID": opp, "OpponentLeagueID": olid,
            "Outcome": outcome, "P": p, "PA": pa, "Team": team or f"T{lid}{rid}", "OppTeam": None, "Lg": f"L{lid}"}


def test_week_13_game_awards_ignore_fictional_and_nit_rows():
    m = pd.DataFrame([
        _row("A", "1", 150.0, "1", "B", 140.0, "Win", "Iowa"),       # real playoff game (cross-league)
        _row("B", "1", 140.0, "1", "A", 150.0, "Loss", "Army"),
        _row("C", "1", 99.0, None, None, None, "Win", "NITGroup"),    # NIT group: result, no opponent
        _row("D", "1", 260.0, "2", "D", 10.0, "Win", "Fiction"),      # Sleeper's fictional pairing (no game)
        _row("D", "2", 10.0, "1", "D", 260.0, "Loss", "Fiction2"),
    ])
    m.loc[0, "OppTeam"], m.loc[1, "OppTeam"] = "Army", "Iowa"
    names = {("A", "1", 13): "Peach Quad · First Round", ("B", "1", 13): "Peach Quad · First Round",
             ("C", "1", 13): "NIT Opening Groups"}
    d = wr.post_week_data(m, None, None, {}, 13, None, names)
    a = d["awards"]
    assert d["games"] == 1
    for k in ("blowout", "closest", "lucky"):
        assert a[k]["Team"] == "Iowa" and a[k]["Game"] == "Peach Quad · First Round"
    assert a["badbeat"]["Team"] == "Army"
    assert a["high"]["Team"] == "Fiction" and a["high"]["Game"] == ""  # score awards: every team
    assert a["low"]["Team"] == "Fiction2" and a["low"]["Opp"] == ""


def test_playoff_games_named_by_quad():
    names = wr.game_names(2026)
    p = pd.read_csv(ROOT / "data/Postseason_Season.csv", dtype=str)
    one = p[(p["Year"] == "2026") & (p["Round"] == "Playoff") & (p["Seed"] == "1")].iloc[0]
    assert names[(one.LeagueID, one.RosterID, int(one.Week))] == "Peach Quad · First Round"
    ccg = p[(p["Year"] == "2026") & (p["Round"] == "CCG")].iloc[0]
    assert names[(ccg.LeagueID, ccg.RosterID, 12)] == f"{ccg.Stage} Championship"


def test_postseason_page_has_no_playoff_rank(season):
    m, (sc, mx, pos, gp) = season
    d = wr.week_data(m, sc, mx, pos, 12, gp)
    tpl = open(ROOT / wr.TEMPLATE, encoding="utf-8").read()
    html = wr.render(d, [12], {}, tpl, "now", {}, {}, year=2026)
    assert "Playoff Rank" not in html and "Unbeaten" not in html and "Winless" not in html
    assert "{{" not in html and "Week 12 awards" in html and "Big Sky Championship" in html


def test_regular_season_week_unchanged(season):
    m, (sc, mx, pos, gp) = season
    d = wr.week_data(m, sc, mx, pos, 11, gp)
    committed = json.loads((ROOT / "reports/data/week-11.json").read_text(encoding="utf-8"))
    assert json.loads(json.dumps(d)) == committed


def test_postseason_weeks_need_awards_and_respect_finished_week(season, monkeypatch):
    m, _ = season
    monkeypatch.setattr(wr, "finished_weeks", lambda year: list(range(1, 19)))
    monkeypatch.delenv("FINISHED_WEEK", raising=False)
    assert wr.completed_weeks(m, awarded={12})[-1] == 12
    assert 13 not in wr.completed_weeks(m, awarded={12})
    monkeypatch.setenv("FINISHED_WEEK", "11")
    assert wr.completed_weeks(m, awarded={12})[-1] == 11


# ---------------------------------------------------------------- week_gate finished_week
@pytest.mark.parametrize("event, state, expected", [
    ("schedule", ("2026", 13, "regular"), "12"),
    ("workflow_dispatch", ("2026", 13, "regular"), "12"),   # manual `post` release needs it too
    ("schedule", ("2026", 19, "regular"), ""),              # past postseason_end_week
    ("workflow_dispatch", ("2027", 1, "post"), ""),         # NFL playoffs: no NCAA 180 week
])
def test_gate_writes_finished_week(tmp_path, monkeypatch, event, state, expected):
    import week_gate
    out = tmp_path / "out.txt"
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    monkeypatch.setenv("GITHUB_EVENT_NAME", event)
    monkeypatch.delenv("AS_SCHEDULED", raising=False)
    monkeypatch.setattr(sys, "argv", ["week_gate.py", "check"])
    monkeypatch.setattr(week_gate, "state", lambda: state)
    monkeypatch.setattr(week_gate, "last", lambda: ("2026", 12))
    monkeypatch.setattr(week_gate, "not_ready", lambda season, done: ([], []))
    monkeypatch.setattr(week_gate, "_finished", None)
    week_gate.main()
    assert f"finished_week={expected}\n" in out.read_text()
