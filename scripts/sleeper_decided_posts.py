"""
sleeper_decided_posts.py -- post interleague postseason games to each conference's Sleeper chat once
they are decided (task 5.49, CW 2026-12-06).

Which games: every postseason game whose round is in config postseason.decided_posts.events
(Playoff, Bowl, NIT) and whose teams come from more than one league; from
decided_posts.same_league_start on (5.49.1), same-league games too. CCG and the Dwight Fight are
never in that list (Champions League can be added there later). Recipients: each league with a
team in the game (the test league never).

Decided (CW's rule; the live_bounds "proven" calls are NOT used -- live display only):
  1v1    the trailing team has 0 minutes left and the leader's worst case is still ahead:
         leader score - live_bounds.max_drop while the leader has starters to play, else the score.
         Both at 0 minutes = decided: higher score wins; an exact tie goes to the higher seed
         (postseason.tied_game), else the team listed first.
  group  (NIT) decided only when every team is at 0 minutes. Lucky dogs depend on other groups,
         so the line is the group's standings, never "X advances" unless the data has settled it.
Minutes, scores and starters-to-play come from live_model.py through game_notify.build_games.

Runs:
  (default)   after each NFL window (game-notify.yml): games decided since the last run, one batch
              per league = one photo message per game (the card), captioned with the game line and the
              @handles of this league's managers in it; the batch's last caption ends with the link
              (task 5.49.1, CW 2026-12-07). A card that does not render goes as a text message with the
              same caption instead (image "skipped", never retried).
  --settle    Tuesday weekly run (update-leagues.yml): settled (standard) results for completed
              weeks. Posts only games never posted (catch-up batch); a posted result that settled
              scores FLIP gets one correction text post per league (with this league's @handles).
              No flip, nothing sent.
  --deliver   only send what is queued (e.g. right after a hold is released).
  --dry-run   print the plan; nothing sent or written.  --test [--test-source "Pac-12"]: send one
              league's batch to the test league only; ledger untouched.

Ledger data/SleeperDecidedPosts_Season.csv, one row per year/week/game/league/kind: queued ->
pending (reserved and committed before the send) -> sent (confirmed). A result carried in its card's
caption has TextStatus "caption" (the image row is the post); a game counts as posted when its image OR
its text was sent. Week 13 rows from before 5.49.1 (text "sent" + image) stay as they are. A pending row is never resent
automatically (check the chat). A held week (data/SleeperPostseasonMatchupHolds.json) stays queued
until the hold is released. Nothing before postseason.decided_posts.start is ever posted.
"""
import argparse
import csv
import datetime as dt
import json
import os
import subprocess
import sys
import time
import uuid
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import league_config as lcfg  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
LEDGER = ROOT / "data" / "SleeperDecidedPosts_Season.csv"
HOLDS = ROOT / "data" / "SleeperPostseasonMatchupHolds.json"
COLS = ["Year", "Week", "GameID", "LeagueID", "Kind", "Batch", "Seq", "Line", "Winner", "Final",
        "TextStatus", "TextMessageID", "ImageStatus", "ImageMessageID", "At", "RosterIDs"]
TEST_LEAGUE = "1432137859359313920"
LEAGUE_DELAY_SECONDS = 15
DEFAULT_MAX_DROP = 11.01


# ---------------- config ----------------

def settings(cfg=None):
    cfg = cfg or lcfg.cfg()
    block = (cfg.get("postseason") or {}).get("decided_posts") or {}
    start = block.get("start") or {}
    same = block.get("same_league_start") or {}
    return {
        "events": tuple(block.get("events") or ()),
        "start": (int(start["year"]), int(start["week"])) if start.get("year") and start.get("week") else None,
        "same_league_start": (int(same["year"]), int(same["week"])) if same.get("year") and same.get("week") else None,
        "max_drop": float((cfg.get("live_bounds") or {}).get("max_drop", DEFAULT_MAX_DROP)),
        "tied_game": (cfg.get("postseason") or {}).get("tied_game", ""),
        "link": str(block.get("link") or ""),
    }


def started(year, week, start):
    """No posts before the configured start point, ever (no start = feature off)."""
    return start is not None and (int(year), int(week)) >= start


# ---------------- which games ----------------

def eligible(sides, events, same_league=False):
    """sides: Postseason_Season rows of one game. Games of a configured event; same-league games only
    when same_league (week at or after decided_posts.same_league_start)."""
    if len(sides) < 2 or any(s["Round"] != sides[0]["Round"] for s in sides):
        return False
    return sides[0]["Round"] in events and (same_league or len({s["LeagueID"] for s in sides}) > 1)


def season_games(rows, year, week, events, leagues, same_league_start=None):
    """{GameID: [rows]} for eligible games of one week, in file order."""
    same_league = started(year, week, same_league_start)
    games = defaultdict(list)
    for r in rows:
        if str(r["Year"]) == str(year) and str(r["Week"]) == str(week) and r["GameID"]:
            games[r["GameID"]].append(r)
    return {gid: sides for gid, sides in games.items()
            if eligible(sides, events, same_league) and all(s["LeagueID"] in leagues for s in sides)}


# ---------------- decided rule ----------------

def to_play(model):
    return any(p["phase"] in ("pre", "in") for p in model["starters"]) or model["minutes"] > 1e-9


def tiebreak(idxs, seeds, rule):
    if rule == "higher_seed":
        sd = [seeds[i] for i in idxs]
        if all(str(x).isdigit() for x in sd):
            return idxs[min(range(len(idxs)), key=lambda k: int(sd[k]))]
    return idxs[0]


def decide(points, playing, seeds, max_drop, tied_game="higher_seed"):
    """points[i], playing[i] (starters to play), seeds[i]. Returns (winner index, final) or None."""
    n = len(points)
    if n == 2:
        if not any(playing):
            top = max(points)
            return tiebreak([i for i in range(2) if points[i] == top], seeds, tied_game), True
        for trail in range(2):
            lead = 1 - trail
            if playing[trail]:
                continue
            worst = points[lead] - max_drop if playing[lead] else points[lead]
            if worst > points[trail]:
                return lead, False
        return None
    if any(playing):
        return None
    top = max(points)
    return tiebreak([i for i in range(n) if points[i] == top], seeds, tied_game), True


# ---------------- text ----------------

def label(side):
    rnd = side["Round"]
    if rnd == "Playoff":
        return " · ".join(x for x in (side.get("Stage"), side.get("BowlName")) if x)
    if rnd == "Bowl":
        return side.get("BowlName") or "Bowl"
    return "NIT " + " · ".join(x for x in (side.get("Stage"), side.get("BowlName")) if x)


def tname(side):
    seed = str(side.get("Seed") or "")
    return f"#{seed} {side['Team']}" if side["Round"] == "Playoff" and seed.isdigit() else side["Team"]


def game_line(sides, points, winner, final):
    """'First Round: #8 Arizona State 128.4 – 112.9 #25 Montana · Final' (winner first)."""
    status = "Final" if final else "Decided"
    pre = f"{label(sides[0])}: " if label(sides[0]) else ""
    if len(sides) == 2:
        loser = 1 - winner
        d = 1 if round(points[winner], 1) != round(points[loser], 1) else 2
        return (f"{pre}{tname(sides[winner])} {points[winner]:.{d}f} – {points[loser]:.{d}f} "
                f"{tname(sides[loser])} · {status}")
    order = sorted(range(len(sides)), key=lambda i: (i != winner, -points[i]))
    standings = " · ".join(f"{tname(sides[i])} {points[i]:.2f}" for i in order)
    adv = [s["Team"] for s in sides if s.get("Status") == "Final" and s.get("Outcome") == "Win"]
    return f"{pre}{standings} · {status}" + (f" · {', '.join(adv)} advance{'s' if len(adv) == 1 else ''}" if adv else "")


def heading(year, week, league_name, kind="result"):
    what = "correction" if kind == "correction" else "decided games"
    return f"{lcfg.brand()} Postseason · Week {week} · {league_name} — {what}:"


def no_handles(league_id, roster_id):
    return ""


def mentions(row, handle_for=no_handles):
    """' @a @b' for this league's managers in the game (RosterIDs); orphaned teams have no handle."""
    handles = [handle_for(row["LeagueID"], rid) for rid in (row.get("RosterIDs") or "").split()]
    return "".join(f" @{h}" for h in handles if h)


def caption(row, handle_for=no_handles, link=""):
    """'<game line> @a @b', plus the link on its own line (last game of the batch only)."""
    return row["Line"] + mentions(row, handle_for) + (f"\n{link}" if link else "")


def batch_text(year, week, league_name, rows, link="", handle_for=no_handles):
    """Correction post: heading, one line per game with this league's @handles, then the link.
    Sleeper chat is plain text: only a full https:// URL becomes tappable (test-league check,
    CW 2026-12-06), so the post ends with one bare link instead of per-game hyperlinks."""
    rows = sorted(rows, key=lambda r: int(r["Seq"]))
    return "\n".join([heading(year, week, league_name, rows[0]["Kind"]),
                      *(caption(r, handle_for) for r in rows), *([link] if link else [])])


# ---------------- ledger ----------------

def read_ledger(path=LEDGER):
    if not Path(path).exists():
        return []
    with open(path, encoding="utf-8", newline="") as f:
        return [dict(r) for r in csv.DictReader(f)]


def write_ledger(rows, path=LEDGER):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        w.writeheader()
        w.writerows(rows)


def git_save(path, message):
    """Commit and push only the ledger, before (reserve) and after (confirm) every send."""
    rel = str(Path(path).relative_to(ROOT))
    subprocess.run(["git", "add", rel], check=True, cwd=ROOT)
    if subprocess.run(["git", "diff", "--cached", "--quiet", "--", rel], cwd=ROOT).returncode == 0:
        return
    subprocess.run(["git", "-c", "user.name=github-actions[bot]",
                    "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com",
                    "commit", "--only", "-q", "-m", message, "--", rel], check=True, cwd=ROOT)
    for i in range(4):
        pulled = subprocess.run(["git", "pull", "--rebase", "--autostash", "-q", "origin", "main"], cwd=ROOT)
        if pulled.returncode == 0 and subprocess.run(
                ["git", "push", "-q", "origin", "HEAD:refs/heads/main"], cwd=ROOT).returncode == 0:
            return
        time.sleep(5 * (i + 1))
    raise SystemExit(f"Could not push {rel}; stop so nothing is sent twice.")


def delivered(r):
    """A game is posted if its image or its text went out ("caption" alone is not a send)."""
    return r["TextStatus"] == "sent" or r["ImageStatus"] == "sent"


def posted(ledger, year, week, gid, league, kind="result"):
    return any(r["Year"] == str(year) and r["Week"] == str(week) and r["GameID"] == gid
               and r["LeagueID"] == league and r["Kind"] == kind for r in ledger)


def held(year, week, holds):
    return f"{year}/{week}" in holds


def now():
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def queue(ledger, year, week, results, kind="result", only=None):
    """results: [(gid, sides, points, winner, final)] newly decided. One batch per league per run:
    adds queued rows for every (game, league) not already in the ledger (only: {gid: leagues} limits
    the recipients, e.g. a correction goes only where the result was posted). Returns the new rows."""
    batch = f"{kind[0]}{now().replace('-', '').replace(':', '')}-{uuid.uuid4().hex[:6]}"
    seq = defaultdict(int)
    added = []
    for gid, sides, points, winner, final in results:
        for league in sorted({s["LeagueID"] for s in sides}):
            if only is not None and league not in only.get(gid, ()):
                continue
            if posted(ledger + added, year, week, gid, league, kind):
                continue
            seq[league] += 1
            line = game_line(sides, points, winner, final)
            if kind == "correction":
                line = f"Correction: {line} after Tuesday's stat corrections"
            added.append({"Year": str(year), "Week": str(week), "GameID": gid, "LeagueID": league, "Kind": kind,
                          "Batch": batch, "Seq": str(seq[league]), "Line": line,
                          "Winner": f"{sides[winner]['LeagueID']}|{sides[winner]['RosterID']}",
                          "Final": "1" if final else "0", "TextStatus": "queued", "TextMessageID": "",
                          "ImageStatus": "queued" if kind == "result" else "none", "ImageMessageID": "",
                          "At": now(),
                          "RosterIDs": " ".join(str(s["RosterID"]).replace(".0", "") for s in sides
                                                if s["LeagueID"] == league)})
    ledger.extend(added)
    return added


def batches(ledger, holds):
    """Queued work grouped (year, week, batch, league) in send order; held weeks wait."""
    groups = defaultdict(list)
    for r in ledger:
        if held(r["Year"], r["Week"], holds):
            continue
        # "caption" rows stay selectable while their image is queued/pending.
        if r["TextStatus"] in ("queued", "pending") or r["ImageStatus"] in ("queued", "pending"):
            groups[(r["Year"], r["Week"], r["Batch"], r["LeagueID"])].append(r)
    return sorted(groups.items(), key=lambda kv: (min(r["At"] for r in kv[1]), kv[0]))


def client_id(*parts):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "ncaa180.decided/" + "/".join(map(str, parts))))


def deliver(ledger, league_names, holds, *, send_text, send_photo, image_for, save, pause=lambda: None,
            link="", handle_for=no_handles):
    """Send every queued batch. Results: one photo per game (card + caption, link on the batch's last
    caption); a card that does not render goes as a text message with the same caption (image skipped).
    Corrections: one text post. reserve (pending + save) -> send -> confirm (sent + save).
    Returns the number of problems."""
    problems, last = 0, None
    for (year, week, batch, league), rows in batches(ledger, holds):
        rows.sort(key=lambda r: int(r["Seq"]))
        tag = f"{year}/{week}/{batch}/{league}"
        if any(r["TextStatus"] == "pending" or r["ImageStatus"] == "pending" for r in rows):
            print(f"{tag}: a send was not confirmed; check the league chat before retrying.")
            problems += 1
            continue
        if last is not None and last != league:
            pause()
        last = league
        if rows[0]["Kind"] == "correction":
            problems += _deliver_text_batch(rows, tag, league_names.get(league, league), link,
                                            send_text=send_text, save=save, handle_for=handle_for)
            continue
        last_seq = max(int(r["Seq"]) for r in ledger if (r["Year"], r["Week"], r["Batch"], r["LeagueID"])
                       == (year, week, batch, league))
        for r in rows:
            gid = r["GameID"]
            if r["TextStatus"] == "sent":
                # Pre-5.49.1 row: its text already went out (with the link); only the card is left.
                cap = caption(r, handle_for)
            else:
                cap = caption(r, handle_for, link if int(r["Seq"]) == last_seq else "")
            image = None
            if r["ImageStatus"] == "queued":
                try:
                    image = image_for(r)
                except Exception as e:  # noqa: BLE001 -- the game goes as text instead; never retried
                    print(f"::warning::{tag} {gid}: card image not rendered ({e}); sending the caption as text.")
            if image is not None:
                r["ImageStatus"] = "pending"
                if r["TextStatus"] == "queued":
                    r["TextStatus"] = "caption"
                save(f"Reserve Sleeper decided-games card {tag}/{gid}")
                try:
                    mid = send_photo(league, image, cap, client_id(tag, "image", gid))
                except (SystemExit, OSError, ValueError) as e:
                    print(f"{tag} {gid}: image not confirmed ({e}); check the league chat before retrying.")
                    problems += 1
                    continue
                r["ImageStatus"], r["ImageMessageID"] = "sent", mid
                save(f"Confirm Sleeper decided-games card {tag}/{gid}")
                print(f"{tag} {gid}: card sent · {cap}")
            elif r["TextStatus"] == "queued":
                r["TextStatus"] = "pending"
                r["ImageStatus"] = "skipped"
                save(f"Reserve Sleeper decided-games text {tag}/{gid}")
                try:
                    mid = send_text(league, cap, client_id(tag, "text", gid))
                except (SystemExit, OSError, ValueError) as e:
                    print(f"{tag} {gid}: text not confirmed ({e}); check the league chat before retrying.")
                    problems += 1
                    continue
                r["TextStatus"], r["TextMessageID"] = "sent", mid
                save(f"Confirm Sleeper decided-games text {tag}/{gid}")
                print(f"{tag} {gid}: text sent (no card) · {cap}")
            elif r["ImageStatus"] == "queued":
                # Pre-5.49.1 row whose text is out: no second text; drop the card.
                r["ImageStatus"] = "skipped"
                save(f"Skip Sleeper decided-games card {tag}/{gid}")
    return problems


def _deliver_text_batch(rows, tag, league_name, link, *, send_text, save, handle_for):
    if rows[0]["TextStatus"] != "queued":
        return 0
    text = batch_text(rows[0]["Year"], rows[0]["Week"], league_name, rows, link, handle_for)
    for r in rows:
        r["TextStatus"] = "pending"
    save(f"Reserve Sleeper decided-games post {tag}")
    try:
        mid = send_text(rows[0]["LeagueID"], text, client_id(tag, "text"))
    except (SystemExit, OSError, ValueError) as e:
        print(f"{tag}: text not confirmed ({e}); check the league chat before retrying.")
        return 1
    for r in rows:
        r["TextStatus"], r["TextMessageID"] = "sent", mid
    save(f"Confirm Sleeper decided-games post {tag}")
    print(f"{tag}: sent\n{text}\n")
    return 0


def load_holds(path=HOLDS):
    return json.loads(Path(path).read_text(encoding="utf-8")) if Path(path).exists() else {}


# ---------------- results ----------------

def live_results(year, week, games, st, build=None):
    """Decided games right now from the live model. games: {GameID: [rows]}."""
    if build is None:
        import game_notify
        build = game_notify.build_games
    try:
        built, _, _ = build(year, week)
    except SystemExit as e:  # e.g. the statistics feed looks incomplete: decide nothing this run
        print(f"::warning::live scores unavailable ({e}); nothing decided this run.")
        return []
    by_id = {g["id"]: g for g in built}
    out = []
    for gid, sides in games.items():
        g = by_id.get(gid)
        if not g:
            continue
        models = {(t["league_id"], str(t["roster_id"])): t["model"] for t in g["teams"]}
        ms = [models.get((s["LeagueID"], str(s["RosterID"]).replace(".0", ""))) for s in sides]
        if any(m is None for m in ms):
            continue
        res = decide([m["actual"] for m in ms], [to_play(m) for m in ms], [s.get("Seed", "") for s in sides],
                     st["max_drop"], st["tied_game"])
        if res:
            out.append((gid, sides, [m["actual"] for m in ms], *res))
    return out


def settled_results(year, week, games, st, points=None):
    """Tuesday: final results from settled (standard) points."""
    if points is None:
        import _postseason_common as ps
        points = ps.week_points(year, week)
    out = []
    for gid, sides in games.items():
        pts = [points.get((s["LeagueID"], str(s["RosterID"]).replace(".0", ""))) for s in sides]
        if any(p is None for p in pts):
            continue
        vals = [float(p[0] if isinstance(p, (tuple, list)) else p) for p in pts]
        winner, _ = decide(vals, [False] * len(vals), [s.get("Seed", "") for s in sides], 0, st["tied_game"])
        out.append((gid, sides, vals, winner, True))
    return out


def corrections(ledger, year, week, settled):
    """Settled results whose winner differs from a posted result (image or text sent)."""
    out = []
    for gid, sides, points, winner, final in settled:
        new = f"{sides[winner]['LeagueID']}|{sides[winner]['RosterID']}"
        flipped = [r for r in ledger if r["Year"] == str(year) and r["Week"] == str(week) and r["GameID"] == gid
                   and r["Kind"] == "result" and delivered(r) and r["Winner"] != new]
        if flipped:
            out.append(((gid, sides, points, winner, final), {r["LeagueID"] for r in flipped}))
    return out


# ---------------- glue ----------------

def league_names(year):
    import _postseason_common as ps
    short = {full: s for s, full in ps.league_short().items()}
    with open(ROOT / "data" / "LeagueIDs_AllYears.csv", encoding="utf-8-sig", newline="") as f:
        return {r["LeagueID"]: short.get(r["LeagueName"].strip(), r["LeagueName"].strip())
                for r in csv.DictReader(f) if r["Year"] == str(year) and r["LeagueID"] != TEST_LEAGUE}


def postseason_rows():
    with open(ROOT / "data" / "Postseason_Season.csv", encoding="utf-8", newline="") as f:
        return [dict(r) for r in csv.DictReader(f)]


def plan(year, weeks, mode, st, ledger, names, *, live=live_results, settled=settled_results):
    """Add this run's queued rows to the ledger. Returns the rows added."""
    rows = postseason_rows()
    added = []
    for week in weeks:
        if not started(year, week, st["start"]):
            continue
        games = season_games(rows, year, week, st["events"], names, st.get("same_league_start"))
        if not games:
            continue
        if mode == "settle":
            res = settled(year, week, games, st)
            flips = corrections(ledger, year, week, res)
            added += queue(ledger, year, week, [item for item, _ in flips], "correction",
                           only={item[0]: leagues for item, leagues in flips})
        else:
            res = live(year, week, games, st)
        # Batch order = the matchup posts' order: Playoff, Bowl, NIT (file order within each).
        res = sorted(res, key=lambda x: st["events"].index(x[1][0]["Round"]))
        added += queue(ledger, year, week, res)
    return added


def captions(rows, link="", handle_for=no_handles):
    """[(row, caption)] for one league's result batch, in order; the link only on the last."""
    rows = sorted(rows, key=lambda r: int(r["Seq"]))
    return [(r, caption(r, handle_for, link if i == len(rows) - 1 else "")) for i, r in enumerate(rows)]


def print_plan(rows, names, link="", handle_for=no_handles):
    by = defaultdict(list)
    for r in rows:
        by[(r["Year"], r["Week"], r["Kind"], r["LeagueID"])].append(r)
    for (year, week, kind, league), rs in sorted(by.items(), key=lambda kv: names.get(kv[0][3], "")):
        if kind == "correction":
            print(batch_text(year, week, names.get(league, league), rs, link, handle_for) + "\n")
            continue
        print(f"{names.get(league, league)} · week {week}:")
        for r, cap in captions(rs, link, handle_for):
            print(f"  [card {r['GameID']}] " + cap.replace("\n", "\n  "))
        print()
    print(f"{len(by)} batch(es), {len(rows)} game post(s).")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--week", type=int)
    ap.add_argument("--settle", action="store_true")
    ap.add_argument("--deliver", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--test-source", default="")
    a = ap.parse_args()
    os.chdir(ROOT)
    st = settings()
    if not st["events"] or not st["start"]:
        print("postseason.decided_posts is not configured; nothing to do.")
        return
    year = lcfg.season()
    names = league_names(year)
    cfg = lcfg.cfg()["schedule"]
    first, last = int(cfg["postseason_start_week"]), int(cfg["postseason_end_week"])
    if a.settle:
        import _postseason_common as ps
        done = set(ps.completed_weeks(year))
        weeks = [w for w in range(first, last + 1) if w in done and (a.week is None or w == a.week)]
    elif a.deliver:
        weeks = []
    else:
        import game_notify
        week = a.week or int(game_notify.get(f"{lcfg.sleeper()}/state/nfl").get("week") or 0)
        if not first <= week <= last:
            print(f"Week {week} is outside the postseason; nothing to do.")
            return
        if not (ROOT / "data" / "scoreboard" / str(year) / f"week-{week:02d}.json").exists():
            print(f"No scoreboard baseline for week {week} yet; nothing decided this run.")
            weeks = []
        else:
            weeks = [week]

    sandbox = a.dry_run or a.test
    ledger = [] if a.test else read_ledger()
    mode = "settle" if a.settle else "live"
    added = plan(year, weeks, mode, st, ledger, names)
    import sleeper_handles
    lookup = sleeper_handles.lookup()

    def handle_for(league_id, roster_id):
        """A failed lookup costs the mention, never the post."""
        try:
            return lookup(league_id, roster_id)
        except Exception as e:  # noqa: BLE001
            print(f"::warning::no @handle for {league_id}/{roster_id} ({e}); posting without it.")
            return ""
    if a.dry_run:
        print_plan(added, names, st["link"], handle_for)
        return

    token = os.environ.pop("SLEEPER_SESSION_TOKEN", "")
    from sleeper_post import send as photo_send
    import sleeper_postseason_matchups as spm
    import decided_cards

    renderer = decided_cards.Renderer()

    def image_for(r):
        return renderer.card(int(r["Year"]), int(r["Week"]), r["GameID"])

    if a.test:
        results = [r for r in added if r["Kind"] == "result"]
        if a.test_source:
            source = next((lid for lid, n in names.items() if n.lower() == a.test_source.lower()), None)
        else:
            counts = defaultdict(int)
            for r in results:
                counts[r["LeagueID"]] += 1
            source = max(counts, key=counts.get) if counts else None
        rows = [r for r in results if r["LeagueID"] == source]
        if not rows:
            print("No decided games for that conference yet; nothing sent.")
            return
        if not token:
            raise SystemExit("The SLEEPER_SESSION_TOKEN Actions secret is missing.")
        print(f"Test batch (as {names[source]}) to the test league:")
        try:
            for r, cap in captions(rows, st["link"], handle_for):
                try:
                    path = image_for(r)
                except Exception as e:  # noqa: BLE001 -- same fallback as a real run
                    print(f"card not rendered ({e}); sending as text")
                    mid = spm.send_post(f"test/{uuid.uuid4()}", TEST_LEAGUE, cap, token)
                    print(f"Test text {mid}: {cap}")
                    continue
                photo_send(year, TEST_LEAGUE, path, cap, token=token, client_id=str(uuid.uuid4()))
                print(f"Test photo: {r['GameID']} · {cap}")
        finally:
            renderer.close()
        return

    def save(message):
        write_ledger(ledger)
        git_save(LEDGER, message)

    if added:
        save(f"Queue Sleeper decided-games posts ({len(added)})")
    holds = load_holds()
    if not batches(ledger, holds):
        print("Nothing to send." + (" Held week: posts stay queued until the hold is released."
                                    if any(held(r["Year"], r["Week"], holds) for r in added) else ""))
        renderer.close()
        return
    if not token:
        raise SystemExit("The SLEEPER_SESSION_TOKEN Actions secret is missing; posts stay queued.")
    try:
        problems = deliver(
            ledger, names, holds,
            send_text=lambda league, text, cid: _text(league, text, cid, token),
            send_photo=lambda league, path, caption, cid: photo_send(year, league, path, caption, token=token, client_id=cid),
            image_for=image_for, save=save, pause=lambda: time.sleep(LEAGUE_DELAY_SECONDS), link=st["link"],
            handle_for=handle_for)
    finally:
        renderer.close()
    if problems:
        raise SystemExit(f"{problems} decided-games delivery problem(s) need review.")


def _text(league, text, cid, token):
    """Text post with this feature's own stable client_id."""
    import urllib.request
    import sleeper_postseason_matchups as spm
    body = {"operationName": "create_message",
            "query": """mutation create_message($league: String!, $client: String, $text: String) {
                create_message(parent_type: "league", parent_id: $league, client_id: $client, text: $text) {
                    message_id parent_id } }""",
            "variables": {"league": league, "client": cid, "text": text}}
    req = urllib.request.Request("https://sleeper.app/graphql", data=json.dumps(body).encode(),
                                 headers={"Authorization": token, "Content-Type": "application/json",
                                          "X-Sleeper-GraphQL-Op": "create_message"})
    with urllib.request.build_opener(spm.NoRedirect()).open(req, timeout=20) as response:
        result = json.load(response)
    out = (result.get("data") or {}).get("create_message") or {}
    if str(out.get("parent_id")) != league or not out.get("message_id"):
        raise ValueError("Sleeper did not confirm delivery")
    return str(out["message_id"])


if __name__ == "__main__":
    main()
