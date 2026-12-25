"""Deliver published NCAA 180 postseason pairings to the participating leagues."""
import argparse
import csv
from collections import defaultdict
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import subprocess
from time import sleep
import urllib.error
import urllib.request
import uuid
from zoneinfo import ZoneInfo

import _postseason_common as postseason
import league_config
import sleeper_postseason_cards as cards
import sleeper_handles
from sleeper_post import send as send_photo
import week_gate

LEDGER = Path("data/SleeperPostseasonMatchupPosts.json")
HOLDS = Path("data/SleeperPostseasonMatchupHolds.json")
API = "https://api.sleeper.app/v1"
EVENTS = ("Playoff", "Bowl", "NIT")
MESSAGE_LIMIT = 10_000
LEAGUE_DELAY_SECONDS = 15
TEST_LEAGUE = "1432137859359313920"
POSTSEASON_URL = "https://ncaa180.short.gy/postseason"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def fetch_json(url):
    with urllib.request.urlopen(url, timeout=20) as response:
        return json.load(response)


def playoff_cut_line(year, last_regular_week):
    with open(postseason.FIELD_FILE, encoding="utf-8-sig", newline="") as source:
        selected = [row for row in csv.DictReader(source)
                    if row["Year"] == year and row["BidType"] == "At-Large"]
    if not selected:
        return ""
    # The published field preserves selection order, including a resolved cut-line tie.
    last = selected[-1]
    # "through Week N": the Sleeper app also counts the CCG week, which selection ignores.
    return (f"Last playoff at-large in: {int(last['Wins'])}–{int(last['Losses'])}, "
            f"{float(last['PointsFor']):,.1f} pts through Week {int(last_regular_week)}. "
            "Think there's an error? Let us know.")


def matchup_posts(rows, year, week, league_names, handle_for, *,
                  playoff_rounds=(), cut_line="", all_bowl_weeks=False):
    """Yield league keys, league IDs, and the ordered blocks of each combined post."""
    games = defaultdict(list)
    for row in rows:
        upcoming_bowl = (all_bowl_weeks and row["Round"] == "Bowl"
                         and row["Week"].isdigit() and int(row["Week"]) >= int(week))
        if (row["Year"] == year and (row["Week"] == week or upcoming_bowl)
                and row["GameID"] and row["Round"] in EVENTS):
            games[row["GameID"]].append(row)

    by_league = defaultdict(lambda: defaultdict(list))
    for _, sides in sorted(games.items()):
        group = sides[0]["Round"] == "NIT" and sides[0]["BowlName"].startswith("Group ")
        if (len(sides) < 2 or (len(sides) != 2 and not group)
                or any(side["Status"] != "Pending" for side in sides)):
            continue
        if len({(side["LeagueID"], side["RosterID"]) for side in sides}) != len(sides):
            continue
        if any(
            side["LeagueID"] not in league_names or not side["RosterID"].isdigit()
            or not side["Team"]
            for side in sides
        ):
            continue
        first = sides[0]
        if any(side["Round"] != first["Round"] for side in sides):
            continue
        event = first["Round"]
        for league_id in sorted({side["LeagueID"] for side in sides}):
            teams = []
            for side in sides:
                team = side["Team"]
                seed = side.get("Seed", "")
                if event == "Playoff" and seed:
                    team = f"#{seed} {team}"
                if side["LeagueID"] == league_id:
                    handle = handle_for(league_id, side["RosterID"])
                    if handle:
                        team += f" & @{handle}"
                teams.append(team)
            lineup = (" · " if group else " vs. ").join(teams)
            if first["BowlName"]:
                lineup = f"{first['BowlName']}: {lineup}"
            by_league[league_id][event].append((first, lineup))

    for league_id, sections in sorted(by_league.items()):
        heading = f"NCAA 180 Postseason · Week {week} · {league_names[league_id]}"
        blocks = []
        for event in EVENTS:
            if event not in sections:
                continue
            first = sections[event][0][0]
            title = event
            if event == "Playoff":
                number = first["PlayoffRound"]
                stage = first["Stage"]
                if number.isdigit() and 1 <= int(number) <= len(playoff_rounds):
                    stage = playoff_rounds[int(number) - 1]
                title = f"Playoff · {stage or number}"
            elif event == "Bowl":
                title = "Bowls"
            elif first["Stage"]:
                title = f"NIT · {first['Stage']}"
            games = sections[event]
            if event == "Bowl" and all_bowl_weeks:
                by_week = defaultdict(list)
                for game, line in games:
                    by_week[int(game["Week"])].append(line)
                lines = [line for game_week, matchups in sorted(by_week.items())
                         for line in [f"Week {game_week}", *matchups]]
            else:
                lines = [line for _, line in games]
            blocks.append("\n".join([title, *lines]))
        # Omit the sign-off only for a Playoff-only post.
        footer = "" if set(sections) == {"Playoff"} else "Good luck!"
        if cut_line and "Playoff" in sections:
            footer = f"{footer}\n{cut_line}".strip()
        footer = "\n".join(filter(None, (footer, POSTSEASON_URL)))
        yield f"{year}/{week}/{league_id}", league_id, heading, blocks, footer


def render_parts(heading, sections, footer, limit=MESSAGE_LIMIT):
    full = "\n\n".join([heading, *sections, *([footer] if footer else [])])
    if len(full) <= limit:
        return [full]

    digits = len(str(len(sections)))
    heading_budget = len(heading) + 3 + digits * 2 + 1
    bodies = []
    body = ""
    for index, section in enumerate(sections):
        if index == len(sections) - 1 and footer:
            section += f"\n\n{footer}"
        joined = f"{body}\n\n{section}" if body else section
        if body and heading_budget + 2 + len(joined) > limit:
            bodies.append(body)
            joined = section
        if heading_budget + 2 + len(joined) > limit:
            raise ValueError("A postseason section exceeds the Sleeper post limit.")
        body = joined
    bodies.append(body)
    return [
        f"{heading} · {index}/{len(bodies)}\n\n{body}"
        for index, body in enumerate(bodies, 1)
    ]


def legacy_leagues(records, year, week):
    return {
        parts[3]
        for key in records
        if len(parts := key.split("/")) == 4 and parts[:2] == [year, str(week)]
        and not parts[3].startswith("card-")
    }


def save_state(records, message, path=LEDGER):
    path.write_text(json.dumps(records, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    subprocess.run(["git", "add", str(path)], check=True)
    subprocess.run([
        "git", "-c", "user.name=github-actions[bot]",
        "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com",
        "commit", "--only", "-m", message, "--", str(path),
    ], check=True)
    subprocess.run(["git", "push", "origin", "HEAD:refs/heads/main"], check=True)


def send_post(key, league_id, caption, token):
    body = {
        "operationName": "create_message",
        "query": """mutation create_message($league: String!, $client: String, $text: String) {
            create_message(parent_type: "league", parent_id: $league, client_id: $client, text: $text) {
                message_id parent_id
            }
        }""",
        "variables": {
            "league": league_id,
            "client": str(uuid.uuid5(uuid.NAMESPACE_URL, f"ncaa180.postseason-matchup/{key}")),
            "text": caption,
        },
    }
    request = urllib.request.Request(
        "https://sleeper.app/graphql", data=json.dumps(body).encode(),
        headers={"Authorization": token, "Content-Type": "application/json",
                 "X-Sleeper-GraphQL-Op": "create_message"},
    )
    with urllib.request.build_opener(NoRedirect()).open(request, timeout=20) as response:
        result = json.load(response)
    posted = (result.get("data") or {}).get("create_message") or {}
    if str(posted.get("parent_id")) != league_id or not posted.get("message_id"):
        raise ValueError("Sleeper did not confirm delivery")
    return str(posted["message_id"])


def hold_code(year, week):
    """Stable per-week code: holding is about the week, not one exact slate."""
    return hashlib.sha256(f"ncaa180-matchup-hold/{year}/{week}".encode()).hexdigest()[:10]


def post_private_review(year, week, code, posts, photos, issues):
    from discord_post import valid
    from poll_discord import send

    hook = os.environ.get("DISCORD_WEBHOOK_LM_PRIVATE_DATA", "")
    if not valid(hook):
        raise SystemExit("The LM private-data Discord webhook is not configured.")
    contact = os.environ.get("DISCORD_CONTACT_ID", "").strip()
    prefix = f"<@{contact}> " if contact else ""
    summary = (
        f"{prefix}**Sleeper matchup review · {year} Week {week}**\n"
        "Unheld posts send on Wednesday. In **Sleeper postseason matchups**, use "
        "`hold_code` to hold this week or `release_code` to release it immediately.\n"
        f"`{code}`"
    )
    send(hook, summary, mentions=[contact] if contact else [])
    for _, league_id, heading, sections, footer in posts:
        for caption in render_parts(heading, sections, footer, limit=1800):
            send(hook, caption, mentions=[])
        filenames = ", ".join(path.name for _, path, _ in photos.get(league_id, ()))
        send(hook, f"{heading} · Images: {filenames or 'None'}", mentions=[])
    cards.report_issues(year, week, issues)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scheduled", action="store_true")
    parser.add_argument("--review", action="store_true")
    parser.add_argument("--hold", default="")
    parser.add_argument("--release", default="")
    parser.add_argument("--test-source", default="", metavar="CONFERENCE")
    # One-off catch-up (CW, 2026-12-25): send one event's current-week pairings to its leagues as a
    # separate text post, after the week's combined post already went out without it.
    parser.add_argument("--supplement", default="", choices=("",) + EVENTS)
    args = parser.parse_args()
    if sum((args.scheduled, args.review, bool(args.hold), bool(args.release), bool(args.test_source),
            bool(args.supplement))) > 1:
        parser.error("select one notification stage")
    if args.scheduled and datetime.now(ZoneInfo("America/New_York")).weekday() != 2:
        return
    year, week, _ = week_gate.state()
    config = league_config.cfg()
    schedule = config["schedule"]
    if not int(schedule["postseason_start_week"]) <= week <= int(schedule["postseason_end_week"]):
        print(f"Week {week} is outside the NCAA 180 postseason window.")
        return

    hold_key = f"{year}/{week}"
    code = hold_code(year, week)
    holds = json.loads(HOLDS.read_text(encoding="utf-8")) if HOLDS.exists() else {}
    if args.hold and args.hold.strip() != code:
        raise SystemExit("This hold code is not for the current week.")
    if args.release and args.release.strip() != code:
        raise SystemExit("This release code is not for the current week.")
    if args.scheduled and hold_key in holds:
        print(f"{hold_key}: postseason posts held. Enter the release code to send.")
        return

    short_names = {full: short for short, full in postseason.league_short().items()}
    with open("data/LeagueIDs_AllYears.csv", encoding="utf-8-sig", newline="") as source:
        league_names = {
            row["LeagueID"]: short_names.get(row["LeagueName"], row["LeagueName"])
            for row in csv.DictReader(source)
            if row["Year"] == year and row["LeagueID"].isdigit() and row["LeagueID"] != TEST_LEAGUE
        }
    publish = args.scheduled or bool(args.release) or bool(args.supplement)
    token = os.environ.pop("SLEEPER_SESSION_TOKEN", "")
    if (publish or args.test_source) and not token:
        raise SystemExit("The SLEEPER_SESSION_TOKEN Actions secret is missing.")
    records = json.loads(LEDGER.read_text(encoding="utf-8")) if LEDGER.exists() else {}
    handle_for = sleeper_handles.lookup(lambda url: fetch_json(url))

    rows = postseason.read_season().to_dict("records")
    if args.supplement:
        rows = [row for row in rows if row["Round"] == args.supplement]
    playoff = config["postseason"]["playoff"]
    first_week = int(playoff["first_week"])
    all_bowl_weeks = week == first_week
    cut_line = ""
    if not args.supplement and all_bowl_weeks and any(
        row["Year"] == year and row["Week"] == str(week)
        and row["Round"] == "Playoff" and row["Status"] == "Pending" for row in rows
    ):
        cut_line = playoff_cut_line(year, config["schedule"]["last_regular_week"])
    posts = list(matchup_posts(
        rows, year, str(week), league_names, handle_for,
        playoff_rounds=playoff.get("rounds", ()), cut_line=cut_line, all_bowl_weeks=all_bowl_weeks,
    ))
    rounds = playoff.get("rounds", ())
    stage_index = week - first_week
    stage = rounds[stage_index] if 0 <= stage_index < len(rounds) else ""
    if args.supplement:
        photos, issues = {}, []
        posts = [(f"{key}/supplement/{args.supplement.lower()}", league_id, f"{heading} · {args.supplement} update",
                  sections, footer) for key, league_id, heading, sections, footer in posts]
    else:
        photos, issues = cards.select(
            year, week, league_names, rows, stage,
            quad_weeks=(first_week, first_week + 1), all_bowl_weeks=all_bowl_weeks,
        )
    app_export_issues = [issue for issue in issues if issue.startswith("app export:")]
    if publish and ((week == first_week and issues) or app_export_issues):
        reason = "app bracket export validation" if app_export_issues else "card validation"
        raise SystemExit("Postseason delivery blocked by " + reason + ":\n" + "\n".join(issues))

    # A card can be relevant to a conference with no matchup of its own this week: send the cards
    # alone, no text post (CW, 2026-12-25: no "follow the postseason" message for leagues with no games).
    paired = {league_id for _, league_id, *_ in posts}
    card_only = sorted(photos.keys() - paired)
    for league_id in card_only:
        heading = f"NCAA 180 Postseason · Week {week} · {league_names[league_id]}"
        posts.append((f"{year}/{week}/{league_id}", league_id, heading, [], POSTSEASON_URL))

    if args.test_source:
        matches = [post for post in posts if league_names[post[1]] == args.test_source]
        if len(matches) != 1 or not photos.get(matches[0][1]) or issues:
            raise SystemExit("Select one conference with a complete published photo set.")
        key, source, heading, sections, footer = matches[0]
        for index, caption in enumerate(render_parts(heading, sections, footer), 1):
            message_id = send_post(f"test/{key}/{index}", TEST_LEAGUE, caption, token)
            print(f"Test text {message_id}:\n{caption}")
        for _, path, caption in photos[source]:
            print(f"Test photo: {path.name} · {caption}", flush=True)
            send_photo(year, TEST_LEAGUE, path, caption, token=token,
                       intended_league=f"{key}/{path.stem}")
        return

    legacy = legacy_leagues(records, year, week)
    for league_id in sorted(legacy):
        print(f"{hold_key}/{league_id}: legacy matchup ledger entry exists, skipping text.")

    if args.hold:
        if hold_key in holds:
            print(f"{hold_key} is already held.")
            return
        if not any((league_id not in legacy and key not in records)
                   or any(f"{key}/card-{card_id}" not in records
                          for card_id, _, _ in photos.get(league_id, ()))
                   for key, league_id, *_ in posts):
            raise SystemExit("There are no unsent postseason posts this week to hold.")
        holds[hold_key] = {"held": True}
        save_state(holds, f"Hold Sleeper postseason posts for {hold_key}", HOLDS)
        return
    if args.review:
        if posts or issues:
            post_private_review(year, week, code, posts, photos, issues)
        return

    deliveries = []
    for key, league_id, heading, sections, footer in posts:
        if league_id in card_only or (publish and league_id in legacy):
            deliveries.append((key, league_id, []))
            continue
        record = records.get(key) if publish else None
        if record is not None:
            if record["status"] == "pending":
                print(f"{key}: check the league chat before retrying this post.")
            parts = record["parts"] if record["status"] == "in_progress" else []
        else:
            parts = [{"caption": caption} for caption in render_parts(heading, sections, footer)]
        deliveries.append((key, league_id, parts))

    if args.release and hold_key in holds:
        if not posts:
            raise SystemExit("No published postseason matchups are ready for release.")
        del holds[hold_key]
        save_state(holds, f"Release Sleeper postseason posts for {hold_key}", HOLDS)

    last_league = None

    def pace_league(league_id):
        nonlocal last_league
        if last_league is not None and last_league != league_id:
            print(f"Waiting {LEAGUE_DELAY_SECONDS} seconds before sending to league {league_id}.",
                  flush=True)
            sleep(LEAGUE_DELAY_SECONDS)
        last_league = league_id

    failures = 0
    count = 0
    for key, league_id, parts in deliveries:
        for index, part in enumerate(parts, 1):
            caption = part["caption"]
            part_key = key if len(parts) == 1 else f"{key}/part-{index}"
            if part.get("status") == "pending":
                print(f"{part_key}: check the league chat before retrying this part.")
                continue
            if part.get("status") == "sent":
                continue
            count += 1
            print(f"{part_key}\n{caption}\n", flush=True)
            if not publish:
                continue

            pace_league(league_id)
            part["status"] = "pending"
            records[key] = (part if len(parts) == 1
                            else {"status": "in_progress", "parts": parts})
            save_state(records, f"Reserve Sleeper matchup post {part_key}")
            try:
                message_id = send_post(part_key, league_id, caption, token)
            except (OSError, ValueError) as error:
                print(f"{part_key}: {type(error).__name__}. Check league chat before retrying.")
                failures += 1
                continue
            part.update(status="sent", message_id=message_id)
            if all(item.get("status") == "sent" for item in parts):
                records[key]["status"] = "sent"
            save_state(records, f"Confirm Sleeper matchup post {part_key}")
        if publish and (league_id in legacy or league_id in card_only
                        or records.get(key, {}).get("status") == "sent"):
            failures += cards.deliver(year, key, league_id, photos.get(league_id, ()),
                                      token, records, save_state, before_attempt=pace_league)
        elif not publish:
            for _, path, caption in photos.get(league_id, ()):
                print(f"{key} · {path.name} · {caption}")
    if publish:
        cards.report_issues(year, week, issues)
    print(f"{count} eligible postseason matchup messages.")
    if failures:
        raise SystemExit("One or more matchup deliveries need review.")


if __name__ == "__main__":
    main()
