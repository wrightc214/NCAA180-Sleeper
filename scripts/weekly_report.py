"""
weekly_report.py -- NCAA 180-wide weekly report pages for GitHub Pages.

Writes (repo root is the Pages site):
  reports/week-NN.html   one page per completed regular-season week (all rebuilt each run,
                         so late stat corrections flow through)
  reports/index.html     copy of the latest week
  reports/data/week-NN.json  the numbers behind each page (small; easy to inspect)

Template: templates/weekly_report.html ({{PLACEHOLDER}} substitution, no extra libraries).

Sections: header KPIs, awards (owner shown; up to 10), Playoff Rank top 32 (wins then points,
ties = 0.5 win, movement vs prior week), top 10 scores, conference average, top starter
per position.

Awards: High Score, Biggest Blowout, Closest Game, Bad Beat (highest score in a loss),
Lucky Win (lowest score in a win), Low Score, You Beat Yourself (losers only whose best
lineup beat the opponent's actual score; biggest MaxPoints - PointsFor; needs
data/MaxPoints_Season.csv, skipped with a warning if missing), Exceeding Expectations (most
points above the GAME-TIME projection of the lineup actually started, from
data/TeamProjectionsGametime_Season.csv; orphans excluded; skipped for weeks not yet pulled).
Within one week every team faces the same projection feed, so the raw margin ranks fairly.

Logos: award cards use assets/logos/teams/<Team>.png when it exists, else the color bar.
Lists always use color bars (logos are unreadable at that size).

Postseason weeks (task 5.31, CW 2026-12-04): CCG week and postseason weeks are built through
schedule.postseason_end_week, wherever data/WeeklyAwards_Season.csv has the week. All awards
are limited to NCAA 180 teams listed for that week in Postseason_Season.csv. Game awards
(Biggest Blowout, Closest Game, Bad Beat, Lucky Win) also require a single opponent --
the pairings league_matchups.py writes into Matchups_Season.csv from
Postseason_Season.csv (OpponentLeagueID; the same rows weekly_awards.py pairs). Sleeper's own
postseason matchups are never used. NIT groups have no single opponent there, so they stay out of
the game awards. Game awards name the game ("Peach Quad · First Round", "Vulcan Bowl"). The
Playoff Rank table, Unbeaten/Winless, Great Coaching and Biggest Upset need regular-season
standings or a 1v1 result chain and are left off postseason pages.
FINISHED_WEEK (the week the gate processed) caps the weeks built, so index.html is that week;
work/report_index_week.txt records the week index.html shows (report_png.py / discord_post.py).
CWD must be repo root. Run after matchups, scores, max_points.
"""
import html
import json
import os
from urllib.parse import quote
import sys
from datetime import datetime, timezone

import math
import re

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from site_common import SECTIONS_JS, logo_html, menu_html, week_round  # noqa: E402
from poll_common import ranks_for_week  # noqa: E402
from week_status import completed_weeks as finished_weeks  # noqa: E402
import league_config as lcfg  # noqa: E402 (shared settings: config/league.json)
from postseason_weeks import postseason_teams  # noqa: E402
import standard_results  # noqa: E402 (standard-scoring scores/results)

MATCHUPS = "data/Matchups_Season.csv"
SCORES = "data/Scores_Season.csv"
MAXPTS = "data/MaxPoints_Season.csv"
GAMETIME = "data/TeamProjectionsGametime_Season.csv"
TEAMS = "data/Teams.csv"
COLORS = "data/Colors - Teams.csv"
PLAYERS = "data/Players.csv"
TEMPLATE = "templates/weekly_report.html"
OUT_DIR = "reports"
LOGO_DIR = "assets/logos/teams"
LAST_REGULAR_WEEK = lcfg.last_regular_week()
CCG_WEEK = int(lcfg.cfg()["schedule"]["ccg_week"])
POSTSEASON_END_WEEK = int(lcfg.cfg()["schedule"]["postseason_end_week"])
AWARDS = "data/WeeklyAwards_Season.csv"
POSTSEASON = "data/Postseason_Season.csv"
INDEX_WEEK = "work/report_index_week.txt"
LEAGUE_COLORS = "data/Colors - Leagues.csv"
N_LEAGUES = 15
UPSET_FIRST_WEEK = 5  # earlier weeks have too few games for a meaningful pregame estimate
# Pregame sim (CW's Excel method, refined 2026-10-13 by backtest on 4,859 games 2021-2026):
SIM_MEAN_SHRINK = 1  # each team's mean includes this many league-average games (pulls early hot/cold starts in)
SIM_SD_SHRINK = 4    # each team's spread blends in this many games at the league-wide spread
# Scores use Student-t odds (df = games of both teams - 2 + SIM_SD_SHRINK): fatter tails with fewer games.

LEAGUE_DISPLAY = lcfg.league_display()  # friendly names: data/LeagueShortNames.csv
POSITIONS = ["QB", "RB", "WR", "TE", "K", "DEF"]
e = html.escape


# ---------------------------------------------------------------- data
def load():
    m = standard_results.apply(pd.read_csv(MATCHUPS, dtype=str))  # standard scores; 2026+ results on them
    m["Week"] = m["Week"].astype(int)
    m["P"] = m["PointsFor"].astype(float)
    m["PA"] = m["PointsAgainst"].astype(float)
    t = pd.read_csv(TEAMS, dtype=str, encoding="utf-8-sig").rename(
        columns={"League": "LeagueName", "Roster ID": "RosterID"})
    m = m.merge(t[["LeagueName", "RosterID", "Team"]], on=["LeagueName", "RosterID"], how="left")
    # postseason games can cross leagues: the opponent's league is OpponentLeagueID (same league before)
    olid = m["OpponentLeagueID"] if "OpponentLeagueID" in m.columns else pd.Series("", index=m.index)
    m["OppLeagueID"] = olid.where(olid.notna() & (olid.astype(str).str.strip() != ""), m["LeagueID"])
    opp = m[["LeagueID", "Week", "RosterID", "Team"]].rename(
        columns={"LeagueID": "OppLeagueID", "RosterID": "OpponentRosterID", "Team": "OppTeam"})
    m = m.merge(opp, on=["OppLeagueID", "Week", "OpponentRosterID"], how="left")
    m["Lg"] = m["LeagueName"].map(LEAGUE_DISPLAY).fillna(m["LeagueName"])
    m["Team"] = m["Team"].fillna(m["OwnerName"])
    return m


def past_seasons():
    """[(year, matchups)] for every finished season in Matchups_Historic.csv: regular season only,
    results as recorded that season, that season's team names. [] if the file is missing."""
    path = "data/Matchups_Historic.csv"
    if not os.path.exists(path):
        return []
    import team_names as tn
    h = pd.read_csv(path, dtype=str)
    h = h[(h["IsRegularSeason"].astype(str) == "True") & h["Outcome"].isin(["Win", "Loss", "Tie"])].copy()
    h["Week"] = h["Week"].astype(int)
    h["P"] = h["PointsFor"].astype(float)
    h["PA"] = h["PointsAgainst"].astype(float)
    h["LeagueName"] = h["LeagueName"].str.strip()
    out = []
    for y, m in h.groupby("Year"):
        n = tn.names(y)[["LeagueName", "RosterID", "Team"]].copy()
        n["LeagueName"] = n["LeagueName"].str.strip()
        n = n.drop_duplicates(["LeagueName", "RosterID"])
        m = m.merge(n, on=["LeagueName", "RosterID"], how="left")
        opp = m[["LeagueID", "Week", "RosterID", "Team"]].rename(columns={"RosterID": "OpponentRosterID", "Team": "OppTeam"})
        m = m.merge(opp, on=["LeagueID", "Week", "OpponentRosterID"], how="left")
        m["Lg"] = m["LeagueName"].map(LEAGUE_DISPLAY).fillna(m["LeagueName"])
        m["Team"] = m["Team"].fillna(m["OwnerName"])
        m["OppTeam"] = m["OppTeam"].fillna("")
        out.append((int(y), m))
    return out


def awards_weeks(year):
    """Weeks with combined awards (weekly_awards.py) for the season."""
    if not os.path.exists(AWARDS):
        return set()
    a = pd.read_csv(AWARDS, dtype=str)
    return set(a.loc[a["Year"] == str(year), "Week"].astype(int))


def finished_cap():
    """FINISHED_WEEK from the gate (int), or None when not set."""
    v = os.environ.get("FINISHED_WEEK", "").strip()
    return int(v) if v.isdigit() and int(v) > 0 else None


def completed_weeks(m, awarded=None):
    """Regular-season weeks as before; postseason weeks (CCG through postseason_end_week) when the
    awards data has them. Capped at FINISHED_WEEK when the gate set it."""
    year = m["Year"].iloc[0]
    have = set(m["Week"])
    awarded = awards_weeks(year) if awarded is None else awarded
    cap = finished_cap() or POSTSEASON_END_WEEK
    return [w for w in finished_weeks(year) if w in have and w <= cap
            and (w <= LAST_REGULAR_WEEK or (w <= POSTSEASON_END_WEEK and w in awarded))]


def standings(m, upto):
    r = m[m["Week"] <= upto].copy()
    r["Wv"] = (r["Outcome"] == "Win") * 1.0 + (r["Outcome"] == "Tie") * 0.5
    # Expected wins: share of the other 179 teams outscored each week (ties = half)
    r["ExpW"] = r.groupby("Week")["P"].transform(lambda p: (p.rank(method="average") - 1) / (len(p) - 1))
    s = r.groupby(["LeagueName", "RosterID"], as_index=False).agg(
        Team=("Team", "last"), Lg=("Lg", "last"), Owner=("OwnerName", "last"),
        Wv=("Wv", "sum"), Pts=("P", "sum"), ExpW=("ExpW", "sum"),
        W=("Outcome", lambda x: int((x == "Win").sum())),
        L=("Outcome", lambda x: int((x == "Loss").sum())),
        T=("Outcome", lambda x: int((x == "Tie").sum())))
    s["Luck"] = s["Wv"] - s["ExpW"]
    s["key"] = list(zip(s["Wv"], s["Pts"].round(2)))
    s["Rank"] = s["key"].rank(method="min", ascending=False).astype(int)
    return s.sort_values("Rank")


def game(r):
    return {"Team": r.Team, "Lg": r.Lg, "Owner": r.OwnerName, "P": round(r.P, 2),
            "Opp": r.OppTeam, "PA": round(r.PA, 2), "Margin": round(r.P - r.PA, 2)}


def win_prob(a, b, league_mean, league_sd):
    """Pregame P(A beats B) from each team's prior scores (Series of points). CW's sim, refined:
    mean = (n x own mean + SIM_MEAN_SHRINK x league mean) / (n + SIM_MEAN_SHRINK);
    sd^2 = ((n-1) x own var + SIM_SD_SHRINK x league var) / (n - 1 + SIM_SD_SHRINK), widened by
    (1 + 1/n) for the uncertainty in the mean itself; P = Student-t CDF of the mean gap over the
    combined sd. Backtest (2021-2026 weeks 2-11): underdogs the old normal/own-sd model gave ~1%
    actually won ~13%; this version's buckets land within a few points of what happened."""
    from scipy.stats import t as student_t

    def est(x):
        n = len(x)
        mu = (n * x.mean() + SIM_MEAN_SHRINK * league_mean) / (n + SIM_MEAN_SHRINK)
        var = (max(n - 1, 0) * (x.var() if n > 1 else 0.0) + SIM_SD_SHRINK * league_sd ** 2) / (max(n - 1, 0) + SIM_SD_SHRINK)
        return mu, var * (1 + 1 / n), n
    (ma, va, na), (mb, vb, nb) = est(a), est(b)
    return float(student_t.cdf((ma - mb) / math.sqrt(va + vb), max(na + nb - 2, 0) + SIM_SD_SHRINK))


def pct_label(p):
    """Win chance for display; never 0% or 100%."""
    return "<1%" if p < 1 else (">99%" if p > 99 else f"{p:.0f}%")


def upset(m, W, done=None):
    """Biggest Upset: the winner with the lowest pregame win probability (win_prob, from
    regular-season scores BEFORE week W). None before UPSET_FIRST_WEEK. done: finished weeks
    (default: this season's, from week_status)."""
    if W < UPSET_FIRST_WEEK:
        return None
    done = finished_weeks(m["Year"].iloc[0]) if done is None else done
    prior = m[m["Week"].isin([w for w in done if w < W])]
    if prior.empty:
        return None
    lm, lsd = prior["P"].mean(), prior["P"].std()
    by = {k: g["P"] for k, g in prior.groupby(["LeagueID", "RosterID"])}
    w = m[(m["Week"] == W) & (m["Outcome"] == "Win")]
    best = None
    for r in w.itertuples():
        a, b = by.get((r.LeagueID, r.RosterID)), by.get((r.LeagueID, r.OpponentRosterID))
        if a is None or b is None:
            continue
        p = win_prob(a, b, lm, lsd)
        if best is None or p < best[0]:
            best = (p, r)
    if best is None:
        return None
    p, r = best
    return {**game(r), "WinPct": round(p * 100, 1)}


def top_players(sc, pos_map, W):
    """Top starter per position across all leagues for week W."""
    out = []
    st = sc[(sc["wk"] == W) & sc["st"]].copy()
    st["pos"] = st["player_id"].map(pos_map)
    best = st.sort_values("pts", ascending=False).drop_duplicates("player_id")
    best = best.assign(_r=best["pts"].round(2))
    for p in POSITIONS:
        b = best[best["pos"] == p]
        if not len(b):
            continue
        # Equal top scores all get a row (CW, 2026-12-08), in a fixed order.
        b = b[b["_r"] == b["_r"].max()].assign(_n=lambda x: x["label"].astype(str).str.casefold())
        for r in (row for _, row in b.sort_values(["_n", "player_id"]).iterrows()):
            lab = str(r["label"]) if isinstance(r["label"], str) else str(r["player_id"])
            out.append({"Pos": p, "Name": lab.split(",")[0],
                        "NFL": lab.split("(")[-1].rstrip(")") if "(" in lab else "",
                        "Pts": round(r["pts"], 2),
                        "Started": int(st.loc[st["player_id"] == r["player_id"], "league_id"].nunique())})
    return out


# ---------------------------------------------------------------- postseason weeks (task 5.31)
def _bracket_order(n):
    order = [1, 2]
    while len(order) < n:
        size = len(order) * 2
        order = [x for s in order for x in (s, size + 1 - s)]
    return order


def _rename(event, year, raw):
    r = lcfg.cfg()["postseason"]["display"].get("round_renames", {}).get(event, {})
    return r.get(str(year), {}).get(raw) or r.get("*", {}).get(raw) or raw


def game_names(year):
    """{(LeagueID, RosterID, Week): display name} for this season's postseason games in
    Postseason_Season.csv: '<Conf> Championship', '<Bowl>', '<Bowl> Quad · <round>' (Playoff
    rounds before the Elite 8 bowls, by bracket quadrant), '<host bowl> · <round>', 'NIT <round>'."""
    if not os.path.exists(POSTSEASON) or os.path.getsize(POSTSEASON) <= 1:
        return {}
    p = pd.read_csv(POSTSEASON, dtype=str).fillna("")
    p = p[p["Year"] == str(year)]
    ps = lcfg.cfg()["postseason"]
    rounds = ps["playoff"].get("rounds", [])
    quad_label = ps["display"].get("bracket", {}).get("quad_label", "{bowl} Quad")
    quad_bowls, pos = [], {}
    if rounds:
        try:
            import _postseason_common as psc
            quad_bowls = psc.playoff_round_bowls(year).get(str(len(rounds) - 2), [])
        except Exception as ex:
            print(f"Quad bowls unavailable ({ex}); playoff games named by round only.")
        n = 2 ** len(rounds)
        pos = {seed: i for i, seed in enumerate(_bracket_order(n))}
    e8 = len(rounds) - 2  # playoff round number (1-based) whose games the quads feed

    def name(r):
        bowl = r.BowlName.strip()
        if r.Round == "CCG":
            return f"{r.Stage} Championship" if r.Stage else "Conference Championship"
        if r.Round == "Bowl":
            return bowl or "Bowl"
        stage = _rename(r.Round, year, r.Stage)
        if r.Round == "NIT":
            stage = f"NIT {stage}" if stage else "NIT"
            return f"{bowl} · {stage}" if bowl and not bowl.startswith("Group") else stage
        if bowl:
            return f"{bowl} · {stage}"
        try:
            rnd, seed = int(float(r.PlayoffRound)), int(float(r.Seed))
        except ValueError:
            return stage
        if quad_bowls and rnd <= e8 and seed in pos:
            b = quad_bowls[min(pos[seed] * len(quad_bowls) // len(pos), len(quad_bowls) - 1)]
            quad = quad_label.replace("{bowl}", re.sub(r"\s*Bowl$", "", b))
            return f"{quad} · {stage}"
        return stage

    return {(r.LeagueID, r.RosterID, int(r.Week)): name(r) for r in p.itertuples() if r.Week}


def pgame(r, label=""):
    """game() for a postseason row: opponent and margin only for a real NCAA 180 game."""
    real = bool(label) and pd.notna(r.OpponentRosterID) and r.OpponentRosterID != "" and pd.notna(r.PA) and r.Outcome in ("Win", "Loss", "Tie")
    return {"Team": r.Team, "Lg": r.Lg, "Owner": r.OwnerName, "P": round(r.P, 2),
            "Opp": (r.OppTeam if isinstance(r.OppTeam, str) else "") if real else "",
            "PA": round(r.PA, 2) if real else None, "Margin": round(r.P - r.PA, 2) if real else None,
            "Game": label, "Outcome": r.Outcome if real else ""}


def post_week_data(m, sc, mx, pos_map, W, gp=None, names=None):
    """Postseason/CCG week: only scheduled teams qualify; game awards require a single opponent."""
    year = m["Year"].iloc[0]
    names = game_names(year) if names is None else names
    eligible = postseason_teams(year, W)
    keys = pd.MultiIndex.from_frame(m[["LeagueID", "RosterID"]])
    w = m[(m["Week"] == W) & m["P"].notna() & keys.isin(eligible)].copy()
    if w.empty:
        return None
    w["Game"] = [names.get((str(a), str(b), W), "") for a, b in zip(w["LeagueID"], w["RosterID"])]
    # a real game: an opponent from Postseason_Season (league_matchups.py) and a result.
    # NIT group rows carry a group result but no opponent, so they never count.
    real = w[(w["Game"] != "") & w["OpponentRosterID"].fillna("").ne("") & w["PA"].notna()
             & w["Outcome"].isin(["Win", "Loss", "Tie"])].copy()
    G = lambda r: pgame(r, r.Game)  # noqa: E731
    d = {"week": W, "phase": "ccg" if W == CCG_WEEK else "post", "round": week_round(year, W),
         "avg": round(w["P"].mean(), 2), "median": round(w["P"].median(), 2),
         "games": int(len(real) // 2)}
    d["top_scores"] = [G(r) for r in w.nlargest(10, "P").itertuples()]
    lg = w.groupby("Lg")["P"].mean().sort_values(ascending=False)
    d["leagues"] = [{"Lg": k, "Avg": round(v, 2)} for k, v in lg.items()]

    aw = {"high": G(next(w.nlargest(1, "P").itertuples())), "low": G(next(w.nsmallest(1, "P").itertuples()))}
    wins = real[real["Outcome"] == "Win"].copy()
    wins["Mg"] = wins["P"] - wins["PA"]
    losses = real[real["Outcome"] == "Loss"]
    if not wins.empty:
        aw["blowout"] = G(next(wins.nlargest(1, "Mg").itertuples()))
        aw["closest"] = G(next(wins.nsmallest(1, "Mg").itertuples()))
        aw["lucky"] = G(next(wins.nsmallest(1, "P").itertuples()))
    if not losses.empty:
        aw["badbeat"] = G(next(losses.nlargest(1, "P").itertuples()))
    if sc is not None:
        b = sc[(sc["wk"] == W) & ~sc["st"]].groupby(["league_id", "roster_id"], as_index=False)["pts"].sum()
        x = w.merge(b, left_on=["LeagueID", "RosterID"], right_on=["league_id", "roster_id"], how="inner")
        if not x.empty:
            r = next(x.nlargest(1, "pts").itertuples())
            aw["bench"] = {**G(r), "Bench": round(r.pts, 2)}
    if mx is not None:
        y = w.merge(mx[mx["Week"] == W][["LeagueID", "RosterID", "MaxPoints"]], on=["LeagueID", "RosterID"], how="inner")
        if not y.empty:
            y["Left"] = y["MaxPoints"] - y["P"]
            r = next(y.nlargest(1, "Left").itertuples())
            if r.Left > 0:
                aw["ybs"] = {**G(r), "Max": round(r.MaxPoints, 2), "Left": round(r.Left, 2)}
    if gp is not None:
        x = w.merge(gp[gp["Week"] == W][["LeagueID", "RosterID", "ProjStarters"]], on=["LeagueID", "RosterID"], how="inner")
        x = x[(x["OwnerID"] != "Orphan") & (x["ProjStarters"] > 0)].copy()
        if not x.empty:
            x["Over"] = x["P"] - x["ProjStarters"]
            r = next(x.nlargest(1, "Over").itertuples())
            aw["exceed"] = {**G(r), "Proj": round(r.ProjStarters, 2), "Over": round(r.Over, 2)}
    d["awards"] = aw
    d["players"] = top_players(sc, pos_map, W) if sc is not None else []
    return d


def week_data(m, sc, mx, pos_map, W, gp=None, done=None):
    if CCG_WEEK <= W <= POSTSEASON_END_WEEK:
        return post_week_data(m, sc, mx, pos_map, W, gp)
    w = m[m["Week"] == W].copy()
    d = {"week": W, "avg": round(w["P"].mean(), 2), "median": round(w["P"].median(), 2)}

    s = standings(m, W)
    d["unbeaten"] = int((s["L"] == 0).sum())
    d["winless"] = int((s["W"] == 0).sum())
    if W > 1:
        prev = standings(m, W - 1)[["LeagueName", "RosterID", "Rank"]].rename(columns={"Rank": "Prev"})
        s = s.merge(prev, on=["LeagueName", "RosterID"], how="left")
        s["Move"] = s["Prev"] - s["Rank"]
    else:
        s["Move"] = None
    top = s[s["Rank"] <= 32]
    d["top32"] = [{"Rank": int(r.Rank), "Team": r.Team, "Lg": r.Lg, "Owner": r.Owner,
                   "Rec": f"{r.W}-{r.L}" + (f"-{r.T}" if r.T else ""), "Pts": round(r.Pts, 2), "Luck": round(r.Luck, 2),
                   "Move": None if pd.isna(r.Move) else int(r.Move)} for r in top.itertuples()]

    d["top_scores"] = [game(r) for r in w.nlargest(10, "P").itertuples()]
    lg = w.groupby("Lg")["P"].mean().sort_values(ascending=False)
    d["leagues"] = [{"Lg": k, "Avg": round(v, 2)} for k, v in lg.items()]

    wins = w[w["Outcome"] == "Win"].copy()
    wins["Mg"] = wins["P"] - wins["PA"]
    losses = w[w["Outcome"] == "Loss"]
    aw = {
        "high": game(w.nlargest(1, "P").iloc[0]),
        "blowout": game(wins.nlargest(1, "Mg").iloc[0]),
        "closest": game(wins.nsmallest(1, "Mg").iloc[0]),
        "badbeat": game(losses.nlargest(1, "P").iloc[0]),
        "lucky": game(wins.nsmallest(1, "P").iloc[0]),
        "low": game(w.nsmallest(1, "P").iloc[0]),
    }
    if mx is not None:
        y = w.merge(mx[mx["Week"] == W][["LeagueID", "RosterID", "MaxPoints"]],
                    on=["LeagueID", "RosterID"], how="inner")
        y = y[(y["Outcome"] == "Loss") & (y["MaxPoints"] > y["PA"])].copy()
        if not y.empty:
            y["Left"] = y["MaxPoints"] - y["P"]
            r = y.nlargest(1, "Left").iloc[0]
            aw["ybs"] = {**game(r), "Max": round(r.MaxPoints, 2), "Left": round(r.Left, 2),
                         "Count": int(len(y))}
    if mx is not None:
        g2 = wins.merge(mx[mx["Week"] == W][["LeagueID", "RosterID", "MaxPoints"]],
                        on=["LeagueID", "RosterID"], how="inner")
        g2 = g2[g2["MaxPoints"] > 0].copy()
        if not g2.empty:
            g2["Eff"] = (g2["P"] / g2["MaxPoints"]).round(4)
            # Great Coaching: best lineup efficiency in a win; tie -> narrowest victory
            r = g2.sort_values(["Eff", "Mg"], ascending=[False, True]).iloc[0]
            aw["coach"] = {**game(r), "Max": round(r.MaxPoints, 2), "Eff": float(r.Eff)}
    up = upset(m, W, done)
    if up:
        aw["upset"] = up
    if gp is not None:
        x = w.merge(gp[gp["Week"] == W][["LeagueID", "RosterID", "ProjStarters"]],
                    on=["LeagueID", "RosterID"], how="inner")
        x = x[(x["OwnerID"] != "Orphan") & (x["ProjStarters"] > 0)].copy()
        if not x.empty:
            x["Over"] = x["P"] - x["ProjStarters"]
            r = x.nlargest(1, "Over").iloc[0]
            aw["exceed"] = {**game(r), "Proj": round(r.ProjStarters, 2), "Over": round(r.Over, 2)}
    d["awards"] = aw

    d["players"] = []
    if sc is None:  # past seasons: player scores not kept
        return d
    d["players"] = top_players(sc, pos_map, W)
    return d


# ---------------------------------------------------------------- render
def award_cols(n):
    """Desktop column count for n award cards: one row up to 7, else the 3-5 column
    grid that leaves the fewest empty slots (ties -> fewer columns, i.e. wider cards)."""
    if n <= 7:
        return n
    return min((3, 4, 5), key=lambda c: ((-n) % c, c))


def render(d, weeks, colors, tpl, updated, lcolors, ranks=None, year=None, past=False):
    W = d["week"]
    ranks = ranks or {}

    def rk(team):
        """Poll rank going into this week's games (the poll that applied to week W)."""
        n = ranks.get(team)
        return f'<span style="color:var(--mute);font-size:.85em">#{n}</span> ' if n else ""

    def chip(team):
        bg, fg = colors.get(team, ("#666666", "#ffffff"))
        return f'<span class="chip" style="background:{bg};color:{fg}" aria-hidden="true"></span>'

    def mark(team):
        return logo_html(team, cls="logo") or chip(team)

    def mv(x):
        if x is None:
            return '<span class="eq">–</span>'
        if x > 0:
            return f'<span class="up">▲{x}</span>'
        if x < 0:
            return f'<span class="dn">▼{-x}</span>'
        return '<span class="eq">–</span>'

    def card(label, g, val, unit, note):
        f = os.path.join(LOGO_DIR, f"{g['Team']}.png")
        has = os.path.exists(f)
        strip = f'<div class="ls">{logo_html(g["Team"], alt=g["Team"] + " logo")}</div>' if has else ""
        return (f'<div class="aw"><div class="al">{label}</div>'
                f'<div class="av n">{val}<small>{unit}</small></div>'
                f'<div class="at">{"" if has else chip(g["Team"])}<b>{rk(g["Team"])}{e(g["Team"])}</b></div>'
                f'<div class="ao">{e(g["Owner"])} · {e(g["Lg"])}</div>'
                f'<div class="an">{note}</div>{strip}</div>')

    a = d["awards"]
    post = d.get("phase") in ("ccg", "post")
    if post:
        return render_post(d, colors, tpl, updated, lcolors, ranks, year, card, chip, rk)
    cards = [
        card("High score", a["high"], f'{a["high"]["P"]:.2f}', "pts", f'over {e(a["high"]["Opp"])}'),
        card("Biggest blowout", a["blowout"], f'+{a["blowout"]["Margin"]:.2f}', "margin",
             f'{a["blowout"]["P"]:.2f}–{a["blowout"]["PA"]:.2f} over {e(a["blowout"]["Opp"])}'),
        card("Closest game", a["closest"], f'{a["closest"]["Margin"]:.2f}', "margin",
             f'{a["closest"]["P"]:.2f}–{a["closest"]["PA"]:.2f} over {e(a["closest"]["Opp"])}'),
        card("Bad beat", a["badbeat"], f'{a["badbeat"]["P"]:.2f}', "pts in a loss",
             f'Lost to {e(a["badbeat"]["Opp"])}, {a["badbeat"]["PA"]:.2f}'),
        card("Lucky win", a["lucky"], f'{a["lucky"]["P"]:.2f}', "pts in a win",
             f'Beat {e(a["lucky"]["Opp"])}, {a["lucky"]["PA"]:.2f}'),
        card("Low score", a["low"], f'{a["low"]["P"]:.2f}', "pts", f'vs. {e(a["low"]["Opp"])}'),
    ]
    if "coach" in a:
        c = a["coach"]
        cards.append(card("Great coaching", c, f'{c["Eff"] * 100:.1f}%', "of max points",
                          f'{c["P"]:.2f} of a possible {c["Max"]:.2f}; beat {e(c["Opp"])} by {c["Margin"]:.2f}'))
    if "upset" in a:
        u = a["upset"]
        cards.append(card("Biggest upset", u, pct_label(u["WinPct"]), "pregame win chance",
                          f'Beat {e(u["Opp"])} {u["P"]:.2f}–{u["PA"]:.2f}'))
    if "exceed" in a:
        x = a["exceed"]
        cards.append(card("Exceeding expectations", x, f'+{x["Over"]:.2f}', "pts over projection",
                          f'Scored {x["P"]:.2f}, projected {x["Proj"]:.2f} at kickoff'))
    if "ybs" in a:
        y = a["ybs"]
        cards.append(card("You beat yourself", y, f'{y["Left"]:.2f}', "pts left",
                          f'Scored {y["P"]:.2f}, best lineup {y["Max"]:.2f}, lost to '
                          f'{e(y["Opp"])} {y["PA"]:.2f}'))

    rows = "".join(
        f'<tr><td class="n">{r["Rank"]}</td><td class="mv">{mv(r["Move"])}</td>'
        f'<td class="tm">{chip(r["Team"])}<b>{rk(r["Team"])}{e(r["Team"])}</b><small>{e(r["Owner"])} · {e(r["Lg"])}</small></td>'
        f'<td class="n">{r["Rec"]}</td><td class="n">{r["Pts"]:.2f}</td>'
        f'<td class="n {"up" if r["Luck"] > 0.005 else "dn" if r["Luck"] < -0.005 else "eq"}">{r["Luck"]:+.2f}</td></tr>'
        for r in d["top32"])
    def result(g):
        """Top-score row result; a top score that LOST stands out in red with the winning score."""
        if g["Margin"] > 0:
            return f'def. {e(str(g["Opp"]))}'
        if g["Margin"] < 0:
            return f'<b class="dn">lost to {e(str(g["Opp"]))}, {g["PA"]:.2f}</b>'
        return f'tied {e(str(g["Opp"]))}'

    ts = "".join(
        f'<li><span class="n rk">{i + 1}</span>{chip(g["Team"])}<span class="nm"><b>{rk(g["Team"])}{e(g["Team"])}</b>'
        f'<small>{e(g["Owner"])} · {e(g["Lg"])} · {result(g)}</small></span>'
        f'<span class="n v">{g["P"]:.2f}</span></li>' for i, g in enumerate(d["top_scores"]))
    lo, hi = 115, max(l["Avg"] for l in d["leagues"])
    lo = min(lo, min(l["Avg"] for l in d["leagues"]) - 5)
    lg = "".join(
        f'<li><span class="ln">{e(l["Lg"])}</span><span class="bar"><i style="width:{(l["Avg"] - lo) / (hi - lo) * 100:.1f}%;background:{lcolors.get(l["Lg"], "var(--gold)")}"></i></span>'
        f'<span class="n">{l["Avg"]:.1f}</span></li>' for l in d["leagues"])
    pl = "".join(
        f'<li><span class="pos">{p["Pos"]}</span><span class="nm"><b>{e(p["Name"])}</b>'
        f'<small>{e(p["NFL"])} · started in {p["Started"]} of {N_LEAGUES} leagues</small></span>'
        f'<span class="n v">{p["Pts"]:.2f}</span></li>' for p in d["players"])
    cur = ' aria-current="page"'
    # shared menu + season/week rows (todo-header-rebuild.md): filled by assets/menu.js
    nav = menu_html("awards" if past else W, ["awards-seasons", f"awards-weeks-{year}"])

    top32 = """<section><h2>Playoff Rank: Top 32 <small>Wins, then points</small></h2>
    <div class="tbl"><table><thead><tr><th class="r">#</th><th>{{PREVHDR}}</th><th>Team</th><th class="r">W-L</th><th class="r">PF</th><th class="r" title="Wins minus expected wins">Luck</th></tr></thead><tbody>{{ROWS}}</tbody></table></div>
    <p class="note">{{MOVENOTE}}Ranked across all 180 teams by wins, then total points. This is not the {{BRAND}} poll.</p>
  </section>"""
    ranksec = top32
    try:  # the NCAA 180 Top 25 poll replaces the Playoff Rank table once a poll exists for this week
        import poll_page
        ps = None if past else poll_page.weekly_section(W)
        if ps:
            ranksec = f"<style>{ps[0]}</style>" + ps[1]
    except Exception as ex:  # fall back to Playoff Rank, never break the report
        print(f"Poll section unavailable ({ex}); using Playoff Rank.")
    out = tpl.replace("{{RANKSEC}}", ranksec)
    for k, v in {
        "WEEK": str(W), "PREVHDR": f"Wk {W - 1}" if W > 1 else "Wk",
        "MOVENOTE": (f"Movement is change in overall standings rank from Week {W - 1}. " if W > 1 else "")
        + "Luck is wins minus expected wins (share of all 179 other teams outscored each week). ",
        "UPDATED": updated, "NAV": nav, "BRAND": lcfg.brand(),
        "YEAR": str(year), "YEARH": f"{year} " if past else "",
        "AVG": f'{d["avg"]:.2f}', "MED": f'{d["median"]:.2f}',
        "UND": str(d["unbeaten"]), "WL": str(d["winless"]),
        "AW": "".join(cards), "AWCOLS": str(award_cols(len(cards))), "ROWS": rows, "TS": ts, "LG": lg, "PL": pl,
    }.items():
        out = out.replace("{{" + k + "}}", v)
    out = out.replace("Bars start at 115 points.", f"Bars start at {lo:.0f} points.")
    if not d["players"]:
        out = out.replace('<ul class="list"></ul>', '<p class="note">Player scores aren\'t kept for this season.</p>')
    # standard sections: fold + collapse all + save image (CW, 2026-11-08)
    return out.replace("</body></html>", SECTIONS_JS + "</body></html>") if "</body></html>" in out else out.replace("</body>", SECTIONS_JS + "</body>")


def render_post(d, colors, tpl, updated, lcolors, ranks, year, card, chip, rk):
    """Postseason/CCG week page (task 5.31): same layout, regular-season-only sections left out."""
    W, a = d["week"], d["awards"]

    def game_note(g):
        """Include the stage for a group game and the opponent for a head-to-head game."""
        if not g.get("Game"):
            return "No game this week"
        if g["PA"] is None:
            return e(g["Game"])
        verb = {"Win": "beat", "Loss": "lost to", "Tie": "tied"}.get(g.get("Outcome"), "vs.")
        return f'{e(g["Game"])}: {verb} {e(g["Opp"])}, {g["PA"]:.2f}'

    def gm(g):
        return f'{e(g["Game"])} · ' if g.get("Game") else ""

    cards = [card("High score", a["high"], f'{a["high"]["P"]:.2f}', "pts", game_note(a["high"]))]
    if "blowout" in a:
        b = a["blowout"]
        cards.append(card("Biggest blowout", b, f'+{b["Margin"]:.2f}', "margin",
                          f'{gm(b)}{b["P"]:.2f}–{b["PA"]:.2f} over {e(b["Opp"])}'))
    if "closest" in a:
        c = a["closest"]
        cards.append(card("Closest game", c, f'{c["Margin"]:.2f}', "margin",
                          f'{gm(c)}{c["P"]:.2f}–{c["PA"]:.2f} over {e(c["Opp"])}'))
    if "badbeat" in a:
        b = a["badbeat"]
        cards.append(card("Bad beat", b, f'{b["P"]:.2f}', "pts in a loss", f'{gm(b)}lost to {e(b["Opp"])}, {b["PA"]:.2f}'))
    if "lucky" in a:
        u = a["lucky"]
        cards.append(card("Lucky win", u, f'{u["P"]:.2f}', "pts in a win", f'{gm(u)}beat {e(u["Opp"])}, {u["PA"]:.2f}'))
    cards.append(card("Low score", a["low"], f'{a["low"]["P"]:.2f}', "pts", game_note(a["low"])))
    if "bench" in a:
        b = a["bench"]
        cards.append(card("Bench tragedy", b, f'{b["Bench"]:.2f}', "bench pts", f'Started {b["P"]:.2f}. {game_note(b)}'))
    if "exceed" in a:
        x = a["exceed"]
        cards.append(card("Exceeding expectations", x, f'+{x["Over"]:.2f}', "pts over projection",
                          f'Scored {x["P"]:.2f}, projected {x["Proj"]:.2f} at kickoff'))
    if "ybs" in a:
        y = a["ybs"]
        cards.append(card("You beat yourself", y, f'{y["Left"]:.2f}', "pts left",
                          f'Scored {y["P"]:.2f}, best lineup {y["Max"]:.2f}. {game_note(y)}'))

    def result(g):
        return game_note(g) if g.get("Game") else "no game this week"

    ts = "".join(
        f'<li><span class="n rk">{i + 1}</span>{chip(g["Team"])}<span class="nm"><b>{rk(g["Team"])}{e(g["Team"])}</b>'
        f'<small>{e(g["Owner"])} · {e(g["Lg"])} · {result(g)}</small></span>'
        f'<span class="n v">{g["P"]:.2f}</span></li>' for i, g in enumerate(d["top_scores"]))
    lo, hi = 115, max(l["Avg"] for l in d["leagues"])
    lo = min(lo, min(l["Avg"] for l in d["leagues"]) - 5)
    lg = "".join(
        f'<li><span class="ln">{e(l["Lg"])}</span><span class="bar"><i style="width:{(l["Avg"] - lo) / (hi - lo) * 100:.1f}%;background:{lcolors.get(l["Lg"], "var(--gold)")}"></i></span>'
        f'<span class="n">{l["Avg"]:.1f}</span></li>' for l in d["leagues"])
    pl = "".join(
        f'<li><span class="pos">{p["Pos"]}</span><span class="nm"><b>{e(p["Name"])}</b>'
        f'<small>{e(p["NFL"])} · started in {p["Started"]} of {N_LEAGUES} leagues</small></span>'
        f'<span class="n v">{p["Pts"]:.2f}</span></li>' for p in d["players"])
    nav = menu_html(W, ["awards-seasons", f"awards-weeks-{year}"])
    rnd = d.get("round") or ""
    phase = "CCG week" if d["phase"] == "ccg" else "postseason"
    out = tpl
    # regular-season-only pieces: Playoff Rank (selection is over), Unbeaten/Winless (records)
    out = out.replace('    <div class="kpi"><b>{{UND}}</b><span>Unbeaten</span></div>\n', "")
    out = out.replace('    <div class="kpi"><b>{{WL}}</b><span>Winless</span></div>\n',
                      f'    <div class="kpi"><b>{d["games"]}</b><span>NCAA 180 games</span></div>\n')
    out = out.replace('<div class="grid">', '<div class="grid" style="grid-template-columns:minmax(0,1fr)">')
    out = out.replace("{{RANKSEC}}", "")
    out = out.replace("One winner across all 180", "NCAA 180 game participants")
    out = out.replace("· {{YEAR}} regular season</div>", f"· {{{{YEAR}}}} {phase}{' · ' + e(rnd) if rnd and rnd != 'CCG' else ''}</div>")
    out = out.replace("Regular season through week {{WEEK}}.", f"{e(lcfg.week_label(W))}{' · ' + e(rnd) if rnd and rnd != 'CCG' else ''}.")
    for k, v in {
        "WEEK": str(W), "UPDATED": updated, "NAV": nav, "BRAND": lcfg.brand(),
        "YEAR": str(year), "YEARH": "",
        "AVG": f'{d["avg"]:.2f}', "MED": f'{d["median"]:.2f}',
        "AW": "".join(cards), "AWCOLS": str(award_cols(len(cards))), "TS": ts, "LG": lg, "PL": pl,
    }.items():
        out = out.replace("{{" + k + "}}", v)
    out = out.replace("Bars start at 115 points.", f"Bars start at {lo:.0f} points.")
    if not d["players"]:
        out = out.replace('<ul class="list"></ul>', '<p class="note">Player scores aren\'t kept for this season.</p>')
    return out.replace("</body></html>", SECTIONS_JS + "</body></html>") if "</body></html>" in out else out.replace("</body>", SECTIONS_JS + "</body>")


def inputs(m):
    """(player scores, max points, position map, game-time projections) for m's season."""
    sc = pd.read_csv(SCORES, dtype=str)
    sc = sc[sc["LeagueYear"] == m["Year"].iloc[0]].copy()
    sc["wk"] = sc["weekNum"].astype(int)
    sc["pts"] = sc["points"].astype(float)
    sc["st"] = sc["is_starter"].str.lower() == "true"
    pl = pd.read_csv(PLAYERS, dtype=str)
    pos_map = dict(zip(pl["player_id"], pl["position"].replace({"FB": "RB"})))
    lab_pos = sc["label"].str.extract(r", ([A-Z]+) \(", expand=False)
    for pid, p in zip(sc["player_id"], lab_pos):
        if pid not in pos_map and isinstance(p, str):
            pos_map[pid] = p

    gp = None
    if os.path.exists(GAMETIME):
        gp = pd.read_csv(GAMETIME, dtype={"LeagueID": str, "RosterID": str})
        gp = gp[gp["Year"].astype(str) == str(m["Year"].iloc[0])]
        gp["Week"] = gp["Week"].astype(int)
    else:
        print(f"WARNING: {GAMETIME} missing; 'Exceeding Expectations' award skipped")
    mx = None
    if os.path.exists(MAXPTS):
        mx = pd.read_csv(MAXPTS, dtype=str)
        mx["Week"] = mx["Week"].astype(int)
        mx["MaxPoints"] = mx["MaxPoints"].astype(float)
    else:
        print(f"WARNING: {MAXPTS} missing; 'You Beat Yourself' award skipped")

    return sc, mx, pos_map, gp


# ---------------------------------------------------------------- main
def main():
    m = load()
    weeks = completed_weeks(m)
    if not weeks:
        print("No completed weeks yet; nothing to build.")
        return
    only = int(sys.argv[1]) if len(sys.argv) > 1 else None
    sc, mx, pos_map, gp = inputs(m)

    c = pd.read_csv(COLORS, dtype=str, encoding="utf-8-sig")
    colors = {r.Team: (r.Primary, r.Secondary) for r in c.itertuples()}
    lc = pd.read_csv(LEAGUE_COLORS, dtype=str, encoding="utf-8-sig")
    full_to_short = {k.upper(): v for k, v in LEAGUE_DISPLAY.items()}
    lcolors = {}
    for r in lc.itertuples():
        short = full_to_short.get(str(r.League).upper())
        bg = str(r.Primary).strip()
        if short and bg:
            lcolors[short] = bg if bg.startswith("#") else "#" + bg
    tpl = open(TEMPLATE, encoding="utf-8").read()
    updated = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    os.makedirs(os.path.join(OUT_DIR, "data"), exist_ok=True)
    year = int(m["Year"].iloc[0])
    hist = past_seasons()
    for y, hm in hist:  # past seasons (CW, 2026-11-08): rebuilt each run, cheap
        if only:
            break
        wk = sorted(set(hm["Week"]))
        for W in wk:
            d = week_data(hm, None, None, {}, W, None, done=wk)
            page = render(d, wk, colors, tpl, updated, lcolors, {}, year=y, past=True)
            with open(os.path.join(OUT_DIR, f"week-{y}-{W:02d}.html"), "w", encoding="utf-8") as f:
                f.write(page)
        print(f"Awards {y}: weeks {wk[0]}-{wk[-1]}")
    for W in weeks:
        if only and W != only:
            continue
        d = week_data(m, sc, mx, pos_map, W, gp)
        if d is None:
            print(f"Week {W}: no NCAA 180 games with scores; skipping awards page.")
            continue
        page = render(d, weeks, colors, tpl, updated, lcolors, ranks_for_week(m["Year"].iloc[0], W), year=year)
        with open(os.path.join(OUT_DIR, f"week-{W:02d}.html"), "w", encoding="utf-8") as f:
            f.write(page)
        with open(os.path.join(OUT_DIR, "data", f"week-{W:02d}.json"), "w", encoding="utf-8") as f:
            json.dump(d, f, indent=1)
        if W == weeks[-1]:
            with open(os.path.join(OUT_DIR, "index.html"), "w", encoding="utf-8") as f:
                f.write(page)
            os.makedirs(os.path.dirname(INDEX_WEEK), exist_ok=True)
            with open(INDEX_WEEK, "w") as f:  # report_png.py records which week latest.png shows
                f.write(str(W))
        print(f"Week {W}: high {d['awards']['high']['Owner']} {d['awards']['high']['P']}, "
              f"YBS {d['awards'].get('ybs', {}).get('Owner', '-')}")
    print(f"Wrote {OUT_DIR}/ for weeks {weeks[0]}-{weeks[-1]} (index = week {weeks[-1]})")


if __name__ == "__main__":
    main()
