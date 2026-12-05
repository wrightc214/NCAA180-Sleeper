"""
discord_post.py -- post the weekly report to the league Discord, or hold it and alert the
data manager privately if anything about the run looks wrong.

Normal:   league channel gets the message + reports/latest.png + short link + @data manager.
Abnormal: nothing goes to the league; the data manager channel gets the reason, the exact
          message/image that would have posted, and the run-log link.

Inputs (environment, set by the workflow):
  DISCORD_WEBHOOK_TEAM_STATS          league channel webhook (secret)
  DISCORD_WEBHOOK_LM_PRIVATE_DATA  private data manager channel webhook (secret)
  DISCORD_CONTACT_ID           data manager's Discord user ID (repo variable)
  FAILED                       space-separated failed script names ("" = none)
  PNG_STATUS                   outcome of the render step: success / skipped / failure / ""
  RUN_URL                      link to this workflow run
  FINISHED_WEEK                the week the gate processed (week_gate.py: Sleeper state.week - 1)

Which week (task 5.31, CW 2026-12-04): always the week that just finished, postseason included,
never the newest page on disk. If reports/data/week-WW.json is missing, or reports/latest.png was
not rendered for week W in this run (report_png.py writes work/latest_png_week.txt), the post is
held and the data manager alerted. Never falls back to an older week.
Ledger data/DiscordWeeklyPosts.csv (Year, Week, PostedAt, Status = posted / skipped (late)): a week
already in it is not posted again, and a week older than the newest one in it is never posted.
Missing webhooks -> prints a notice and exits 0 (feature not set up yet).
CWD must be repo root.
"""
import csv
import datetime
import glob
import json
import re
import os
import sys

import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import league_config as lcfg  # noqa: E402 (shared settings: config/league.json)

PNG = "reports/latest.png"
WEEK_JSON = "reports/data/week-{:02d}.json"
PNG_WEEK = "work/latest_png_week.txt"  # report_png.py: the week latest.png shows, written only when it renders
LEDGER = "data/DiscordWeeklyPosts.csv"
LEDGER_COLS = ["Year", "Week", "PostedAt", "Status"]
SHORT_LINK = json.load(open("config/short_links.json"))["home"]  # CW's short links
MAX_BYTES = 9_500_000  # stay under Discord's smallest upload limit
PARTS = "reports/discord/*.png"  # one image per report section (legible on phones); max 10 per message


POLL_IMAGES = "reports/discord-poll/*.png"


def poll_posts_to_league():
    """True when this run's poll post (poll_discord.py, next step) carries the Top 25 to the league.
    POLL_PUBLISHED is set by the workflow (poll published + publishing not blocked); the
    league switch mirrors poll_discord.py (repo var POLL_POST_TO_LEAGUE, else config/poll.json)."""
    if os.environ.get("POLL_PUBLISHED", "").strip().lower() != "true" or not glob.glob(POLL_IMAGES):
        return False
    env = os.environ.get("POLL_POST_TO_LEAGUE", "").strip().lower()
    if env in ("true", "false"):
        return env == "true"
    try:
        return bool(json.load(open("config/poll.json")).get("publish", {}).get("post_to_league", False))
    except (OSError, ValueError):
        return False


def images():
    """Section images if report_png.py made them, else the single full-page image. The Top 25
    section is left out when the poll post sends it (CW, 2026-11-17: no duplicate Top 25)."""
    parts = sorted(glob.glob(PARTS))
    if poll_posts_to_league():
        parts = [f for f in parts if "top-25" not in os.path.basename(f)]
    parts = parts[:10]
    if parts and sum(os.path.getsize(f) for f in parts) <= MAX_BYTES:
        return parts
    return [PNG]


def finished_week():
    """FINISHED_WEEK from the gate, or None when it's blank/invalid."""
    v = os.environ.get("FINISHED_WEEK", "").strip()
    return int(v) if v.isdigit() and int(v) > 0 else None


def png_week():
    try:
        v = open(PNG_WEEK).read().strip()
    except OSError:
        return None
    return int(v) if v.isdigit() else None


def ledger(year):
    """{week: status} already recorded for this season."""
    if not os.path.exists(LEDGER):
        return {}
    with open(LEDGER, newline="", encoding="utf-8") as f:
        return {int(r["Week"]): r["Status"] for r in csv.DictReader(f) if str(r.get("Year")) == str(year)}


def record(year, week, status):
    new = not os.path.exists(LEDGER)
    with open(LEDGER, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=LEDGER_COLS)
        if new:
            w.writeheader()
        w.writerow({"Year": year, "Week": week, "Status": status,
                    "PostedAt": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")})


def message(week, contact):
    ask = f"<@{contact}>" if contact else "the data manager"
    return (f"**{lcfg.brand()} · Week {week} Awards** 🏆\n"
            f"Full report, standings and roster map: {SHORT_LINK}\n"
            f"Questions? Ask {ask}.")


def note(kind, text):
    """Print + GitHub annotation, so the outcome shows on the run summary page."""
    print(f"::{kind}::{text}")


def valid(url):
    return re.match(r"^https://(discord|discordapp)\.com/api/webhooks/\d+/[\w-]+$", url) is not None


def send(url, content, mention_ids, with_png):
    payload = {"content": content, "allowed_mentions": {"parse": [], "users": mention_ids}}
    files = {}
    if with_png:
        for i, f in enumerate(images()):
            name = "ncaa180-weekly.png" if f == PNG else "ncaa180-" + os.path.basename(f)
            files[f"files[{i}]"] = (name, open(f, "rb"), "image/png")
    r = requests.post(url + "?wait=true", data={"payload_json": json.dumps(payload)}, files=files or None, timeout=60)
    ok = r.status_code < 300
    try:
        ok = ok and "id" in r.json()  # wait=true returns the created message
    except ValueError:
        ok = False
    if not ok:
        note("error", f"Discord did not accept the post (HTTP {r.status_code}): {r.text[:200]}")
        sys.exit(1)


def main():
    league = os.environ.get("DISCORD_WEBHOOK_TEAM_STATS", "").strip()
    alert_hook = os.environ.get("DISCORD_WEBHOOK_LM_PRIVATE_DATA", "").strip()
    contact = os.environ.get("DISCORD_CONTACT_ID", "").strip()
    failed = os.environ.get("FAILED", "").split()
    png_status = os.environ.get("PNG_STATUS", "")
    run_url = os.environ.get("RUN_URL", "")

    if not league or not alert_hook:
        note("warning", "Discord post skipped: DISCORD_WEBHOOK_TEAM_STATS / DISCORD_WEBHOOK_LM_PRIVATE_DATA secret not set")
        return
    for name, u in (("DISCORD_WEBHOOK_TEAM_STATS", league), ("DISCORD_WEBHOOK_LM_PRIVATE_DATA", alert_hook)):
        if not valid(u):
            note("error", f"{name} is not a Discord webhook URL (expected https://discord.com/api/webhooks/<id>/<token>)")
            sys.exit(1)
    if not contact:
        note("warning", "DISCORD_CONTACT_ID variable not set; posting without the @ mention")

    year = lcfg.season()
    week = finished_week()
    png_ok = os.path.exists(PNG) and os.path.getsize(PNG) <= MAX_BYTES and png_status != "failure"

    done = ledger(year) if week else {}
    if week and week in done:  # re-run after posting (or a week skipped on purpose): nothing to do
        note("notice", f"Week {week} is already in {LEDGER} ({done[week]}); nothing posted.")
        return

    problems = []
    if os.path.exists("work/publish_blocked.txt"):  # zero_game_check.py: 0-0 games, nothing published
        problems.append("🛑 PUBLISHING BLOCKED, 0-0 games — " + open("work/publish_blocked.txt").read().strip()
                        + " Nothing posted or committed; the next scheduled run retries.")
    if failed:
        problems.append(f"Scripts failed: {', '.join(failed)}")
    if week is None:
        problems.append("Finished week unknown (the gate gave no FINISHED_WEEK; Sleeper state unavailable?)")
    else:
        if done and week < max(done):
            problems.append(f"Week {week} is older than week {max(done)} already in {LEDGER}; "
                            "an older week is never posted")
        if not os.path.exists(WEEK_JSON.format(week)):
            problems.append(f"Week {week} awards not built ({WEEK_JSON.format(week)} missing)")
        elif png_week() != week:
            shown = png_week()
            problems.append(f"Week {week} awards not built (report image not rendered for week {week} in this run"
                            + (f"; it shows week {shown})" if shown else ")"))
    if not os.path.exists(PNG):
        problems.append("Report image missing")
    elif os.path.getsize(PNG) > MAX_BYTES:
        problems.append(f"Report image too large for Discord ({os.path.getsize(PNG):,} bytes)")
    elif png_status == "failure":
        problems.append("Report image failed to render (existing image may be last week's)")

    msg = message(week if week else "?", contact)
    if not problems:
        send(league, msg, [contact] if contact else [], True)
        record(year, week, "posted")
        note("notice", f"Posted week {week} to the league channel.")
        return

    alert = (f"⚠️ **{lcfg.brand()} weekly post held** — nothing went to the league.\n"
             + "\n".join(f"• {p}" for p in problems)
             + (f"\nRun log: {run_url}" if run_url else "")
             + "\nTo release after fixing: run the workflow manually with `post` checked."
             + "\n\n**Would have posted:**\n>>> " + msg)
    # attach the image only when it shows the week that would have posted
    send(alert_hook, alert, [contact] if contact else [], png_ok and week is not None and png_week() == week)
    note("warning", "League post held; alert sent: " + "; ".join(problems))


if __name__ == "__main__":
    main()
