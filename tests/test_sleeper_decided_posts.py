"""Decided interleague games to Sleeper chats (task 5.49, CW 2026-12-06). Offline: sends, images and
saves are fakes; the ledger lives in memory (never data/SleeperDecidedPosts_Season.csv)."""
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import sleeper_decided_posts as D  # noqa: E402

ST = {"events": ("Playoff", "Bowl", "NIT"), "start": (2026, 13), "max_drop": 11.01, "tied_game": "higher_seed"}
A, B, C = "100", "200", "300"
NAMES = {A: "Pac-12", B: "Big Ten", C: "SEC"}


def side(gid, rnd, league, rid, team, seed="", week="13", stage="First Round", bowl=""):
    return {"Year": "2026", "Round": rnd, "Stage": stage, "Week": week, "GameID": gid, "BowlName": bowl,
            "Seed": seed, "LeagueID": league, "RosterID": rid, "Team": team, "Status": "Pending", "Outcome": "Pending"}


PO1 = [side("PO1", "Playoff", A, "1", "Arizona State", "8"), side("PO1", "Playoff", B, "2", "Montana", "25")]
PO2 = [side("PO2", "Playoff", A, "3", "Oregon", "4"), side("PO2", "Playoff", C, "4", "Alabama", "29")]
CCG = [side("CCG1", "CCG", A, "5", "Utah"), side("CCG1", "CCG", A, "6", "USC")]
DWIGHT = [side("DW1", "Dwight Fight", A, "7", "X"), side("DW1", "Dwight Fight", B, "8", "Y")]
INTRA = [side("BW1", "Bowl", A, "9", "Stanford", bowl="Rose Bowl"), side("BW1", "Bowl", A, "10", "Cal", bowl="Rose Bowl")]
NIT = [side("NIT-A", "NIT", A, "11", "Indiana", stage="Opening Groups", bowl="Group A"),
       side("NIT-A", "NIT", B, "12", "Marshall", stage="Opening Groups", bowl="Group A"),
       side("NIT-A", "NIT", C, "13", "Nevada", stage="Opening Groups", bowl="Group A")]
ROWS = PO1 + PO2 + CCG + DWIGHT + INTRA + NIT


# Sleeper usernames by (league, roster); roster 4 (Alabama) is orphaned -> no handle.
HANDLES = {(A, "1"): "wrightc214", (B, "2"): "lanceboneau", (A, "3"): "duckfan", (A, "11"): "hoosier",
           (B, "12"): "herd", (C, "13"): "wolfpack", (A, "20"): "rainbow", (A, "21"): "rebel"}
LINK = "https://ncaa180.short.gy/postseason"


def handle_for(league, rid):
    return HANDLES.get((league, rid), "")


def res(sides, points, winner, final=True):
    return (sides[0]["GameID"], sides, points, winner, final)


class Fakes:
    def __init__(self):
        self.texts, self.photos, self.saves = [], [], 0

    def kw(self):
        return dict(send_text=lambda lg, text, cid: self.texts.append((lg, text, cid)) or f"t{len(self.texts)}",
                    send_photo=lambda lg, path, cap, cid: self.photos.append((lg, path, cap)) or f"p{len(self.photos)}",
                    image_for=lambda r: f"{r['GameID']}.png", save=self.save, handle_for=handle_for)

    def save(self, msg):
        self.saves += 1


class DecidedRule(unittest.TestCase):
    def test_trailing_done_leader_safe_after_max_drop(self):
        self.assertEqual(D.decide([130.0, 110.0], [True, False], ["8", "25"], 11.01), (0, False))

    def test_leader_minus_max_drop_not_ahead(self):
        self.assertIsNone(D.decide([120.0, 110.0], [True, False], ["8", "25"], 11.01))
        self.assertIsNone(D.decide([121.01, 110.0], [True, False], ["8", "25"], 11.01))  # equal is not ahead

    def test_leader_done_uses_plain_score(self):
        self.assertEqual(D.decide([110.5, 110.0], [False, False], ["", ""], 11.01), (0, True))

    def test_trailing_team_still_playing_not_decided(self):
        self.assertIsNone(D.decide([150.0, 20.0], [False, True], ["", ""], 11.01))

    def test_both_done_tie_goes_to_higher_seed(self):
        self.assertEqual(D.decide([100.0, 100.0], [False, False], ["25", "8"], 11.01), (1, True))
        self.assertEqual(D.decide([100.0, 100.0], [False, False], ["", ""], 11.01), (0, True))

    def test_nit_group(self):
        self.assertIsNone(D.decide([150.0, 90.0, 80.0], [False, False, True], ["", "", ""], 11.01))
        self.assertEqual(D.decide([90.0, 150.0, 80.0], [False, False, False], ["", "", ""], 11.01), (1, True))

    def test_live_results_use_live_model(self):
        def model(actual, phases):
            return {"actual": actual, "minutes": 60.0 * sum(p == "in" for p in phases),
                    "starters": [{"phase": p} for p in phases]}
        built = [{"id": "PO1", "teams": [
            {"league_id": A, "roster_id": "1", "model": model(140.0, ["in", "post"])},
            {"league_id": B, "roster_id": "2", "model": model(100.0, ["post", "out"])}]}]
        out = D.live_results(2026, 13, {"PO1": PO1}, ST, build=lambda y, w: (built, [], True))
        self.assertEqual([(g, w, f) for g, _, _, w, f in out], [("PO1", 0, False)])


class Selection(unittest.TestCase):
    def test_only_interleague_configured_events(self):
        games = D.season_games(ROWS, 2026, 13, ST["events"], NAMES)
        self.assertEqual(sorted(games), ["NIT-A", "PO1", "PO2"])  # no CCG, Dwight Fight, intra-league bowl

    def test_same_league_games_from_their_start_week(self):
        rows = [dict(r, Week="14") for r in ROWS]
        self.assertEqual(sorted(D.season_games(rows, 2026, 14, ST["events"], NAMES, (2026, 14))),
                         ["BW1", "NIT-A", "PO1", "PO2"])  # + intra-league bowl; never CCG or Dwight Fight
        self.assertEqual(sorted(D.season_games(ROWS, 2026, 13, ST["events"], NAMES, (2026, 14))),
                         ["NIT-A", "PO1", "PO2"])  # week 13: interleague only
        self.assertEqual(sorted(D.season_games(rows, 2026, 14, ST["events"], NAMES, None)),
                         ["NIT-A", "PO1", "PO2"])  # no same_league_start: off

    def test_tuesday_catch_up_never_backfills_same_league_before_start(self):
        ledger, st = [], dict(ST, same_league_start=(2026, 14))
        with mock.patch.object(D, "postseason_rows", return_value=INTRA):
            added = D.plan(2026, [13], "settle", st, ledger, NAMES, settled=lambda y, w, games, s: [
                res(sides, [120, 100], 0) for sides in games.values()])
        self.assertEqual(added, [])
        with mock.patch.object(D, "postseason_rows", return_value=[dict(r, Week="14") for r in INTRA]):
            added = D.plan(2026, [14], "live", st, ledger, NAMES, live=lambda y, w, games, s: [
                res(sides, [120, 100], 0) for sides in games.values()])
        self.assertEqual([(r["GameID"], r["LeagueID"], r["RosterIDs"]) for r in added], [("BW1", A, "9 10")])

    def test_dwight_never_even_if_listed_by_mistake_needs_config(self):
        games = D.season_games(ROWS, 2026, 13, ("Playoff",), NAMES)
        self.assertEqual(sorted(games), ["PO1", "PO2"])

    def test_start_point(self):
        self.assertFalse(D.started(2026, 13, (2026, 14)))
        self.assertTrue(D.started(2026, 13, (2026, 13)))
        self.assertFalse(D.started(2026, 13, None))

    def test_start_week_14_never_posts_week_13(self):
        ledger = []
        st = dict(ST, start=(2026, 14))
        with mock.patch.object(D, "postseason_rows", return_value=ROWS):
            added = D.plan(2026, [13], "live", st, ledger, NAMES, live=lambda *a: [res(PO1, [130, 100], 0)])
            self.assertEqual(added, [])
            added = D.plan(2026, [13], "settle", st, ledger, NAMES, settled=lambda *a: [res(PO1, [130, 100], 0)])
            self.assertEqual(added, [])

    def test_first_run_one_batch_per_league(self):
        ledger, f = [], Fakes()
        with mock.patch.object(D, "postseason_rows", return_value=ROWS):
            D.plan(2026, [13], "live", ST, ledger, NAMES,
                   live=lambda *a: [res(PO1, [130, 100], 0), res(PO2, [140, 90], 0), res(NIT, [120, 110, 100], 0)])
        D.deliver(ledger, NAMES, {}, **f.kw())
        self.assertEqual(f.texts, [])  # no combined text post
        self.assertEqual([p for lg, p, _ in f.photos if lg == A], ["PO1.png", "PO2.png", "NIT-A.png"])
        self.assertEqual([p for lg, p, _ in f.photos if lg == B], ["PO1.png", "NIT-A.png"])
        self.assertEqual([p for lg, p, _ in f.photos if lg == C], ["PO2.png", "NIT-A.png"])
        pac = [c for lg, _, c in f.photos if lg == A]
        self.assertEqual(pac[0], "First Round: #8 Arizona State 130.0 – 100.0 #25 Montana · Final @wrightc214")
        self.assertTrue(all(r["TextStatus"] == "caption" and r["ImageStatus"] == "sent" for r in ledger))


class Batching(unittest.TestCase):
    def test_one_photo_per_game_caption_mentions_link_on_last(self):
        ledger, f = [], Fakes()
        D.queue(ledger, 2026, 13, [res(PO1, [130.4, 112.9], 0, False), res(PO2, [99.0, 120.0], 1)])
        D.deliver(ledger, NAMES, {}, link=LINK, **f.kw())
        self.assertEqual(f.texts, [])
        self.assertEqual([(p, c) for lg, p, c in f.photos if lg == A], [
            ("PO1.png", "First Round: #8 Arizona State 130.4 – 112.9 #25 Montana · Decided @wrightc214"),
            ("PO2.png", "First Round: #29 Alabama 120.0 – 99.0 #4 Oregon · Final @duckfan\n" + LINK)])
        # cross-league: each chat mentions only its own manager; the orphaned Alabama gets none
        self.assertEqual([c for lg, _, c in f.photos if lg == B],
                         ["First Round: #8 Arizona State 130.4 – 112.9 #25 Montana · Decided @lanceboneau\n" + LINK])
        self.assertEqual([c for lg, _, c in f.photos if lg == C],
                         ["First Round: #29 Alabama 120.0 – 99.0 #4 Oregon · Final\n" + LINK])
        self.assertEqual(sum(LINK in c for _, _, c in f.photos), 3)  # once per league batch
        # reserve + confirm saved around every send
        self.assertEqual(f.saves, 2 * len(f.photos))

    def test_same_league_game_mentions_both(self):
        game = [side("PO6", "Playoff", A, "20", "Hawaii", "1"), side("PO6", "Playoff", A, "21", "UNLV", "13")]
        ledger, f = [], Fakes()
        D.queue(ledger, 2026, 13, [res(game, [120.0, 100.0], 0)])
        D.deliver(ledger, NAMES, {}, **f.kw())
        self.assertEqual([c for _, _, c in f.photos],
                         ["First Round: #1 Hawaii 120.0 – 100.0 #13 UNLV · Final @rainbow @rebel"])

    def test_nit_group_mentions_this_leagues_manager(self):
        ledger, f = [], Fakes()
        D.queue(ledger, 2026, 13, [res(NIT, [110.0, 130.0, 90.0], 1)])
        D.deliver(ledger, NAMES, {}, **f.kw())
        caps = {lg: c for lg, _, c in f.photos}
        self.assertTrue(caps[A].endswith("· Final @hoosier"))
        self.assertTrue(caps[B].endswith("· Final @herd"))
        self.assertTrue(caps[C].endswith("· Final @wolfpack"))

    def test_render_failure_sends_one_text_and_skips_image(self):
        ledger, f = [], Fakes()
        D.queue(ledger, 2026, 13, [res(PO1, [130.0, 100.0], 0), res(PO2, [140.0, 90.0], 0)])
        kw = f.kw()

        def image_for(r):
            if r["GameID"] == "PO1":
                raise RuntimeError("playwright timeout")
            return f"{r['GameID']}.png"
        kw["image_for"] = image_for
        self.assertEqual(D.deliver(ledger, NAMES, {}, link=LINK, **kw), 0)
        self.assertEqual([(lg, t) for lg, t, _ in f.texts], [
            (A, "First Round: #8 Arizona State 130.0 – 100.0 #25 Montana · Final @wrightc214"),
            (B, "First Round: #8 Arizona State 130.0 – 100.0 #25 Montana · Final @lanceboneau\n" + LINK)])
        self.assertEqual([(lg, p) for lg, p, _ in f.photos], [(A, "PO2.png"), (C, "PO2.png")])
        po1 = [r for r in ledger if r["GameID"] == "PO1"]
        self.assertTrue(all(r["TextStatus"] == "sent" and r["ImageStatus"] == "skipped" for r in po1))
        f2 = Fakes()
        D.deliver(ledger, NAMES, {}, **f2.kw())  # re-run: nothing, and no card retry
        self.assertEqual((f2.texts, f2.photos), ([], []))

    def test_old_format_rows_never_resent(self):
        ledger = []
        D.queue(ledger, 2026, 13, [res(PO1, [130.0, 100.0], 0)])
        for r in ledger:  # pre-5.49.1 week 13 row: text + image both sent, no RosterIDs column
            r.update(TextStatus="sent", TextMessageID="t", ImageStatus="sent", ImageMessageID="p")
            del r["RosterIDs"]
        f = Fakes()
        D.queue(ledger, 2026, 13, [res(PO1, [131.0, 100.0], 0)])
        D.deliver(ledger, NAMES, {}, **f.kw())
        self.assertEqual((f.texts, f.photos, len(ledger)), ([], [], 2))

    def test_nit_group_line_is_standings_not_advances(self):
        line = D.game_line(NIT, [110.0, 130.0, 90.0], 1, True)
        self.assertEqual(line, "NIT Opening Groups · Group A: Marshall 130.00 · Indiana 110.00 · Nevada 90.00 · Final")
        self.assertNotIn("advance", line)


class Ledger(unittest.TestCase):
    def setUp(self):
        self.ledger, self.f = [], Fakes()
        D.queue(self.ledger, 2026, 13, [res(PO1, [130, 100], 0)])
        D.deliver(self.ledger, NAMES, {}, **self.f.kw())

    def test_rerun_sends_nothing(self):
        before = len(self.ledger)
        D.queue(self.ledger, 2026, 13, [res(PO1, [131, 100], 0)])
        f = Fakes()
        D.deliver(self.ledger, NAMES, {}, **f.kw())
        self.assertEqual((len(self.ledger), f.texts, f.photos), (before, [], []))

    def test_tuesday_settle_sends_nothing_for_posted(self):
        f = Fakes()
        with mock.patch.object(D, "postseason_rows", return_value=PO1):
            added = D.plan(2026, [13], "settle", ST, self.ledger, NAMES, settled=lambda *a: [res(PO1, [128, 100], 0)])
        D.deliver(self.ledger, NAMES, {}, **f.kw())
        self.assertEqual((added, f.texts, f.photos), ([], [], []))

    def test_catch_up_sends_only_unposted(self):
        f = Fakes()
        with mock.patch.object(D, "postseason_rows", return_value=PO1 + PO2):
            D.plan(2026, [13], "settle", ST, self.ledger, NAMES,
                   settled=lambda *a: [res(PO1, [128, 100], 0), res(PO2, [90, 120], 1)])
        D.deliver(self.ledger, NAMES, {}, **f.kw())
        self.assertEqual(f.texts, [])
        self.assertEqual(sorted(lg for lg, _, _ in f.photos), [A, C])
        self.assertTrue(all(p == "PO2.png" and "Oregon" in c and "Arizona State" not in c for _, p, c in f.photos))

    def test_pending_is_never_resent(self):
        self.ledger.clear()
        D.queue(self.ledger, 2026, 13, [res(PO1, [130, 100], 0)])
        for r in self.ledger:
            r["TextStatus"] = "pending"
        f = Fakes()
        self.assertEqual(D.deliver(self.ledger, NAMES, {}, **f.kw()), 2)
        self.assertEqual((f.texts, f.photos), ([], []))

    def test_image_pending_with_caption_status_is_never_resent(self):
        self.ledger.clear()
        D.queue(self.ledger, 2026, 13, [res(PO1, [130, 100], 0)])
        for r in self.ledger:
            r.update(TextStatus="caption", ImageStatus="pending")
        self.assertEqual(len(D.batches(self.ledger, {})), 2)  # still selectable ...
        f = Fakes()
        self.assertEqual(D.deliver(self.ledger, NAMES, {}, **f.kw()), 2)  # ... flagged, not resent
        self.assertEqual((f.texts, f.photos), ([], []))

    def test_client_ids_stable(self):
        self.assertEqual(D.client_id("2026/13/b/100", "text"), D.client_id("2026/13/b/100", "text"))

    def test_csv_round_trip(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "l.csv"
            D.write_ledger(self.ledger, p)
            self.assertEqual(D.read_ledger(p), self.ledger)


class Corrections(unittest.TestCase):
    old_format = False

    def setUp(self):
        self.ledger = []
        D.queue(self.ledger, 2026, 13, [res(PO1, [101.0, 100.0], 0)])
        D.deliver(self.ledger, NAMES, {}, **Fakes().kw())
        if self.old_format:  # pre-5.49.1 rows: text "sent" + image "sent"
            for r in self.ledger:
                r["TextStatus"] = "sent"

    def settle(self, points, winner):
        f = Fakes()
        with mock.patch.object(D, "postseason_rows", return_value=PO1):
            D.plan(2026, [13], "settle", ST, self.ledger, NAMES, settled=lambda *a: [res(PO1, points, winner)])
        D.deliver(self.ledger, NAMES, {}, **f.kw())
        return f

    def test_flip_sends_one_correction_per_league(self):
        if not self.old_format:
            self.assertTrue(all(r["TextStatus"] == "caption" for r in self.ledger))
        f = self.settle([99.5, 100.0], 1)
        self.assertEqual(sorted(lg for lg, _, _ in f.texts), [A, B])
        self.assertTrue(all("— correction:" in t and "Correction: First Round: #25 Montana 100.0 – 99.5 #8 Arizona State · Final"
                            " after Tuesday's stat corrections" in t for _, t, _ in f.texts))
        texts = dict((lg, t) for lg, t, _ in f.texts)
        self.assertIn("stat corrections @wrightc214", texts[A])
        self.assertIn("stat corrections @lanceboneau", texts[B])
        self.assertNotIn("@lanceboneau", texts[A])
        self.assertEqual(f.photos, [])
        self.assertEqual(sum(r["Kind"] == "correction" for r in self.ledger), 2)
        self.assertEqual(self.settle([99.5, 100.0], 1).texts, [])  # once

    def test_no_flip_sends_nothing(self):
        f = self.settle([101.5, 100.0], 0)
        self.assertEqual((f.texts, f.photos), ([], []))

    def test_settled_results_tiebreak(self):
        out = D.settled_results(2026, 13, {"PO1": PO1}, ST, points={(A, "1"): (100.0, 99.0), (B, "2"): (100.0, 101.0)})
        self.assertEqual(out[0][3], 0)  # tied: #8 beats #25


class CorrectionsOldFormat(Corrections):
    old_format = True


class Holds(unittest.TestCase):
    def test_held_week_queues_then_release_sends_once_in_order(self):
        ledger, f = [], Fakes()
        D.queue(ledger, 2026, 13, [res(PO1, [130, 100], 0)])
        for r in ledger:
            r["At"] = "2026-12-06T21:00:00Z"
        D.queue(ledger, 2026, 13, [res(PO2, [140, 90], 0)])
        self.assertEqual(D.deliver(ledger, NAMES, {"2026/13": {"held": True}}, **f.kw()), 0)
        self.assertEqual((f.texts, f.photos), ([], []))
        D.deliver(ledger, NAMES, {}, **f.kw())
        self.assertEqual(f.texts, [])
        pac = [c for lg, _, c in f.photos if lg == A]
        self.assertEqual(len(pac), 2)
        self.assertIn("Arizona State", pac[0])
        self.assertIn("Oregon", pac[1])
        n = (len(f.texts), len(f.photos))
        D.deliver(ledger, NAMES, {}, **f.kw())
        self.assertEqual((len(f.texts), len(f.photos)), n)


class Config(unittest.TestCase):
    def test_repo_config(self):
        st = D.settings()
        self.assertEqual(st["events"], ("Playoff", "Bowl", "NIT"))
        self.assertEqual(st["start"], (2026, 13))
        self.assertEqual(st["same_league_start"], (2026, 14))
        self.assertEqual(st["max_drop"], 11.01)
        self.assertTrue(st["link"].startswith("https://"))


if __name__ == "__main__":
    unittest.main()
