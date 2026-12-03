"""Verify league routing and Sleeper mentions for published matchups."""
from datetime import datetime as notifications_date
import json
from pathlib import Path

import pytest
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import sleeper_postseason_matchups as notifications
def matchup_posts(rows, year, week, league_ids, handle_for):
    names = {league_id: league_id for league_id in league_ids}
    return [
        (key, league_id, notifications.render_parts(heading, sections, footer)[0])
        for key, league_id, heading, sections, footer in
        notifications.matchup_posts(rows, year, week, names, handle_for)
    ]


def test_postseason_matchups_route_only_pending_current_round_games():
    base = {
        "Year": "2026", "Week": "13", "Round": "Playoff", "Status": "Pending",
        "BowlName": "", "PlayoffRound": "First Round", "Stage": "First Round",
    }
    first = {"LeagueID": "100", "RosterID": "1", "Team": "Arizona State"}
    second = {"LeagueID": "200", "RosterID": "2", "Team": "Auburn"}
    rows = [
        {**base, **side, "GameID": game, **overrides}
        for game, overrides in [
            ("active", {}), ("final", {"Status": "Final"}), ("future", {"Week": "14"}),
            ("ccg", {"Round": "CCG"}),
        ]
        for side in (first, second)
    ]
    handles = {("100", "1"): "manager_one", ("200", "2"): "manager_two"}
    posts = list(matchup_posts(rows, "2026", "13", {"100", "200"},
                               lambda league, roster: handles[league, roster]))
    assert len(posts) == 2
    assert posts[0][1] == "100"
    assert "Arizona State & @manager_one vs. Auburn" in posts[0][2]
    assert "Good luck!" not in posts[0][2]
    assert posts[0][2].endswith("https://ncaa180.short.gy/postseason")
    assert posts[1][1] == "200"
    assert "Arizona State vs. Auburn & @manager_two" in posts[1][2]
    assert "Good luck!" not in posts[1][2]


def test_same_league_mentions_both_managers_once():
    base = {
        "Year": "2026", "Week": "13", "Round": "Bowl", "Status": "Pending",
        "BowlName": "Rose Bowl", "PlayoffRound": "", "Stage": "", "GameID": "bowl",
        "LeagueID": "100",
    }
    rows = [dict(base, RosterID="1", Team="Arizona State"), dict(base, RosterID="2", Team="Utah")]
    posts = list(matchup_posts(rows, "2026", "13", {"100"},
                               lambda league, roster: {"1": "one", "2": "two"}[roster]))
    assert len(posts) == 1
    assert "Arizona State & @one vs. Utah & @two" in posts[0][2]
    assert posts[0][2].endswith("Good luck!\nhttps://ncaa180.short.gy/postseason")


def test_hold_code_is_stable_per_week():
    code = notifications.hold_code("2026", 13)
    assert code == notifications.hold_code("2026", 13)
    assert code != notifications.hold_code("2026", 14)
    assert len(code) == 10


def _wednesday_setup(tmp_path, monkeypatch, week, argv):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("SLEEPER_SESSION_TOKEN", "test-token")
    monkeypatch.setattr(sys, "argv", ["sleeper_postseason_matchups.py", *argv])
    monkeypatch.setattr(notifications.week_gate, "state", lambda: ("2026", week, "postseason"))
    monkeypatch.setattr(notifications.league_config, "cfg", lambda: {
        "schedule": {"postseason_start_week": 13, "postseason_end_week": 17},
        "postseason": {
            "playoff": {"first_week": 13}, "bowls": {"tiers": [{"week": 13}]},
            "nit": {"group_stage_1": {"week": 13}},
        },
    })
    monkeypatch.setattr(notifications.postseason, "league_short", lambda: {"SEC": "NCAA SEC"})

    class Wednesday:
        @staticmethod
        def now(zone):
            return notifications_date(2026, 12, 2)

    monkeypatch.setattr(notifications, "datetime", Wednesday)
    data = tmp_path / "data"
    data.mkdir()
    (data / "LeagueIDs_AllYears.csv").write_text("Year,LeagueID,LeagueName\n2026,100,NCAA SEC\n", encoding="utf-8")

    class PublishedSlate:
        def to_dict(self, orient):
            return []

    key = f"2026/{week}/100"
    posts = [(key, "100", "Week preview", ["Auburn & @one vs. Clemson"], "Good luck!")]
    monkeypatch.setattr(notifications.postseason, "read_season", PublishedSlate)
    monkeypatch.setattr(notifications, "matchup_posts",
                        lambda *args, **kwargs: iter(posts))
    calls = []
    monkeypatch.setattr(notifications, "post_private_review", lambda *args: calls.append("review"))
    monkeypatch.setattr(notifications, "save_state",
                        lambda records, message, path=None: calls.append(message))
    monkeypatch.setattr(notifications, "send_post", lambda *args: calls.append("send") or "123")
    return key, calls


@pytest.mark.parametrize("week, held", [(13, False), (13, True), (14, False), (14, True)])
def test_wednesday_sends_unless_the_week_is_held(tmp_path, monkeypatch, week, held):
    key, calls = _wednesday_setup(tmp_path, monkeypatch, week, ["--scheduled"])
    if held:
        (tmp_path / notifications.HOLDS).write_text(
            json.dumps({f"2026/{week}": {"held": True}}), encoding="utf-8",
        )
    notifications.main()
    assert calls == ([] if held else [
        f"Reserve Sleeper matchup post {key}",
        "send",
        f"Confirm Sleeper matchup post {key}",
    ])


def test_hold_code_records_hold_for_current_week(tmp_path, monkeypatch):
    _, calls = _wednesday_setup(tmp_path, monkeypatch, 13, ["--hold", "wrong"])
    with pytest.raises(SystemExit, match="not for the current week"):
        notifications.main()
    monkeypatch.setattr(sys, "argv", ["x", "--hold", notifications.hold_code("2026", 13)])
    notifications.main()
    assert calls == ["Hold Sleeper postseason posts for 2026/13"]
    monkeypatch.setattr(notifications.week_gate, "state", lambda: ("2026", 14, "postseason"))
    monkeypatch.setattr(sys, "argv", ["x", "--hold", notifications.hold_code("2026", 14)])
    notifications.main()
    assert calls[-1] == "Hold Sleeper postseason posts for 2026/14"


def test_review_posts_hold_and_release_code(tmp_path, monkeypatch):
    _, calls = _wednesday_setup(tmp_path, monkeypatch, 13, ["--review"])
    notifications.main()
    assert calls == ["review"]


@pytest.mark.parametrize("week,expected", [(13, True), (14, False)])
def test_cut_line_is_only_on_initial_playoff_posts(tmp_path, monkeypatch, capsys, week, expected):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["sleeper_postseason_matchups.py"])
    monkeypatch.setattr(notifications.week_gate, "state", lambda: ("2026", week, "postseason"))
    monkeypatch.setattr(notifications.league_config, "cfg", lambda: {
        "schedule": {"postseason_start_week": 13, "postseason_end_week": 17, "last_regular_week": 11},
        "postseason": {
            "playoff": {"first_week": 13}, "bowls": {"tiers": [{"week": 13}]},
            "nit": {"group_stage_1": {"week": 13}},
        },
    })
    monkeypatch.setattr(notifications.postseason, "league_short", lambda: {"SEC": "NCAA SEC"})
    data = tmp_path / "data"
    data.mkdir()
    (data / "LeagueIDs_AllYears.csv").write_text("Year,LeagueID,LeagueName\n2026,100,NCAA SEC\n", encoding="utf-8")
    (tmp_path / notifications.postseason.FIELD_FILE).write_text(
        "Year,BidType,Wins,Losses,PointsFor\n2026,At-Large,9,3,1700\n"
        "2026,At-Large,8,4,1642.3\n2026,Auto,6,6,1510\n", encoding="utf-8",
    )
    game = dict(Year="2026", Week=str(week), Round="Playoff", GameID="game",
                Status="Pending", BowlName="", PlayoffRound="Round", Stage="", LeagueID="100")

    class PublishedSlate:
        def to_dict(self, orient):
            return [dict(game, Team="Auburn", RosterID="1"), dict(game, Team="Clemson", RosterID="2")]

    monkeypatch.setattr(notifications.postseason, "read_season", PublishedSlate)
    monkeypatch.setattr(notifications, "fetch_json", lambda url: [])
    notifications.main()
    output = capsys.readouterr().out
    assert "Auburn vs. Clemson" in output
    assert ("Last playoff at-large in: 8–4, 1,642.3 pts through Week 11. Think there's an error? Let us know." in output) == expected
    assert "Good luck!" not in output


def test_nit_opening_group_includes_all_managers_in_their_home_leagues():
    base = dict(Year="2026", Week="13", Round="NIT", Status="Pending", GameID="group-a",
                BowlName="Group A", PlayoffRound="", Stage="Opening Groups")
    roster_data = [("100", "1", "Auburn"), ("100", "2", "Clemson"), ("200", "3", "Utah")]
    rows = [dict(base, LeagueID=league, RosterID=roster, Team=team)
            for league, roster, team in roster_data]
    posts = list(matchup_posts(rows, "2026", "13", {"100", "200"},
                               lambda league, roster: f"manager_{roster}"))
    assert len(posts) == 2
    assert "Auburn & @manager_1 · Clemson & @manager_2 · Utah" in posts[0][2]
    assert "Auburn · Clemson · Utah & @manager_3" in posts[1][2]


def test_combines_events_and_renders_configured_playoff_round_and_seeds():
    base = dict(Year="2026", Week="13", Status="Pending", LeagueID="100", Stage="")
    rows = [
        dict(base, Round=event, GameID=event, BowlName=bowl, PlayoffRound=round_id,
             Seed=str(seed), Team=team, RosterID=str(seed), Stage=stage)
        for event, bowl, round_id, stage, teams in [
            ("NIT", "Group D", "", "Opening Groups", ["Team E", "Team F"]),
            ("Bowl", "Citrus Bowl", "", "", ["Team C", "Team D"]),
            ("Playoff", "", "1", "", ["Team A", "Team B"]),
        ]
        for seed, team in enumerate(teams, 1)
    ]
    [post] = list(notifications.matchup_posts(
        rows, "2026", "13", {"100": "SEC"}, lambda league, roster: f"user{roster}",
        playoff_rounds=["First Round"], cut_line="Last playoff at-large in: example",
    ))
    key, league_id, heading, sections, footer = post
    assert (key, league_id) == ("2026/13/100", "100")
    [caption] = notifications.render_parts(heading, sections, footer)
    assert caption == (
        "NCAA 180 Postseason · Week 13 · SEC\n\n"
        "Playoff · First Round\n#1 Team A & @user1 vs. #2 Team B & @user2\n\n"
        "Bowls\nCitrus Bowl: Team C & @user1 vs. Team D & @user2\n\n"
        "NIT · Opening Groups\nGroup D: Team E & @user1 · Team F & @user2\n\n"
        "Good luck!\nLast playoff at-large in: example\n"
        "https://ncaa180.short.gy/postseason"
    )
    [bowl_post] = list(notifications.matchup_posts(
        rows[2:4], "2026", "13", {"100": "SEC"}, lambda *_: "",
        cut_line="Last playoff at-large in: example",
    ))
    assert bowl_post[-1] == "Good luck!\nhttps://ncaa180.short.gy/postseason"


def test_splits_at_section_boundary_with_numbering_and_one_footer():
    heading = "Week 13"
    sections = ["Playoff\n" + "A" * 30, "Bowls\n" + "B" * 30, "NIT\n" + "C" * 30]
    parts = notifications.render_parts(heading, sections, "Good luck!", limit=100)
    assert parts == [
        f"{heading} · 1/2\n\n{sections[0]}\n\n{sections[1]}",
        f"{heading} · 2/2\n\n{sections[2]}\n\nGood luck!",
    ]
    assert all(len(part) <= 100 for part in parts)


def test_release_clears_hold_before_sending_on_a_tuesday(tmp_path, monkeypatch):
    code = notifications.hold_code("2026", 13)
    key, calls = _wednesday_setup(tmp_path, monkeypatch, 13, ["--release", code])
    monkeypatch.setattr(notifications, "datetime", None)
    notifications.HOLDS.write_text(json.dumps({"2026/13": {"held": True}, "2026/14": {}}))
    def save(records, message, path=None):
        calls.append(message)
        if path == notifications.HOLDS:
            assert records == {"2026/14": {}}
    monkeypatch.setattr(notifications, "save_state", save)
    notifications.main()
    assert calls == [
        "Release Sleeper postseason posts for 2026/13",
        f"Reserve Sleeper matchup post {key}", "send", f"Confirm Sleeper matchup post {key}",
    ]


@pytest.mark.parametrize("ledger_key", ["2026/13/100", "2026/13/old-game/100"])
def test_existing_league_entry_prevents_duplicate_send(tmp_path, monkeypatch, capsys, ledger_key):
    _, calls = _wednesday_setup(tmp_path, monkeypatch, 13, ["--scheduled"])
    notifications.LEDGER.write_text(json.dumps({ledger_key: {"status": "sent"}}))
    notifications.main()
    assert calls == []
    assert ("legacy matchup ledger entry" in capsys.readouterr().out) == ("old-game" in ledger_key)


def test_wrong_week_release_keeps_hold_and_sends_nothing(tmp_path, monkeypatch):
    _, calls = _wednesday_setup(tmp_path, monkeypatch, 13, [
        "--release", notifications.hold_code("2026", 14),
    ])
    notifications.HOLDS.write_text(json.dumps({"2026/13": {"held": True}}))
    with pytest.raises(SystemExit, match="release code is not for the current week"):
        notifications.main()
    assert json.loads(notifications.HOLDS.read_text()) == {"2026/13": {"held": True}}
    assert calls == []


def test_multipart_retry_preserves_confirmed_parts_and_client_keys(tmp_path, monkeypatch):
    key, _ = _wednesday_setup(tmp_path, monkeypatch, 13, ["--scheduled"])
    parts = [{"caption": f"Part {index}"} for index in range(1, 4)]
    monkeypatch.setattr(notifications, "render_parts", lambda *_: [part["caption"] for part in parts])
    attempts = []

    def save(records, message):
        notifications.LEDGER.write_text(json.dumps(records))

    def send(part_key, league, caption, token):
        attempts.append(part_key)
        if part_key.endswith("/part-2"):
            raise OSError("delivery uncertain")
        return "123"

    monkeypatch.setattr(notifications, "save_state", save)
    monkeypatch.setattr(notifications, "send_post", send)
    with pytest.raises(SystemExit, match="deliveries need review"):
        notifications.main()

    assert attempts == [f"{key}/part-{index}" for index in range(1, 4)]
    record = json.loads(notifications.LEDGER.read_text())[key]
    assert [part["status"] for part in record["parts"]] == ["sent", "pending", "sent"]

    monkeypatch.setenv("SLEEPER_SESSION_TOKEN", "test-token")
    notifications.main()
    assert len(attempts) == 3


def _card_manifest(root, year, week, entries):
    root.mkdir(parents=True)
    (root / "cards.json").write_text(json.dumps({
        "year": year, "rendered_week": week, "cards": [
            {"id": card, "png": f"{card}.png", "title": card, "weeks": weeks, "leagues": leagues}
            for card, weeks, leagues in entries
        ],
    }))
    for card, _, _ in entries:
        (root / f"{card}.png").touch()


def _app_card_manifest(root, year, week, entries):
    root.mkdir(parents=True, exist_ok=True)
    (root / "app-cards.json").write_text(json.dumps({
        "year": year, "rendered_week": week, "cards": [
            {"id": card, "png": f"app/{card}.png",
             "title": "Elite 8 & Beyond" if card == "e8" else card.removeprefix("quad-").title(),
             "weeks": [week], "leagues": leagues}
            for card, leagues in entries
        ],
    }))
    (root / "app").mkdir(exist_ok=True)
    for card, _ in entries:
        (root / "app" / f"{card}.png").touch()


def test_app_bracket_exports_are_selected_by_stage_and_preflighted(tmp_path):
    playoff = tmp_path / "playoff/2026"
    names = {"100": "SEC", "200": "ACC"}
    rows = [{"Year": "2026", "Round": "Playoff", "Week": "13"}]
    _app_card_manifest(playoff, 2026, 14, [("quad-peach", ["100"])])
    photos, issues = notifications.cards.select(2026, 14, names, rows, "Sweet 16", tmp_path)
    assert not issues
    assert [photo[0] for photo in photos["100"]] == ["quad-peach"]
    assert photos["100"][0][2] == "Peach Quad · Sweet 16 · Week 14"
    assert "200" not in photos

    _app_card_manifest(playoff, 2026, 15, [("e8", ["100", "200"])])
    photos, issues = notifications.cards.select(2026, 15, names, rows, "Elite 8", tmp_path)
    assert not issues
    assert {league: [photo[0] for photo in items] for league, items in photos.items()} == {
        "100": ["e8"], "200": ["e8"],
    }
    assert photos["100"][0][0] == "e8"  # internal routing key remains stable
    assert photos["100"][0][2] == "Elite 8 & Beyond · Week 15"
    assert "e8" not in photos["100"][0][2]

    (playoff / "app" / "e8.png").unlink()
    photos, issues = notifications.cards.select(2026, 15, names, rows, "Elite 8", tmp_path)
    assert not photos
    assert issues == ["app export: e8.png: missing"]


def test_card_selection_by_week_league_and_nit_part(tmp_path):
    playoff = tmp_path / "playoff/2026"
    published = tmp_path / "2026"
    _card_manifest(playoff, 2026, 13, [
        ("playoff-field", [13], ["100", "200"]),
        ("road-to-the-title", [13, 14, 15, 16, 17], ["100", "200"]),
        ("quad-peach", [13, 14], ["100"]),
    ])
    _card_manifest(published, 2026, 13, [
        ("nit-opening-groups-1", [13], ["100"]),
        ("nit-opening-groups-2", [13], ["200"]),
        ("bowls-opening", [13], ["100", "200"]),
        ("bowls-premier", [15], ["200"]),
    ])
    names = {"100": "SEC", "200": "ACC"}
    photos, issues = notifications.cards.select(2026, 13, names, [], "First Round", tmp_path)
    assert not issues
    assert [photo[0] for photo in photos["100"]] == [
        "playoff-field", "quad-peach", "bowls-opening", "nit-opening-groups-1",
    ]
    assert [photo[0] for photo in photos["200"]] == [
        "playoff-field", "bowls-opening", "nit-opening-groups-2",
    ]
    assert photos["100"][1][2] == "Peach Quad · First Round · Week 13"

    photos, issues = notifications.cards.select(
        2026, 13, names, [], "First Round", tmp_path, all_bowl_weeks=True,
    )
    assert not issues
    assert [photo[0] for photo in photos["200"]] == [
        "playoff-field", "bowls-opening", "bowls-premier", "nit-opening-groups-2",
    ]
    assert photos["200"][2][2] == "bowls-premier · Week 15"

    _app_card_manifest(playoff, 2026, 15, [("e8", ["100", "200"])])
    for directory in (playoff, published):
        manifest = directory / "cards.json"
        data = json.loads(manifest.read_text())
        data["rendered_week"] = 15
        manifest.write_text(json.dumps(data))
    photos, issues = notifications.cards.select(2026, 15, names, [], "Quarterfinals", tmp_path)
    assert not issues
    assert [photo[0] for photo in photos["100"]] == ["e8"]
    assert [photo[0] for photo in photos["200"]] == ["e8", "bowls-premier"]


def test_held_release_sends_text_then_photos_once(tmp_path, monkeypatch):
    key, calls = _wednesday_setup(tmp_path, monkeypatch, 13, ["--scheduled"])
    notifications.HOLDS.write_text(json.dumps({"2026/13": {"held": True}}))
    _card_manifest(Path("reports/postseason/playoff/2026"), 2026, 13, [
        ("road-to-the-title", [13], ["100"]),
        ("quad-peach", [13], ["100"]),
    ])

    def save(records, message, path=None):
        (path or notifications.LEDGER).write_text(json.dumps(records))

    def send(year, league, path, caption, *, token, client_id, before_post):
        before_post()
        reserved = json.loads(notifications.LEDGER.read_text())[f"{key}/card-{path.stem}"]
        assert reserved["status"] == "pending"
        assert reserved["client_id"] == client_id
        calls.append(path.stem)
        return path.stem

    monkeypatch.setattr(notifications, "save_state", save)
    monkeypatch.setattr(notifications.cards, "send", send)
    notifications.main()
    assert calls == []
    monkeypatch.setattr(sys, "argv", ["x", "--release", notifications.hold_code("2026", 13)])
    notifications.main()
    assert calls == ["send", "quad-peach"]
    assert all(record["status"] == "sent"
               for record in json.loads(notifications.LEDGER.read_text()).values())
    monkeypatch.setenv("SLEEPER_SESSION_TOKEN", "test-token")
    notifications.main()
    assert calls == ["send", "quad-peach"]


def test_stale_app_export_blocks_postseason_delivery(tmp_path, monkeypatch):
    _, calls = _wednesday_setup(tmp_path, monkeypatch, 14, ["--scheduled"])
    playoff = Path("reports/postseason/playoff/2026")
    _app_card_manifest(playoff, 2026, 12, [("quad-peach", ["100"])])
    manifest = json.loads((playoff / "app-cards.json").read_text())
    manifest["cards"][0]["weeks"] = [14]
    (playoff / "app-cards.json").write_text(json.dumps(manifest))
    published = Path("reports/postseason/2026")
    _card_manifest(published, 2026, 14, [("bowls-opening", [14], ["100"])])
    (published / "bowls-opening.png").unlink()
    monkeypatch.setattr(notifications.cards, "send", lambda *a, **kw: pytest.fail("sent invalid photo"))
    with pytest.raises(SystemExit) as error:
        notifications.main()
    assert "Postseason delivery blocked by app bracket export validation" in str(error.value)
    assert "stale (rendered Week 12)" in str(error.value)
    assert "bowls-opening.png: missing" in str(error.value)
    assert calls == []


def test_smoke_replay_routes_text_and_all_photos_only_to_test_league(tmp_path, monkeypatch):
    _, calls = _wednesday_setup(tmp_path, monkeypatch, 13, ["--test-source", "SEC"])
    _card_manifest(Path("reports/postseason/playoff/2026"), 2026, 13, [
        ("road-to-the-title", [13], ["100"]),
        ("quad-peach", [13], ["100"]),
    ])
    monkeypatch.setattr(notifications, "send_post",
                        lambda key, league, caption, token: calls.append((league, "text")))
    monkeypatch.setattr(notifications, "send_photo",
                        lambda year, league, path, *a, **kw: calls.append((league, path.stem)))
    notifications.main()
    assert calls == [(notifications.TEST_LEAGUE, part)
                     for part in ("text", "quad-peach")]


def test_rejected_private_lm_report_does_not_fail_delivery(monkeypatch, capsys):
    import poll_discord

    monkeypatch.setenv("DISCORD_WEBHOOK_LM_PRIVATE_DATA", "https://discord.com/api/webhooks/1/test")

    def reject(*args, **kwargs):
        raise SystemExit(1)

    monkeypatch.setattr(poll_discord, "send", reject)
    notifications.cards.report_issues("2026", 13, ["bowls-opening.png: missing"])
    assert "Private LM card report failed" in capsys.readouterr().out


def test_newly_published_nit_missing_from_an_existing_manifest_is_reported(tmp_path):
    _card_manifest(tmp_path / "2026", 2026, 13, [("bowls-opening", [13], ["100"])])
    photos, issues = notifications.cards.select(
        2026, 13, {"100": "ACC"}, [{"Year": "2026", "Week": "13", "Round": "NIT"}],
        "First Round", tmp_path,
    )
    assert [card[0] for card in photos["100"]] == ["bowls-opening"]
    assert issues == [f"{tmp_path}/2026/cards.json: no nit card for Week 13"]


def test_initial_text_includes_four_bowl_weeks_only_for_participating_leagues():
    rows = [
        dict(Year="2026", Week=str(week), Round="Bowl", Status="Pending",
             BowlName=f"Bowl {week}", GameID=f"bowl-{week}", LeagueID=league,
             RosterID=str(week), Team=f"Team {league}", Stage="")
        for week in (16, 13, 15, 14)
        for league in ("100", "200" if week == 16 else "300")
    ]
    names = {"100": "ACC", "200": "Big Sky", "300": "SEC"}
    posts = dict((post[1], post[3][0]) for post in notifications.matchup_posts(
        rows, "2026", "13", names, lambda *_: "", all_bowl_weeks=True,
    ))
    assert posts["100"] == (
        "Bowls\nWeek 13\nBowl 13: Team 100 vs. Team 300\n"
        "Week 14\nBowl 14: Team 100 vs. Team 300\n"
        "Week 15\nBowl 15: Team 100 vs. Team 300\n"
        "Week 16\nBowl 16: Team 100 vs. Team 200"
    )
    assert posts["200"] == "Bowls\nWeek 16\nBowl 16: Team 100 vs. Team 200"
    assert "Bowl 16" not in posts["300"]
    later = list(notifications.matchup_posts(rows, "2026", "14", names, lambda *_: ""))
    assert [post[1] for post in later] == ["100", "300"]
    assert later[0][3] == ["Bowls\nBowl 14: Team 100 vs. Team 300"]


def test_missing_full_field_keeps_quad_and_reports_skip(tmp_path):
    _card_manifest(tmp_path / "playoff/2026", 2026, 13, [("quad-peach", [13, 14], ["100"])])
    rows = [{"Year": "2026", "Week": "13", "Round": "Playoff"}]
    photos, issues = notifications.cards.select(2026, 13, {"100": "ACC"}, rows,
                                                 "First Round", tmp_path)
    assert [card[0] for card in photos["100"]] == ["quad-peach"]
    assert issues == [f"{tmp_path}/playoff/2026/cards.json: no playoff-field card for Week 13"]


def test_release_waits_only_between_leagues_with_new_deliveries(tmp_path, monkeypatch):
    _, calls = _wednesday_setup(
        tmp_path, monkeypatch, 13, ["--release", notifications.hold_code("2026", 13)],
    )
    league_ids = ("100", "200", "300")
    posts = [(f"2026/13/{league}", league, "Week 13", ["Matchups"], "")
             for league in league_ids]
    monkeypatch.setattr(notifications, "matchup_posts", lambda *a, **kw: iter(posts))
    notifications.LEDGER.write_text(json.dumps({
        "2026/13/200": {"status": "sent"},
        "2026/13/300": {"status": "sent"},
    }))
    photos = {league: [("quad-peach", Path("quad-peach.png"), "Peach Quad")]
              for league in ("100", "300")}
    monkeypatch.setattr(notifications.cards, "select", lambda *a, **kw: (photos, []))
    monkeypatch.setattr(notifications, "save_state", lambda *a, **kw: None)
    monkeypatch.setattr(notifications, "sleep", lambda seconds: calls.append(("wait", seconds)))
    monkeypatch.setattr(notifications, "send_post",
                        lambda key, league, *a: calls.append(("text", league)) or "text-id")

    def send_photo(year, league, path, caption, *, token, client_id, before_post):
        before_post()
        calls.append(("photo", league))
        return "photo-id"

    monkeypatch.setattr(notifications.cards, "send", send_photo)
    notifications.main()
    assert calls == [("text", "100"), ("photo", "100"), ("wait", 15), ("photo", "300")]


@pytest.mark.parametrize("manual", [False, True], ids=["scheduled", "manual"])
def test_opening_release_blocks_before_delivery_when_full_field_is_missing(
    tmp_path, monkeypatch, manual,
):
    argv = ["--release", notifications.hold_code("2026", 13)] if manual else ["--scheduled"]
    _, calls = _wednesday_setup(tmp_path, monkeypatch, 13, argv)
    playoff = Path("reports/postseason/playoff/2026")
    _card_manifest(playoff, 2026, 13, [
        ("playoff-field", [13], ["100"]),
        ("quad-peach", [13, 14], ["100"]),
    ])
    (playoff / "playoff-field.png").unlink()
    if manual:
        notifications.HOLDS.write_text('{"2026/13": {"held": true}}')
        original_hold = notifications.HOLDS.read_bytes()

    monkeypatch.setattr(notifications.cards, "send", lambda *a, **kw: calls.append("photo send"))
    with pytest.raises(SystemExit, match=r"playoff-field\.png: missing"):
        notifications.main()

    assert calls == []
    assert not notifications.LEDGER.exists()
    if manual:
        assert notifications.HOLDS.read_bytes() == original_hold
