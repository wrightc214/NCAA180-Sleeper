"""
decided_cards.py -- server-side PNG of one postseason game card, exactly as the Games overview's
save-image button makes it (task 5.48 / #207; used by sleeper_decided_posts.py, task 5.49).

Opens reports/scoreboard.html?season=Y&week=W in headless Chromium under the real site address (the
files come from this checkout, so the image footer shows the public site and the data is this run's),
waits for the game's card (.mm[data-snap="p|<GameID>"]) and presses its save-image button with
NCAASnap.save captured, so the image is the page's own render: title, "LIVE · UNOFFICIAL · as of
<time>" while anyone is still playing, "FINAL · UNOFFICIAL until stat corrections" once both teams
are at 0 minutes (site labelling rule, CW 2026-11-07). The page pulls live data from Sleeper; ESPN's
clock feed is fetched server-side (ESPN rejects headless Chrome on CI; same as announce_cards.py).

  python scripts/decided_cards.py --week 13 2026-PO-R1-G01 [more GameIDs]   -> work/decided-cards/*.png
"""
import argparse
import base64
import mimetypes
import os
import re
import tempfile
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
SITE = "https://wrightc214.github.io/NCAA180-Sleeper/"  # served from this checkout (see _local)
LOAD_TIMEOUT_MS = 90_000
READY = "document.getElementById('updated')?.textContent.startsWith('Updated')"

CAPTURE = """
async key => {
  const btn = document.querySelector(`.mm[data-snap="${CSS.escape(key)}"] > .snap-btn`);
  if (!btn) throw new Error('no save-image button for ' + key);
  const snap = window.NCAASnap;
  const done = new Promise((ok, bad) => {
    snap.save = async spec => {
      try {
        const blob = await snap.render(spec.html, spec.footer, snap.labels(spec.stamp, spec.whatif),
                                       spec.width || 400, spec.scale || 2);
        const buf = new Uint8Array(await blob.arrayBuffer());
        let bin = ''; for (let i = 0; i < buf.length; i += 0x8000) bin += String.fromCharCode(...buf.subarray(i, i + 0x8000));
        ok({png: btoa(bin), state: spec.stamp && spec.stamp.state, title: spec.title});
      } catch (e) { bad(e); }
    };
  });
  btn.click();
  return await done;
}
"""


def _local(route):
    """Site files from this checkout; anything outside the repo is refused."""
    rel = unquote(urlsplit(route.request.url).path)[len(urlsplit(SITE).path):]
    path = (ROOT / rel).resolve()
    if ROOT not in path.parents or not path.is_file():
        return route.fulfill(status=404, body="not found")
    route.fulfill(status=200, body=path.read_bytes(),
                  content_type=mimetypes.guess_type(path.name)[0] or "application/octet-stream")


def _espn(route):
    import requests
    r = requests.get(route.request.url, timeout=30)
    route.fulfill(status=r.status_code, body=r.content,
                  headers={"content-type": "application/json", "access-control-allow-origin": "*"})


class Renderer:
    """Lazy: no server or browser until the first card is asked for. Cards are cached per game."""

    def __init__(self, out_dir=None, page_hook=None):
        self.out = Path(out_dir) if out_dir else Path(tempfile.mkdtemp(prefix="decided-cards-"))
        self.out.mkdir(parents=True, exist_ok=True)
        self._pw = self._browser = None
        self._pages = {}
        self._cache = {}
        self._hook = page_hook  # tests: route Sleeper/ESPN to fixtures

    def _start(self):
        if self._browser:
            return
        from playwright.sync_api import sync_playwright
        self._pw = sync_playwright().start()
        args = {"args": ["--no-sandbox", "--disable-dev-shm-usage"]}
        if os.environ.get("SCOREBOARD_BROWSER"):
            args["executable_path"] = os.environ["SCOREBOARD_BROWSER"]
        self._browser = self._pw.chromium.launch(**args)

    def _page(self, year, week):
        if (year, week) not in self._pages:
            self._start()
            page = self._browser.new_page(viewport={"width": 1200, "height": 1600}, color_scheme="light",
                                          service_workers="block")
            page.route(SITE + "**", _local)
            page.route("https://site.api.espn.com/**", _espn)
            if self._hook:  # registered last = takes precedence
                self._hook(page, year, week)
            page.goto(f"{SITE}reports/scoreboard.html?season={year}&week={week}",
                      wait_until="load", timeout=LOAD_TIMEOUT_MS)
            page.wait_for_function(READY, timeout=LOAD_TIMEOUT_MS)
            self._pages[(year, week)] = page
        return self._pages[(year, week)]

    def card(self, year, week, game_id):
        """Path of the game's card PNG."""
        if game_id in self._cache:
            return self._cache[game_id]
        page = self._page(year, week)
        key = f"p|{game_id}"
        page.wait_for_selector(f'.mm[data-snap="{key}"] > .snap-btn', state="attached", timeout=LOAD_TIMEOUT_MS)
        page.evaluate("document.fonts.ready")
        shot = page.evaluate(CAPTURE, key)
        path = self.out / (re.sub(r"[^A-Za-z0-9_.-]+", "-", game_id) + ".png")
        path.write_bytes(base64.b64decode(shot["png"]))
        print(f"card {game_id}: {shot.get('state')} · {shot.get('title')} · {path.stat().st_size:,} bytes")
        self._cache[game_id] = path
        return path

    def close(self):
        if self._browser:
            self._browser.close()
            self._pw.stop()
        self._browser = self._pw = None
        self._pages = {}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--year", type=int)
    ap.add_argument("--week", type=int, required=True)
    ap.add_argument("games", nargs="+")
    a = ap.parse_args()
    import league_config as lcfg
    r = Renderer(ROOT / "work" / "decided-cards")
    try:
        for gid in a.games:
            r.card(a.year or lcfg.season(), a.week, gid)
    finally:
        r.close()


if __name__ == "__main__":
    import sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    main()
