"""Build the Conference Cup and Conference Prestige pages and their shared data."""
import argparse
import json
import os
from pathlib import Path

import conference_cup as cup
import league_config as lcfg
from site_common import SECTIONS_JS, menu_html, page_head

OUT = Path("reports")
PAGES = {
    "cup": ("Conference Cup", "conference-cup.html"),
    "prestige": ("Conference Prestige", "conference-prestige.html"),
}

CUP = """
<section aria-labelledby="cup-rankings">
  <h2 id="cup-rankings">Annual standings</h2>
  <label>Season <select id="cup-season"></select></label>
  <p id="cup-status" role="status"></p>
  <div class="cup-scroll" role="region" aria-label="Annual standings table" tabindex="0">
    <table id="cup-current">
      <thead><tr><th scope="col">Rank</th><th scope="col">Conference</th>
      <th scope="col" class="r">AP pts</th><th scope="col" class="r">Total pts</th>
      <th scope="col" class="r">Coeff.</th></tr></thead><tbody></tbody>
    </table>
  </div>
</section>
<aside class="cup-stack">
  <section aria-labelledby="cup-breakdown">
    <h2 id="cup-breakdown">Scoring breakdown</h2>
    <label>Conference <select id="cup-detail-choice"></select></label>
    <dl id="cup-detail" class="cup-detail"></dl>
  </section>
  <section aria-labelledby="cup-winners">
    <h2 id="cup-winners">Cup winners</h2>
    <ul class="cup-winners" id="cup-history"></ul>
  </section>
</aside>
"""

PRESTIGE = """
<section aria-labelledby="prestige-rankings">
  <h2 id="prestige-rankings">Current rankings</h2>
  <p id="cup-status" role="status"></p>
  <div class="cup-scroll" role="region" aria-label="Current prestige rankings table" tabindex="0">
    <table id="prestige-current">
      <thead><tr><th scope="col">Rank</th><th scope="col">Conference</th>
      <th scope="col" class="r">Prestige</th><th scope="col" class="r">Prev.</th>
      <th scope="col" class="r">Coeff.</th><th scope="col" class="r">Change</th></tr></thead><tbody></tbody>
    </table>
  </div>
</section>
<aside class="cup-stack">
  <section aria-labelledby="prestige-trends">
    <h2 id="prestige-trends">Prestige by season</h2>
    <label>Conference <select id="prestige-choice"></select></label>
    <table id="prestige-history"><thead><tr><th scope="col">Year</th>
      <th scope="col" class="r">Coefficient</th><th scope="col" class="r">Prestige</th>
      <th scope="col" class="r">Rank</th></tr></thead><tbody></tbody>
    </table>
  </section>
</aside>
"""


def html(view):
    title, _ = PAGES[view]
    import trophies as TR
    trophy_css = f'<style>{TR.CSS}</style>\n' if view == "cup" else ""
    head = page_head(title).replace("</head>", f'{trophy_css}<link rel="stylesheet" href="assets/conference-cup.css">\n</head>', 1)
    return f"""{head}
<div class="wrap cup-wrap" data-cup-view="{view}">
{menu_html("conference", ("conference",))}
<header><h1>{title}</h1></header>
<p class="cup-error" role="alert" hidden></p>
<noscript>Enable JavaScript to view the standings and season history.</noscript>
<main class="cup-layout">{CUP if view == "cup" else PRESTIGE}</main>
<section class="cup-rules">
  <h2>{'How Cup scoring works' if view == 'cup' else 'How prestige works'}</h2>
  <div id="cup-rules"></div>
</section>
</div>
{'<script defer src="assets/trophy.js"></script>' if view == "cup" else ""}<script defer src="assets/conference-cup.js"></script>
{SECTIONS_JS}
</body></html>
"""


def write(path, content):
    if not path.exists() or path.read_text(encoding="utf-8") != content:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_text(content, encoding="utf-8")
        temporary.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--finished-week", type=int, help="Officially completed week for the active season")
    args = parser.parse_args()
    os.chdir(lcfg.ROOT)
    cfg = cup.settings()
    data = cup.calculate(cfg, args.finished_week)
    names = {row["conference"] for season in data["annual"].values() for row in season["rows"]}
    data["logos"] = {name: f"../assets/logos/Leagues/{name}.png" for name in sorted(names)
                     if (Path("assets/logos/Leagues") / f"{name}.png").is_file()}
    data["points"] = cup.POINT_LABELS
    data["rules"] = {
        "points": {key: cfg["points"][key] for key in cup.POINT_LABELS},
        "all_play": cfg["all_play"],
        "annual_divisor": cfg["annual_divisor"],
        "first_season": cfg["first_season"],
        "postseason_only_through": cfg["postseason_only_through"],
        "regular_weeks": lcfg.last_regular_week(),
        "half_life": cfg["prestige"]["half_life"],
        "anchor_percentiles": [item[0] for item in cfg["prestige"]["anchors"]],
    }
    write(OUT / "data/conference-cup.json", json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n")
    for view, (_, file) in PAGES.items():
        write(OUT / file, html(view))


if __name__ == "__main__":
    main()
