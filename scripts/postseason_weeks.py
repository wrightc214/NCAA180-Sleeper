"""Which postseason rounds a bowl/playoff/NIT week must have published before it is frozen (task 5.40).

Shared by matchups_page.py (the freeze) and scoreboard_data.py (the alarm), so both use one rule.
Weeks come from config/league.json -> postseason, never typed here:
- Playoff: playoff.first_week .. first_week + len(rounds) - 1.
- NIT: nit.group_stage_1.week, nit.group_stage_2.week, nit.bracket.first_week .. + len(rounds) - 1.
- Bowls: the bowl count is flexible and every bowl week is drawn and published at once, so before any
  bowl is published for the season every configured bowl week (bowls.tiers[].week) expects bowls;
  after that, a week expects bowls only if it has published bowl rows.
Light module (csv + json only) so the scoreboard build stays pandas-free.
"""
import csv
import json
from pathlib import Path

CONFIG = "config/league.json"
SEASON_FILE = "data/Postseason_Season.csv"
ROUNDS = ("Playoff", "Bowl", "NIT")


def _span(first, rounds):
    return set(range(int(first), int(first) + len(rounds))) if first is not None and rounds else set()


def configured_weeks(cfg=None):
    """{round: set(weeks)} from config."""
    ps = (cfg or json.loads(Path(CONFIG).read_text()))["postseason"]
    p, n, b = ps.get("playoff", {}), ps.get("nit", {}), ps.get("bowls", {})
    nit = {int(n[k]["week"]) for k in ("group_stage_1", "group_stage_2") if n.get(k, {}).get("week") is not None}
    nit |= _span(n.get("bracket", {}).get("first_week"), n.get("bracket", {}).get("rounds"))
    return {"Playoff": _span(p.get("first_week"), p.get("rounds")),
            "Bowl": {int(t["week"]) for t in b.get("tiers", []) if t.get("week") is not None},
            "NIT": nit}


def published(year, path=None):
    """{week: set(rounds)} of published Playoff/Bowl/NIT rows for one season."""
    out, path = {}, path or SEASON_FILE
    if not Path(path).exists():
        return out
    with open(path, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if str(r.get("Year")) == str(year) and r.get("Round") in ROUNDS and str(r.get("Week", "")).isdigit():
                out.setdefault(int(r["Week"]), set()).add(r["Round"])
    return out


def postseason_teams(year, week):
    """Published NCAA 180 participants as (LeagueID, RosterID) pairs, including NIT groups."""
    if not Path(SEASON_FILE).exists():
        return set()
    with open(SEASON_FILE, newline="", encoding="utf-8-sig") as f:
        return {(r["LeagueID"], r["RosterID"]) for r in csv.DictReader(f)
                if r["Year"] == str(year) and r["Week"] == str(week)
                and r["Round"] in ("CCG", *ROUNDS)}


def expected(year, week, cfg=None, path=None):
    """Rounds week `week` must have published before it can be frozen."""
    weeks, pub = configured_weeks(cfg), published(year, path)
    exp = {r for r in ("Playoff", "NIT") if week in weeks[r]}
    any_bowls = any("Bowl" in v for v in pub.values())
    if (week in weeks["Bowl"] and not any_bowls) or "Bowl" in pub.get(week, set()):
        exp.add("Bowl")
    return exp


def missing(year, week, cfg=None, path=None):
    """Expected rounds not yet published for this week (empty set = complete)."""
    return expected(year, week, cfg, path) - published(year, path).get(week, set())


def has_any(year, week, path=None):
    return bool(published(year, path).get(week))
