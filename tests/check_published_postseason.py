"""Read-only smoke check for a freshly published postseason page and scoreboard."""
import argparse
import csv
import json
from collections import defaultdict
from html.parser import HTMLParser
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import postseason_weeks


class PostseasonPage(HTMLParser):
    def __init__(self):
        super().__init__()
        self.season = None
        self.game_ids = set()

    def handle_starttag(self, _tag, attrs):
        attrs = dict(attrs)
        if attrs.get("data-live-season"):
            self.season = int(attrs["data-live-season"])
        if attrs.get("data-gid"):
            self.game_ids.add(attrs["data-gid"])


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def check(root, finished_week=None):
    config = read_json(root / "config/league.json")
    scoreboard = root / "data/scoreboard"
    index = read_json(scoreboard / "index.json")
    year, default_week = int(index["season"]), int(index["week"])
    indexed_weeks = set(map(int, index["weeks"]))
    if default_week not in indexed_weeks:
        raise ValueError(f"Scoreboard default week {default_week} is absent from its index")

    source = root / postseason_weeks.SEASON_FILE
    by_week = defaultdict(dict)
    page_ids = set()
    with source.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            if row["Year"] != str(year) or row["Round"] not in ("CCG", *postseason_weeks.ROUNDS):
                continue
            gid, week = row["GameID"], int(row["Week"])
            page_ids.add(gid)
            if row["Round"] != "CCG":
                by_week[week].setdefault(gid, set()).add((row["LeagueID"], row["RosterID"]))
    if page_ids:
        page = PostseasonPage()
        page.feed((root / "reports/postseason.html").read_text(encoding="utf-8"))
        if page.season != year or page.game_ids != page_ids:
            raise ValueError(f"Postseason HTML/CSV mismatch for {year} "
                             f"(page season {page.season}, missing {sorted(page_ids - page.game_ids)}, "
                             f"extra {sorted(page.game_ids - page_ids)})")

    through_week = max(default_week, finished_week + 1 if finished_week is not None else default_week)
    checked, pending = [], {}
    # Future pairings can appear in HTML before the pregame snapshot is due.
    # An incomplete current slate still needs JSON for every published pairing.
    weeks = indexed_weeks | {week for week in by_week if week <= through_week}
    for week in sorted(weeks):
        if week < int(config["schedule"]["postseason_start_week"]):
            continue
        expected = by_week.get(week, {})
        missing = postseason_weeks.missing(year, week, cfg=config, path=source)
        if missing:
            pending[week] = sorted(missing)
        if week not in indexed_weeks:
            raise ValueError(f"Week {week}: published games are missing from the scoreboard index")

        data = read_json(scoreboard / str(year) / f"week-{week:02d}.json")
        if (int(data["season"]), int(data["week"]), data.get("event")) != (year, week, "postseason"):
            raise ValueError(f"Week {week}: scoreboard JSON points to the wrong season, week, or event")
        actual = {}
        for game in data["games"]:
            gid = game["id"]
            if game.get("round") == "Guillotine":
                continue  # scoreboard-only Guillotine tiebreaker (CW, 2026-12-31); not a published pairing
            sides = {(str(side["LeagueID"]), str(side["RosterID"])) for side in game["sides"]}
            if gid in actual or len(sides) != len(game["sides"]):
                raise ValueError(f"Week {week}: duplicate scoreboard game or side in {gid}")
            actual[gid] = sides
        if not expected or actual != expected:
            mismatched = sorted(gid for gid in actual.keys() | expected.keys() if actual.get(gid) != expected.get(gid))
            raise ValueError(f"Week {week}: published pairings and scoreboard JSON disagree for {mismatched}")
        checked.append(week)

    print(f"Postseason smoke check: {year}, {len(page_ids)} rendered games, scoreboard weeks {checked}")
    for week, rounds in pending.items():
        print(f"Week {week}: waiting for {', '.join(rounds)} pairings to publish")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--finished-week", type=int)
    args = parser.parse_args()
    try:
        check(Path(__file__).resolve().parents[1], args.finished_week)
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(1, f"Published postseason smoke check failed: {exc}\n")
