"""Select published postseason photos and deliver them with durable reservations."""
from collections import defaultdict
import json
import os
from pathlib import Path
import uuid

from discord_post import valid
from sleeper_post import send

ROOT = Path("reports/postseason")
FULL_FIELD = "playoff-field"


def select(year, week, league_names, rows, playoff_stage, root=None, *,
           quad_weeks=(13, 14), all_bowl_weeks=False):
    """Return ordered photos per league and any files that cannot be sent."""
    root = root or ROOT
    photos = defaultdict(list)
    issues = set()
    playoff_dir = root / "playoff" / str(year)
    published_dir = root / str(year)
    events = {row["Round"] for row in rows if row["Year"] == str(year)
              and (row["Round"] == "Playoff" or row["Week"] == str(week)
                   or all_bowl_weeks and row["Round"] == "Bowl"
                   and row["Week"].isdigit() and int(row["Week"]) >= week)}
    if week == quad_weeks[0]:
        playoff_expected = {FULL_FIELD, "quad-"}
        app_exports = False
    elif week == quad_weeks[1]:
        playoff_expected = {"quad-"}
        app_exports = True
    elif week > quad_weeks[1]:
        playoff_expected = {"e8"}
        app_exports = True
    else:
        playoff_expected = set()
        app_exports = False
    for directory, expected in (
        (playoff_dir, playoff_expected if "Playoff" in events else set()),
        (published_dir, {prefix for event, prefix in (("Bowl", "bowls-"), ("NIT", "nit-"))
                         if event in events}),
    ):
        manifest = directory / ("app-cards.json" if directory == playoff_dir and app_exports else "cards.json")
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            if expected:
                prefix = "app export: " if directory == playoff_dir and app_exports else ""
                issues.add(f"{prefix}{manifest}: missing or unreadable manifest")
            continue
        current = [
            card for card in data.get("cards", [])
            if week in card["weeks"] or (all_bowl_weeks and card["id"].startswith("bowls-")
                                         and any(game_week >= week for game_week in card["weeks"]))
        ]
        if directory == published_dir:
            current.sort(key=lambda card: min(card["weeks"]))
        for prefix in expected:
            if not any(card["id"] == prefix if prefix == "e8" else card["id"].startswith(prefix)
                       for card in current):
                label = "Elite 8 & Beyond" if prefix == "e8" else prefix.rstrip("-")
                prefix = "app export: " if directory == playoff_dir and app_exports else ""
                issues.add(f"{prefix}{manifest}: no {label} card for Week {week}")
        for card in current:
            card_id = card["id"]
            if card_id == "road-to-the-title":
                continue
            leagues = sorted(set(card["leagues"]) & league_names.keys())
            if not leagues:
                continue
            path = directory / card["png"]
            if data.get("rendered_week") != week or str(data.get("year")) != str(year):
                prefix = "app export: " if directory == playoff_dir and app_exports else ""
                issues.add(f"{prefix}{path.name}: stale (rendered Week {data.get('rendered_week')})")
                continue
            if not path.is_file():
                prefix = "app export: " if directory == playoff_dir and app_exports else ""
                issues.add(f"{prefix}{path.name}: missing")
                continue
            if directory == playoff_dir:
                title = "Playoff Full Field"
                if card_id.startswith("quad-"):
                    title = f"{card_id.removeprefix('quad-').title()} Quad"
                elif card_id == "e8":
                    title = (card.get("title") or "Elite 8 & Beyond")
                if playoff_stage and card_id != "e8":
                    title += f" · {playoff_stage}"
            else:
                title = card["title"]
            caption_week = min(card["weeks"]) if card_id.startswith("bowls-") else week
            for league in leagues:
                photos[league].append((card_id, path, f"{title} · Week {caption_week}"))

    def order(photo):
        card_id = photo[0]
        if card_id == FULL_FIELD:
            return 0
        if card_id.startswith("quad-") or card_id == "e8":
            return 1
        return 2 if card_id.startswith("bowls-") else 3

    for cards in photos.values():
        cards.sort(key=order)
    return photos, sorted(issues)


def report_issues(year, week, issues):
    if not issues:
        return
    message = f"Sleeper postseason cards skipped · {year} Week {week}\n" + "\n".join(issues)
    print(message)
    hook = os.environ.get("DISCORD_WEBHOOK_LM_PRIVATE_DATA", "")
    if not valid(hook):
        print("The LM private-data Discord webhook is not configured.")
        return
    from poll_discord import send as discord_send

    try:
        discord_send(hook, message, mentions=[])
    except (OSError, SystemExit) as error:
        print(f"Private LM card report failed: {type(error).__name__}")


def deliver(year, key, league_id, photos, token, records, save_state, *, before_attempt):
    failures = 0
    for card_id, image, caption in photos:
        image_key = f"{key}/card-{card_id}"
        if image_key in records:
            if records[image_key]["status"] == "pending":
                print(f"{image_key}: check the league chat before retrying this photo.")
            continue
        client_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"ncaa180.postseason-photo/{image_key}"))
        record = {"status": "pending", "caption": caption, "client_id": client_id}

        def reserve():
            records[image_key] = record
            save_state(records, f"Reserve Sleeper postseason photo {image_key}")

        before_attempt(league_id)
        try:
            message_id = send(year, league_id, image, caption, token=token,
                              client_id=client_id, before_post=reserve)
        except (SystemExit, ValueError, KeyError) as error:
            reason = str(error) if isinstance(error, SystemExit) else type(error).__name__
            print(f"{image_key}: {reason}")
            failures += 1
            continue
        record.update(status="sent", message_id=message_id)
        save_state(records, f"Confirm Sleeper postseason photo {image_key}")
    return failures
