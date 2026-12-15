"""Guillotine page Save image (task 5.54): one NCAASnap button per block of the board (week board, a finished
week's cut, eliminated list, champion banner), kept at one after each refresh, with the site labels.
Network-free (Sleeper / ESPN mocked). Opt-in like the other browser checks:
RUN_SCOREBOARD_BROWSER_TESTS=1 python3 -m pytest -q tests/test_guillotine_snap_browser.py
Saved PNGs go to $GUILLOTINE_SNAPS (a folder) when set.
"""
import copy
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import shutil
import sys
import threading
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_guillotine_browser import _gd  # noqa: E402

# Record every NCAASnap.save call (the real one still runs and downloads the PNG).
SPY = """window.__snaps=[];addEventListener('DOMContentLoaded',()=>{const S=window.NCAASnap;if(!S)return;const o=S.save;
  S.save=a=>{window.__snaps.push({...a,stamp:a.stamp&&{state:a.stamp.state,time:!!a.stamp.time,note:a.stamp.note||null},
    labels:S.labels(a.stamp)});return o(a);};});"""
BLOCKS = {'board': '.gl-head', 'cut': '.fz-t .gl-cut', 'out': 'details.gl-out>summary', 'champ': '.gl-champ'}
COUNTS = "s=>Object.fromEntries(Object.entries(s).map(([k,q])=>[k,[...document.querySelectorAll('#board '+q)].map(h=>h.querySelectorAll(':scope>.snap-btn').length)]))"
LIVE = {'period': 4, 'displayClock': '5:00', 'type': {'state': 'in', 'completed': False}}
PRE = {'period': 0, 'displayClock': '0:00', 'type': {'state': 'pre', 'completed': False}}


@unittest.skipUnless(os.environ.get('RUN_SCOREBOARD_BROWSER_TESTS') == '1', 'opt-in browser checks')
class GuillotineSnapBrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from playwright.sync_api import sync_playwright
        cls.fixture = json.loads((ROOT / 'tests/fixtures/scoreboard-week06.json').read_text())
        cls.base6 = json.loads((ROOT / 'data/scoreboard/2026/week-06.json').read_text())
        cls.index = json.loads((ROOT / 'data/scoreboard/index.json').read_text())
        cls.teams = sorted({p['team'] for p in cls.base6['player_info'].values() if p['team']})

        class Quiet(SimpleHTTPRequestHandler):
            def log_message(self, *a): pass
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), partial(Quiet, directory=str(ROOT)))
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.pw = sync_playwright().start()
        args = {'headless': True, 'args': ['--no-sandbox', '--disable-dev-shm-usage', '--disable-gpu']}
        if os.environ.get('SCOREBOARD_BROWSER'):
            args['executable_path'] = os.environ['SCOREBOARD_BROWSER']
        cls.browser = cls.pw.chromium.launch(**args)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close(); cls.pw.stop(); cls.server.shutdown(); cls.server.server_close()

    def open(self, gd, week, espn_state, width=400, path='reports/special.html', my_team=None, web_fonts=False):
        page = self.browser.new_page(viewport={'width': width, 'height': 1200}, service_workers='block', accept_downloads=True)
        store = json.dumps({'myTeam': my_team} if my_team else {})
        page.add_init_script("try{sessionStorage.setItem('ncaa180.push.snooze','1');localStorage.setItem('ncaa180.push',%s)}catch(e){}" % json.dumps(store))
        page.add_init_script(SPY)
        errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))
        idx = {**self.index, 'week': week, 'weeks': self.index['weeks'] + [13, 14]}
        base = {**self.base6, 'week': week, 'odds': [], 'event': 'postseason', 'games': []}

        def api(route):
            u = route.request.url
            d = copy.deepcopy(self.fixture['rosters']) if '/matchups/' in u else self.fixture['stats'] if '/stats/' in u \
                else {'scoring_settings': self.fixture['scoring']}
            route.fulfill(content_type='application/json', body=json.dumps(d))

        def espn(route):
            ev = {'id': '0', 'date': '2026-12-08T01:15:00Z', 'status': espn_state,
                  'competitions': [{'competitors': [{'team': {'abbreviation': x}} for x in self.teams]}]}
            route.fulfill(content_type='application/json', body=json.dumps({'season': {'year': 2026}, 'week': {'number': week}, 'events': [ev]}))
        page.route('https://api.sleeper.app/**', api)
        page.route('https://site.api.espn.com/**', espn)
        if not web_fonts:
            page.route('https://fonts.googleapis.com/**', lambda r: r.abort())
            page.route('https://fonts.gstatic.com/**', lambda r: r.abort())
        if gd is not None:
            page.route('**/scoreboard/index.json', lambda r: r.fulfill(content_type='application/json', body=json.dumps(idx)))
            page.route('**/2026/guillotine.json', lambda r: r.fulfill(content_type='application/json', body=json.dumps(gd)))
            page.route(f'**/week-{week:02d}.json', lambda r: r.fulfill(content_type='application/json', body=json.dumps(base)))
        page.goto(f'http://127.0.0.1:{self.server.server_port}/{path}')
        page.wait_for_function("document.getElementById('updated')?.textContent.length>0 && !document.getElementById('updated').textContent.startsWith('Loading')", timeout=30000)
        page.wait_for_function("document.querySelector('#board .snap-btn')", timeout=30000)
        return page, errors

    def refresh_twice(self, page):
        for _ in range(2):
            page.evaluate("window.__painted=document.querySelector('#board .snap-btn')")
            page.click('#refresh')
            page.wait_for_function("!document.getElementById('refresh').disabled && document.querySelector('#board .snap-btn')!==window.__painted", timeout=30000)

    def save(self, page, locator, name):
        n = page.evaluate('window.__snaps.length')
        with page.expect_download(timeout=60000) as dl:
            locator.click()
        png = Path(dl.value.path()).read_bytes()
        self.assertEqual(png[:8], b'\x89PNG\r\n\x1a\n')
        self.assertGreater(len(png), 2000)
        if os.environ.get('GUILLOTINE_SNAPS'):
            shutil.copy(dl.value.path(), os.path.join(os.environ['GUILLOTINE_SNAPS'], f'{name}.png'))
        calls = page.evaluate('window.__snaps')
        self.assertEqual(len(calls), n + 1)
        return calls[-1]

    def frag(self, page, html, js):
        return page.evaluate("([h,f])=>{const d=document.createElement('div');d.innerHTML=h;return (new Function('d',f))(d)}", [html, js])

    def test_live_week(self):
        gd = _gd(self.index, live=True)
        lid, lg = next(iter(self.index['leagues'].items()))
        my = f"ncaa180|{lg['label']}:{next(iter(lg['teams']))}"
        for width in (400, 1300):
            with self.subTest(width=width):
                page, errors = self.open(gd, 13, LIVE, width=width, my_team=my)
                self.assertEqual(page.locator('.live-t .gl-r.mine').count(), 1)
                self.refresh_twice(page)
                counts = page.evaluate(COUNTS, BLOCKS)
                self.assertEqual(counts['board'], [1])
                self.assertEqual(counts['cut'], [])  # no finished week on screen
                self.assertEqual(counts['champ'], [])
                self.assertEqual(page.locator('#board .snap-btn').count(), 1)
                call = self.save(page, page.locator('.gl-head>.snap-btn'), f'live-{width}')
                self.assertEqual(call['stamp'], {'state': 'live', 'time': True, 'note': None})
                self.assertIn('LIVE · UNOFFICIAL', call['labels'])
                self.assertIn(' ET', call['labels'])  # "as of <time> ET"
                self.assertEqual(call['width'], 400)
                self.assertRegex(call['footer'], r'^NCAA 180 · The Guillotine · .*13.* · 127\.0\.0\.1:\d+/reports/$')
                f = self.frag(page, call['html'], """return {head:d.querySelectorAll('.gl-head').length,state:d.querySelector('.gl-state').textContent.includes('Live'),
                    rows:d.querySelectorAll('.live-t .gl-r').length,cut:d.querySelectorAll('.live-t .gl-cut').length,
                    mine:d.querySelectorAll('.mine').length,myTeam:d.textContent.includes('My Team'),btn:d.querySelectorAll('.snap-btn').length}""")
                self.assertEqual(f, {'head': 1, 'state': True, 'rows': 180, 'cut': 1, 'mine': 0, 'myTeam': False, 'btn': 0})
                # the screen keeps its My Team row
                self.assertEqual(page.locator('.live-t .gl-r.mine').count(), 1)
                self.assertEqual(errors, [])
                page.close()

    def test_live_table_fits_phone_image(self):
        """The six live columns fit the 400 px image frame (no horizontal overflow), measured with the
        site's own fonts (Barlow / Barlow Condensed from Google Fonts): fallback fonts are wider and
        would not match what a phone saves."""
        page, errors = self.open(_gd(self.index, live=True), 13, LIVE, width=400, web_fonts=True)
        if not page.evaluate("document.fonts.ready.then(()=>document.fonts.check('600 15px \"Barlow Condensed\"') && [...document.fonts].some(f=>f.family.includes('Barlow Condensed')&&f.status==='loaded'))"):
            page.close()
            self.skipTest('Google Fonts not reachable: the fit check needs the site fonts')
        call = self.save(page, page.locator('.gl-head>.snap-btn'), 'live-fit')
        over = page.evaluate("""async h=>{const f=document.createElement('iframe');f.style.cssText='position:fixed;left:-10000px;top:0;width:400px;height:3000px;border:0';
            const css=[...document.querySelectorAll('style,link[rel="stylesheet"]')].map(n=>n.outerHTML).join('');
            document.body.append(f);await new Promise(r=>{f.onload=r;f.srcdoc=`<!doctype html><html><head><meta name="viewport" content="width=400">${css}</head><body style="margin:0"><div class="wrap" style="padding:12px">${h}</div></body></html>`;});
            await f.contentDocument.fonts.ready;
            const d=f.contentDocument,t=d.querySelector('.live-t');
            const out=[...t.querySelectorAll('.gl-h>span,.gl-h button,.gl-r>span')].filter(s=>s.scrollWidth>s.clientWidth+1)
              .map(s=>`${s.className||s.tagName}: "${s.textContent.trim().slice(0,30)}" ${s.scrollWidth}>${s.clientWidth}`);
            const r={table:t.scrollWidth>t.clientWidth+1,cells:[...new Set(out)]};f.remove();return r;}""", call['html'])
        self.assertEqual(over, {'table': False, 'cells': []})
        self.assertEqual(errors, [])
        page.close()

    def test_preview_week_is_pregame(self):
        page, errors = self.open(_gd(self.index, live=True), 13, PRE)
        call = self.save(page, page.locator('.gl-head>.snap-btn'), 'pregame')
        self.assertEqual(call['stamp'], {'state': 'pregame', 'time': True, 'note': None})
        self.assertNotIn('LIVE', call['labels'])
        self.assertEqual(errors, [])
        page.close()

    def test_frozen_week_cut_and_eliminated(self):
        gd = _gd(self.index, live=False)
        page, errors = self.open(gd, 14, PRE)
        self.refresh_twice(page)
        counts = page.evaluate(COUNTS, BLOCKS)
        self.assertEqual((counts['board'], counts['cut'], counts['out']), ([1], [], [1]))
        # eliminated list collapsed on screen -> expanded in the image
        page.evaluate("document.querySelector('details.gl-out').open=false")
        call = self.save(page, page.locator('details.gl-out>summary>.snap-btn'), 'eliminated')
        self.assertFalse(page.evaluate("document.querySelector('details.gl-out').open"))  # the button did not toggle it
        self.assertEqual(call['stamp']['state'], 'final')
        f = self.frag(page, call['html'], "const x=d.querySelector('details.gl-out');return {open:x.open,rows:x.querySelectorAll('.out-t .gl-r').length}")
        self.assertEqual(f, {'open': True, 'rows': 89})
        # the finished week
        page.click('.gl-weeks a >> nth=0')
        page.wait_for_selector('.fz-t .gl-cut>.snap-btn')
        counts = page.evaluate(COUNTS, BLOCKS)
        self.assertEqual((counts['board'], counts['cut'], counts['out']), ([1], [1], [1]))
        call = self.save(page, page.locator('.gl-head>.snap-btn'), 'frozen-board')
        self.assertEqual(call['stamp'], {'state': 'final', 'time': False, 'note': None})
        self.assertNotIn('LIVE', call['labels'])
        self.assertEqual(self.frag(page, call['html'], "return d.querySelectorAll('.fz-t .gl-r').length"), 180)
        call = self.save(page, page.locator('.fz-t .gl-cut>.snap-btn'), 'frozen-cut')
        self.assertNotIn('LIVE', call['labels'])
        f = self.frag(page, call['html'], """return {rows:d.querySelectorAll('.gl-r').length,gone:d.querySelectorAll('.gl-r.gone').length,
            cut:d.querySelectorAll('.gl-cut.final').length,state:d.querySelector('.gl-state').textContent}""")
        self.assertEqual((f['rows'], f['gone'], f['cut']), (89, 89, 1))
        self.assertIn('89 teams eliminated', f['state'])
        self.assertEqual(errors, [])
        page.close()

    def test_replay_champion(self):
        page, errors = self.open(None, 0, PRE, path='reports/guillotine-2025.html')
        counts = page.evaluate(COUNTS, BLOCKS)
        self.assertEqual((counts['board'], counts['champ'], counts['out']), ([1], [1], [1]))
        call = self.save(page, page.locator('.gl-champ>.snap-btn'), 'replay-champion')
        self.assertEqual(call['stamp'], {'state': 'final', 'time': False, 'note': 'Replay · not an official result'})
        self.assertIn('The Guillotine 2025 replay', call['footer'])
        self.assertEqual(self.frag(page, call['html'], "return d.querySelectorAll('.gl-champ').length"), 1)
        self.assertEqual(errors, [])
        page.close()


if __name__ == '__main__':
    unittest.main()
