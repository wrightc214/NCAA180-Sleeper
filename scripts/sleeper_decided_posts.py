"""
sleeper_decided_posts.py -- post interleague postseason games to each conference's Sleeper chat once
they are decided (task 5.49, CW 2026-12-06).

Which games: every postseason game whose round is in config postseason.decided_posts.events
(Playoff, Bowl, NIT) and whose teams come from more than one league. CCG and the Dwight Fight are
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
              per league = one text post, then that league's game card images in the same order.
  --settle    Tuesday weekly run (update-leagues.yml): settled (standard) results for completed
              weeks. Posts only games never posted (catch-up batch); a posted result that settled
              scores FLIP gets one correction post per league. No flip, nothing sent.
  --deliver   only send what is queued (e.g. right after a hold is released).
  --dry-run   print the plan; nothing sent or written.  --test [--test-source "Pac-12"]: send one
              league's batch to the test league only; ledger untouched.

Ledger data/SleeperDecidedPosts_Season.csv, one row per year/week/game/league/kind: queued ->
pending (reserved and committed before the send) -> sent (confirmed). A pending row is never resent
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
        "TextStatus", "TextMessageID", "ImageStatus", "ImageMessageID", "At"]
TEST_LEAGUE = "1432137859359313920"
LEAGUE_DELAY_SECONDS = 15
DEFAULT_MAX_DROP = 11.01


# ---------------- config ----------------

def settings(cfg=None):
    cfg = cfg or lcfg.cfg()
    block = (cfg.get("postseason") or {}).get("decided_posts") or {}
    start = block.get("start") or {}
    return {
        "events": tuple(block.get("events") or ()),
        "start": (int(start["year"]), int(start["week"])) if start.get("year") and start.get("week") else None,
        "max_drop": float((cfg.get("live_bounds") or {}).get("max_drop", DEFAULT_MAX_DROP)),
        "tied_game": (cfg.get("postseason") or {}).get("tied_game", ""),
        "link": str(block.get("link") or ""),
    }


def started(year, week, start):
    """No posts before the configured start point, ever (no start = feature off)."""
    return start is not None and (int(year), int(week)) >= start


# ---------------- which games ----------------

def eligible(sides, events):
    """sides: Postseason_Season rows of one game. Interleague games of a configured event only."""
    if len(sides) < 2 or any(s["Round"] != sides[0]["Round"] for s in sides):
        return False
    return sides[0]["Round"] in events and len({s["LeagueID"] for s in sides}) > 1


def season_games(rows, year, week, events, leagues):
    """{GameID: [rows]} for eligible games of one week, in file order."""
    games = defaultdict(list)
    for r in rows:
        if str(r["Year"]) == str(year) and str(r["Week"]) == str(week) and r["GameID"]:
            games[r["GameID"]].append(r)
    return {gid: sides for gid, sides in games.items()
            if eligible(sides, events) and all(s["LeagueID"] in leagues for s in sides)}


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


def batch_text(year, week, league_name, rows, link=""):
    """Sleeper chat is plain text: only a full https:// URL becomes tappable (test-league check,
    CW 2026-12-06), so the post ends with one bare link instead of per-game hyperlinks."""
    rows = sorted(rows, key=lambda r: int(r["Seq"]))
    return "\n".join([heading(year, week, league_name, rows[0]["Kind"]), *(r["Line"] for r in rows),
                      *([link] if link else [])])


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
                          "At": now()})
    ledger.extend(added)
    return added


def batches(ledger, holds):
    """Queued work grouped (year, week, batch, league) in send order; held weeks wait."""
    groups = defaultdict(list)
    for r in ledger:
        if held(r["Year"], r["Week"], holds):
            continue
        if r["TextStatus"] in ("queued", "pending") or (r["TextStatus"] == "sent" and r["ImageStatus"] in ("queued", "pending")):
            groups[(r["Year"], r["Week"], r["Batch"], r["LeagueID"])].append(r)
    return sorted(groups.items(), key=lambda kv: (min(r["At"] for r in kv[1]), kv[0]))


def client_id(*parts):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "ncaa180.decided/" + "/".join(map(str, parts))))


def deliver(ledger, league_names, holds, *, send_text, send_photo, image_for, save, pause=lambda: None, link=""):
    """Send every queued batch: text (all of the batch's games), then each game's card image.
    reserve (pending + save) -> send -> confirm (sent + save). Returns the number of problems."""
    problems, last = 0, None
    for (year, week, batch, league), rows in batches(ledger, holds):
        rows.sort(key=lambda r: int(r["Seq"]))
        tag = f"{year}/{week}/{batch}/{league}"
        if any(r["TextStatus"] == "pending" or r["ImageStatus"] == "pending" for r in rows):
            print(f"{tag}: a send was not confirmed; check the league chat before retrying.")
            problems += 1
            continue
        images = {}
        for r in rows:
            if r["ImageStatus"] == "queued":
                try:
                    images[r["GameID"]] = image_for(r)
                except Exception as e:  # noqa: BLE001 -- the text still goes; the image retries next run
                    print(f"::warning::{tag} {r['GameID']}: card image not rendered ({e}); retrying next run.")
        if last is not None and last != league:
            pause()
        last = league
        if rows[0]["TextStatus"] == "queued":
            text = batch_text(year, week, league_names.get(league, league), rows, link)
            for r in rows:
                r["TextStatus"] = "pending"
            save(f"Reserve Sleeper decided-games post {tag}")
            try:
                mid = send_text(league, text, client_id(tag, "text"))
            except (SystemExit, OSError, ValueError) as e:
                print(f"{tag}: text not confirmed ({e}); check the league chat before retrying.")
                problems += 1
                continue
            for r in rows:
                r["TextStatus"], r["TextMessageID"] = "sent", mid
            save(f"Confirm Sleeper decided-games post {tag}")
            print(f"{tag}: sent\n{text}\n")
        for r in rows:
            if r["ImageStatus"] != "queued" or r["GameID"] not in images:
                continue
            r["ImageStatus"] = "pending"
            save(f"Reserve Sleeper decided-games card {tag}/{r['GameID']}")
            try:
                mid = send_photo(league, images[r["GameID"]], r["Line"], client_id(tag, "image", r["GameID"]))
            except (SystemExit, OSError, ValueError) as e:
                print(f"{tag} {r['GameID']}: image not confirmed ({e}); check the league chat before retrying.")
                problems += 1
                continue
            r["ImageStatus"], r["ImageMessageID"] = "sent", mid
            save(f"Confirm Sleeper decided-games card {tag}/{r['GameID']}")
    return problems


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
    """Settled results whose winner differs from a posted (sent) result."""
    out = []
    for gid, sides, points, winner, final in settled:
        new = f"{sides[winner]['LeagueID']}|{sides[winner]['RosterID']}"
        flipped = [r for r in ledger if r["Year"] == str(year) and r["Week"] == str(week) and r["GameID"] == gid
                   and r["Kind"] == "result" and r["TextStatus"] == "sent" and r["Winner"] != new]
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
        games = season_games(rows, year, week, st["events"], names)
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


def print_plan(rows, names, link=""):
    by = defaultdict(list)
    for r in rows:
        by[(r["Year"], r["Week"], r["Kind"], r["LeagueID"])].append(r)
    for (year, week, kind, league), rs in sorted(by.items(), key=lambda kv: names.get(kv[0][3], "")):
        print(batch_text(year, week, names.get(league, league), rs, link))
        imgs = [r["GameID"] for r in sorted(rs, key=lambda r: int(r["Seq"])) if r["ImageStatus"] != "none"]
        print(f"  images ({len(imgs)}): {', '.join(imgs) or 'none'}\n")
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
    if a.dry_run:
        print_plan(added, names, st["link"])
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
        text = batch_text(rows[0]["Year"], rows[0]["Week"], names[source], rows, st["link"])
        try:
            mid = spm.send_post(f"test/{uuid.uuid4()}", TEST_LEAGUE, text, token)
            print(f"Test text {mid} (as {names[source]}):\n{text}\n")
            for r in rows:
                path = image_for(r)
                photo_send(year, TEST_LEAGUE, path, r["Line"], token=token, client_id=str(uuid.uuid4()))
                print(f"Test photo: {r['GameID']} · {r['Line']}")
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
            image_for=image_for, save=save, pause=lambda: time.sleep(LEAGUE_DELAY_SECONDS), link=st["link"])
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
