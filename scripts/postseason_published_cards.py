"""Render published bowls and NIT cards without modifying postseason data."""
import argparse
import json
import os
import re
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd

import _postseason_common as ps
import league_config as lcfg
import nit
import postseason_preview as preview
import week_gate
from discord_post import note, valid

WORK = Path("work")
CHANGES = WORK / "postseason-published-changes.txt"


def published(year):
    rows = ps.read_season()
    rows = rows[rows["Year"] == str(year)]
    cards = {}
    bowls = rows[rows["Round"] == "Bowl"]
    if not bowls.empty:
        cards["bowls"] = bowls
    for stage, group in rows[rows["Round"] == "NIT"].groupby("Stage", sort=False):
        slug = re.sub(r"[^a-z0-9]+", "-", stage.lower()).strip("-")
        cards[f"nit_{slug}"] = group
    return cards


def fill_results(year, cards):
    """Use weekly scoring for published games still pending in the CSV."""
    completed = set(ps.completed_weeks(year))
    standings = {preview.key(r): r for r in ps.standings(year).to_dict("records")}
    weekly = None
    for name, rows in cards.items():
        results = []
        for gid, game in rows.groupby("GameID", sort=False):
            first = game.iloc[0]
            week = first["Week"]
            if not week or int(week) not in completed or (game["Status"] == "Final").all():
                results.extend(game.to_dict("records"))
                continue
            teams = [standings[preview.key(row)] for row in game.to_dict("records")]
            refreshed = ps.game_rows(year, first["Round"], week, gid, teams, stage=first["Stage"],
                                     bowl=first["BowlName"], draw=first["DrawSeed"])
            if name != "bowls" and all(row["Status"] == "Final" for row in refreshed):
                if weekly is None:
                    weekly = nit.weekly(year)
                settled = nit.settle(refreshed, standings, weekly)
                refreshed = settled[0]
            results.extend(refreshed)
        cards[name] = pd.DataFrame(results, columns=ps.COLUMNS)


def render(year, week=None):
    CHANGES.unlink(missing_ok=True)
    cards = published(year)
    if not cards:
        return []
    fill_results(year, cards)
    week = week if week is not None else week_gate.state()[1]
    manifest = []
    sections, _ = preview.cards(year, cards, draft=False, manifest=manifest)
    WORK.mkdir(exist_ok=True)
    html = WORK / "postseason-published.html"
    preview.write_page(sections, html, f"{lcfg.brand()} published postseason")
    out = Path("reports/postseason") / str(year)
    changed = []
    with TemporaryDirectory(dir=WORK) as temp:
        for file in preview.capture(html, temp):
            source = Path(file)
            target = out / source.name
            if not target.exists() or source.read_bytes() != target.read_bytes():
                out.mkdir(parents=True, exist_ok=True)
                source.replace(target)
                changed.append(str(target))
    if manifest:
        manifest_path = out / "cards.json"
        manifest_path.write_text(
            json.dumps({"year": year, "rendered_week": week, "cards": manifest}, indent=2) + "\n",
            encoding="utf-8",
        )
    CHANGES.write_text("".join(f"{path}\n" for path in changed), encoding="utf-8")
    return changed


def notify(year):
    if not CHANGES.exists() or not (files := CHANGES.read_text(encoding="utf-8").splitlines()):
        return
    url = os.environ.get("DISCORD_WEBHOOK_LM_PRIVATE_DATA", "").strip()
    if not valid(url):
        note("warning", "Published postseason preview skipped: private LM webhook not configured")
        return
    from poll_discord import send

    for start in range(0, len(files), 10):
        send(url, f"**{lcfg.brand()} published postseason cards · {year}**", files=files[start:start + 10])


def weekly_ready(year):
    # Start with the run opening Week 13 and include the one settling Week 17.
    return 12 <= max(ps.completed_weeks(year), default=0) <= 17


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--year", type=int)
    parser.add_argument("--week", type=int)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--notify", action="store_true")
    mode.add_argument("--check-week", action="store_true")
    args = parser.parse_args()
    os.chdir(lcfg.ROOT)
    year = args.year or ps.current_season()
    if args.check_week:
        raise SystemExit(0 if weekly_ready(year) else 1)
    if args.notify:
        notify(year)
    else:
        changed = render(year, args.week)
        print(f"Published postseason cards {year}: {len(changed)} image(s) changed")


if __name__ == "__main__":
    main()
