"""
week_gate.py -- run the weekly update once per NFL week, right after Sleeper advances.

Sleeper flips its NFL week on Tuesday, but the time varies by hours, so the workflow
wakes every 2 hours Tue-Wed and asks this script whether to do the full run.

  python scripts/week_gate.py check   -> writes run=true/false and finished_week=<W> to $GITHUB_OUTPUT
  python scripts/week_gate.py mark    -> records the current Sleeper season/week as done

data/LastProcessedWeek.csv (Season, Week, ProcessedAt) holds the last Sleeper week a
full, successful scheduled run covered. Scheduled runs go ahead only when Sleeper's
(season, week) differs from it and the NFL season is active. Manual runs always go.
If Sleeper can't be reached, a scheduled run is skipped (the next wake-up retries).

Readiness (added 2026-10-06): Sleeper flips the shared NFL week at once, but finishes each
league's end-of-week processing over roughly an hour (CW's leagues: 11:12-12:05 ET). So a
scheduled run also waits until EVERY league for the season reports settings.last_scored_leg >=
the week just finished. Before the regular-season finale, missing readiness counts as ready and
READY_DEADLINE (Wed 12:00 UTC) allows lagging leagues to be bypassed. Starting with the run that
closes the regular season, missing readiness and lagging leagues both block the scheduled run,
including after the deadline. The first strict hold past the deadline alerts lm-private-data.
Manual runs skip the check, except a dispatch with as_scheduled
(CW, 2026-12-01), which gets exactly the scheduled checks and must use script_to_run = all.

Finished week (task 5.31): the week this run covers is Sleeper state.week - 1, the same week the
readiness check uses. `check` writes it as finished_week (blank when Sleeper can't be reached or
the NFL regular season isn't on), for manual runs too; the build job hands it to weekly_report.py
and discord_post.py as FINISHED_WEEK, so the report and the post always mean the same week.
"""
import datetime
import os
import re
import subprocess
import sys

import pandas as pd
import requests
import league_config as lcfg  # noqa: E402 (shared settings: config/league.json)

STATE_URL = lcfg.sleeper() + "/state/nfl"
FILE = "data/LastProcessedWeek.csv"
LEAGUES = "data/LeagueIDs_AllYears.csv"
LEAGUE_URL = lcfg.sleeper() + "/league/{}"
READY_DEADLINE = (2, 12)  # (weekday Mon=0, UTC hour): from Wed 12:00 UTC run even if not all ready


def not_ready(season, done_week):
    """League names whose last scored week is still behind done_week; (list, warnings)."""
    lg = pd.read_csv(LEAGUES, dtype=str)
    lg = lg[lg["Year"] == season]
    if lg.empty:
        raise ValueError(f"No configured leagues for {season}")
    behind, warn = [], []
    for r in lg.itertuples():
        response = requests.get(LEAGUE_URL.format(r.LeagueID), timeout=20,
                                headers={"User-Agent": "NCAA180-Sleeper/1.0"})
        response.raise_for_status()
        s = response.json() or {}
        leg = (s.get("settings") or {}).get("last_scored_leg")
        if leg is None:
            warn.append(r.LeagueName)
        elif int(leg) < done_week:
            behind.append(f"{r.LeagueName} (scored through wk {leg})")
    return behind, warn


def past_deadline():
    now = datetime.datetime.now(datetime.timezone.utc)
    return (now.weekday(), now.hour) >= READY_DEADLINE and now.weekday() <= 3


def alert_strict_hold(season, finished_week, reason):
    hook = os.environ.get("DISCORD_WEBHOOK_LM_PRIVATE_DATA", "").strip()
    contact = os.environ.get("DISCORD_CONTACT_ID", "").strip()
    if not re.fullmatch(r"https://(?:discord|discordapp)\.com/api/webhooks/\d+/[\w-]+", hook):
        print("::warning::Strict week gate alert skipped: private Discord webhook is missing or invalid.")
        return
    if not contact.isdecimal():
        print("::warning::Strict week gate alert skipped: DISCORD_CONTACT_ID is missing or invalid.")
        return

    # Scheduled runs are serialized by the workflow. Reserve before the webhook so
    # an ambiguous response cannot result in a second alert on the next wake-up.
    ref = f"refs/tags/automation/strict-week-gate/{season}/{finished_week}"
    try:
        existing = subprocess.run(
            ["git", "ls-remote", "--exit-code", "--refs", "origin", ref], capture_output=True, timeout=20,
        )
        if existing.returncode == 0:
            return
        if existing.returncode != 2:
            raise RuntimeError("could not check the alert reservation")
        subprocess.run(["git", "push", "origin", f"HEAD:{ref}"], check=True, capture_output=True, timeout=20)
        response = requests.post(
            hook,
            json={
                "content": (
                    f"<@{contact}> Weekly League Update held · {season} Week {finished_week}\n"
                    f"{reason}\n"
                    'A manual "Weekly League Update" run bypasses the gate.'
                ),
                "allowed_mentions": {"parse": [], "users": [contact]},
            },
            timeout=20,
            allow_redirects=False,
        )
        if not 200 <= response.status_code < 300:
            raise RuntimeError(f"Discord returned HTTP {response.status_code}")
    except (OSError, subprocess.SubprocessError, requests.RequestException, RuntimeError) as error:
        # A requests exception can include the private webhook URL.
        detail = str(error) if isinstance(error, RuntimeError) else type(error).__name__
        print(f"::warning::Strict week gate alert failed ({detail}).")


def state():
    r = requests.get(STATE_URL, timeout=20, headers={"User-Agent": "NCAA180-Sleeper/1.0"})
    r.raise_for_status()
    s = r.json()
    return str(s.get("season")), int(s.get("week") or 0), s.get("season_type")


def last():
    try:
        d = pd.read_csv(FILE, dtype=str)
        return d["Season"].iloc[-1], int(d["Week"].iloc[-1])
    except Exception:
        return None, None


def finished(week, stype):
    """The week a run at Sleeper (week, season_type) covers: week - 1, from 1 to the last
    postseason week; None outside the NFL regular season (NCAA 180 weeks 1-17 all fall in it)."""
    w = int(week or 0) - 1
    if stype != "regular" or w < 1 or w > int(lcfg.cfg()["schedule"]["postseason_end_week"]):
        return None
    return w


_finished = None  # set once Sleeper state is known; written beside run= by out()


def out(run, why):
    print(f"run={run}: {why}")
    gh = os.environ.get("GITHUB_OUTPUT")
    if gh:
        with open(gh, "a") as f:
            f.write(f"run={'true' if run else 'false'}\n")
            f.write(f"finished_week={_finished or ''}\n")


def main():
    global _finished
    mode = sys.argv[1] if len(sys.argv) > 1 else "check"
    if mode == "check":
        if "GITHUB_EVENT_NAME" in os.environ and not lcfg.scheduled_run():
            try:  # a manual run (e.g. `post` release) still needs the finished week
                _, wk, st = state()
                _finished = finished(wk, st)
            except Exception as e:
                print(f"::warning::Sleeper state unavailable ({e}); finished_week left blank")
            return out(True, "manual run")
        if os.environ.get("GITHUB_EVENT_NAME") != "schedule" and lcfg.scheduled_run():
            # as_scheduled dispatch (CW, 2026-12-01): same checks as the schedule, full run only.
            script = os.environ.get("SCRIPT_TO_RUN", "").strip() or "all"
            if script != "all":
                print(f"::error::as_scheduled needs script_to_run = all (got {script}); nothing ran")
                out(False, f"as_scheduled with script_to_run={script}; use all")
                sys.exit(1)
        try:
            season, week, stype = state()
        except Exception as e:
            return out(False, f"Sleeper state unavailable ({e}); next wake-up retries")
        _finished = finished(week, stype)
        if stype not in ("regular", "post"):
            return out(False, f"season_type={stype}; weekly run only in season")
        ls, lw = last()
        if (ls, lw) == (season, week):
            return out(False, f"Sleeper week {season}/{week} already processed")
        if week > 1:
            try:
                behind, warn = not_ready(season, week - 1)
            except Exception as e:
                return out(False, f"League readiness check failed ({e}); next wake-up retries")
            strict = week - 1 >= lcfg.last_regular_week()
            if strict and (behind or warn):
                waiting = behind + [f"{league} (missing last_scored_leg)" for league in warn]
                reason = (f"Waiting for confirmed league scoring through Week {week - 1}: "
                          f"{'; '.join(waiting)}; next wake-up retries")
                if past_deadline():
                    alert_strict_hold(season, week - 1, reason)
                return out(False, reason)
            if warn:
                print(f"::warning::No last_scored_leg for: {', '.join(warn)} (treated as ready)")
            if behind:
                if past_deadline():
                    print(f"::warning::Running anyway (past deadline); not finished: {'; '.join(behind)}")
                else:
                    return out(False, f"{len(behind)} league(s) still finishing week {week - 1}: "
                                      f"{'; '.join(behind)}; next wake-up retries")
        return out(True, f"Sleeper advanced to {season}/{week} (last processed {ls}/{lw}); all leagues ready")
    if mode == "mark":
        season, week, _ = state()
        now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        pd.DataFrame([{"Season": season, "Week": week, "ProcessedAt": now}]).to_csv(FILE, index=False)
        print(f"Marked {season}/{week} processed at {now}")


if __name__ == "__main__":
    main()
