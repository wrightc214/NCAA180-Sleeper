"""Render NCAA 180 playoff field, Quad, Road to the Title, and championship cards as PNGs.

The renderer reads only the published playoff rows in Postseason_Season.csv. It never
creates or changes a field, a seed, a pairing, or a result.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
import hashlib
import json
import os
from pathlib import Path
import re
from urllib.parse import quote
import urllib.request

import pandas as pd

import _postseason_common as ps
import league_config as lcfg
from playoff_bracket import bracket_order
from site_common import display_pair, fixed_bg_src, logo_info, palettes

ROOT = Path(__file__).resolve().parents[1]
POSTSEASON = ROOT / "data" / "Postseason_Season.csv"
STANDINGS = ROOT / "data" / "Standings_Season.csv"
TEAM_COLORS = ROOT / "data" / "Colors - Teams.csv"
PREVIEW_STATE = ROOT / "data" / "PlayoffCardPreviewHashes_Current.json"
OUT_ROOT = ROOT / "reports" / "postseason" / "playoff"
TEMPLATE_DIR = ROOT / "templates"
API = "https://api.sleeper.app/v1"
WIDTH, HEIGHT = 1080, 1350
PRIMARY_SIMILARITY = 50


def distance(a, b):
    """Euclidean RGB distance for deciding whether adjacent team bars look alike."""
    try:
        x = [int(a.strip().lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)]
        y = [int(b.strip().lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)]
        return sum((u - v) ** 2 for u, v in zip(x, y)) ** .5
    except (AttributeError, ValueError):
        return 10_000


def colors_for_rows(team_rows):
    """Apply the shared readable-pair rule, with a secondary-color collision fix per game."""
    data = {}
    for row in team_rows:
        name = str(row["Team"])
        data[name] = {str(k): str(v or "") for k, v in row.items()}
    out = {}
    for name, row in data.items():
        p, s = row.get("Primary", ""), row.get("Secondary", "")
        bg, ink = display_pair(p, s, palettes().get(name, []), name=name)
        out[name] = {"background": bg, "text": ink, "primary": p, "secondary": s}
    return out


def apply_matchup_colors(sides, team_colors):
    """Lower seed uses its Secondary when the two Primary colors are nearly identical."""
    result = [dict(side, **team_colors.get(side["team"], {})) for side in sides]
    if len(result) == 2 and distance(result[0].get("primary"), result[1].get("primary")) <= PRIMARY_SIMILARITY:
        lower = max(range(2), key=lambda i: int(result[i]["seed"]))
        side = result[lower]
        if side.get("secondary"):
            bg, ink = display_pair(side["secondary"], side.get("primary"),
                                   palettes().get(side["team"], []), name=side["team"])
            side["background"], side["text"] = bg, ink
    return result


def matchup_groups(rows):
    """Map round numbers to bracket-ordered games, each with its two source rows."""
    grouped = {}
    for row in rows:
        if row.get("Round") != "Playoff" or not str(row.get("PlayoffRound", "")).isdigit():
            continue
        round_no = int(row["PlayoffRound"])
        grouped.setdefault(round_no, {}).setdefault(row["GameID"], []).append(dict(row))
    out = {}
    for round_no, games in grouped.items():
        def game_number(gid):
            match = re.search(r"-G(\d+)$", gid)
            return int(match.group(1)) if match else 10_000
        out[round_no] = []
        for gid, sides in sorted(games.items(), key=lambda item: game_number(item[0])):
            sides.sort(key=lambda row: int(row.get("Seed") or 999))
            out[round_no].append({"id": gid, "sides": sides,
                                  "final": len(sides) == 2 and all(r.get("Status") == "Final" for r in sides),
                                  "winner": next((r for r in sides if r.get("Outcome") == "Win"), None)})
    return out


def _game_by_number(games, number):
    return next((game for game in games or []
                 if int(re.search(r"-G(\d+)$", game["id"]).group(1)) == int(number)), None)


def quarter_and_semifinal_bowls(year):
    """Use configured bowl rotation; list order is the bracket's quarter and semifinal order."""
    rounds = ps.playoff_round_bowls(year)
    quarter_round = len(lcfg.cfg()["postseason"]["playoff"]["rounds"]) - 2
    semifinal_round = quarter_round + 1
    return rounds.get(str(quarter_round), []), rounds.get(str(semifinal_round), [])


def semifinal_pairings(quarter_bowls, semifinal_bowls):
    if len(quarter_bowls) != 4 or len(semifinal_bowls) != 2:
        raise ValueError("Playoff bowl rotation must provide four Elite 8 hosts and two semifinal hosts")
    return [{"bowl": semifinal_bowls[i], "quads": [quarter_bowls[2 * i], quarter_bowls[2 * i + 1]]}
            for i in range(2)]


def _key(row):
    return str(row.get("LeagueID", "")), str(row.get("RosterID", ""))


def published_card_rows(year, postseason_rows):
    """Keep the published playoff field and CCG results needed for card records."""
    return [dict(row) for row in postseason_rows
            if str(row.get("Year")) == str(year) and row.get("Round") in {"CCG", "Playoff"}]


def record_map(year, regular_rows, postseason_rows):
    """Regular-season standings plus completed CCG results; playoff games are excluded."""
    records = {}
    for row in regular_rows:
        if str(row.get("Year", year)) != str(year):
            continue
        records[_key(row)] = {"wins": int(float(row.get("Wins") or 0)),
                              "losses": int(float(row.get("Losses") or 0)),
                              "ties": int(float(row.get("Ties") or 0))}
    for row in postseason_rows:
        if str(row.get("Year")) != str(year) or row.get("Round") != "CCG" or row.get("Status") != "Final":
            continue
        rec = records.setdefault(_key(row), {"wins": 0, "losses": 0, "ties": 0})
        if row.get("Outcome") == "Win":
            rec["wins"] += 1
        elif row.get("Outcome") == "Loss":
            rec["losses"] += 1
        elif row.get("Outcome") == "Tie":
            rec["ties"] += 1
    return records


def record_label(record):
    if not record:
        return "—"
    base = f'{record["wins"]}-{record["losses"]}'
    return f'{base}-{record["ties"]}' if record.get("ties") else base


def verified_usernames(rows, fetch_json=None):
    """Resolve Sleeper usernames through the public API, caching by user ID; never use OwnerName."""
    fetch_json = fetch_json or _fetch_json
    owners = {}
    for row in rows:
        league, roster = _key(row)
        if league and roster:
            owners.setdefault(league, set()).add(roster)
    def league_rosters(league):
        try:
            return league, fetch_json(f"{API}/league/{league}/rosters")
        except Exception:
            return league, []

    with ThreadPoolExecutor(max_workers=8) as pool:
        roster_results = dict(pool.map(league_rosters, owners))
    owner_slots = {}
    for league, roster_ids in owners.items():
        owner_by_roster = {str(r.get("roster_id")): str(r.get("owner_id") or "")
                           for r in roster_results[league] if isinstance(r, dict)}
        for roster in roster_ids:
            owner = owner_by_roster.get(roster, "")
            owner_slots[(league, roster)] = owner if owner.isdigit() else ""
    owner_ids = sorted({owner for owner in owner_slots.values() if owner})

    def account(owner):
        try:
            return owner, fetch_json(f"{API}/user/{owner}") or {}
        except Exception:
            return owner, {}

    with ThreadPoolExecutor(max_workers=8) as pool:
        accounts = dict(pool.map(account, owner_ids))
    handles = {}
    for slot, owner in owner_slots.items():
        if not owner:
            handles[slot] = ""
            continue
        account_data = accounts[owner]
        handle = str(account_data.get("username") or "")
        handles[slot] = (handle if str(account_data.get("user_id")) == owner
                         and re.fullmatch(r"[A-Za-z0-9_]+", handle) else "")
    return handles


def _fetch_json(url):
    with urllib.request.urlopen(url, timeout=20) as response:
        return json.load(response)


def asset_logo(path):
    full = ROOT / "assets" / "logos" / "Playoffs" / path
    return f"../../../../assets/logos/Playoffs/{'/'.join(quote(p) for p in path.split('/'))}" if full.is_file() else ""


def _team_image(team, background):
    info = logo_info(team, prefix="../../../../")
    return fixed_bg_src(info, background) if info else ""


def build_model(year, week, postseason_rows, regular_rows, colors_rows, handles,
                *, config=None, team_logo=None):
    """Build presentation data from published rows. Pure except for caller-supplied assets."""
    config = config or lcfg.cfg()
    playoff = [dict(r) for r in postseason_rows if str(r.get("Year")) == str(year)
               and r.get("Round") == "Playoff"]
    if not playoff:
        return None
    field = matchup_groups(playoff)
    size = int(config["postseason"]["playoff"]["field_size"])
    rounds = config["postseason"]["playoff"]["rounds"]
    expected_games = {i + 1: size // (2 ** (i + 1)) for i in range(len(rounds))}
    if len(field.get(1, [])) * 2 != size or sorted(
            int(side.get("Seed") or 0) for game in field[1] for side in game["sides"]) != list(range(1, size + 1)):
        raise ValueError("Published playoff bracket is incomplete or seeds are not exactly 1..32")
    if len(field.get(1, [])) != expected_games[1]:
        raise ValueError("Published first round is incomplete")

    color_data = colors_for_rows(colors_rows)
    records = record_map(year, regular_rows, postseason_rows)
    team_logo = team_logo or _team_image
    seed_rows = {int(side["Seed"]): side for game in field[1] for side in game["sides"]}
    order = bracket_order(size)
    # Validate the first-round game order against the fixed-seed bracket rather than sorting by team names.
    expected_pairs = [set(order[i:i + 2]) for i in range(0, size, 2)]
    actual_pairs = [set(int(s["Seed"]) for s in g["sides"]) for g in field[1]]
    if actual_pairs != expected_pairs:
        raise ValueError("Published first-round game order does not match the fixed-seed bracket")

    def prepare_side(source, *, dim=False, score=False):
        k = _key(source)
        team = str(source.get("Team") or "")
        league_name = str(source.get("LeagueName") or "").strip()
        conference = re.sub(r"^NCAA\\s+", "", league_name, flags=re.I)
        row = {"seed": int(source.get("Seed") or 0), "team": team,
               "league_id": k[0], "conference": conference,
               "handle": handles.get(k, ""), "record": record_label(records.get(k)),
               "outcome": source.get("Outcome", ""), "dim": bool(dim),
               "points": source.get("Points", "") if score else ""}
        row.update(color_data.get(team, {}))
        row["logo"] = team_logo(team, row.get("background", "#130C0E"))
        return row

    def game_view(game, inputs=None):
        sides = game["sides"]
        colors = apply_matchup_colors([prepare_side(s, dim=s.get("Outcome") == "Loss",
                                                     score=game["final"]) for s in sides], color_data)
        return {"id": game["id"], "final": game["final"], "sides": colors,
                "winner": prepare_side(game["winner"], score=game["final"]) if game["winner"] else None,
                "inputs": inputs or []}

    def advanced_inputs(source_games, target_game=None):
        """Logos entering the next round stay blank until their source game is final."""
        out = []
        target_outcomes = {_key(side): side.get("Outcome") for side in target_game["sides"]} if target_game else {}
        for source_game in source_games:
            winner = source_game["winner"] if source_game and source_game["final"] else None
            if not winner:
                out.append(None)
                continue
            side = prepare_side(winner, score=bool(target_game and target_game["final"]))
            side["dim"] = target_outcomes.get(_key(winner)) == "Loss"
            if target_game and target_game["final"]:
                side["points"] = winner.get("Points", "")
            out.append(side)
        return out

    bowl_quads, bowl_semis = quarter_and_semifinal_bowls(year)
    if len(bowl_quads) != 4:
        raise ValueError(f"No four-bowl Elite 8 rotation configured for {year}")
    quad_round = len(rounds) - 2
    semifinal_round = quad_round + 1
    title_round = semifinal_round + 1
    for n in range(1, title_round + 1):
        games_n = field.get(n, [])
        if len(games_n) > expected_games.get(n, 0):
            raise ValueError(f"Published playoff round {n} has an incomplete game set")

    # The postseason helper returns Elite 8 games in quarter order: 1, 4, 2, 3.
    quads = []
    for i, bowl in enumerate(bowl_quads):
        r1_games = [_game_by_number(field.get(1), i * 4 + j + 1) for j in range(4)]
        r2_games = [_game_by_number(field.get(2), i * 2 + j + 1) for j in range(2)]
        r3_game = _game_by_number(field.get(quad_round), i + 1)
        raw_r1 = r1_games
        raw_r2 = r2_games
        sweet = []
        for j, game in enumerate(raw_r2):
            previous = [g for g in raw_r1[j * 2:j * 2 + 2] if g]
            sweet.append(game_view(game, inputs=advanced_inputs(previous, game)) if game else
                         {"id": "", "final": False, "sides": [], "winner": None,
                          "inputs": advanced_inputs(previous)})
        final_view = (game_view(r3_game, inputs=advanced_inputs(raw_r2, r3_game))
                      if r3_game else {"id": "", "final": False, "sides": [], "winner": None,
                                       "inputs": advanced_inputs(raw_r2)})
        quads.append({"name": bowl.removesuffix(" Bowl"), "bowl": bowl,
                      "badge": asset_logo(f"Quads/{bowl.removesuffix(' Bowl')} Quad.png"),
                      "mark": asset_logo(f"Quads/Marks/{bowl.removesuffix(' Bowl')} Quad.png"),
                      "bowl_logo": asset_logo(f"{bowl}.png"),
                      "first": [game_view(g) for g in r1_games if g],
                      "sweet16": sweet, "final": final_view})

    semis = []
    semi_games = field.get(semifinal_round, [])
    for i, semi_bowl in enumerate(bowl_semis):
        game = _game_by_number(semi_games, i + 1)
        qgames = [_game_by_number(field.get(quad_round), 2 * i + j + 1) for j in range(2)]
        semis.append({"bowl": semi_bowl, "logo": asset_logo(f"{semi_bowl}.png"),
                      "quads": [bowl.removesuffix(" Bowl") for bowl in bowl_quads[2 * i:2 * i + 2]],
                      "game": game_view(game, inputs=advanced_inputs(qgames, game)) if game else
                      {"id": "", "final": False, "sides": [], "winner": None,
                       "inputs": advanced_inputs(qgames)}})
    title_games = field.get(title_round, [])
    championship = _game_by_number(title_games, 1)
    championship = (game_view(championship, inputs=advanced_inputs(semi_games, championship))
                    if championship else {"id": "", "final": False, "sides": [], "winner": None,
                                          "inputs": advanced_inputs([_game_by_number(semi_games, 1),
                                                                     _game_by_number(semi_games, 2)])})
    site = config["postseason"]["playoff"].get("championship_sites", {}).get(str(year), {})
    city = site.get("city", "")
    round_index = min(max(int(week) - int(config["postseason"]["playoff"]["first_week"]), 0), len(rounds) - 1)
    status = f"{year} · {rounds[round_index]} · Week {week}"
    return {"year": int(year), "week": int(week), "status": status, "city": city,
            "quad_logo": asset_logo("National Championship.png"),
            "quads": quads, "semis": semis, "championship": championship,
            "quad_round": quad_round, "semifinal_round": semifinal_round,
            "road_mode": "elite8" if int(week) == int(lcfg.cfg()["postseason"]["playoff"]["first_week"]) + quad_round - 1
            else "advancement" if int(week) > int(lcfg.cfg()["postseason"]["playoff"]["first_week"]) + quad_round - 1
            else "quad-winners"}


def card_manifest(model, league_rows, *, include_quads=True, snapshot_week=None):
    """Machine-readable card map, limited to cards saved in this render."""
    start = int(lcfg.cfg()["postseason"]["playoff"]["first_week"])
    all_leagues = sorted({str(r["LeagueID"]) for r in league_rows
                          if str(r.get("Year")) == str(model["year"]) and str(r.get("LeagueID", "")).isdigit()})
    week_list = [int(snapshot_week)] if snapshot_week is not None else []
    rows = [{"id": "road-to-the-title", "png": "road-to-the-title.png",
             "weeks": week_list or list(range(start, int(lcfg.cfg()["schedule"]["postseason_end_week"]) + 1)),
             "leagues": all_leagues}]
    if snapshot_week is None or int(snapshot_week) == start:
        rows.append({"id": "playoff-field", "png": "playoff-field.png",
                     "weeks": [start] if snapshot_week is None else week_list,
                     "leagues": all_leagues})
    has_finalists = sum(bool(side) for side in (model.get("championship", {}).get("inputs") or [])) == 2
    if has_finalists:
        rows.append({"id": "title-game", "png": "title-game.png",
                     "weeks": week_list or list(range(start + int(model["semifinal_round"]) - 1, int(lcfg.cfg()["schedule"]["postseason_end_week"]) + 1)),
                     "leagues": all_leagues})
    for quad in model["quads"] if include_quads else []:
        league_ids = sorted({str(side["league_id"]) for game in quad["first"] for side in game["sides"]
                             if str(side.get("league_id", "")).isdigit()})
        quad_weeks = [int(snapshot_week)] if snapshot_week is not None else [start, start + 1]
        rows.append({"id": f"quad-{quad['name'].lower().replace(' ', '-')}",
                     "png": f"quad-{quad['name'].lower().replace(' ', '-')}.png",
                     "weeks": quad_weeks, "leagues": league_ids})
    return {"year": model["year"], "rendered_week": model["week"], "cards": rows}

def _template(name, data):
    raw = (TEMPLATE_DIR / name).read_text(encoding="utf-8")
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    if "__PLAYOFF_CARD_DATA__" not in raw:
        raise ValueError(f"Template {name} is missing its data placeholder")
    return raw.replace("__PLAYOFF_CARD_DATA__", payload)


def render(model, out_dir=None, *, include_quads=True):
    """Render PNG outputs with Playwright; temporary HTML is removed even on failure."""
    from playwright.sync_api import sync_playwright

    out_dir = Path(out_dir or OUT_ROOT / str(model["year"]))
    out_dir.mkdir(parents=True, exist_ok=True)
    jobs = []
    first_week = int(lcfg.cfg()["postseason"]["playoff"]["first_week"])
    if int(model["week"]) == first_week:
        jobs.append(("playoff-field", "playoff_field_card.html", model))
    if include_quads:
        for quad in model["quads"]:
            q_model = dict(model, active_quad=quad)
            jobs.append((f"quad-{quad['name'].lower().replace(' ', '-')}", "playoff_quad_card.html", q_model))
    jobs.append(("road-to-the-title", "playoff_road_card.html", model))
    finalists = [side for side in (model.get("championship", {}).get("inputs") or []) if side]
    if len(finalists) == 2:
        jobs.append(("title-game", "playoff_title_card.html", model))
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": WIDTH, "height": HEIGHT}, device_scale_factor=1,
                                color_scheme="dark")
        html_dir = OUT_ROOT / str(model["year"])
        html_dir.mkdir(parents=True, exist_ok=True)
        try:
            for slug, template_name, data in jobs:
                # Keep temporary pages under the annual output root so shared assets resolve.
                html_path = html_dir / f".{slug}.render.html"
                png_path = out_dir / f"{slug}.png"
                html_path.write_text(_template(template_name, data), encoding="utf-8")
                try:
                    page.goto(html_path.resolve().as_uri(), wait_until="load")
                    page.wait_for_function(
                        "document.querySelector('.poster svg.wires') !== null", timeout=5000,
                    )
                    page.evaluate("document.fonts.ready")
                    page.evaluate("Promise.all(Array.from(document.images).map(i=>i.decode().catch(()=>{})))")
                    page.locator(".poster").screenshot(path=str(png_path), animations="disabled")
                finally:
                    html_path.unlink(missing_ok=True)
                print(f"{png_path}: {png_path.stat().st_size:,} bytes")
        finally:
            browser.close()
    league_rows = (pd.read_csv(ROOT / "data" / "LeagueIDs_AllYears.csv", dtype=str, keep_default_na=False)
                   .to_dict("records"))
    manifest = card_manifest(model, league_rows, include_quads=include_quads,
                             snapshot_week=model["week"])
    manifest_path = out_dir / "cards.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{manifest_path}: delivery map for {len(manifest['cards'])} cards")
    return [out_dir / f"{slug}.png" for slug, _, _ in jobs]

def build(year, week, *, postseason_path=POSTSEASON, standings_path=STANDINGS,
          colors_path=TEAM_COLORS, fetch_json=None, do_render=True, out_dir=None,
          include_quads=True):
    if not Path(postseason_path).is_file():
        print(f"Playoff cards {year}: no postseason results file")
        return []
    post_df = pd.read_csv(postseason_path, dtype=str, keep_default_na=False)
    post_rows = post_df.to_dict("records")
    published = [r for r in post_rows if str(r.get("Year")) == str(year)
                 and r.get("Round") == "Playoff"]
    if not published:
        print(f"Playoff cards {year}: no published bracket; no cards rendered")
        return []
    reg_rows = (pd.read_csv(standings_path, dtype=str, keep_default_na=False).to_dict("records")
                if Path(standings_path).is_file() else [])
    color_rows = pd.read_csv(colors_path, dtype=str, keep_default_na=False, encoding="utf-8-sig").to_dict("records")
    handles = verified_usernames(published, fetch_json=fetch_json)
    model = build_model(year, week, published_card_rows(year, post_rows), reg_rows, color_rows, handles)
    return render(model, out_dir=out_dir, include_quads=include_quads) if do_render else model


def archive_target(year, week, first_week, last_week, *, initial_exists, championship_final):
    """Persist the opening announcement set and the completed title cards."""
    initial_dir = OUT_ROOT / str(year) / "initial"
    final_dir = OUT_ROOT / str(year) / "final"
    if int(week) == int(first_week) and not initial_exists:
        return initial_dir, True
    if int(week) >= int(last_week) and championship_final:
        return final_dir, False
    return ROOT / "work" / "playoff-card-renders" / str(year) / f"week-{int(week)}", True


def post_changed_preview(paths, model):
    """Post only changed PNGs to the private LM webhook; never publish to a league channel."""
    state = {}
    if PREVIEW_STATE.is_file():
        try:
            state = json.loads(PREVIEW_STATE.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            state = {}
    season_state = state.get(str(model["year"]), {})
    paths = [Path(path) for path in paths]
    changed = []
    current_hashes = {}
    for path in paths:
        card_id = path.stem
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        current_hashes[card_id] = digest
        if season_state.get(card_id) != digest:
            changed.append(str(path))
    if not changed:
        print("Playoff cards: no image changes; private preview skipped")
        return False
    hook = os.environ.get("DISCORD_WEBHOOK_LM_PRIVATE_DATA", "").strip()
    if not re.fullmatch(r"https://(?:discord\.com|discordapp\.com)/api/webhooks/\d+/[\w-]+", hook):
        print("Playoff cards: private LM webhook unavailable; preview skipped")
        return False
    import requests
    contact = str(lcfg.cfg().get("contact", {}).get("discord_user_id", "")).strip()
    mention = f"<@{contact}> " if contact.isdigit() else ""
    payload = {"content": f'{mention}**Playoff card preview · {model["year"]} · Week {model["week"]}**',
               "allowed_mentions": {"parse": [], "users": [contact] if contact.isdigit() else []}}
    files = {f"files[{i}]": (Path(p).name, open(p, "rb"), "image/png") for i, p in enumerate(changed)}
    try:
        response = requests.post(hook + "?wait=true", data={"payload_json": json.dumps(payload)},
                                 files=files, timeout=60)
    finally:
        for _, (_, fh, _) in files.items():
            fh.close()
    if response.status_code >= 300 or not response.json().get("id"):
        raise RuntimeError(f"Private playoff preview returned HTTP {response.status_code}")
    state[str(model["year"])] = {**season_state, **current_hashes}
    PREVIEW_STATE.parent.mkdir(parents=True, exist_ok=True)
    PREVIEW_STATE.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Playoff cards: sent {len(changed)} changed image(s) to private LM")
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--year", type=int)
    parser.add_argument("--week", type=int)
    parser.add_argument("--preview", action="store_true", help="send changed cards to the private LM channel")
    args = parser.parse_args()
    if args.week is None:
        import week_gate
        year, week, _ = week_gate.state()
        year = args.year or int(year)
    else:
        year, week = args.year or ps.current_season(), args.week
    cfg = lcfg.cfg()
    start = int(cfg["schedule"]["postseason_start_week"])
    end = int(cfg["schedule"]["postseason_end_week"])
    if not start <= week <= end:
        print(f"Playoff cards: week {week} is outside {start}–{end}; no cards rendered")
        return
    championship_is_final = False
    if POSTSEASON.is_file():
        rows = pd.read_csv(POSTSEASON, dtype=str, keep_default_na=False).to_dict("records")
        field = matchup_groups([r for r in rows if str(r.get("Year")) == str(year)
                                and r.get("Round") == "Playoff"])
        championship_is_final = bool(field.get(len(cfg["postseason"]["playoff"]["rounds"]), [{}])[0].get("final"))

    first_week = int(cfg["postseason"]["playoff"]["first_week"])
    final_week = int(cfg["schedule"]["postseason_end_week"])
    out_dir, include_quads = archive_target(
        year, week, first_week, final_week,
        initial_exists=(OUT_ROOT / str(year) / "initial" / "cards.json").is_file(),
        championship_final=championship_is_final,
    )
    paths = build(year, week, out_dir=out_dir, include_quads=include_quads)
    if args.preview and paths:
        post_changed_preview(paths, {"year": year, "week": week})


if __name__ == "__main__":
    main()
