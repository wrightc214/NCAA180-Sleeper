"""Special Events -> The Guillotine page (2026-11-14). Opt-in like the other browser checks:
RUN_SCOREBOARD_BROWSER_TESTS=1 python -m unittest tests/test_guillotine_browser.py
Screenshots go to $GUILLOTINE_SHOTS (a folder) when set."""
import copy
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import threading
import unittest


def _gd(index, live=True):
    """Synthetic guillotine.json: every 2026 team; live = week 13 in progress, else week 13 frozen."""
    teams = []
    for lid, lg in index['leagues'].items():
        for rid, t in lg['teams'].items():
            teams.append({'l': lid, 'r': rid, 'team': t['name'], 'owner': f'mgr{rid}', 'league': lg['name'],
                          'status': 'alive', 'out': None, 'scores': {}, 'added': []})
    gd = {'season': 2026, 'name': 'The Guillotine', 'first_week': 13, 'last_week': 17, 'tiebreak_week': 18,
          'logos': {'wordmark': 'assets/logos/Guillotine/Guillotine.png', 'mark': 'assets/logos/Guillotine/Guillotine G.png',
                    'weeks': {str(w): f'assets/logos/Guillotine/{n}.png' for w, n in zip(range(13, 18), ['Round 1', 'Round 2', 'Round 3', 'Round 4', 'Final'])}},
          'status': 'upcoming', 'next_week': 13,
          'entrants': len(teams), 'weeks': [], 'champions': [], 'teams': teams}
    if not live:
        for i, t in enumerate(teams):
            t['scores'] = {'13': 200 - i * 0.75}
            if i >= 90:
                t['status'], t['out'] = 'out', 13
        teams[100]['scores']['13'] = teams[89]['scores']['13']  # tied at the line -> survives (PGA)
        teams[100]['status'], teams[100]['out'] = 'alive', None
        teams[100]['added'] = [13]
        gd.update(status='live', next_week=14,
                  weeks=[{'week': 13, 'field': 180, 'advance': 90, 'advanced': 91, 'cutline': teams[89]['scores']['13'], 'added': 1, 'final': True}])
    return gd


@unittest.skipUnless(os.environ.get('RUN_SCOREBOARD_BROWSER_TESTS') == '1', 'opt-in browser checks')
class GuillotineBrowserTests(unittest.TestCase):
    def run_page(self, gd, week, espn_state, shots_name, check):
        from playwright.sync_api import sync_playwright
        root = Path(__file__).resolve().parents[1]
        fixture = json.loads((root / 'tests/fixtures/scoreboard-week06.json').read_text())
        base6 = json.loads((root / 'data/scoreboard/2026/week-06.json').read_text())
        index = json.loads((root / 'data/scoreboard/index.json').read_text())
        idx = {**index, 'week': week, 'weeks': index['weeks'] + [13, 14, week]}
        base = {**base6, 'week': week, 'odds': [], 'event': 'postseason', 'games': []}
        teams = sorted({p['team'] for p in base6['player_info'].values() if p['team']})
        shots = os.environ.get('GUILLOTINE_SHOTS')

        class Quiet(SimpleHTTPRequestHandler):
            def log_message(self, *a): pass
        server = ThreadingHTTPServer(('127.0.0.1', 0), partial(Quiet, directory=str(root)))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with sync_playwright() as pw:
                b = pw.chromium.launch(args=['--no-sandbox', '--disable-dev-shm-usage', '--disable-gpu'])
                for width in (1300, 400):
                    with self.subTest(width=width):
                        page = b.new_page(viewport={'width': width, 'height': 1400}, service_workers='block')
                        page.add_init_script("try{sessionStorage.setItem('ncaa180.push.snooze','1')}catch(e){}")
                        errors = []
                        page.on('pageerror', lambda e: errors.append(str(e)))
                        fetched = []

                        def api(route):
                            u = route.request.url
                            if '/matchups/' in u:
                                fetched.append(u.split('/league/')[1].split('/')[0])
                                data = copy.deepcopy(fixture['rosters'])
                            elif '/stats/' in u:
                                data = fixture['stats']
                            else:
                                data = {'scoring_settings': fixture['scoring']}
                            route.fulfill(content_type='application/json', body=json.dumps(data))

                        def espn(route):
                            # Monday 2026-12-07 20:15 ET (Tue 01:15 UTC): MNF
                            ev = lambda i, t2: {'id': str(i), 'date': '2026-12-08T01:15:00Z', 'status': espn_state, 'competitions': [{'competitors': [{'team': {'abbreviation': x}} for x in t2]}]}  # noqa: E731
                            data = {'season': {'year': 2026}, 'week': {'number': week}, 'events': [ev(0, teams)]}
                            route.fulfill(content_type='application/json', body=json.dumps(data))
                        page.route('https://api.sleeper.app/**', api)
                        page.route('https://site.api.espn.com/**', espn)
                        page.route('https://fonts.googleapis.com/**', lambda r: r.abort())
                        page.route('https://fonts.gstatic.com/**', lambda r: r.abort())
                        page.route('**/scoreboard/index.json', lambda r: r.fulfill(content_type='application/json', body=json.dumps(idx)))
                        page.route('**/2026/guillotine.json', lambda r: r.fulfill(content_type='application/json', body=json.dumps(gd)))
                        page.route(f'**/week-{week:02d}.json', lambda r: r.fulfill(content_type='application/json', body=json.dumps(base)))
                        page.goto(f'http://127.0.0.1:{server.server_port}/reports/special.html')
                        page.wait_for_function("document.getElementById('updated')?.textContent.length>0 && !document.getElementById('updated').textContent.startsWith('Loading')", timeout=30000)
                        page.wait_for_timeout(300)
                        check(page, fetched, gd, width)
                        self.assertEqual(errors, [])
                        if shots:
                            page.screenshot(path=os.path.join(shots, f'{shots_name}-{width}.png'), full_page=True)
                        page.close()
                b.close()
        finally:
            server.shutdown()

    def test_live_week(self):
        index = json.loads((Path(__file__).resolve().parents[1] / 'data/scoreboard/index.json').read_text())
        gd = _gd(index, live=True)
        live = {'period': 4, 'displayClock': '5:00', 'type': {'state': 'in', 'completed': False}}

        def check(page, fetched, gd, width):
            self.assertEqual(sorted(set(fetched)), sorted(index['leagues']))  # week 1: every conference
            self.assertEqual(page.locator('.live-t .gl-r').count(), 180)
            self.assertEqual(page.locator('.gl-cut').count(), 1)
            k = page.locator('.gl-k b').all_inner_texts()
            self.assertEqual(k[:2], ['180', '90'])
            odds = [t for t in page.locator('.live-t .gl-n.od').all_inner_texts()]
            self.assertTrue(all(o.endswith('%') for o in odds))
            # MNF Q4 -> automatic refresh every 30 seconds
            self.assertIn('every 30 seconds', page.locator('#updated').inner_text())
            self.assertEqual(page.locator('nav[aria-label="Special events"] a').first.inner_text(), 'The Guillotine')
            self.assertIn('Round%201.png', page.locator('#gl-logo').get_attribute('src'))
            self.assertTrue(page.evaluate("[...document.images].filter(i=>i.src.includes('Guillotine')).every(i=>i.complete&&i.naturalWidth>0)"))
            self.assertIn('Special Events', page.locator('nav.weeks[aria-label="Pages"]').inner_text())
        self.run_page(gd, 13, live, 'live', check)

    def test_not_mnf_manual_only(self):
        index = json.loads((Path(__file__).resolve().parents[1] / 'data/scoreboard/index.json').read_text())
        gd = _gd(index, live=True)
        pre = {'period': 0, 'displayClock': '0:00', 'type': {'state': 'pre', 'completed': False}}

        def check(page, fetched, gd, width):
            self.assertIn('tap Refresh', page.locator('#updated').inner_text())
            self.assertEqual(page.locator('.live-t .gl-r').count(), 180)
        self.run_page(gd, 13, pre, 'preview', check)

    def test_frozen_week_and_eliminated(self):
        index = json.loads((Path(__file__).resolve().parents[1] / 'data/scoreboard/index.json').read_text())
        gd = _gd(index, live=False)
        pre = {'period': 0, 'displayClock': '0:00', 'type': {'state': 'pre', 'completed': False}}

        def check(page, fetched, gd, width):
            # week 14 live view: only the 91 survivors, from their conferences only
            self.assertEqual(page.locator('.live-t .gl-r').count(), 91)
            self.assertEqual(page.locator('.out-t .gl-r').count(), 89)
            self.assertIn('Round%202.png', page.locator('#gl-logo').get_attribute('src'))
            self.assertEqual(page.locator('.gl-weeks a').count(), 2)
            page.click('.gl-weeks a >> nth=0')
            page.wait_for_selector('.fz-t')
            self.assertEqual(page.locator('.fz-t .gl-r').count(), 180)
            self.assertIn('Round%201.png', page.locator('#gl-logo').get_attribute('src'))
            self.assertEqual(page.locator('.fz-t .gl-r.gone').count(), 89)
            self.assertIn('added after stat corrections', page.locator('.fz-t').inner_text())
        self.run_page(gd, 14, pre, 'frozen', check)


if __name__ == '__main__':
    unittest.main()


def _tied_gd(index, resolved=False):
    """Weeks 13-17 frozen; two teams tied for first in week 17 (the last week); week 18 breaks it."""
    gd = _gd(index, live=True)
    teams = gd['teams']
    for i, t in enumerate(teams):
        t['status'], t['out'] = 'out', 13
        t['scores'] = {'13': 100 - i * 0.1}
    a, b = teams[0], teams[1]
    for t in (a, b):
        t['out'] = None
        t['status'] = 'tied'
        t['scores'] = {str(w): 150.0 for w in range(13, 18)}
    weeks = [{'week': w, 'field': 2, 'advance': 1, 'advanced': 2, 'cutline': 150.0, 'added': 0, 'final': True}
             for w in range(13, 17)]
    weeks.append({'week': 17, 'field': 2, 'advance': 1, 'advanced': 0, 'cutline': 150.0, 'added': 0,
                  'final': False, 'tied': 2, 'tiebreak_week': 18})
    gd.update(status='live', next_week=18, weeks=weeks)
    if resolved:
        a['status'], a['tb'] = 'champion', 131.2
        b['status'], b['out'], b['tb'] = 'out', 17, 120.4
        weeks[-1].update(final=True, advanced=1)
        gd.update(status='final', next_week=None, champions=[{'l': a['l'], 'r': a['r'], 'team': a['team']}])
    return gd, a, b


@unittest.skipUnless(os.environ.get('RUN_SCOREBOARD_BROWSER_TESTS') == '1', 'opt-in browser checks')
class GuillotineTiebreakBrowserTests(GuillotineBrowserTests):
    """CW, 2026-12-31: the Tiebreaker tab shows only while the last week is tied and unresolved."""
    test_live_week = test_not_mnf_manual_only = test_frozen_week_and_eliminated = None

    def test_tiebreak_pending_has_its_own_tab(self):
        index = json.loads((Path(__file__).resolve().parents[1] / 'data/scoreboard/index.json').read_text())
        gd, a, b = _tied_gd(index)
        pre = {'period': 0, 'displayClock': '0:00', 'type': {'state': 'pre', 'completed': False}}

        def check(page, fetched, gd, width):
            nav = page.locator('nav.gl-weeks').inner_text()
            self.assertIn('Tiebreaker', nav)
            self.assertEqual(page.locator('nav.gl-weeks a[aria-current="page"]').inner_text(), 'Wk 18 · Tiebreaker')
            self.assertEqual(page.locator('.live-t .gl-r').count(), 2)
            self.assertEqual(page.locator('.gl-k span').first.inner_text().lower(), 'tied')
            self.assertIn('Tiebreaker.', page.locator('#board').inner_text())
            self.assertEqual(sorted(set(fetched)), sorted({a['l'], b['l']}))
            self.assertIn('Final.png', page.locator('#gl-logo').get_attribute('src'))
        self.run_page(gd, 18, pre, 'tiebreak', check)

    def test_resolved_tiebreak_has_no_tab(self):
        index = json.loads((Path(__file__).resolve().parents[1] / 'data/scoreboard/index.json').read_text())
        gd, a, b = _tied_gd(index, resolved=True)
        pre = {'period': 0, 'displayClock': '0:00', 'type': {'state': 'pre', 'completed': False}}

        def check(page, fetched, gd, width):
            self.assertNotIn('Tiebreaker', page.locator('nav.gl-weeks').inner_text())
            board = page.locator('.fz-t').inner_text()
            self.assertIn('Champion', board)
            self.assertIn('131.20', board)
            self.assertIn('120.40', board)
        self.run_page(gd, 17, pre, 'tiebreak-done', check)
