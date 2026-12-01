"""Conference page integration tests in Chromium. Opt in with RUN_SCOREBOARD_BROWSER_TESTS=1."""
import os
import threading
import unittest
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def handle_error(self, request, client_address):
        pass


@unittest.skipUnless(os.environ.get("RUN_SCOREBOARD_BROWSER_TESTS") == "1", "opt-in Playwright")
class ConferencePageBrowser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from playwright.sync_api import sync_playwright
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Quiet, directory=str(ROOT)))
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}/"
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch(executable_path=os.environ.get("CHROMIUM_EXECUTABLE") or None,
                                              args=["--no-sandbox", "--disable-dev-shm-usage"])

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        cls.server.shutdown()
        cls.server.server_close()

    def open(self, path, width=1280, dev=False):
        page = self.browser.new_page(viewport={"width": width, "height": 900})
        self.addCleanup(page.close)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        self.addCleanup(lambda: self.assertEqual(errors, []))
        page.add_init_script("localStorage.setItem('ncaa180.push', JSON.stringify({myTeam:'ncaa180|ACC:12'}));"
                             + ("localStorage.setItem('ncaa180.dev','1');" if dev else ""))
        page.route("https://fonts.googleapis.com/**", lambda route: route.abort())
        page.route("https://fonts.gstatic.com/**", lambda route: route.abort())
        page.goto(self.base + path)
        page.wait_for_selector("body[data-ready='1']", timeout=20000)
        return page

    def test_my_team_default_hidden_dev_gate_and_season_navigation(self):
        page = self.open("reports/conference.html", width=390)
        self.assertEqual(page.input_value("#cf-conference"), "ncaa-acc")
        self.assertEqual(page.input_value("#cf-season"), "2026")
        self.assertEqual(page.locator("#cf-table tbody tr").count(), 12)
        self.assertEqual(page.locator(".cf-team.is-mine").count(), 1)
        self.assertIn("fold", page.get_attribute("#cf-standings", "class"))
        self.assertGreaterEqual(page.locator("#cf-standings > .snap-btn").count(), 1)
        self.assertIn("BotConsensus", page.inner_text("#cf-standings"))
        self.assertEqual(page.locator(".weeks a").filter(has_text="Conferences").count(), 0,
                         "hidden-dev Conference tab is absent in public mode")
        self.assertEqual(page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth"), 0)

        page.select_option("#cf-season", "2025")
        page.wait_for_function("new URL(location.href).searchParams.get('season') === '2025'")
        self.assertEqual(page.locator("#cf-table tbody tr").count(), 12)

        page.select_option("#cf-conference", "ncaa-american")
        page.wait_for_function("document.querySelector('#cf-name').textContent === 'American'")
        self.assertEqual(page.locator("#cf-table tbody tr").count(), 0)
        self.assertIn("was not an NCAA 180 conference", page.inner_text("#cf-standings-note"))
        page.select_option("#cf-season", "2019")
        page.wait_for_function("document.querySelector('#cf-standings-note').textContent.includes('2019')")
        self.assertEqual(page.locator("#cf-table tbody tr").count(), 12)

    def test_conference_tab_is_available_in_dev_view(self):
        page = self.open("reports/conference.html?conference=ncaa-acc&season=2026", dev=True)
        link = page.locator(".weeks a").filter(has_text="Conferences")
        self.assertEqual(link.count(), 1)
        self.assertIn("DEV", link.inner_text())


if __name__ == "__main__":
    unittest.main()
