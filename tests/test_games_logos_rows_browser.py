"""Games page browser checks for tasks 5.44 (logo on the white tile) and 5.45 (Starters/Bench scanning).
Network-free (Sleeper / ESPN mocked, same fixture as test_scoreboard_browser.py).
RUN_SCOREBOARD_BROWSER_TESTS=1 python3 -m pytest -q tests/test_games_logos_rows_browser.py
"""
import copy
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import re
from pathlib import Path
import threading
import unittest
from urllib.parse import urlparse, parse_qs

ROOT = Path(__file__).resolve().parents[1]
GAME = 'scoreboard.html?league=1316899756005412864&week=6&roster=6'  # Stony Brook vs Montana State (Big Sky)
READY = "document.getElementById('updated')?.textContent.startsWith('Updated')"


def ev(i, state, teams, period=3):
    return {'id': i, 'date': '2026-10-20T00:15:00Z',
            'status': {'period': period, 'displayClock': '6:12', 'type': {'state': state, 'completed': state == 'post'}},
            'competitions': [{'competitors': [{'team': {'abbreviation': t}} for t in teams]}]}


# One live matchup with every phase: Purdy (SF) live, Tuten (JAX) final, Egbuka (TB) not started, Zvada (NYG) bye.
MIXED = [ev('a', 'in', ['SF', 'GB', 'LV', 'ATL']), ev('b', 'post', ['JAX', 'BUF', 'PIT', 'ARI'], 4),
         ev('c', 'pre', ['TB', 'CHI', 'DAL', 'NO', 'HOU', 'DEN'])]
# Score cell of the first starter whose info line contains `needle` (e.g. "QB · SF", "NYG Bye", "JAX Final").
SCORE_OF = """n=>{const c=[...document.querySelectorAll('.board .pc')].find(c=>c.querySelector('small')?.textContent.includes(n));if(!c)return null;
  const s=c.classList.contains('r')?c.previousElementSibling:c.nextElementSibling;
  return {title:c.title,text:s.querySelector('[aria-hidden]')?.textContent??s.textContent,muted:s.classList.contains('nd'),color:getComputedStyle(s).color};}"""


@unittest.skipUnless(os.environ.get('RUN_SCOREBOARD_BROWSER_TESTS') == '1', 'opt-in browser checks')
class GamesLogosRowsBrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from playwright.sync_api import sync_playwright
        cls.fixture = json.loads((ROOT / 'tests/fixtures/scoreboard-week06.json').read_text())
        meta = json.loads((ROOT / 'data/scoreboard/2026/players.json').read_text())
        cls.all_teams = sorted({p['team'] for p in meta.values() if p['team']})
        cls.index = json.loads((ROOT / 'data/scoreboard/index.json').read_text())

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

    def open(self, url, width=1440, phase='in', events=None, scheme='light'):
        page = self.browser.new_page(viewport={'width': width, 'height': 1000}, service_workers='block', color_scheme=scheme)
        page.add_init_script("try{sessionStorage.setItem('ncaa180.push.snooze','1');localStorage.setItem('sb-bench-open','1')}catch(e){}")
        errors = []; page.on('pageerror', lambda e: errors.append(str(e)))
        rs = copy.deepcopy(self.fixture['rosters'])
        if phase == 'pre':
            for r in rs: r['points'] = 0; r['players_points'] = {p: 0 for p in r['players']}

        def api(route):
            u = route.request.url
            if '/matchups/' in u: d = rs
            elif '/stats/' in u: d = {} if phase == 'pre' else self.fixture['stats']
            elif u.endswith('/users'): d = [{'user_id': 'u' + str(r['roster_id']), 'display_name': 'Manager ' + str(r['roster_id'])} for r in rs]
            elif u.endswith('/rosters'): d = [{'roster_id': r['roster_id'], 'owner_id': 'u' + str(r['roster_id'])} for r in rs]
            else: d = {'scoring_settings': self.fixture['scoring']}
            route.fulfill(content_type='application/json', body=json.dumps(d))

        def espn(route):
            w = int(parse_qs(urlparse(route.request.url).query).get('week', ['6'])[0])
            e = events if events is not None else [ev('all', phase, self.all_teams, 4)]
            route.fulfill(content_type='application/json', body=json.dumps({'season': {'year': 2026}, 'week': {'number': w}, 'events': e}))
        page.route('https://api.sleeper.app/**', api)
        page.route('https://site.api.espn.com/**', espn)
        page.route('https://fonts.googleapis.com/**', lambda r: r.abort())
        page.route('https://fonts.gstatic.com/**', lambda r: r.abort())
        page.goto(f'http://127.0.0.1:{self.server.server_port}/reports/{url}')
        page.wait_for_function(READY)
        return page, errors

    def team(self, name):
        return next(t for l in self.index['leagues'].values() for t in l['teams'].values() if t['name'] == name)

    # ---- 5.44: the white tile gets the regular logo ------------------------------------------------------
    def icon_src(self, page, name):
        return page.evaluate("""n=>[...document.querySelectorAll('.score-row')].filter(r=>[...r.querySelector('.school')?.childNodes||[]].some(x=>x.nodeType===3&&x.textContent.trim()===n))
          .map(r=>r.querySelector('.team-icon img')?.getAttribute('src'))""", name)

    def test_544_nit_groups_dark_primary_alt_dark_teams_use_regular_logo(self):
        page, errors = self.open('scoreboard.html?week=13')
        for name, group in (('Oklahoma', 'Group I'), ('Air Force', 'Group J')):
            t = self.team(name)
            self.assertIn('/alt-dark/', t['logo_dark'], name)  # the conflict case: dark primary + white alt file
            card = page.locator(f'a.mini-match[aria-label$="{group}"]')
            self.assertEqual(card.count(), 1, group)
            src = card.locator('.score-row', has_text=name).locator('.team-icon img').get_attribute('src')
            self.assertEqual(src, t['logo'], name)
            bg = card.locator('.score-row', has_text=name).locator('.team-icon img').evaluate('i=>getComputedStyle(i).backgroundColor')
            self.assertEqual(bg, 'rgb(255, 255, 255)')  # the white tile stays
        srcs = page.evaluate("[...document.querySelectorAll('.team-icon img')].map(i=>i.getAttribute('src'))")
        self.assertTrue(srcs)
        self.assertEqual([s for s in srcs if '/alt-dark/' in s or '/glow-dark/' in s], [])
        self.assertEqual(errors, [])
        page.close()

    def test_544_regular_season_alt_dark_and_forced_teams_use_regular_logo(self):
        page, errors = self.open('scoreboard.html?week=6')
        for name in ('Oklahoma', 'Air Force', 'Tennessee'):  # Tennessee: logos.force (glow-dark) team
            t = self.team(name)
            got = self.icon_src(page, name)
            self.assertTrue(got, name)
            self.assertEqual(set(got), {t['logo']}, name)
        self.assertTrue(self.team('Tennessee')['logo_forced'])
        srcs = page.evaluate("[...document.querySelectorAll('.team-icon img')].map(i=>i.getAttribute('src'))")
        self.assertEqual([s for s in srcs if '/alt-dark/' in s or '/glow-dark/' in s], [])
        self.assertEqual(errors, [])
        page.close()

    # ---- 5.45: Starters / Bench scanning -----------------------------------------------------------------
    def test_545_live_matchup_scores_dash_width_and_shading(self):
        for width in (1440, 390):
            for scheme in ('light', 'dark'):
                with self.subTest(width=width, scheme=scheme):
                    page, errors = self.open(GAME, width=width, events=MIXED, scheme=scheme)
                    self.assertNotIn('projected points', page.locator('.board h2').first.inner_text().lower())
                    s = lambda n: page.evaluate(SCORE_OF, n)  # noqa: E731
                    pre, bye, live, fin = s('WR · TB'), s('NYG Bye'), s('QB · SF'), s('JAX Final')
                    self.assertTrue(all((pre, bye, live, fin)), (pre, bye, live, fin))
                    for p, who in ((pre, 'pre'), (bye, 'bye')):
                        self.assertEqual(p['text'], '—', who); self.assertTrue(p['muted'], who)
                    for p, who in ((live, 'live'), (fin, 'final')):
                        self.assertRegex(p['text'], r'^\d+\.\d\d$', who); self.assertFalse(p['muted'], who)
                    # unplayed players keep their projection on the proj line
                    self.assertIn('proj ', page.locator(f'.board .pc[title="{pre["title"]}"] small').last.inner_text())
                    # alternate shading, restarting per block
                    bgs = page.evaluate("[...document.querySelector('.board .prs').children].map(r=>getComputedStyle(r).backgroundColor)")
                    self.assertGreater(len(bgs), 3)
                    self.assertNotEqual(bgs[0], bgs[1]); self.assertEqual(bgs[0], bgs[2]); self.assertEqual(bgs[1], bgs[3])
                    self.assertEqual(page.evaluate("getComputedStyle(document.querySelector('.bench-d .prs>.pr')).backgroundColor"), bgs[0])
                    w = page.evaluate("document.querySelector('.board-in').getBoundingClientRect().width")
                    if width == 1440:
                        self.assertLessEqual(w, 760)
                        rows = page.evaluate("[...document.querySelectorAll('.board .pr')].filter(r=>r.offsetParent).map(r=>r.getBoundingClientRect().width)")
                        self.assertTrue(rows and max(rows) <= 772, max(rows))  # 760 + the 6px shading bleed each side
                    self.assertFalse(page.evaluate('document.documentElement.scrollWidth > innerWidth'))
                    self.assertEqual(errors, [])
                    page.close()

    def test_545_pregame_view_keeps_projections(self):
        page, errors = self.open(GAME, phase='pre')
        self.assertIn('projected points', page.locator('.board h2').first.inner_text().lower())
        txt = page.evaluate("[...document.querySelectorAll('.board>.board-in>.prs .ps')].map(s=>s.textContent)")
        self.assertTrue(txt)
        self.assertEqual(page.locator('.board .ps.nd').count(), 0)
        self.assertTrue(any(re.fullmatch(r'\d+\.\d', t) for t in txt), txt)  # projections, 1 decimal
        self.assertEqual(errors, [])
        page.close()

    def test_545_save_image_has_new_look(self):
        page, errors = self.open(GAME, width=1440, events=MIXED)
        html = page.evaluate("(()=>{const c=document.getElementById('board').cloneNode(true);return c.outerHTML})()")
        self.assertIn('class="prs"', html); self.assertIn('ps nd', html)
        with page.expect_download(timeout=30000) as dl:
            page.click('#save-img')
        with open(dl.value.path(), 'rb') as fh:
            self.assertEqual(fh.read(8), b'\x89PNG\r\n\x1a\n')
        self.assertEqual(errors, [])
        page.close()


if __name__ == '__main__':
    unittest.main()
