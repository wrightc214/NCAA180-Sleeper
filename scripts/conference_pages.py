"""conference_pages.py -- one data-driven Conference page template.

Writes reports/conference.html and reports/data/conferences/{index,<slug>}.json.
The JSON is a normalized, season-keyed view over existing standings sources. This
first phase exposes Conference selection and season-aware regular-season standings;
later sections can extend the same payload without creating per-conference pages.
Run after standings.py and team_pages.py.
"""
import csv
import glob
import json
import os
import re
import sys
from itertools import combinations
from pathlib import Path
from urllib.parse import quote

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import league_config as lcfg  # noqa: E402
import team_names as tn  # noqa: E402
from site_common import logo_info, menu_html, page_head, team_colors  # noqa: E402
from team_pages import identity as team_identity, norm_league, rid, slug  # noqa: E402
from records_page import lg_short  # noqa: E402 (the Records page's conference short names)

STANDING_FILES = (
    "data/Standings_Historic.csv",
    "data/Standings_Season.csv",
)
RANK_FILES = ("data/Poll_Historic.csv", "data/Poll_Season.csv")
PAGE = "reports/conference.html"
COMPARISON_PAGE = "reports/conference-comparison.html"  # national Conference Comparison hub (CP-15)
DATA_DIR = "reports/data/conferences"
NAV_CONFIG = "config/nav.json"
# Active event snapshots are exposed only when their own public Event sub-row is visible.
ACTIVE_EVENT_NAV_HREF = {
    "guillotine.json": "special.html",
    "dwight.json": "dwight-fight.html",
    "champions-league.json": "cl-standings.html",
}

CSS = """
.cf-tools{display:flex;flex-wrap:wrap;align-items:center;gap:10px 16px;margin:10px 0}
.cf-tools label{display:flex;align-items:center;gap:7px;font-weight:700}
.cf-tools select{max-width:min(70vw,320px);font:600 14px var(--num);padding:6px 8px;border:1px solid var(--line);border-radius:6px;background:var(--panel);color:var(--ink)}
.cf-head{display:flex;align-items:center;gap:14px;margin:10px 0 14px;padding:14px;border-radius:12px;background:var(--cf-bg);color:var(--cf-ink)}
/* Logo sits on a white tile: league logos are drawn for light backgrounds and several vanish on their own primary (e.g. ACC on ACC blue). */
.cf-head img{width:68px;height:68px;object-fit:contain;flex:none;box-sizing:border-box;padding:6px;border-radius:10px;background:#fff}
.cf-head h1{margin:0;color:inherit;font-size:clamp(24px,7vw,38px);line-height:1.05}
.cf-head .eyebrow,.cf-head .summary{color:inherit;opacity:.9}
.cf-head .summary{display:flex;flex-wrap:wrap;gap:5px 16px;margin-top:7px;font-size:14px;font-weight:700}
.cf-jump{display:flex;flex-wrap:wrap;gap:8px;margin:10px 0 16px}
.cf-jump a{padding:6px 10px;border:1px solid var(--line);border-radius:999px;color:var(--ink);font-weight:700;text-decoration:none}
.cf-table{width:100%;min-width:0;max-width:100%;overflow-x:auto}.cf-table table{width:max-content;min-width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
#cf-page,#cf-standings{min-width:0}
.cf-table th,.cf-table td{padding:8px 9px;border-bottom:1px solid var(--line);white-space:nowrap;text-align:left}
.cf-table th{position:sticky;top:0;background:var(--panel);z-index:1}
.cf-table th button{all:unset;cursor:pointer;font-weight:700}.cf-table th button:focus-visible{outline:2px solid var(--accent)}
.cf-table th[aria-sort=ascending] button::after{content:" ▲"}.cf-table th[aria-sort=descending] button::after{content:" ▼"}
.cf-table td.n,.cf-table th.n{text-align:right}.cf-team{display:flex;align-items:center;gap:8px;padding:3px 7px;border-radius:999px;background:var(--team-bg);color:var(--team-ink);font-weight:700}
.cf-team img{width:28px;height:28px;object-fit:contain}.cf-team a{color:inherit;text-decoration:none}.cf-team a:hover{text-decoration:underline}
.cf-team.is-mine{outline:2px solid var(--accent);outline-offset:2px;border-radius:6px}
/* Scroll cue: edge shadows appear only while more columns sit off-screen. */
.cf-table{background:linear-gradient(to right,var(--panel) 30%,transparent) left/40px 100% no-repeat local,linear-gradient(to left,var(--panel) 30%,transparent) right/40px 100% no-repeat local,radial-gradient(farthest-side at 0 50%,color-mix(in srgb,var(--ink) 22%,transparent),transparent) left/14px 100% no-repeat scroll,radial-gradient(farthest-side at 100% 50%,color-mix(in srgb,var(--ink) 22%,transparent),transparent) right/14px 100% no-repeat scroll}
.cf-team-wrap{display:flex;flex-direction:column;align-items:stretch;gap:6px;max-width:100%;min-width:0}
.cf-game-side .cf-team-wrap{display:inline-flex;align-items:flex-start}
.cf-mine-tag{font:800 10px var(--num);letter-spacing:.08em;text-transform:uppercase;color:var(--accent);padding-left:4px}
.cf-note{color:var(--mute);font-size:13px}.cf-empty{padding:14px;border:1px dashed var(--line);border-radius:8px;color:var(--mute)}
.cf-activity-summary{display:flex;flex-wrap:wrap;gap:8px;margin:10px 0}.cf-activity-summary span{padding:8px 10px;border:1px solid var(--line);border-radius:8px;background:var(--panel)}
.cf-games{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,320px),1fr));gap:10px;margin:10px 0}
.cf-game{padding:12px;border:1px solid var(--line);border-radius:8px;background:var(--panel);min-width:0}
.cf-game-head{display:flex;justify-content:space-between;gap:8px;margin-bottom:8px;color:var(--mute);font-size:12px}
/* Game cards: long names wrap onto a second line instead of being cut off. */
.cf-game .cf-team a,.cf-game .cf-team>span{line-height:1.15}.cf-game .cf-team img{width:22px;height:22px}
.cf-game-sides{display:grid;grid-template-columns:minmax(0,1fr) auto minmax(0,1fr);gap:8px;align-items:center}
.cf-game-side{min-width:0}.cf-game-side:last-child{text-align:right}.cf-game-side .cf-team{display:inline-flex;max-width:100%}
.cf-game-side .cf-team a{white-space:normal;overflow-wrap:break-word}.cf-game-score{font:700 18px var(--num);white-space:nowrap}
.cf-game-side small{display:block;color:var(--mute);font-size:11px;margin-top:4px}.cf-game-mid{color:var(--mute);font-size:11px;text-align:center}
.cf-swing{border-top:1px solid var(--line);margin-top:8px;padding-top:7px;font-size:12px;color:var(--mute)}
.cf-swing-value{display:block}.cf-swing-value .up{color:var(--good,#1a7f37)}.cf-swing-value .down{color:var(--bad,#b42318)}
.cf-game-link{display:inline-block;margin-top:7px;font-size:12px;font-weight:700;color:var(--accent)}
.cf-all-controls{display:flex;flex-wrap:wrap;gap:8px 14px;align-items:center;margin:10px 0}
.cf-all-controls label{display:flex;align-items:center;gap:5px;font-size:13px;font-weight:700}
.cf-all-controls select{max-width:150px;padding:5px 7px;border:1px solid var(--line);border-radius:6px;background:var(--panel);color:var(--ink)}
.cf-all-columns{padding:6px 9px;border:1px solid var(--line);border-radius:7px;background:var(--panel)}
.cf-all-columns label{display:inline-flex;gap:5px;align-items:center;margin:4px 8px 4px 0;font-size:12px}
.cf-total{font-weight:700;background:var(--panel)}
.cf-active-events{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,300px),1fr));gap:10px;margin:10px 0}
.cf-legend-views{display:inline-flex;margin:8px 0 10px;border:1px solid var(--line);border-radius:8px;overflow:hidden}
.cf-legend-views button{border:0;background:var(--panel);color:var(--ink);padding:6px 12px;font:700 13px var(--num);cursor:pointer}
.cf-legend-views button+button{border-left:1px solid var(--line)}
.cf-legend-views button[aria-pressed="true"]{background:var(--ink);color:var(--panel)}
.cf-legend-manager{display:flex;flex-direction:column;gap:4px;min-width:0}.cf-legend-manager>strong{font-weight:700}
.cf-legend-total{font-weight:700}
#cf-legend-table abbr{text-decoration:none}
.cf-event{padding:12px;border:1px solid var(--line);border-radius:8px;background:var(--panel)}
.cf-event h3{margin:0 0 4px;font:700 20px var(--disp)}
.cf-event ul{padding-left:20px;margin:6px 0 0}
.cf-event-group{margin-top:10px}
.cf-event-group ul{padding-left:0;list-style:none}
.cf-event-group h4{margin:0;font:800 12px var(--num);letter-spacing:.08em;text-transform:uppercase;color:var(--mute)}.cf-event li{margin:4px 0}
.cf-trophy-row{display:flex;flex-wrap:wrap;align-items:center;gap:8px 14px;padding:8px;border-bottom:1px solid var(--line)}
.cf-trophy-row figure{margin:0}.cf-trophy-meta{font-size:13px}.cf-trophy-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px}
.cf-ccg-feature{display:flex;flex-wrap:wrap;align-items:center;gap:12px;padding:10px;border:1px solid var(--line);border-radius:8px;background:var(--panel);margin:10px 0}
.cf-ccg-feature figure{margin:0}
.cf-records{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,320px),1fr));gap:12px}
.cf-records article{border:1px solid var(--line);border-radius:10px;padding:10px 12px;background:var(--panel)}
.cf-records h3{font-size:14px;margin:0 0 6px}.cf-records h3 small{display:block;font-weight:400;color:var(--mute);font-size:12px}
.cf-records ol{list-style:none;margin:0;padding:0}.cf-records article{min-width:0}.cf-records li>span:nth-child(2){min-width:0;overflow-wrap:anywhere}
.cf-records li{display:grid;grid-template-columns:2.2em minmax(0,1fr) auto;gap:8px;align-items:baseline;padding:5px 0;border-top:1px solid var(--line)}
.cf-records li:first-child{border-top:0}.cf-records .k{color:var(--mute);font-variant-numeric:tabular-nums}.cf-records .v{font-weight:700;font-variant-numeric:tabular-nums;text-align:right;white-space:nowrap}
.cf-records small{display:block;color:var(--mute);font-size:12px}.cf-records .live{font-size:11px;font-weight:700;margin-left:6px;color:var(--accent)}
#cf-draft-table td:first-child,#cf-future-picks td:first-child{color:inherit;font-weight:inherit}
.cf-draft-round th{background:var(--panel);text-align:left;font-weight:800}
.cf-pos{display:inline-block;min-width:2.4em;padding:1px 6px;border:1px solid var(--line);border-radius:6px;font:700 12px var(--num,sans-serif);text-align:center}
.cf-ic-conf{display:inline-flex;align-items:center;gap:8px;font-weight:700}.cf-ic-conf img{width:32px;height:32px;object-fit:contain;background:#fff;border-radius:6px;padding:2px;box-sizing:border-box}
.cf-table tfoot td{font-weight:700}
.cf-h2h-scroll{max-height:65vh;overflow:auto;background:var(--panel)}
.cf-h2h-scroll table{border-collapse:separate;border-spacing:0}
.cf-table.cf-h2h-scroll th,.cf-table.cf-h2h-scroll td{text-align:center;padding:4px;border-right:1px solid var(--line)}
.cf-h2h-scroll thead th{z-index:2;vertical-align:top}
.cf-h2h-scroll tbody th,.cf-h2h-scroll thead th:first-child{left:0;z-index:1}
.cf-table.cf-h2h-scroll th:first-child{text-align:left}
.cf-h2h-scroll tbody th{top:auto}
.cf-h2h-scroll thead th:first-child{z-index:3;vertical-align:middle}
.cf-h2h-scroll .cf-h2h-team{display:flex;align-items:center;gap:4px;white-space:normal;min-width:112px;max-width:135px;font-size:12px}
.cf-h2h-scroll thead .cf-h2h-team{flex-direction:column;min-width:60px;max-width:72px;margin:auto}
.cf-h2h-team img{inline-size:28px;block-size:28px;object-fit:contain;flex:none}
.cf-h2h-team .cf-h2h-logo-tile{box-sizing:border-box;padding:2px;border-radius:4px;background:var(--logo-tile,#fff)}
.cf-h2h-team .cf-mine-tag{padding:0;display:block}
.cf-h2h-scroll th.cf-h2h-mine{box-shadow:inset 0 -3px var(--accent)}
.cf-h2h-scroll td.cf-h2h-mine{box-shadow:inset 0 0 0 1px var(--accent)}
.cf-h2h-scroll td[data-result="winning"]{background:color-mix(in srgb,var(--good,#1a7f37) var(--h2h-strength),var(--panel))}
.cf-h2h-scroll td[data-result="losing"]{background:color-mix(in srgb,var(--bad,#b42318) var(--h2h-strength),var(--panel))}
.cf-h2h-scroll td{font-size:12px}
.cf-h2h-scroll td button,#cf-h2h-detail button{font:inherit;color:var(--ink);background:transparent;border:1px solid var(--line);border-radius:5px;cursor:pointer}
.cf-h2h-scroll td button{width:100%;min-height:32px;padding:2px;font-weight:700}
.cf-h2h-scroll td button:focus-visible,.cf-h2h-scroll:focus-visible{outline:2px solid var(--accent);outline-offset:-2px}
#cf-h2h-detail{max-width:min(640px,calc(100vw - 32px));max-height:85vh;box-sizing:border-box;background:var(--panel);color:var(--ink);border:1px solid var(--line);border-radius:10px;padding:16px}
#cf-h2h-detail form{display:flex;justify-content:flex-end}#cf-h2h-detail button{padding:6px 10px}
#cf-h2h-detail::backdrop{background:rgba(0,0,0,.5)}
#cf-h2h-meetings ol{padding-left:22px}#cf-h2h-meetings li+li{margin-top:7px}
.snapwrap .cf-h2h-scroll{max-height:none;overflow:visible}
.snapwrap .cf-h2h-scroll th{position:static}
@media(max-width:640px){.cf-head img{width:52px;height:52px}.cf-table th,.cf-table td{padding:7px 8px}}
"""


def _read(path):
    return pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8-sig") if os.path.exists(path) else pd.DataFrame()


def _read_many(paths):
    frames = [_read(path) for path in paths]
    frames = [frame for frame in frames if not frame.empty]
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def _number(value):
    try:
        n = float(value)
        return n if pd.notna(n) else None
    except (TypeError, ValueError):
        return None


def _league_display():
    return {norm_league(full): short for full, short in lcfg.league_display().items()}


def _conference_metadata(standings):
    """Known conference seasons from league IDs, including years before standings are available."""
    league_ids = _read_many(("data/backfill/LeagueIDs_2019_2020.csv", "data/LeagueIDs_AllYears.csv"))
    display = _league_display()
    metadata = {}
    all_years = set(int(y) for y in standings["Year"].dropna().unique()) if not standings.empty else set()
    for row in league_ids.to_dict("records"):
        year = _number(row.get("Year"))
        full = str(row.get("LeagueName", "")).strip()
        if year is None or not full:
            continue
        year = int(year)
        all_years.add(year)
        norm = norm_league(full)
        item = metadata.setdefault(norm, {"leagueName": full, "name": display.get(norm, full), "seasons": set()})
        item["seasons"].add(year)
    for row in standings.to_dict("records"):
        year, full = int(float(row["Year"])), str(row["LeagueName"]).strip()
        norm = norm_league(full)
        item = metadata.setdefault(norm, {"leagueName": full, "name": display.get(norm, full), "seasons": set()})
        item["seasons"].add(year)
        all_years.add(year)
    current_year = max(all_years) if all_years else lcfg.season()
    teams = _read("data/Teams.csv")
    current_members = {}
    if not teams.empty and {"League", "Roster ID"}.issubset(teams.columns):
        team_ids = {}
        for row in teams.to_dict("records"):
            team_ids.setdefault(norm_league(row["League"]), set()).add(rid(row["Roster ID"]))
        current_members = {key: len(ids) for key, ids in team_ids.items()}
    for item in metadata.values():
        item["seasons"] = sorted(item["seasons"])
    return current_year, metadata, current_members, sorted(all_years | {current_year})


def _league_art():
    colors = {}
    with open("data/Colors - Leagues.csv", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            colors[norm_league(row.get("League"))] = row
    return colors


def _conference_identity(league_name, short, colors):
    row = colors.get(norm_league(league_name), {})
    bg, ink = team_colors(row.get("Primary"), row.get("Secondary"), row.get("Background"), row.get("Text"),
                          name=league_name, default=("#14213a", "#ffffff"))
    logo_file = os.path.join("assets", "logos", "Leagues", f"{short}.png")
    logo = "../" + logo_file if os.path.isfile(logo_file) else ""
    return {"bg": bg, "ink": ink, "logo": logo}


def _rank_lookup():
    """Latest existing BotConsensus rank by season, conference and RosterID."""
    import glob

    files = [path for pattern in RANK_FILES for path in glob.glob(pattern)]
    out = {}
    for path in files:
        frame = _read(path)
        if frame.empty or "LeagueName" not in frame or "RosterID" not in frame or "PollType" not in frame:
            continue
        frame = frame[frame["PollType"] == "BotConsensus"].copy()
        if frame.empty:
            continue
        frame["Year"] = pd.to_numeric(frame["Year"], errors="coerce")
        frame["ThroughWeek"] = pd.to_numeric(frame["ThroughWeek"], errors="coerce")
        frame["Rank"] = pd.to_numeric(frame["Rank"], errors="coerce")
        frame = frame.dropna(subset=["Year", "ThroughWeek", "Rank"])
        if frame.empty:
            continue
        frame = frame.sort_values("ThroughWeek").drop_duplicates(["Year", "LeagueName", "RosterID"], keep="last")
        for row in frame.to_dict("records"):
            out[(int(row["Year"]), norm_league(row["LeagueName"]), rid(row["RosterID"]))] = int(row["Rank"])
    return out


def _current_ccg_winners(path="data/Postseason_Season.csv"):
    """Decided conference championship games in the season feed: {(year, norm): roster}. Archived seasons
    read the CCG from their matchups; the current season's CCG lives only in this feed until archived."""
    out = {}
    for row in _read(path).to_dict("records"):
        if row.get("Round") == "CCG" and row.get("Status") == "Final" and row.get("Outcome") == "Win":
            out[(int(float(row["Year"])), norm_league(row["LeagueName"]))] = rid(row["RosterID"])
    return out


RECORD_FIELDS = ("Category", "Rank", "Value", "Year", "Team", "Owner", "League", "Detail", "Dagger", "Live", "Hover")


def record_book(path="data/Records_Lists.json"):
    """Conference-filtered record book (CP-12, task 5.29.9) from the Records page's own rankings.

    records_page.py writes every list with its conference-filter candidates; this applies the Records page's
    filter (each conference's first N of the same ranking; milestones scoped to the conference) and, separately,
    picks national top-N entries held by the conference's teams. No second record engine.
    Returns short name -> {"season", "conference": [...], "national": [...]}, or {} without the source.
    """
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {}
    shorts = {t for s in data["sections"] for l in s["lists"] for r in l["rows"]
              for t in str(r.get("Lgs", "")).split("|") if t}
    shorts |= {r["Scope"] for s in data["sections"] for l in s["lists"] for r in l["rows"] if r.get("Scope")}
    out = {}
    for short in sorted(shorts):
        conference, national = [], []
        for section in data["sections"]:
            for lst in section["lists"]:
                rows = lst["rows"]
                scope = any(r["Category"] == "Milestone" for r in rows)
                n = max((r.get("N") or 0 for r in rows), default=0)
                tagged = lambda r: short in str(r.get("Lgs", "")).split("|")  # noqa: E731
                mine = [r for r in rows if r.get("Scope") == short] if scope else [r for r in rows if tagged(r)]
                if not scope and n:
                    mine = mine[:n]
                ranked, position = [], 0
                for r in mine:
                    row = {k: r.get(k) for k in RECORD_FIELDS if r.get(k) not in (None, "")}
                    if not scope and r["Category"] != "Champion" and (isinstance(r.get("Rank"), int) or r.get("Rank") == ""):
                        position += 1
                        row["Rank"] = position  # the Records page renumbers a filtered list the same way
                    ranked.append(row)
                if ranked:
                    conference.append({"section": section["title"], "title": lst["title"], "rows": ranked})
                held = [] if scope else [{k: r.get(k) for k in RECORD_FIELDS if r.get(k) not in (None, "")}
                                         for r in rows if r.get("Shown", True) and not r.get("Scope") and tagged(r)]
                if held:
                    national.append({"section": section["title"], "title": lst["title"], "rows": held})
        out[short] = {"season": data.get("season"), "conference": conference, "national": national}
    return out


def _draft_boards():
    """Conference draft boards by season (CP-14, task 5.29.11), regrouped from the Team page's draft loader
    (team_pages.drafts: Sleeper picks plus the 2020-2021 draft sheets). {(year, norm): [board]}."""
    import team_pages as tp
    try:
        rows = tp.drafts(tp.settings(), tp.player_names())
    except FileNotFoundError:
        return {}
    boards = {}
    for key, drafts in rows.items():
        norm, roster = key.split("|", 1)
        for d in drafts:
            board = boards.setdefault((d["year"], norm), {}).setdefault(
                d["label"], {"label": d["label"], "sources": set(), "picks": []})
            board["sources"].add(d["source"])
            board["picks"] += [dict(p, roster=roster) for p in d["picks"]]
    out = {}
    for key, by_label in boards.items():
        items = []
        for board in by_label.values():
            board["picks"].sort(key=lambda p: (p["overall"], p["round"], p["pick"]))
            items.append({"label": board["label"], "source": "sheet" if "sheet" in board["sources"] else "sleeper",
                          "rounds": max(p["round"] for p in board["picks"]), "picks": board["picks"]})
        items.sort(key=lambda b: b["label"] != "Rookie draft")
        out[key] = items
    return out


def _future_picks(path="data/FuturePicks_Current.csv"):
    """Current ownership of future rookie picks by conference (draft_picks.py): {norm: [...]}."""
    out = {}
    for row in _read(path).to_dict("records"):
        out.setdefault(norm_league(row["LeagueName"]), []).append({
            "season": int(float(row["Season"])), "round": int(float(row["Round"])),
            "original": rid(row["OriginalRosterID"]), "owner": rid(row["OwnerRosterID"])})
    for rows in out.values():
        rows.sort(key=lambda r: (r["season"], r["round"], int(r["original"]) if r["original"].isdigit() else 0))
    return out


def _postseason_achievements(current_year):
    """National achievements per season and conference for the Comparison hub (CP-15), from the Conference
    Cup's game set (all Playoff/Bowl/NIT games, groups included). Final Four = the playoff round before the
    title game. A season with no published results is absent, never zero. {year: {norm: {...}}}."""
    import conference_cup as cup
    from postseason_export import league_ids

    names = {(year, league): name for (year, name), league in league_ids().items()}
    out = {}
    for year, membership in sorted(cup.index_membership().items()):
        active = year == current_year
        if not active and not (Path("data/postseason") / f"{year}.json").is_file():
            continue
        games, _ = cup.unique_games(cup.season_games(year, active), membership)
        conf = lambda team: norm_league(names.get((year, team[0]), ""))  # noqa: E731
        rows = {norm_league(name): {"playoffTeams": set(), "finalFour": set(), "titleGame": set(), "nationalTitles": 0,
                                    "nitTitles": 0, "bowlWins": 0}
                for (y, _league), name in names.items() if y == year}
        playoff = [g for g in games.values() if g.event == "Playoff"]
        title_weeks = {g.week for g in playoff if g.title}
        semi_week = max((g.week for g in playoff if title_weeks and g.week < min(title_weeks)), default=None)
        for g in games.values():
            for team in g.teams:
                row = rows.get(conf(team))
                if row is None or g.event != "Playoff":
                    continue
                row["playoffTeams"].add(team)
                if g.title:
                    row["titleGame"].add(team)
                elif g.week == semi_week:
                    row["finalFour"].add(team)
            if not (g.final and g.winner):
                continue
            row = rows.get(conf(g.winner))
            if row is None:
                continue
            if g.title:
                row["nationalTitles" if g.event == "Playoff" else "nitTitles"] += 1
            elif g.event == "Bowl" or (g.event == "Playoff" and g.stage.startswith("Third Place")):
                row["bowlWins"] += 1
        for row in rows.values():
            row["finalFour"] |= row["titleGame"]
            for key in ("playoffTeams", "finalFour", "titleGame"):
                row[key] = len(row[key])
        out[year] = rows
    return out


def _comparison(pages, achievements, current_year):
    """Per-conference, per-season figures for the national Conference Comparison hub (CP-15), built from the
    same payloads as the individual pages. Volume figures only; the page derives per-team-season rates."""
    out = []
    for slug_name, page in pages.items():
        conf = page["conference"]
        norm = norm_league(conf["leagueName"])
        seasons = {}
        for season in page["seasons"]:
            year, teams = season["year"], season["teams"]
            scored = [t for t in teams if t["pf"] is not None and (t["wins"] + t["losses"] + t["ties"])]
            ic = [g for g in (season.get("interconferencePostseason") or []) if g["status"] == "Final"]
            post = achievements.get(year, {}).get(norm) if year in achievements else None
            activity = season.get("activity") or {}
            seasons[year] = {
                "members": season["members"],
                "pf": round(sum(t["pf"] for t in scored), 2) if scored else None,
                "games": sum(t["wins"] + t["losses"] + t["ties"] for t in scored) if scored else None,
                "icWins": sum(g["result"] == "win" for g in ic) if season.get("interconferencePostseason") is not None else None,
                "icLosses": sum(g["result"] == "loss" for g in ic) if season.get("interconferencePostseason") is not None else None,
                "top25": (season.get("top25") or {}).get("count"),
                "legend": ((page.get("legend") or {}).get("bySeason") or {}).get(year),
                "transactions": activity.get("transactions") if activity.get("coverage") == "available" else None,
                **({k: post[k] for k in ("nationalTitles", "nitTitles", "bowlWins", "playoffTeams", "finalFour", "titleGame")}
                   if post else {}),
                "inProgress": year == current_year,
            }
        out.append({"slug": slug_name, "name": conf["name"], "active": conf["active"], "logo": conf.get("logo"),
                    "bg": conf.get("bg"), "ink": conf.get("ink"), "seasons": seasons})
    return sorted(out, key=lambda c: c["name"].casefold())


def _top25_lookup():
    """Teams in the national Top 25 per season and conference (CP-11). Uses the Final poll when the
    season has one, otherwise the latest weekly Top 25 (labelled as such). {(year, norm): {...}}."""
    frames = [f for f in (_read(path) for path in RANK_FILES) if not f.empty and "PollType" in f]
    if not frames:
        return {}
    polls = pd.concat(frames, ignore_index=True)
    polls = polls[polls["PollType"].isin(["Final", "Top25"])].copy()
    for col in ("Year", "ThroughWeek", "Rank"):
        polls[col] = pd.to_numeric(polls[col], errors="coerce")
    polls = polls.dropna(subset=["Year", "ThroughWeek", "Rank"])
    out = {}
    for year, rows in polls.groupby("Year"):
        final = rows[rows["PollType"] == "Final"]
        if not final.empty:
            pick, label = final[final["ThroughWeek"] == final["ThroughWeek"].max()], "Final"
        else:
            weekly = rows[rows["PollType"] == "Top25"]
            pick, label = weekly[weekly["ThroughWeek"] == weekly["ThroughWeek"].max()], "Latest"
        ranked = pick[pick["Rank"] <= 25]
        week = int(pick["ThroughWeek"].max())
        for norm in {norm_league(n) for n in rows["LeagueName"].dropna()}:
            out[(int(year), norm)] = {"count": 0, "poll": label, "week": week}
        for name, group in ranked.groupby("LeagueName"):
            out[(int(year), norm_league(name))]["count"] = int(group["RosterID"].nunique())
    return out


def _max_points_lookup():
    """Best-lineup points by team; unavailable unless every regular-season matchup week is present."""
    matchups = _read_many(("data/backfill/Matchups_2019_2020.csv", "data/Matchups_Historic.csv", "data/Matchups_Season.csv"))
    if matchups.empty or "IsRegularSeason" not in matchups:
        return {}
    matchups = matchups[matchups["IsRegularSeason"].astype(str).str.lower().isin(("true", "1"))]
    weeks = {}
    for row in matchups.to_dict("records"):
        key = (int(float(row["Year"])), norm_league(row["LeagueName"]), rid(row["RosterID"]))
        weeks.setdefault(key, set()).add(int(float(row["Week"])))
    values = {}
    for path, column in (("data/LineupWeeks_Historic.csv", "Best"), ("data/LineupWeeks_Season.csv", "Best"),
                         ("data/MaxPoints_Season.csv", "MaxPoints")):
        frame = _read(path)
        if frame.empty:
            continue
        for row in frame.to_dict("records"):
            if not all(k in row for k in ("Year", "LeagueName", "RosterID", "Week", column)):
                continue
            v = _number(row.get(column))
            if v is None:
                continue
            key = (int(float(row["Year"])), norm_league(row["LeagueName"]), rid(row["RosterID"]))
            values[(key, int(float(row["Week"])))] = v
    out = {}
    for key, team_weeks in weeks.items():
        if team_weeks and all((key, week) in values for week in team_weeks):
            out[key] = round(sum(values[(key, week)] for week in team_weeks), 2)
    return out


def _trophy_summary():
    trophies = _read_many(("data/Trophies_Historic.csv", "data/Trophies_Season.csv"))
    counts = {}
    if trophies.empty:
        return counts
    full_names = {norm_league(short): full for full, short in lcfg.league_display().items()}
    # Count only completed national titles; CCG awards are displayed separately later.
    for row in trophies.to_dict("records"):
        if row.get("EventType") != "NationalTitle" or row.get("Status", "Final") not in ("Final", "Complete", "Completed"):
            continue
        key = full_names.get(norm_league(row.get("Conference")), norm_league(row.get("Conference")))
        counts[key] = counts.get(key, 0) + 1
    return counts


def _postseason_lookup(standings):
    """Best available postseason destination/status, keyed to season and roster identity."""
    lookup = {}
    known_names = {}
    for row in standings.to_dict("records"):
        year = int(float(row["Year"]))
        league = norm_league(row["LeagueName"])
        roster = rid(row["RosterID"])
        team = tn.season_name(year, row["LeagueName"], roster) or str(row.get("Team") or "").strip()
        if team:
            key = (year, league, roster)
            known_names.setdefault((year, norm_league(team)), set()).add(key)

    completed = _read("data/Postseason_Historic.csv")
    complete_years = set()
    if not completed.empty:
        complete_years = {int(float(y)) for y in completed["Season"].dropna().unique()}
        priority = {"CCG": 1, "Bowl": 2, "NIT": 3, "Playoff": 4}
        for row in completed.to_dict("records"):
            year = int(float(row["Season"]))
            event = str(row.get("Event", "")).strip()
            if event not in priority:
                continue
            round_no = _number(row.get("Round")) or 0
            winner = norm_league(row.get("Winner"))
            for side in ("A", "B"):
                team = str(row.get(f"Team{side}", "")).strip()
                candidates = known_names.get((year, norm_league(team)), set())
                if len(candidates) != 1:
                    continue
                key = next(iter(candidates))
                is_winner = winner == norm_league(team)
                if event == "CCG":
                    label = "Conference champion" if is_winner else "CCG runner-up"
                elif event == "Bowl":
                    label = f"{row.get('Bowl') or 'Bowl'} · {'Win' if is_winner else 'Loss'}"
                elif event == "Playoff":
                    label = f"CFP · {row.get('RoundName') or 'Postseason'} · {'Win' if is_winner else 'Loss'}"
                else:
                    label = f"NIT · {row.get('RoundName') or 'Postseason'} · {'Win' if is_winner else 'Loss'}"
                candidate = {"label": label, "ccgChampion": event == "CCG" and is_winner,
                             "priority": priority[event], "round": round_no}
                previous = lookup.get(key)
                if previous is None or (candidate["priority"], candidate["round"]) > (previous["priority"], previous["round"]):
                    lookup[key] = candidate

    current = _read("data/Postseason_Season.csv")
    if not current.empty:
        for row in current.to_dict("records"):
            if not all(row.get(k) for k in ("Year", "LeagueName", "RosterID")):
                continue
            key = (int(float(row["Year"])), norm_league(row["LeagueName"]), rid(row["RosterID"]))
            event = str(row.get("Round") or row.get("Event") or "Postseason").strip()
            stage = str(row.get("Stage") or "").strip()
            status = str(row.get("Status") or row.get("Outcome") or "Scheduled").strip()
            if status.lower() == "pending":
                label = f"{event} · Pending"
            elif event == "CCG" and str(row.get("Outcome", "")).lower() in ("win", "loss"):
                label = "Conference champion" if row["Outcome"].lower() == "win" else "CCG runner-up"
            else:
                label = f"{stage or event} · {status}"
            lookup[key] = {"label": label, "ccgChampion": label == "Conference champion", "priority": 5, "round": 0}
    return lookup, complete_years


def _matchup_history():
    """Final regular/postseason results keyed by season + conference; team identity uses roster slots."""
    display = _league_display()
    out = {}
    regular = _read_many(("data/backfill/Matchups_2019_2020.csv", "data/Matchups_Historic.csv"))
    current = _read("data/Matchups_Season.csv")
    if not current.empty and not regular.empty:
        regular = pd.concat([regular, current], ignore_index=True)
    elif not current.empty:
        regular = current
    seen = set()
    if not regular.empty:
        # Match the Team and Managers pages: scores are standardized for comparison
        # across eras while historical outcomes before the approved cutoff stay as played.
        import standard_results
        regular = standard_results.apply(regular)
        regular = regular[regular.get("IsRegularSeason", pd.Series(dtype=str)).astype(str).str.lower().isin(("true", "1"))]
        for row in regular.to_dict("records"):
            year = int(float(row["Year"]))
            league = str(row["LeagueName"]).strip()
            a, b = rid(row.get("RosterID")), rid(row.get("OpponentRosterID"))
            if not a or not b:
                continue
            week = int(float(row["Week"]))
            key = (year, norm_league(league), week, tuple(sorted((a, b))))
            if key in seen:
                continue
            pa, pb = _number(row.get("PointsFor")), _number(row.get("PointsAgainst"))
            if pa is None or pb is None:
                continue
            seen.add(key)
            team_a = tn.season_name(year, league, a) or f"Roster {a}"
            team_b = tn.season_name(year, league, b) or str(row.get("OpponentName") or f"Roster {b}")
            outcome = str(row.get("Outcome", "")).strip().lower()
            game = {"week": week, "kind": "regular", "label": f"Week {week}", "status": "Final",
                    "a": {"league": display.get(norm_league(league), league), "conferenceKey": norm_league(league),
                          "roster": a, "team": team_a, "score": pa},
                    "b": {"league": display.get(norm_league(league), league), "conferenceKey": norm_league(league),
                          "roster": b, "team": team_b, "score": pb},
                    "winner": team_a if outcome == "win" else team_b if outcome == "loss" else None}
            if outcome == "tie":
                game["tie"] = True
            out.setdefault((year, norm_league(league)), []).append(game)

    post = _read("data/Postseason_Historic.csv")
    if not post.empty:
        for row in post.to_dict("records"):
            year = int(float(row["Season"]))
            teams = []
            for side in ("A", "B"):
                name = str(row.get(f"Team{side}") or "").strip()
                slot = tn.slot(year, name) if name else None
                if not slot:
                    teams.append(None)
                    continue
                league, roster = slot
                teams.append({"league": display.get(norm_league(league), league), "conferenceKey": norm_league(league), "roster": rid(roster),
                              "team": name, "score": _number(row.get(f"Score{side}"))})
            if not any(teams):
                continue
            label = str(row.get("RoundName") or row.get("Bowl") or row.get("Event") or "Postseason").strip()
            if row.get("Bowl") and row.get("Event") != "CCG":
                label = str(row["Bowl"]).strip()
            winner = str(row.get("Winner") or "").strip()
            game = {"week": int(_number(row.get("Week")) or 0), "kind": "postseason", "label": label,
                    "event": str(row.get("Event") or "Postseason"), "status": "Final" if winner else "Unavailable",
                    "a": teams[0], "b": teams[1], "winner": winner or None}
            for team in teams:
                if team:
                    out.setdefault((year, team["conferenceKey"]), []).append(game)
    for games in out.values():
        # One postseason game may be indexed through each participating conference. Deduplicate it
        # locally and keep chronological order for the historical season view.
        unique = {}
        for g in games:
            key = (g["kind"], g["week"], g["label"], (g.get("a") or {}).get("team"), (g.get("b") or {}).get("team"))
            unique.setdefault(key, g)
        games[:] = sorted(unique.values(), key=lambda g: (g["week"], g["kind"], g["label"], (g.get("a") or {}).get("team", "")))
    return out


def _head_to_head_postseason(history, current, current_year):
    """Published postseason meetings by season and conference, independent of live projections."""
    from postseason_page import history_games, season_games
    from team_pages import post_label

    years = set(history) - ({current_year} if current else set())
    games_by_year = {year: history_games(year) for year in sorted(years)}
    if current:
        games_by_year[current_year] = season_games(current_year, current)
    meetings = {}
    for year, games in games_by_year.items():
        by_conference = meetings.setdefault(year, {})
        seen = set()
        for game in games:
            event = game["event"]
            if event not in {"CCG", "Playoff", "Bowl", "NIT"}:
                continue
            label = post_label(event, game["name"], game["bowl"], "", game["group"])
            teams = {}
            for row in game["teams"]:
                conference, roster = norm_league(row["LeagueName"]), rid(row["RosterID"])
                if conference and roster:
                    teams[(conference, roster)] = {
                        "roster": roster, "team": row["Team"], "score": _number(row["Points"]),
                        "won": row["Win"],
                    }
            group = len(game["teams"]) > 2
            for ((conference, a_id), a), ((other, b_id), b) in combinations(sorted(teams.items()), 2):
                if conference != other:
                    continue
                key = (game.get("id") or (event, game["week"], label), conference, a_id, b_id)
                if key in seen:
                    continue
                seen.add(key)
                # Group meetings compare points, independent of advancement. The front end
                # uses the recorded winner for a two-team game with a published decision.
                winner = None
                status = "Unavailable"
                tie = False
                if game["final"]:
                    if not group and a["won"] != b["won"]:
                        winner = a["team"] if a["won"] else b["team"]
                        status = "Final"
                    elif not group and all(side.get("Outcome") == "Tie" for side in game["teams"]):
                        status, tie = "Final", True
                    elif a["score"] is not None and b["score"] is not None:
                        status = "Final"
                elif year == current_year:
                    status = "Pending"
                meeting = {
                    "week": game["week"], "kind": "postseason", "label": label,
                    "event": event, "status": status, "winner": winner,
                    "a": {key: a[key] for key in ("roster", "team", "score")},
                    "b": {key: b[key] for key in ("roster", "team", "score")},
                }
                if tie:
                    meeting["tie"] = True
                by_conference.setdefault(conference, []).append(meeting)
    return meetings


def _postseason_category(game):
    """Filter category; a playoff third-place game counts once, as a bowl (as in All-time standings)."""
    if game.event == "Playoff":
        return "bowl" if game.stage.startswith("Third Place") else "cfp"
    return {"Bowl": "bowl", "NIT": "nit"}[game.event]


def _interconference_postseason(current_year):
    """Interconference postseason games by season and conference (CP-10).

    Uses the Conference Cup's game set, classification and dedupe: two-team Playoff, Bowl and NIT
    games between conferences. Points are standard scoring. A season with no published results is
    left out (None), never counted as zero.
    """
    import conference_cup as cup
    from postseason_export import league_ids

    names = {(year, league): name for (year, name), league in league_ids().items()}
    out = {}
    for year, membership in sorted(cup.index_membership().items()):
        active = year == current_year
        if not active and not (Path("data/postseason") / f"{year}.json").is_file():
            continue
        games, _issues = cup.unique_games(cup.season_games(year, active), membership)
        scores = cup.game_scores(year, active)
        by_conference = out.setdefault(year, {})
        for game in games.values():
            if not cup.interconference(game):
                continue
            stage_label = game.stage if game.event != "Bowl" else "Bowl"
            for own, other in (game.teams, game.teams[::-1]):
                own_name, other_name = names.get((year, own[0]), ""), names.get((year, other[0]), "")
                if not own_name or not other_name:
                    continue
                pf = scores.get((game.event, game.week, own))
                pa = scores.get((game.event, game.week, other))
                if game.final and game.winner:
                    status, result = "Final", "win" if game.winner == own else "loss"
                else:
                    status, result = ("Pending" if active else "Unavailable"), None
                by_conference.setdefault(norm_league(own_name), []).append({
                    "week": game.week, "event": game.event, "stage": stage_label,
                    "category": _postseason_category(game), "status": status, "result": result,
                    "roster": rid(own[1]), "team": tn.season_name(year, own_name, own[1]) or own_name,
                    "opponentKey": norm_league(other_name), "opponentLeagueName": other_name,
                    "opponentRoster": rid(other[1]),
                    "opponentTeam": tn.season_name(year, other_name, other[1]) or other_name,
                    "pf": pf, "pa": pa,
                })
        for rows in by_conference.values():
            rows.sort(key=lambda row: (row["week"], row["event"], row["team"]))
    return out


def _regular_matchup_stats(matchups):
    """Regular-season record and points from the existing matchup history.

    Some 2019–2020 standings exports contain the full-season result rather than only
    regular-season games. The matchup feed is the source of truth for this page's
    regular-season view and keeps postseason games out of that row.
    """
    out = {}
    for (year, _conference), games in matchups.items():
        for game in games:
            if game.get("kind") != "regular" or not game.get("a") or not game.get("b"):
                continue
            a, b = game["a"], game["b"]
            for side, opponent in ((a, b), (b, a)):
                key = (year, norm_league(side.get("conferenceKey") or side.get("league")), rid(side.get("roster")))
                stats = out.setdefault(key, {"wins": 0, "losses": 0, "ties": 0, "pf": 0.0, "pa": 0.0, "games": 0})
                score, against = _number(side.get("score")), _number(opponent.get("score"))
                if score is None or against is None:
                    continue
                winner = str(game.get("winner") or "").strip().casefold()
                if winner:
                    result = "wins" if winner == str(side.get("team") or "").strip().casefold() else "losses"
                else:
                    result = "wins" if score > against else "losses" if score < against else "ties"
                stats[result] += 1
                stats["pf"] += score
                stats["pa"] += against
                stats["games"] += 1
    for stats in out.values():
        stats["pf"], stats["pa"] = round(stats["pf"], 2), round(stats["pa"], 2)
    return out


def _active_event_lookup(nav_path=NAV_CONFIG, feed_glob="data/scoreboard/*/*.json"):
    """Current visible special-event participation, keyed by season and conference.

    Each feed must map to its own public item in config/nav.json rows.special. Missing
    nav items fail closed. Event feeds publish team/roster identity; manager names are
    intentionally omitted.
    """
    try:
        with open(nav_path, encoding="utf-8") as f:
            nav = json.load(f)
        items = nav.get("rows", {}).get("special", {}).get("items", [])
        nav_by_href = {str(item.get("href")): item for item in items if isinstance(item, dict)}
    except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
        print(f"WARNING: cannot read special-event visibility from {nav_path}: {exc}; event feeds excluded")
        nav_by_href = {}
    out = {}
    for path in sorted(glob.glob(feed_glob)):
        filename = os.path.basename(path).lower()
        href = ACTIVE_EVENT_NAV_HREF.get(filename)
        if href is None:
            continue
        nav_item = nav_by_href.get(href)
        if nav_item is None:
            print(f"WARNING: active event feed {filename} has no matching special nav item ({href}); excluded")
            continue
        if nav_item.get("state", "visible") != "visible":
            continue
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            year = int(data.get("season") or os.path.basename(os.path.dirname(path)))
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            continue
        if filename == "guillotine.json":
            name = data.get("name") or "The Guillotine"
            status = data.get("status") or "Status unavailable"
            entrants = data.get("teams") or []
            for entrant in entrants:
                league = str(entrant.get("league") or "").strip()
                roster = rid(entrant.get("r"))
                if not league or not roster:
                    continue
                team_status = str(entrant.get("status") or "Status unavailable")
                detail = (f"Eliminated after Week {entrant['out']}" if entrant.get("out") is not None
                          else team_status.replace("_", " ").title())
                record = {"name": name, "status": status, "roster": roster,
                          "team": entrant.get("team") or f"Roster {roster}", "detail": detail}
                out.setdefault((year, norm_league(league)), []).append(record)
        elif filename == "dwight.json":
            name = data.get("name") or "Dwight Fight"
            status = data.get("status") or "Status unavailable"
            for entrant in data.get("entrants") or []:
                league = str(entrant.get("league") or "").strip()
                roster = rid(entrant.get("roster_id"))
                if not league or not roster:
                    continue
                record = {"name": name, "status": status, "roster": roster,
                          "team": entrant.get("team") or f"Roster {roster}",
                          "detail": f"Seed {entrant['seed']}" if entrant.get("seed") is not None else "Entered"}
                out.setdefault((year, norm_league(league)), []).append(record)
        else:
            name = data.get("cup_name") or data.get("name") or "Champions League"
            status = data.get("status") or "Status unavailable"
            seeds = {str(row.get("seed")): row for row in data.get("standings") or []}
            for entrant in data.get("teams") or []:
                league = str(entrant.get("league_name") or entrant.get("league") or "").strip()
                roster = rid(entrant.get("roster") or entrant.get("r"))
                if not league or not roster:
                    continue
                rank = seeds.get(str(entrant.get("seed")), {}).get("rank")
                detail = str(entrant.get("route") or "Qualified")
                if rank is not None:
                    detail += f" · {rank}{'th' if int(rank) % 100 in (11, 12, 13) else {1:'st',2:'nd',3:'rd'}.get(int(rank) % 10, 'th')}"
                record = {"name": name, "status": status, "roster": roster,
                          "team": entrant.get("team") or f"Roster {roster}", "detail": detail}
                out.setdefault((year, norm_league(league)), []).append(record)
    return out


def _standings_rows():
    frames = [_read(path) for path in STANDING_FILES]
    frames = [frame for frame in frames if not frame.empty]
    if not frames:
        return pd.DataFrame()
    result = pd.concat(frames, ignore_index=True)
    result["Year"] = pd.to_numeric(result["Year"], errors="coerce")
    result["RosterID"] = result["RosterID"].map(rid)
    # Protect against accidental duplicate rows across a rollover file.
    return result.drop_duplicates(["Year", "LeagueName", "RosterID"], keep="last")


def _literal(value, fallback):
    import ast
    try:
        return ast.literal_eval(value) if value else fallback
    except (ValueError, SyntaxError, TypeError):
        return fallback


def _activity_lookup():
    """Team-attributed transactions and observed finalized lineup changes.

    Rows are keyed by (year, normalized conference, roster ID). Historical scores
    are usable only when every configured starter slot is present in both adjacent
    weeks; current data uses Sleeper's lineup_slot field. Missing coverage stays null.
    """
    league_rows = _read_many(("data/backfill/LeagueIDs_2019_2020.csv", "data/LeagueIDs_AllYears.csv"))
    slot_counts = {}
    for row in league_rows.to_dict("records"):
        slots = [s for s in str(row.get("RosterPositions", "")).split(",") if s and s not in ("BN", "IR", "TAXI")]
        if row.get("Year") and row.get("LeagueID") and slots:
            slot_counts[(int(float(row["Year"])), str(row["LeagueID"]))] = len(slots)

    metrics = {}
    tx_files = ("data/backfill/Transactions_2019_2020.csv", "data/Transactions_Historic.csv", "data/Transactions_Season.csv")
    tx = _read_many(tx_files)
    if not tx.empty and {"Year", "LeagueName", "TransactionID"}.issubset(tx.columns):
        tx["_eventKey"] = tx.apply(lambda row: (str(row["Year"]), norm_league(row["LeagueName"]), str(row["TransactionID"])), axis=1)
        tx = tx.drop_duplicates("_eventKey", keep="last").drop(columns=["_eventKey"])
    tx_coverage = set()
    for year in sorted({int(float(v)) for v in tx.get("Year", pd.Series(dtype=str)).dropna().unique()}):
        tx_coverage.add(year)
    for row in tx.to_dict("records"):
        if str(row.get("Status", "")).lower() != "complete":
            continue
        try:
            year = int(float(row["Year"]))
            roster_ids = _literal(row.get("RosterIDs"), [])
            adds = _literal(row.get("Adds"), {})
            involved = {rid(x) for x in roster_ids}
            involved.update(rid(x) for x in adds.values())
        except (ValueError, TypeError, KeyError):
            continue
        league = norm_league(row.get("LeagueName"))
        typ = str(row.get("Type", "")).lower()
        for roster in involved:
            key = (year, league, roster)
            item = metrics.setdefault(key, {"trades": 0, "transactions": 0, "waiverAdds": 0, "freeAgentAdds": 0,
                                           "lastTransactionWeek": None, "lastTransactionAt": None})
            item["transactions"] += 1
            if typ == "trade":
                item["trades"] += 1
            elif typ == "waiver":
                item["waiverAdds"] += sum(1 for target in adds.values() if rid(target) == roster)
            elif typ == "free_agent":
                item["freeAgentAdds"] += sum(1 for target in adds.values() if rid(target) == roster)
            try:
                week = int(float(row.get("Week")))
                stamp = int(float(row.get("Created")))
                previous_stamp = int(float(item["lastTransactionAt"])) if item["lastTransactionAt"] else None
                if previous_stamp is None or stamp > previous_stamp:
                    item["lastTransactionWeek"] = week
                    item["lastTransactionAt"] = str(stamp)
            except (ValueError, TypeError):
                pass

    # Conference totals use unique completed events and distinct player additions.
    conference_totals = {}
    for year in tx_coverage:
        conference_totals[(year, "__coverage__")] = True
    for row in tx.to_dict("records"):
        if str(row.get("Status", "")).lower() != "complete":
            continue
        try:
            year = int(float(row["Year"]))
        except (ValueError, TypeError, KeyError):
            continue
        league = norm_league(row.get("LeagueName"))
        item = conference_totals.setdefault((year, league), {"trades": 0, "transactions": 0,
            "waiverAdds": 0, "freeAgentAdds": 0})
        item["transactions"] += 1
        typ = str(row.get("Type", "")).lower()
        if typ == "trade":
            item["trades"] += 1
        adds = _literal(row.get("Adds"), {})
        if typ == "waiver":
            item["waiverAdds"] += len(adds)
        elif typ == "free_agent":
            item["freeAgentAdds"] += len(adds)
    for row in league_rows.to_dict("records"):
        try:
            year = int(float(row.get("Year")))
            if year in tx_coverage and row.get("LeagueName"):
                conference_totals.setdefault((year, norm_league(row["LeagueName"])),
                    {"trades": 0, "transactions": 0, "waiverAdds": 0, "freeAgentAdds": 0})
        except (ValueError, TypeError):
            continue

    # Ordered finalized slots: source rows with absent/incomplete configured slots
    # are unavailable, never treated as zero activity. Week 1 is a baseline only.
    lineup_by_team = {}
    historic = _read_many(("data/backfill/Scores_2019_2020.csv", "data/Scores_Historic.csv"))
    current = _read("data/Scores_Season.csv")
    if not historic.empty:
        for row in historic.to_dict("records"):
            try:
                year, week = int(float(row["LeagueYear"])), int(float(row["weekNum"]))
                league_id, roster = str(row["league_id"]), rid(row["roster_id"])
                slot, player = int(float(row["array_index"])), str(row["starter"])
            except (ValueError, TypeError, KeyError):
                continue
            expected = slot_counts.get((year, league_id))
            if expected:
                lineup_by_team.setdefault((year, league_id, roster), {}).setdefault(week, {})[slot] = player
    if not current.empty:
        for row in current.to_dict("records"):
            try:
                if str(row.get("is_starter", "")).lower() not in ("true", "1"):
                    continue
                year, week = int(float(row["LeagueYear"])), int(float(row["weekNum"]))
                league_id, roster = str(row["league_id"]), rid(row["roster_id"])
                slot, player = int(float(row["lineup_slot"])), str(row["player_id"])
            except (ValueError, TypeError, KeyError):
                continue
            lineup_by_team.setdefault((year, league_id, roster), {}).setdefault(week, {})[slot] = player

    # Map league ID to conference and configured number of slots.
    lid_info = {}
    for row in league_rows.to_dict("records"):
        if row.get("Year") and row.get("LeagueID"):
            lid_info[(int(float(row["Year"])), str(row["LeagueID"]))] = (norm_league(row.get("LeagueName")), slot_counts.get((int(float(row["Year"])), str(row["LeagueID"]))))
    for (year, league_id, roster), weeks in lineup_by_team.items():
        league, expected = lid_info.get((year, league_id), (None, None))
        if not league or not expected:
            continue
        valid = {w: lineup for w, lineup in weeks.items() if len(lineup) == expected and set(lineup) == set(range(1, expected + 1))}
        changes, changed_weeks, compared = 0, [], 0
        for week in sorted(valid):
            if week <= 1 or week - 1 not in valid:
                continue
            delta = sum(valid[week][slot] != valid[week - 1][slot] for slot in range(1, expected + 1))
            compared += 1
            if delta:
                changes += delta
                changed_weeks.append(week)
        key = (year, league, roster)
        item = metrics.setdefault(key, {})
        item.update({"lineupChanges": changes if compared else None,
                     "lastLineupChangeWeek": max(changed_weeks) if changed_weeks else None,
                     "lineupChangeWeeks": len(changed_weeks), "lineupWeeksCompared": compared,
                     "lineupCoverage": "available" if compared else "unavailable"})
    # Populate explicit nulls for teams lacking a source row; the page distinguishes
    # unavailable from confirmed zero using the coverage flags below.
    return metrics, tx_coverage, conference_totals




def _competition_rank(items, key):
    """1, 2, 2, 4 ranking on key (descending); returns {id: rank}."""
    ordered = sorted(items, key=lambda x: -x[key])
    ranks, prev, rank = {}, None, 0
    for i, item in enumerate(ordered, 1):
        if item[key] != prev:
            rank, prev = i, item[key]
        ranks[id(item)] = rank
    return ranks


def legend_lookup(seasons_path="data/ManagerSeasons_AllTime.csv", managers_path="data/Managers_AllTime.csv"):
    """Conference Legend Score (task 5.29.5, CP-08), reusing the Managers page's per manager-season Legend points.

    By Team: summed by Conference + roster ID, so a franchise keeps its points through manager turnover.
    By Manager: only points earned in that Conference (former managers included); the national rank is the
    manager's full-career rank on the Managers page. Seasons with no owner (orphan) carry no Legend points
    in the source, so they add nothing here either. Returns {norm: {...}} plus a national total per Conference.
    """
    try:
        rows = pd.read_csv(seasons_path, dtype={"OwnerID": str})
    except (FileNotFoundError, pd.errors.EmptyDataError):
        return {}
    if rows.empty:
        return {}
    rows = rows.dropna(subset=["Legend", "LeagueName"])
    rows["norm"] = rows["LeagueName"].astype(str).str.strip().map(norm_league)
    rows["roster"] = rows["RosterID"].map(rid)
    rows["Year"] = rows["Year"].astype(int)
    # National franchise ranks: every Conference + roster ID ever played, retired Conferences included.
    teams = [{"norm": norm, "roster": roster, "score": round(float(g["Legend"].sum()), 1),
              "seasons": int(g["Year"].nunique()), "firstSeason": int(g["Year"].min()), "lastSeason": int(g["Year"].max())}
             for (norm, roster), g in rows.groupby(["norm", "roster"])]
    team_national = _competition_rank(teams, "score")
    career = {}
    try:
        managers = pd.read_csv(managers_path, dtype={"OwnerID": str})
        managers = [{"owner": str(r.OwnerID), "score": round(float(r.Legend), 1)} for r in managers.itertuples() if pd.notna(r.Legend)]
        national = _competition_rank(managers, "score")
        career = {m["owner"]: {"nationalRank": national[id(m)], "careerScore": m["score"]} for m in managers}
        manager_count = len(managers)
    except (FileNotFoundError, pd.errors.EmptyDataError):
        manager_count = 0
    out = {}
    for norm, conf_rows in rows.groupby("norm"):
        conf_teams = [dict(t) for t in teams if t["norm"] == norm]
        for t, src in zip(conf_teams, [t for t in teams if t["norm"] == norm]):
            t["nationalRank"] = team_national[id(src)]
        local = _competition_rank(conf_teams, "score")
        for t in conf_teams:
            t["conferenceRank"] = local[id(t)]
            del t["norm"]
        conf_teams.sort(key=lambda t: (t["conferenceRank"], t["roster"]))
        conf_managers = []
        for owner, g in conf_rows.groupby("OwnerID"):
            last = g.sort_values("Year").iloc[-1]
            conf_managers.append({"manager": str(last["Manager"]), "score": round(float(g["Legend"].sum()), 1),
                                  "seasons": int(g["Year"].nunique()), "roster": rid(last["RosterID"]),
                                  "lastSeason": int(last["Year"]), "firstSeason": int(g["Year"].min()),
                                  "nationalRank": career.get(str(owner), {}).get("nationalRank"),
                                  "careerScore": career.get(str(owner), {}).get("careerScore")})
        local = _competition_rank(conf_managers, "score")
        for m in conf_managers:
            m["conferenceRank"] = local[id(m)]
        conf_managers.sort(key=lambda m: (m["conferenceRank"], m["manager"].lower()))
        out[norm] = {"teams": conf_teams, "managers": conf_managers,
                     "total": round(float(conf_rows["Legend"].sum()), 1),
                     # Season history (CP-11): Legend points earned in this Conference each season.
                     "bySeason": {int(y): round(float(v), 1) for y, v in conf_rows.groupby("Year")["Legend"].sum().items()},
                     "throughSeason": int(rows["Year"].max()),
                     "nationalTeams": len(teams), "nationalManagers": manager_count}
    # Cumulative Conference totals and their national rank, for the comparison hub (CP-15).
    totals = [{"norm": n, "score": v["total"]} for n, v in out.items()]
    ranks = _competition_rank(totals, "score")
    for item in totals:
        out[item["norm"]]["totalRank"] = ranks[id(item)]
        out[item["norm"]]["conferences"] = len(totals)
    return out


def _national_by_season(groups, activity_conferences, activity_tx_years):
    """National per-season baselines for the season-history charts (CP-11): standard points per game
    across every team with regular-season data, and transactions per team where coverage exists."""
    out = {}
    years = sorted({year for group in groups.values() for year in group["seasons"]})
    for year in years:
        teams = [t for group in groups.values() for t in group["seasons"].get(year, [])]
        scored = [t for t in teams if t["pf"] is not None and (t["wins"] + t["losses"] + t["ties"])]
        games = sum(t["wins"] + t["losses"] + t["ties"] for t in scored)
        row = {"teams": len(teams), "ppg": round(sum(t["pf"] for t in scored) / games, 2) if games else None,
               "transactionsPerTeam": None}
        if year in activity_tx_years:
            counted = [(values, len(groups[norm]["seasons"].get(year, []))) for (y, norm), values in activity_conferences.items()
                       if y == year and norm in groups and "transactions" in values]
            members = sum(n for _, n in counted)
            if members:
                row["transactionsPerTeam"] = round(sum(v["transactions"] for v, _ in counted) / members, 2)
        out[year] = row
    return out


def _opponent_links(rows, groups, display):
    """Resolve each opponent conference to its page slug and display name."""
    out = []
    for row in rows:
        key = row["opponentKey"]
        group = groups.get(key)
        out.append({k: v for k, v in row.items() if k not in ("opponentKey", "opponentLeagueName")} | {
            "opponentSlug": group["slug"] if group else None,
            "opponentName": group["name"] if group else display.get(key, re.sub(r"^NCAA\s+", "", row["opponentLeagueName"], flags=re.I).title()),
        })
    return out


def build_payload(standings, current_year=None, ranks=None, max_points=None, trophy_counts=None,
                  display=None, colors=None, postseason=None, complete_postseason_years=None,
                  conference_meta=None, current_members=None, all_seasons=None, matchups=None, activity=None,
                  active_events=None, legend=None, h2h_postseason=None, interconference=None, top25=None, ccg_winners=None, records=None, drafts=None, future_picks=None):
    """Build the client contract; extracted for fixture-based regression tests."""
    ranks, max_points, trophy_counts = ranks or {}, max_points or {}, trophy_counts or {}
    display, colors = display or {}, colors or {}
    postseason = postseason or {}
    complete_postseason_years = complete_postseason_years or set()
    conference_meta, current_members = conference_meta or {}, current_members or {}
    matchups = matchups or {}
    active_events = active_events or {}
    legend = legend or {}
    h2h_postseason = h2h_postseason or {}
    interconference = interconference or {}
    top25 = top25 or {}
    ccg_winners = ccg_winners or {}
    records = records or {}
    drafts = drafts or {}
    future_picks = future_picks or {}
    activity = activity or ({}, set(), {})
    activity_teams, activity_tx_years, activity_conferences = activity
    regular_stats = _regular_matchup_stats(matchups)
    years = sorted(int(y) for y in standings["Year"].dropna().unique()) if not standings.empty else []
    current_year = int(current_year if current_year is not None else (max(years) if years else lcfg.season()))
    groups = {}
    for row in standings.to_dict("records"):
        year = int(float(row["Year"]))
        league_name = str(row["LeagueName"]).strip()
        norm = norm_league(league_name)
        short = display.get(norm, re.sub(r"^NCAA\s+", "", league_name, flags=re.I).title())
        slug_name = slug(league_name)
        group = groups.setdefault(norm, {"name": short, "leagueName": league_name, "slug": slug_name, "seasons": {}})
        roster = rid(row.get("RosterID"))
        season = group["seasons"].setdefault(year, [])
        team = tn.season_name(year, league_name, roster) or str(row.get("Team") or f"{short} roster {roster}").strip()
        wins, losses, ties = (_number(row.get(k)) for k in ("Wins", "Losses", "Ties"))
        wins, losses, ties = wins or 0, losses or 0, ties or 0
        pf, pa = _number(row.get("PointsFor")), _number(row.get("PointsAgainst"))
        regular = regular_stats.get((year, norm, roster))
        if regular and regular["games"]:
            wins, losses, ties = regular["wins"], regular["losses"], regular["ties"]
            pf, pa = regular["pf"], regular["pa"]
        games = wins + losses + ties
        maxpf = max_points.get((year, norm, roster))
        identity = team_identity(team)
        bg, ink, logo = identity["bg"], identity["ink"], identity["logo"]
        league_id = str(row.get("LeagueID", ""))
        season.append({
            "team": team, "roster": roster, "leagueId": league_id, "conferenceKey": norm,
            "record": f"{int(wins)}–{int(losses)}" + (f"–{int(ties)}" if ties else ""),
            "wins": wins, "losses": losses, "ties": ties,
        "winPct": (wins + ties * 0.5) / games if games else None,
            "recordSort": wins + ties * 0.5,
            "pf": pf, "pa": pa, "maxPf": maxpf,
            "efficiency": (pf / maxpf if pf is not None and maxpf else None),
            "rank": ranks.get((year, norm, roster)),
            "postseason": postseason.get((year, norm, roster), {}).get("label") or
                ("No postseason appearance recorded" if year in complete_postseason_years else
                 ("Not yet assigned" if year == current_year else None)),
            "ccgChampion": postseason.get((year, norm, roster), {}).get("ccgChampion", False),
            "href": f"team.html?league={quote(league_id)}&roster={quote(roster)}",
            "logo": logo, "bg": bg, "ink": ink,
            "activity": ({"trades": 0, "transactions": 0, "waiverAdds": 0, "freeAgentAdds": 0,
                          "lineupChanges": None, "lastLineupChangeWeek": None, "lineupChangeWeeks": None,
                          "lastTransactionWeek": None, "lastTransactionAt": None,
                          "transactionCoverage": "available" if year in activity_tx_years else "unavailable",
                          "lineupCoverage": "unavailable"}
                         | activity_teams.get((year, norm, roster), {})),
        })
    for norm, meta in conference_meta.items():
        group = groups.setdefault(norm, {"name": meta["name"], "leagueName": meta["leagueName"],
                                         "slug": slug(meta["leagueName"]), "seasons": {}})
        group["knownSeasons"] = meta["seasons"]
    index = {"currentSeason": current_year, "seasons": sorted(set(all_seasons or years) | {current_year}), "conferences": [],
             "national": _national_by_season(groups, activity_conferences, activity_tx_years)}
    pages = {}
    for norm, group in sorted(groups.items(), key=lambda kv: kv[1]["name"].casefold()):
        short = group["name"]
        identity = _conference_identity(group["leagueName"], short, colors)
        seasons = []
        for year, teams in sorted(group["seasons"].items()):
            teams.sort(key=lambda t: (-t["wins"], -(t["winPct"] or 0), -(t["pf"] or 0), t["team"].casefold()))
            totals = activity_conferences.get((year, norm))
            activity_summary = None
            if totals:
                activity_summary = dict(totals)
                for metric in ("trades", "transactions", "waiverAdds", "freeAgentAdds"):
                    ranking = []
                    for (other_year, other_conf), values in activity_conferences.items():
                        if other_year == year and other_conf != "__coverage__" and metric in values:
                            ranking.append((values[metric], other_conf))
                    ranking.sort(key=lambda pair: pair[0], reverse=True)
                    higher = sum(1 for value, _ in ranking if value > totals[metric])
                    activity_summary[metric + "Rank"] = {"rank": higher + 1, "denominator": len(ranking)}
                activity_summary["coverage"] = "available" if year in activity_tx_years else "unavailable"
            lineup_teams = [t for t in teams if t.get("activity", {}).get("lineupCoverage") == "available"]
            if activity_summary is None:
                activity_summary = {"trades": None, "transactions": None, "waiverAdds": None, "freeAgentAdds": None,
                                    "coverage": "available" if year in activity_tx_years else "unavailable"}
            activity_summary["lineupChanges"] = (sum(t["activity"]["lineupChanges"] for t in lineup_teams)
                                                  if len(lineup_teams) == len(teams) and teams else None)
            activity_summary["lineupCoverage"] = "available" if activity_summary["lineupChanges"] is not None else "incomplete"
            for metric in ("trades", "transactions", "waiverAdds", "freeAgentAdds", "lineupChanges"):
                value = activity_summary.get(metric)
                if value is None:
                    activity_summary[metric + "Rank"] = None
                    continue
                if metric == "lineupChanges":
                    candidates = []
                    for other_norm, other_group in groups.items():
                        other_teams = other_group["seasons"].get(year, [])
                        lineups = [t.get("activity", {}) for t in other_teams]
                        if lineups and all(a.get("lineupCoverage") == "available" for a in lineups):
                            candidates.append(sum(a["lineupChanges"] for a in lineups))
                    higher = sum(1 for candidate in candidates if candidate > value)
                    activity_summary[metric + "Rank"] = {"rank": higher + 1, "denominator": len(candidates)} if candidates else None
                elif totals:
                    activity_summary[metric + "Rank"] = activity_summary.get(metric + "Rank")
                else:
                    activity_summary[metric + "Rank"] = None
            activity_summary["lineupChangesPerTeam"] = (round(activity_summary["lineupChanges"] / len(teams), 2)
                                                         if activity_summary["lineupChanges"] is not None and teams else None)
            seasons.append({"year": year, "members": len({t["roster"] for t in teams}), "teams": teams,
                            "matchups": matchups.get((year, norm), []), "activity": activity_summary,
                            "activeEvents": active_events.get((year, norm), []),
                            "headToHeadPostseason": h2h_postseason[year].get(norm, []) if year in h2h_postseason else None,
                            "top25": top25.get((year, norm)),
                            "ccgWinnerRoster": ccg_winners.get((year, norm)),
                            "drafts": drafts.get((year, norm), []),
                            "futurePicks": future_picks.get(norm, []) if year == current_year else None,
                            "interconferencePostseason": _opponent_links(interconference[year].get(norm, []), groups, display)
                            if year in interconference else None})
        known_seasons = group.get("knownSeasons", sorted(group["seasons"]))
        active = current_year in known_seasons
        current = next((s for s in seasons if s["year"] == current_year), None)
        item = {"name": short, "leagueName": group["leagueName"], "slug": group["slug"], "active": active,
                "currentMembers": current_members.get(norm, current["members"] if current else None),
                "nationalTitles": trophy_counts.get(norm, 0), "seasons": [s["year"] for s in seasons],
                "knownSeasons": known_seasons, **identity}
        conf_legend = legend.get(norm)
        if conf_legend:
            # Cumulative Legend total for the comparison hub (CP-15); the full lists live in the page payload.
            item["legendTotal"] = conf_legend["total"]
            item["legendTotalRank"] = conf_legend.get("totalRank")
        index["conferences"].append(item)
        # Record book (CP-12): the Records page tags each entry with the conference's short name.
        records_short = lg_short(group["leagueName"]) if records else None
        pages[group["slug"]] = {"conference": item, "seasons": seasons, "legend": conf_legend,
                                "records": records.get(records_short) if records else None}
    return index, pages


def _write_json(path, data):
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"), default=str) + "\n"
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    if not p.exists() or p.read_text(encoding="utf-8") != text:
        p.write_text(text, encoding="utf-8")


def write_page(path=PAGE):
    import trophies as TR
    from team_pages import chart_css
    css = CSS + TR.CSS + chart_css()
    body = f"""
<div class="wrap">
{menu_html("conference", ("conference",))}
<div class="cf-tools" aria-label="Conference page controls">
  <label for="cf-conference">Conference <select id="cf-conference" aria-label="Conference"></select></label>
  <label for="cf-season">Season <select id="cf-season" aria-label="Season"></select></label>
</div>
<header class="cf-head" id="cf-head"><img id="cf-logo" alt="" hidden><div><div class="eyebrow" id="cf-eyebrow">Conference</div><h1 id="cf-name">Loading…</h1><div class="summary" id="cf-summary"></div></div></header>
<nav class="cf-jump" aria-label="Conference page sections"><a href="#cf-standings">Standings</a><a href="#cf-matchups">Matchups</a><a href="#cf-events">Active events</a><a href="#cf-activity">Team activity</a><a href="#cf-all-time">All-time standings</a><a href="#cf-history">Season history</a><a href="#cf-legend">Legend Score</a><a href="#cf-h2h">Head to head</a><a href="#cf-interconference">Interconference postseason</a><a href="#cf-trophies">Trophy case</a><a href="#cf-ccg-history">Championship history</a><a href="#cf-drafts">Draft history</a><a href="#cf-records">Record book</a></nav>
<main id="cf-page" hidden>
  <section id="cf-standings"><h2>Regular-season standings</h2>
    <p class="cf-note" id="cf-standings-note"></p>
    <div class="cf-table"><table id="cf-table"><thead><tr>
      <th data-sort="team"><button type="button">Team</button></th><th class="n" data-sort="recordSort"><button type="button">Record</button></th>
      <th class="n" data-sort="winPct"><button type="button">Win %</button></th><th class="n" data-sort="pf"><button type="button">Points for</button></th>
      <th class="n" data-sort="pa"><button type="button">Points against</button></th><th class="n" data-sort="maxPf"><button type="button">Max PF</button></th>
      <th class="n" data-sort="efficiency"><button type="button">Lineup efficiency</button></th><th class="n" data-sort="rank"><button type="button">National rank</button></th>
      <th data-sort="postseason"><button type="button">Postseason</button></th>
    </tr></thead><tbody></tbody></table></div>
    <p class="cf-note">Win % counts a tie as half a win. National rank is the latest available BotConsensus poll rank for that season. Max PF and lineup efficiency are shown only where the complete regular-season source data is available. Historical postseason results are shown when the season has complete recorded results.</p>
  </section>
  <section id="cf-matchups"><h2>Matchups</h2><p class="cf-note" id="cf-matchups-note">Loading matchups…</p><div class="cf-games" id="cf-games"></div></section>
  <section id="cf-activity"><h2>Team activity and participation</h2>
    <p class="cf-note" id="cf-activity-note"></p><div class="cf-activity-summary" id="cf-activity-summary"></div>
    <div class="cf-table"><table id="cf-activity-table"><thead><tr><th data-sort="team"><button type="button">Team</button></th><th class="n" data-sort="trades"><button type="button">Trades</button></th><th class="n" data-sort="transactions"><button type="button">Transactions</button></th><th class="n" data-sort="waiverAdds"><button type="button">Waiver acquisitions</button></th><th class="n" data-sort="freeAgentAdds"><button type="button">Free-agent acquisitions</button></th><th class="n" data-sort="lineupChanges"><button type="button">Lineup slot changes</button></th><th data-sort="lineupChangeWeeks"><button type="button">Weeks with changes</button></th><th data-sort="lastLineupChangeWeek"><button type="button">Last lineup change</button></th><th data-sort="lastTransactionWeek"><button type="button">Last transaction</button></th></tr></thead><tbody></tbody></table></div>
    <p class="cf-note">Activity follows conference roster ID. Team transactions count completed Sleeper events involving that team, including commissioner events; conference totals count each event once. Acquisition columns count added players in waiver and free-agent events, not drops. Last transaction week retains Sleeper's reported week (offseason activity is currently labeled Week 1). Lineup changes compare finalized ordered starter slots from consecutive weeks; Week 1 is the baseline. Missing or incomplete source coverage is shown as —, not zero.</p>
  </section>
  <section id="cf-events" hidden><h2>Active events</h2><p class="cf-note" id="cf-events-note"></p><div class="cf-active-events" id="cf-active-events"></div></section>
  <section id="cf-all-time"><h2>All-time team standings</h2>
    <p class="cf-note" id="cf-all-time-note"></p>
    <div class="cf-all-controls"><label>From <select id="cf-all-start"></select></label><label>Through <select id="cf-all-end"></select></label>
      <details class="cf-all-columns"><summary>Optional columns</summary><div id="cf-all-column-options"></div></details>
    </div>
    <div class="cf-table"><table id="cf-all-table"><thead><tr>
      <th data-sort="team"><button type="button">Team</button></th><th class="n" data-sort="overallWins"><button type="button">Overall</button></th>
      <th class="n" data-sort="regularWins"><button type="button">Regular season</button></th><th class="n optional" data-col="bowl" data-sort="bowlWins"><button type="button">Bowl</button></th>
      <th class="n optional" data-col="ccg" data-sort="ccgWins"><button type="button">CCG</button></th><th class="n optional" data-col="cfp" data-sort="cfpWins"><button type="button">CFP</button></th>
      <th class="n optional" data-col="nit" data-sort="nitWins"><button type="button">NIT</button></th><th class="n" data-sort="winPct"><button type="button">Win %</button></th>
      <th class="n optional" data-col="championships" data-sort="conferenceTitles"><button type="button">Conf. titles</button></th><th class="n optional" data-col="national" data-sort="nationalTitles"><button type="button">National titles</button></th>
      <th class="n optional" data-col="pf" data-sort="pf"><button type="button">Points for</button></th><th class="n optional" data-col="pa" data-sort="pa"><button type="button">Points against</button></th>
      <th class="n optional" data-col="ppg" data-sort="ppg"><button type="button">Points/game</button></th><th class="n" data-sort="seasons"><button type="button">Seasons</button></th>
    </tr></thead><tbody></tbody><tfoot></tfoot></table></div>
  </section>
  <section id="cf-history"><h2>Season-by-season history</h2>
    <p class="cf-note" id="cf-history-summary"></p>
    <div class="cf-table"><table id="cf-history-table"><thead><tr>
      <th>Season</th><th class="n">Teams</th><th>Champion</th><th class="n">CFP bids</th><th class="n">CFP</th><th class="n">NIT</th>
      <th class="n">Bowls</th><th class="n"><abbr title="National titles">Natl. titles</abbr></th><th class="n"><abbr title="Teams in the final national Top 25">Top 25</abbr></th>
      <th class="n"><abbr title="Standard-scoring points per regular-season game">Std. PPG</abbr></th><th class="n">Cup points</th><th class="n">Cup rank</th><th class="n">Prestige</th>
    </tr></thead><tbody></tbody></table></div>
    <div class="tm-charts" id="cf-history-charts"></div>
    <p class="cf-note" id="cf-history-note">Champion = conference championship game winner. CFP, NIT and bowl records count every recorded postseason game for the conference's teams, as in All-time standings (a playoff third-place game counts as a bowl). Top 25 = teams ranked in that season's Final poll; the current season uses the latest weekly Top 25. Std. PPG is standard-scoring points per regular-season game, so eras compare on one scoring system. Cup points, Cup rank and Prestige (grade and rank, three-year half-life) come from the Conference Cup; a provisional Cup season is marked. — means the source data is not available, not zero.</p>
  </section>
  <section id="cf-legend"><h2>Legend Score</h2>
    <p class="cf-note" id="cf-legend-note"></p>
    <div class="cf-legend-views" role="group" aria-label="Legend Score view"><button type="button" data-view="team" aria-pressed="true">By Team</button><button type="button" data-view="manager" aria-pressed="false">By Manager</button></div>
    <div class="cf-table"><table id="cf-legend-table"><thead><tr><th class="n"><abbr title="Conference rank">Conf. rank</abbr></th><th id="cf-legend-subject">Team</th><th class="n">Seasons</th><th class="n">Legend Score</th><th class="n">National rank</th></tr></thead><tbody></tbody></table></div>
  </section>
  <section id="cf-h2h"><h2>Head to head</h2>
    <div class="cf-all-controls" data-nosnap-part>
      <label>Games <select id="cf-h2h-kind"><option value="combined">Combined</option><option value="regular">Regular season</option><option value="postseason">Postseason</option></select></label>
      <label>From <select id="cf-h2h-start"></select></label>
      <label>Through <select id="cf-h2h-end"></select></label>
    </div>
    <p class="cf-note" id="cf-h2h-summary" aria-live="polite"></p>
    <div class="cf-table cf-h2h-scroll" tabindex="0" role="region" aria-label="Head-to-head matrix, scroll to see more teams">
      <table id="cf-h2h-table" aria-describedby="cf-h2h-note"><thead></thead><tbody></tbody></table>
    </div>
    <p class="cf-note" id="cf-h2h-note">Read across for the row team’s wins and losses, with ties shown when recorded. Stronger green means a higher win percentage and stronger red means a lower one, with ties worth half a win. No games means no completed meetings in the available records. An asterisk marks incomplete coverage. Postseason group meetings compare the two teams’ scores.</p>
    <dialog id="cf-h2h-detail" aria-labelledby="cf-h2h-detail-title" data-nosnap-part>
      <form method="dialog"><button autofocus>Close</button></form>
      <h3 id="cf-h2h-detail-title"></h3>
      <div id="cf-h2h-meetings"></div>
    </dialog>
  </section>
  <section id="cf-interconference"><h2>Interconference postseason records</h2>
    <div class="cf-all-controls" data-nosnap-part>
      <label>Games <select id="cf-ic-kind"><option value="all">All postseason</option><option value="cfp">CFP</option><option value="bowl">Bowls</option><option value="nit">NIT</option></select></label>
      <label>From <select id="cf-ic-start"></select></label>
      <label>Through <select id="cf-ic-end"></select></label>
    </div>
    <p class="cf-note" id="cf-ic-summary" aria-live="polite"></p>
    <div class="cf-table"><table id="cf-ic-table"><thead><tr>
      <th data-sort="name"><button type="button">Opponent conference</button></th><th class="n" data-sort="games"><button type="button">Games</button></th>
      <th class="n" data-sort="recordSort"><button type="button">Record</button></th><th class="n" data-sort="winPct"><button type="button">Win %</button></th>
      <th class="n" data-sort="pf"><button type="button">Points for</button></th><th class="n" data-sort="pa"><button type="button">Points against</button></th>
      <th class="n" data-sort="margin"><button type="button">Avg. margin</button></th>
    </tr></thead><tbody></tbody><tfoot></tfoot></table></div>
    <p class="cf-note" id="cf-ic-note">Completed CFP, bowl and NIT games between this conference and another, the same games the Conference Cup counts head to head. Each game counts once; a playoff third-place game counts as a bowl. NIT and 2020 playoff group stages, and the 2020 four-team NIT semifinals, have no single opponent and are not included. Conference championship games are always within one conference. Points use standard scoring. Seasons without published results are left out, not counted as zero, and unfinished games are not counted.</p>
  </section>
  <section id="cf-trophies"><h2>Conference trophy case</h2><p class="cf-note" id="cf-trophy-note"></p><div id="cf-national-trophies"></div><div id="cf-trophy-collections"></div></section>
  <section id="cf-ccg-history"><h2>Conference Championship History</h2><div class="cf-all-controls"><label>Featured trophy season <select id="cf-ccg-season"></select></label></div>
    <div class="cf-ccg-feature" id="cf-ccg-feature" hidden></div><p class="cf-note" id="cf-ccg-note"></p>
    <div class="cf-table"><table id="cf-ccg-table"><thead><tr><th>Season</th><th>Champion</th><th>Runner-up</th><th>Final score</th><th class="n">Championships</th></tr></thead><tbody></tbody></table></div>
  </section>
  <section id="cf-drafts"><h2>Draft history</h2>
    <div class="cf-all-controls" data-nosnap-part><label id="cf-draft-pick" hidden>Draft <select id="cf-draft-select"></select></label></div>
    <p class="cf-note" id="cf-draft-summary" aria-live="polite"></p>
    <div class="cf-table"><table id="cf-draft-table"><thead><tr><th class="n">Pick</th><th>Player</th><th>Pos.</th><th>Team</th><th>NFL</th><th class="n">Overall</th></tr></thead><tbody></tbody></table></div>
    <div id="cf-future-picks"></div>
    <p class="cf-note" id="cf-draft-note">Draft boards follow the season selector. Picks come from Sleeper; the 2020–2021 rookie drafts Sleeper has no records for come from the commissioner's draft sheets and are labelled. Team names are as of that season. Traded picks: a board lists the team that made each pick. Future picks list current ownership, with every traded pick marked. Draft grades are not part of this page.</p>
  </section>
  <section id="cf-records"><h2>Record book</h2>
    <div class="cf-legend-views" role="group" aria-label="Record book view" data-nosnap-part><button type="button" data-records="conference" aria-pressed="true">Conference records</button><button type="button" data-records="national" aria-pressed="false">National records held</button></div>
    <p class="cf-note" id="cf-records-summary" aria-live="polite"></p>
    <div class="cf-records" id="cf-records-lists"></div>
    <p class="cf-note" id="cf-records-note">Conference records are this conference's own top entries from the All-Time Records rankings: the same lists and rules as the Records page with its conference filter. A score counts for the team's conference; a game record between two conferences counts for both. National records held lists entries in the national top lists that belong to this conference's teams, with their national rank. Franchise records total each franchise's conference titles and postseason wins from All-time standings. Streaks count regular-season weeks 1–11, carried across seasons; a tie ends a streak. † = a game whose standard score would have flipped it.</p>
  </section>
</main>
<p class="cf-empty" id="cf-error" role="status" hidden></p>
</div>
<script id="cf-trophy-points" type="application/json">{json.dumps(TR.trophy_display_points())}</script>
<script src="assets/trophy.js"></script><script src="assets/line-chart.js"></script><script src="assets/conference.js"></script>
{{SECTIONS}}
</body></html>
"""
    # Keep the standard collapsible / Save Image controls shared with every report page.
    from site_common import SECTIONS_JS
    page = page_head(f"{lcfg.brand()} {lcfg.term(cap=True)}", css) + body.replace("{SECTIONS}", SECTIONS_JS)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(page, encoding="utf-8")


def write_comparison_page(path=COMPARISON_PAGE):
    """National Conference Comparison hub (CP-15, task 5.29.12): reads index.json's comparison block.
    Hidden-dev; the Conferences landing destination does not change without CW's approval."""
    css = CSS + """
.cc-views{display:inline-flex;border:1px solid var(--line);border-radius:8px;overflow:hidden}
.cc-views button{border:0;background:var(--panel);color:var(--ink);padding:6px 12px;font:700 13px var(--num);cursor:pointer}
.cc-views button+button{border-left:1px solid var(--line)}.cc-views button[aria-pressed="true"]{background:var(--ink);color:var(--panel)}
.cc-conf{display:inline-flex;align-items:center;gap:8px;font-weight:700}.cc-conf img{width:30px;height:30px;object-fit:contain;background:#fff;border-radius:6px;padding:2px;box-sizing:border-box}
.cc-retired{font-weight:400;color:var(--mute);font-size:12px}
#cc-table th small{display:block;font-weight:400;text-transform:none;letter-spacing:0;color:var(--mute)}
#cc-table td:first-child{color:inherit;font-weight:inherit}
#cc-page,#cc-compare{min-width:0;max-width:100%}
"""
    body = f"""
<div class="wrap">
{menu_html("conference", ("conference",))}
<header class="cf-head" style="--cf-bg:#14213a;--cf-ink:#fff"><div><div class="eyebrow">National</div><h1>Conference Comparison</h1><div class="summary" id="cc-summary"></div></div></header>
<main id="cc-page">
  <section id="cc-compare"><h2>Conferences compared</h2>
    <div class="cf-all-controls" data-nosnap-part>
      <label>Season <select id="cc-season"><option value="">All seasons</option></select></label>
      <div class="cc-views" role="group" aria-label="Figures"><button type="button" data-view="volume" aria-pressed="true">Totals</button><button type="button" data-view="rate" aria-pressed="false">Per 100 team-seasons</button></div>
      <label><input type="checkbox" id="cc-retired" checked> Include retired conferences</label>
    </div>
    <p class="cf-note" id="cc-note" aria-live="polite"></p>
    <div class="cf-table"><table id="cc-table"><thead><tr></tr></thead><tbody></tbody></table></div>
    <p class="cf-note">Built from the same data as each Conference page. <b>Totals</b> are volume: they grow with seasons played and conference size. <b>Per 100 team-seasons</b> divides each count by the conference's team-seasons in the selection, so conferences of different sizes and ages compare fairly. Columns marked "rate" are already normalized and are the same in both views. Postseason counts use the Conference Cup's game set: Final Four = the playoff round before the title game; a playoff third-place game counts as a bowl. Interconference record = completed CFP, bowl and NIT games against other conferences. Std. PPG uses standard scoring. Cup wins count completed Conference Cup seasons; Prestige is the latest completed grade in the selection. Historical membership is per season, so a retired conference keeps the seasons it played. — = source data unavailable, not zero. No composite score is shown.</p>
  </section>
</main>
<p class="cf-empty" id="cf-error" role="status" hidden></p>
</div>
<script src="assets/conference-comparison.js"></script>
{{SECTIONS}}
</body></html>
"""
    from site_common import SECTIONS_JS
    page = page_head(f"{lcfg.brand()} Conference Comparison", css) + body.replace("{SECTIONS}", SECTIONS_JS)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(page, encoding="utf-8")


def build(data_dir=DATA_DIR, page=PAGE):
    standings = _standings_rows()
    if standings.empty:
        raise FileNotFoundError("No historical or current standings inputs found")
    current_year, conference_meta, current_members, all_seasons = _conference_metadata(standings)
    ranks = _rank_lookup()
    max_points = _max_points_lookup()
    postseason, complete_postseason_years = _postseason_lookup(standings)
    matchups = _matchup_history()
    activity = _activity_lookup()
    active_events = _active_event_lookup()
    display = _league_display()
    colors = _league_art()
    # Use the newest available standings year; in normal builds this is the current season.
    current_year = int(standings["Year"].max())
    current_postseason = _read("data/Postseason_Season.csv")
    current_rows = [row for row in current_postseason.to_dict("records")
                    if row["Year"] == str(current_year) and row["GameID"]]
    h2h_postseason = _head_to_head_postseason(complete_postseason_years, current_rows, current_year)
    interconference = _interconference_postseason(current_year)
    index, pages = build_payload(standings, current_year, ranks, max_points, _trophy_summary(), display, colors,
                                 postseason, complete_postseason_years, conference_meta, current_members, all_seasons,
                                 matchups, activity, active_events, legend_lookup(), h2h_postseason, interconference,
                                 _top25_lookup(), _current_ccg_winners(), record_book(),
                                 _draft_boards(), _future_picks())
    index["comparison"] = _comparison(pages, _postseason_achievements(current_year), current_year)
    team_names = {team["team"] for page_data in pages.values()
                  for season in page_data["seasons"] for team in season["teams"]}
    index["teamLogos"] = {}
    for team in sorted(team_names):
        info = logo_info(team)
        if info:
            index["teamLogos"][team] = {"light": info["src"], "dark": info["dark"]}
    os.makedirs(data_dir, exist_ok=True)
    keep = {"index.json"}
    _write_json(os.path.join(data_dir, "index.json"), index)
    for conference_slug, data in pages.items():
        name = conference_slug + ".json"
        keep.add(name)
        _write_json(os.path.join(data_dir, name), data)
    for old in Path(data_dir).glob("*.json"):
        if old.name not in keep:
            old.unlink()
    write_page(page)
    write_comparison_page()
    print(f"Wrote {len(pages)} Conference payloads and {page}; seasons {min(index['conferences'][0]['seasons'])}–{current_year}")
    return index, pages


if __name__ == "__main__":
    build()
