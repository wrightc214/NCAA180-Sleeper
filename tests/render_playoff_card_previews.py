"""Build the published card set plus simulated weekly states for PR review artifacts."""
import argparse
import copy
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import league_config as lcfg  # noqa: E402
import playoff_cards as cards  # noqa: E402
import postseason_page  # noqa: E402


def mock_rows(year, published_rows, completed_through):
    """Use the real first-round field, then advance the better seed at each mock stage."""
    cfg = lcfg.cfg()["postseason"]["playoff"]
    source = [dict(r) for r in published_rows if str(r["Year"]) == str(year)]
    ccg = [r for r in source if r["Round"] == "CCG"]
    field = [r for r in source if r["Round"] == "Playoff"]
    first = cards.matchup_groups(field).get(1, [])
    if len(first) != 16 or sorted(int(side["Seed"]) for game in first for side in game["sides"]) != list(range(1, 33)):
        raise ValueError(f"{year}: expected all 16 published first-round games for visual preview")
    next_games = [[copy.deepcopy(side) for side in game["sides"]] for game in first]
    output = list(ccg)
    for round_no, stage in enumerate(cfg["rounds"], 1):
        winners = []
        for game_no, sides in enumerate(next_games, 1):
            final = round_no <= completed_through
            winner = min(sides, key=lambda row: int(row["Seed"]))
            for side in sides:
                row = {**side, "Year": str(year), "Round": "Playoff", "Stage": stage,
                       "Week": str(int(cfg["first_week"]) + round_no - 1),
                       "GameID": f"{year}-PO-R{round_no}-G{game_no:02d}",
                       "PlayoffRound": str(round_no), "Status": "Final" if final else "Pending",
                       "Outcome": ("Win" if side["Seed"] == winner["Seed"] else "Loss") if final else "Pending",
                       "Points": ("140" if side["Seed"] == winner["Seed"] else "121") if final else ""}
                output.append(row)
            winners.append(winner)
        if len(winners) == 1:
            break
        next_games = [[copy.deepcopy(winners[i]), copy.deepcopy(winners[i + 1])]
                      for i in range(0, len(winners), 2)]
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "work" / "playoff-card-previews")
    args = parser.parse_args()
    post = pd.read_csv(ROOT / "data" / "Postseason_Season.csv", dtype=str, keep_default_na=False)
    years = sorted({int(y) for y in post.loc[post["Round"] == "Playoff", "Year"] if str(y).isdigit()})
    if not years:
        print("No published playoff bracket; skipping PNG review artifact")
        return
    year = years[-1]
    rows = post.to_dict("records")
    published = cards.published_card_rows(year, rows)
    field = [r for r in published if r["Round"] == "Playoff"]
    regular = pd.read_csv(ROOT / "data" / "Standings_Season.csv", dtype=str, keep_default_na=False).to_dict("records")
    colors = pd.read_csv(ROOT / "data" / "Colors - Teams.csv", dtype=str, encoding="utf-8-sig",
                         keep_default_na=False).to_dict("records")
    handles = cards.verified_usernames(field)
    first_week = int(lcfg.cfg()["postseason"]["playoff"]["first_week"])
    # Keep the final CCG rows alongside the bracket so published card records
    # match the week 11 cut line plus postseason results.
    stages = [("published-week-13", published, first_week)]
    for label, completed in (("sweet16", 2), ("elite8", 3), ("semifinals", 4), ("champion", 5)):
        week = first_week + completed - 1
        stages.append((label, mock_rows(year, rows, completed), week))

    # The native app exports read the generated postseason page, so make that page
    # from the same simulated results as each review card set. Restore all source
    # data and generated pages after the preview to keep this check read-only.
    post_path = ROOT / "data" / "Postseason_Season.csv"
    report_paths = [ROOT / "reports" / "postseason.html",
                    ROOT / "reports" / f"postseason-{year}.html"]
    original_post = post_path.read_bytes()
    original_reports = {path: path.read_bytes() for path in report_paths if path.exists()}
    try:
        for label, source_rows, week in stages:
            if week > first_week:
                passthrough = [r for r in rows if r["Round"] not in {"CCG", "Playoff"}]
                matching_rows = passthrough + [dict(r) for r in source_rows]
                pd.DataFrame(matching_rows, columns=post.columns).to_csv(post_path, index=False)
                page = postseason_page.build_season(year, [year])
                for path in report_paths:
                    path.write_text(page, encoding="utf-8")
            model = cards.build_model(year, week, source_rows, regular, colors, handles)
            paths = cards.render(model, out_dir=args.out / label)
            total = sum(path.stat().st_size for path in paths)
            print(f"{label}: {len(paths)} PNGs, {total:,} bytes total")
    finally:
        post_path.write_bytes(original_post)
        for path in report_paths:
            if path in original_reports:
                path.write_bytes(original_reports[path])
            else:
                path.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
