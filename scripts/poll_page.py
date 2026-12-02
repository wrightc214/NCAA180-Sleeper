"""
poll_page.py -- reports/poll.html (latest official poll) plus one archive page per
published poll this season (reports/poll-<type>-wkNN.html), built from data/Poll_Season.csv.

Static HTML (no script needed), so poll_png.py can screenshot sections for Discord.
Sections: the poll (rank, movement, team in its colors, record, BCS score, first-place
votes), others receiving votes + dropped out, ranked games in the week it applies to,
and every bot's rank for each ranked team (dropped best/worst struck through). Team blocks use site_common.team_colors().
CWD must be repo root. Run after poll_aggregate.py. Also writes reports/poll-how.html (poll_how.py).
"""
import html
import os
import sys

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _postseason_common as ps  # noqa: E402
import poll_common as pc  # noqa: E402
from site_common import SECTIONS_JS, logo_html, menu_html, page_head, team_colors  # noqa: E402
from poll_aggregate import ranked_games  # noqa: E402
import league_config as lcfg  # noqa: E402 (shared settings: config/league.json)

COLORS = "data/Colors - Teams.csv"
OUT_DIR = "reports"
e = html.escape

CSS = """
.pt{display:inline-block;padding:3px 9px;border-radius:3px;font-weight:700;line-height:1.25}
td.tm .pt{margin-right:8px}
td.rk{font:700 18px var(--num);width:42px;text-align:right}
.fpv{color:var(--mute);font-size:12px}
.orv{line-height:1.9}
.orv .pt{font-size:13px;padding:1px 7px;margin:0 4px 0 0}
.archive{display:flex;flex-wrap:wrap;gap:6px 14px;font:600 14px var(--num)}
.archive a{color:var(--accent)}.archive b{color:var(--ink)}
ul.games{list-style:none;margin:0;padding:0;display:grid;gap:6px}
ul.games li{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
ul.games .vs{color:var(--mute);font:600 12px var(--num);letter-spacing:.1em}
.rvr{border-left:4px solid var(--gold);padding-left:8px}
#bots td.n{text-align:center;min-width:34px}#bots th.r{text-align:center}
#bots td.drop{color:var(--mute);text-decoration:line-through}
#poll table{border-collapse:separate;border-spacing:0 4px}
#poll tbody td{vertical-align:middle;border:none}
#poll td.lg{width:44px;padding:2px 6px}
#poll td.lg img{width:44px;height:44px;object-fit:contain;display:block;margin:auto}
#poll td.band{padding:7px 12px;border-radius:6px 0 0 6px}
#poll td.band b{display:block;font-weight:700;line-height:1.2}
#poll td.band small{display:block;margin:2px 0 0;padding:0;opacity:.85;color:inherit}
#poll td.bs{text-align:right;padding:7px 6px}
#poll td.be{padding:7px 10px 7px 4px;border-radius:0 6px 6px 0;font-size:12px}
"""


def colors():
    c = pd.read_csv(COLORS, dtype=str, encoding="utf-8-sig").fillna("")
    return {r.Team: team_colors(r.Primary, r.Secondary, r.Background, r.Text, name=r.Team) for r in c.itertuples()}


LOGOS = "assets/logos/teams"  # one PNG per school name (that season's name)


def logo(team, bg=None):
    """Team logo <img>; bg = a fixed background color behind it (team-color chips), else the
    page theme decides (dark alt / glow, site_common.logo_html)."""
    return logo_html(team, bg=bg)


def pill(team, col, rank=None):
    bg, fg = col.get(team, ("#14213a", "#ffffff"))
    r = f"#{rank} " if rank else ""
    return f'<span class="pt" style="background:{bg};color:{fg}">{e(r)}{e(team)}</span>'


def format_record(record):
    wins, losses, ties = record
    return f"{wins}-{losses}" + (f"-{ties}" if ties else "")


def display_record(row, postseason):
    if row.Wins == "" or pd.isna(row.Wins):
        return ""
    ties = int(float(row.Ties)) if str(row.Ties) not in ("", "nan") else 0
    regular = (int(float(row.Wins)), int(float(row.Losses)), ties)
    post = postseason.get((row.LeagueID, row.RosterID))
    if not post:
        return format_record(regular)
    overall = tuple(a + b for a, b in zip(regular, post))
    return f"{format_record(overall)} ({format_record(post)})"


def postseason_records(poll):
    """Count official postseason results through the poll's snapshot week."""
    if poll.empty:
        return {}
    snapshot = poll.iloc[0]
    games = ps.read_season()
    games = games[(games["Year"] == str(snapshot.Year))
                  & (pd.to_numeric(games["Week"], errors="coerce") <= int(snapshot.ThroughWeek))
                  & (games["Round"].isin(("CCG", "Playoff", "Bowl", "NIT")))
                  & (games["Status"] == "Final")
                  & (games["Outcome"].isin(("Win", "Loss", "Tie")))]
    out = {}
    for key, outcomes in games.groupby(["LeagueID", "RosterID"])["Outcome"]:
        counts = outcomes.value_counts()
        out[key] = tuple(counts.get(result, 0) for result in ("Win", "Loss", "Tie"))
    return out


def mv(r, first=False):
    if first:
        return ""
    if str(r.PrevRank) in ("", "nan"):
        return '<span class="up">NEW</span>' if r.Status == "Ranked" else ""
    x = int(float(r.Move)) if str(r.Move) not in ("", "nan") else 0
    return (f'<span class="up">▲{x}</span>' if x > 0 else f'<span class="dn">▼{-x}</span>' if x < 0
            else '<span class="eq">–</span>')


def fname(ptype, week):
    return f"poll-{ptype.lower()}-wk{int(week):02d}.html"


def ballot_bots(cfg, bots):
    """Bots to show for one week's ballots: every bot that actually voted that week (retired ones
    included, so published polls keep their columns), plus enabled bots with no data (shown –)
    unless the week is before the bot's `since` ("YYYY-W" = first ThroughWeek it votes)."""
    present = set(bots["Bot"]) if len(bots) else set()
    yw = (int(bots["Year"].iloc[0]), int(bots["ThroughWeek"].iloc[0])) if len(bots) else None

    def started(b):
        if not b.get("since") or yw is None:
            return True
        y, w = (int(x) for x in str(b["since"]).split("-"))
        return yw >= (y, w)
    return [b for b in cfg["bots"] if b["id"] in present or (b.get("enabled", True) and started(b))]


def bot_grid(cfg, bots, poll, col, ptype):
    """Each ranked team's rank on every bot; the dropped best/worst are struck through."""
    ranked = poll[poll["Status"] == "Ranked"]
    if bots.empty or ranked.empty:
        return ""
    meta = ballot_bots(cfg, bots)
    keys = list(zip(ranked["LeagueID"], ranked["RosterID"]))
    if pc.poll_cfg(cfg, ptype).get("pool") == "playoff_field":  # ranks inside the field
        bots = bots[[k in set(keys) for k in zip(bots["LeagueID"], bots["RosterID"])]].copy()
        bots["Rank"] = bots.groupby("Bot")["Rank"].rank(method="min").astype(int).astype(str)
    br = {(r.Bot, r.LeagueID, r.RosterID): int(r.Rank) for r in bots.itertuples()}
    vs = bots["ValueSource"] if "ValueSource" in bots.columns else pd.Series("", index=bots.index)
    filled = {(b, a, r) for b, a, r, v in zip(bots["Bot"], bots["LeagueID"], bots["RosterID"], vs.fillna(""))
              if v not in ("", "actual", "nan")}
    drop = bool(cfg.get("consensus", {}).get("drop_high_low", True)) and len(meta) >= 3
    head = "".join(f'<th class="r" title="{e(b["name"])}: {e(b.get("blurb", ""))}">{e(b.get("short", b["name"]))}</th>' for b in meta)
    rows = []
    for r, k in zip(ranked.itertuples(), keys):
        vals = [br.get((b["id"],) + k) for b in meta]
        ok = [v for v in vals if v is not None]
        hi_i = vals.index(min(ok)) if drop and ok else -1
        lo_i = len(vals) - 1 - vals[::-1].index(max(ok)) if drop and ok else -1
        cells = "".join(
            f'<td class="n{" drop" if i in (hi_i, lo_i) else ""}">{v if v is not None else "–"}'
            f'{"*" if (b["id"],) + k in filled else ""}</td>' for i, (v, b) in enumerate(zip(vals, meta)))
        rows.append(f'<tr><td class="rk">{int(r.Rank)}</td><td class="tm">{pill(r.Team, col)}</td>{cells}</tr>')
    legend = " · ".join(f'<b>{e(b.get("short", ""))}</b> {e(b["name"])}: {e(b.get("blurb", ""))}' for b in meta)
    marks = (" * = input bridged from the nearest weeks with data." if filled else "") + \
        (" – = no data for this bot." if any(b["id"] not in set(bots["Bot"]) for b in meta) else "")
    legend += marks
    return (f'<section id="bots"><h2>Bot ballots <small>Struck = dropped (best and worst) · <a href="poll-how.html">how each bot works</a></small></h2>'
            f'<div class="tbl"><table><thead><tr><th class="r">Rk</th><th>Team</th>{head}</tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div><p class="note">{legend}</p></section>')



def poll_section(poll, col, prev_ranked, label, pct, link=None):
    """The ranked table (team color bands) + others receiving votes + dropped out, as one <section>.
    Shared by the poll page and the weekly awards report."""
    ranked = poll[poll["Status"] == "Ranked"]
    orv = poll[poll["Status"] == "ORV"]
    first = not prev_ranked and poll["PrevRank"].replace("", None).isna().all()
    def band(team):  # team color band: team name through score (rank, movement, logo stay outside)
        bg, fg = col.get(team, ("#14213a", "#ffffff"))
        return f'background:{bg};color:{fg}'
    postseason = postseason_records(ranked)

    record_label = (" <small>Overall (Postseason)</small>"
                    if any((r.LeagueID, r.RosterID) in postseason for r in ranked.itertuples()) else "")
    rows = "".join(
        f'<tr><td class="rk">{"T-" if r.Tied == "True" else ""}{int(r.Rank)}</td><td class="mv">{mv(r, first)}</td>'
        f'<td class="lg">{logo(r.Team)}</td>'
        f'<td class="band" style="{band(r.Team)}"><b>{e(r.Team)}</b><small>{display_record(r, postseason)} · {e(r.League)}</small></td>'
        f'<td class="n bs" style="{band(r.Team)}">{pct(r.Score)}</td>'
        f'<td class="be" style="{band(r.Team)}">{"(" + str(int(float(r.FirstPlaceVotes))) + ")" if float(r.FirstPlaceVotes or 0) else ""}</td></tr>'
        for r in ranked.itertuples())
    orv_html = ", ".join(f'{e(r.Team)} {pct(r.Score)}' for r in orv.itertuples()) or "None"
    now_keys = set(zip(ranked["LeagueID"], ranked["RosterID"]))
    dropped = [t for k, t in prev_ranked.items() if k not in now_keys]
    dropped_html = ", ".join(e(t) for t in dropped) or "None"

    more = f' <a href="{link}">Full poll</a>' if link else ""
    return (f'<section id="poll"><h2>{e(label)} <small>Score (first-place votes)</small></h2>'
            f'<div class="tbl"><table><thead><tr><th class="r">Rk</th><th></th><th></th><th>Team{record_label}</th><th class="r">Score</th><th></th></tr></thead>'
            f'<tbody>{rows}</tbody></table></div>'
            f'<p class="orv"><b>Others receiving votes:</b> {orv_html}</p>'
            + ("" if first else f'<p class="orv"><b>Dropped out:</b> {dropped_html}</p>') + f'{more}</section>')


def weekly_section(week):
    """(css, html) of the Top 25 poll for results through `week` (latest season), or None."""
    if not os.path.exists(pc.POLL_SEASON):
        return None
    cfg = pc.config()
    p = pd.read_csv(pc.POLL_SEASON, dtype=str).fillna("")
    year = str(p["Year"].astype(int).max())
    p = p[(p["Year"] == year) & (p["PollType"] == "Top25")]
    poll = p[p["ThroughWeek"] == str(week)].copy()
    if poll.empty:
        return None
    poll["_r"] = poll["Rank"].astype(int)
    poll = poll.sort_values(["_r", "Team"])
    prevp = p[p["ThroughWeek"] == str(int(week) - 1)]
    prev = {(r.LeagueID, r.RosterID): r.Team for r in prevp[prevp["Status"] == "Ranked"].itertuples()}
    human = int(float(poll["HumanBallots"].iloc[0] or 0))
    zmode = cfg.get("consensus", {}).get("method") == "zscore" and not human
    pct = (lambda x: f"{float(x):+.2f}") if zmode else (lambda x: f"{float(x):.3f}".lstrip("0"))
    label = pc.poll_cfg(cfg, "Top25").get("label", "Top 25")
    return CSS, poll_section(poll, colors(), prev, label, pct, link="poll.html")

def page(cfg, poll, bots, archive, col, year, week, ptype, prev_ranked):
    pcfg = pc.poll_cfg(cfg, ptype)
    label, size = pcfg.get("label", ptype), int(pcfg["size"])
    ranked = poll[poll["Status"] == "Ranked"]
    orv = poll[poll["Status"] == "ORV"]
    nbots = int(float(poll["BotsUsed"].iloc[0] or 0))
    human = int(float(poll["HumanBallots"].iloc[0] or 0))

    zmode = cfg.get("consensus", {}).get("method") == "zscore" and not human
    final = ptype == "Final"

    def pct(x):
        return f"{float(x):+.2f}" if zmode else f"{float(x):.3f}".lstrip("0")

    first = not prev_ranked and poll["PrevRank"].replace("", None).isna().all()
    poll_html = poll_section(poll, col, prev_ranked, label, pct)
    games = ranked_games(cfg, year, week, poll)
    if len(games) and not final:
        g = "".join(
            f'<li class="{"rvr" if str(r.RankedVsRanked) == "True" else ""}">{pill(r.Team, col, r.Rank)}'
            f'<span class="vs">VS</span>{pill(r.OppTeam, col, r.OppRank if str(r.OppRank) not in ("", "nan") else None)}'
            f'<small>{e(str(r.League))}</small></li>' for r in games.itertuples())
        games_html = (f'<section><h2>Ranked games <small>Week {week + 1}</small></h2><ul class="games">{g}</ul>'
                      f'<p class="note">Gold bar: ranked vs. ranked.</p></section>')
    else:
        games_html = ""

    arch = " ".join(
        (f'<b>{e(a_label)} wk {w}</b>' if (t == ptype and w == week) else f'<a href="{fname(t, w)}">{e(a_label)} wk {w}</a>')
        for t, w, a_label in archive)
    kpi_h = f'<div class="kpi"><b>{human}</b><span>Panel ballots</span></div>' if human else ""
    nm = {b["id"]: b["name"] for b in cfg["bots"] if b.get("enabled", True)}
    post_names = ", ".join(nm[i] for i in ("record", "resume", "efficiency") if i in nm)
    method = (f"Each of the {nbots} bots rates every team; ratings are put on one scale (standard deviations from the "
              "average team). For each team the best and worst bot are dropped (BCS style) and the rest averaged = Score. "
              + ("Final poll: postseason games count as extra games for " + post_names + ", and each "
                 "postseason win adds a bump (playoff rounds +.15/+.25/+.45/+.85/+1.65, CCG and bowl +.15, NIT +.05); "
                 "a semifinal or final winner always ranks above the team it beat. " if final else "")
              + ("The panel's ballots (#1 = " + str(size) + " points) are a second component, averaged with the bots. " if human else "")
              + "Others receiving votes: in at least one counted bot's top " + str(size) + ". "
              "(First-place votes) = bots ranking the team #1.")

    eyebrow = ("Season complete · regular season + postseason" if final
               else f"Results through week {week} · applies to week {week + 1} games")
    body = f"""
<div class="wrap">
{menu_html("poll", ["poll"])}
<header><div><div class="eyebrow">{eyebrow}</div>
<h1>{lcfg.brand()} <em>{e(label)}</em></h1></div>
<div class="kpis"><div class="kpi"><b>{nbots}</b><span>Computer bots</span></div>{kpi_h}</div></header>

{poll_html}
{games_html}
{bot_grid(cfg, bots, poll, col, ptype)}
<section><h2>Archive <small>{year}</small></h2><div class="archive">{arch}</div>
<p class="note">{e(method)} <a href="poll-how.html">How it works</a> · <a href="../data/Poll_Season.csv">Raw CSV</a> · <a href="../data/PollBots_Season.csv">Bot ballots CSV</a></p></section>
</div></body></html>
"""
    return page_head(f"{lcfg.brand()} {label}", CSS) + body


def main():
    if not os.path.exists(pc.POLL_SEASON):
        print(f"{pc.POLL_SEASON} missing; skipping poll page.")
        return
    cfg = pc.config()
    p = pd.read_csv(pc.POLL_SEASON, dtype=str).fillna("")
    year = int(p["Year"].astype(int).max())
    p = p[p["Year"] == str(year)]
    off = p[p["PollType"] != pc.CONSENSUS]
    allbots = pd.read_csv(pc.BOTS_SEASON, dtype=str) if os.path.exists(pc.BOTS_SEASON) else pd.DataFrame(columns=pc.BOT_COLS)
    allbots = allbots[allbots["Year"] == str(year)]
    if off.empty:
        print("No official poll published yet; skipping poll page.")
        return
    col = colors()
    polls = (off[["PollType", "ThroughWeek"]].drop_duplicates()
             .assign(w=lambda d: d["ThroughWeek"].astype(int)).sort_values("w"))
    archive = [(r.PollType, r.w, pc.poll_cfg(cfg, r.PollType).get("label", r.PollType)) for r in polls.itertuples()]
    os.makedirs(OUT_DIR, exist_ok=True)
    html_latest = None
    prev = {}
    for ptype, w, _ in archive:
        poll = off[(off["PollType"] == ptype) & (off["ThroughWeek"] == str(w))].copy()
        poll["_r"] = poll["Rank"].astype(int)
        poll = poll.sort_values(["_r", "Team"])
        bots = allbots[allbots["ThroughWeek"] == str(w)]
        doc = page(cfg, poll, bots, archive, col, year, w, ptype, prev)
        with open(os.path.join(OUT_DIR, fname(ptype, w)), "w", encoding="utf-8") as f:
            f.write(doc.replace("</body></html>", SECTIONS_JS + "</body></html>"))
        ranked = poll[poll["Status"] == "Ranked"]
        prev = {(r.LeagueID, r.RosterID): r.Team for r in ranked.itertuples()}
        html_latest = doc
    with open(os.path.join(OUT_DIR, "poll.html"), "w", encoding="utf-8") as f:
        f.write(html_latest.replace("</body></html>", SECTIONS_JS + "</body></html>"))
    print(f"Wrote {OUT_DIR}/poll.html + {len(archive)} archive page(s)")
    import poll_how  # "How it works" page, built from config/poll.json alongside the poll
    poll_how.main()


if __name__ == "__main__":
    main()
