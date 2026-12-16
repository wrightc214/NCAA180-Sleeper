"""Conference Cup points and prestige snapshots from the published season records."""
import csv
import json
from collections import defaultdict
from dataclasses import dataclass
from fractions import Fraction
from itertools import combinations
from math import fsum, isfinite
from pathlib import Path

import league_config as lcfg
import week_gate
from postseason_export import league_ids, split

CONFIG = Path("config/conference_cup.json")
DATA = Path("data")
EVENTS = {"Playoff", "Bowl", "NIT"}
POINT_LABELS = {
    "regular_win": "Interleague wins",
    "postseason_win": "Postseason wins",
    "playoff_advance": "Playoff advancement",
    "national_title": "National title",
    "bowl_victory": "Bowl victories",
    "nit_advance": "NIT advancement",
    "nit_group_win": "NIT group wins",
    "nit_wildcard": "NIT wildcards",
    "nit_title": "NIT title",
}


def read_rows(path):
    if path.is_file():
        with path.open(encoding="utf-8-sig", newline="") as source:
            yield from csv.DictReader(source)


def settings():
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    numeric = [cfg["annual_divisor"], cfg["prestige"]["half_life"]]
    if any(not isfinite(value) or value <= 0 for value in numeric):
        raise ValueError("Conference Cup divisor and prestige half-life must be positive")
    (low, low_score), (high, high_score) = cfg["prestige"]["anchors"]
    if not 0 <= low < high <= 1 or not low_score < high_score:
        raise ValueError("Conference prestige anchors must increase in percentile and score")
    return cfg


def index_membership():
    display = lcfg.league_display()
    out = defaultdict(dict)
    for (year, name), league_id in league_ids().items():
        out[year][league_id] = display.get(name, name)
    return out


def team_key(row):
    return row["LeagueID"], row["RosterID"]


def is_group(event, stage, count):
    # The NIT group-stage award follows the round, not the number of teams:
    # 2021 had two-team opening pods and 2020 had four-team bracket semifinals.
    if event == "NIT":
        return "Group" in stage or "Pod" in stage
    return count > 2


@dataclass(frozen=True)
class Game:
    event: str
    week: int
    stage: str
    teams: tuple
    winner: tuple | None
    group: bool = False
    final: bool = True
    other_qualifiers: tuple = ()

    @property
    def title(self):
        return ((self.event == "Playoff" and self.stage == "National Championship")
                or (self.event == "NIT" and self.stage == "Final"))

    @property
    def identity(self):
        # Team slots and week also catch duplicate fixtures carrying different source IDs.
        return self.event, self.week, self.teams


def archive_games(year):
    path = DATA / "postseason" / f"{year}.json"
    if not path.is_file():
        return []
    games = []
    for row in json.loads(path.read_text(encoding="utf-8"))["games"]:
        if row["event"] not in EVENTS:
            continue
        teams = tuple(sorted((side["league_id"], side["roster_id"]) for side in row["sides"]))
        stage = row["round_raw"]
        group = is_group(row["event"], stage, len(teams))
        qualifiers = set(split(row["winner"]))
        advancing = [side for side in row["sides"] if side["team"] in qualifiers]
        advancing.sort(key=lambda side: -(side["official"] if side["official"] is not None
                                          else side["points"] or 0))
        # The 2020 opening NIT groups list two qualifiers in the Winner field.
        # Credit the higher official score as the group winner and both as ordinary qualifiers.
        qualified = tuple((side["league_id"], side["roster_id"]) for side in advancing)
        winner = qualified[0] if qualified and len(qualified) == len(qualifiers) else None
        games.append(Game(row["event"], row["week"], stage, teams, winner, group, bool(winner),
                          qualified[1:]))
    return games


def current_games(year, finished, scores):
    by_game = defaultdict(dict)
    for row in read_rows(DATA / "Postseason_Season.csv"):
        if int(row["Year"]) == year and row["Round"] in EVENTS:
            key = team_key(row)
            sides = by_game[row["GameID"]]
            if key in sides and sides[key] != row:
                raise ValueError(f"Conflicting postseason entries for {row['GameID']}, {key}")
            sides[key] = row
    group_stages = {lcfg.cfg()["postseason"]["nit"][key]["name"]
                    for key in ("group_stage_1", "group_stage_2")}
    for sides in by_game.values():
        row = next(iter(sides.values()))
        event, week, stage = row["Round"], int(row["Week"] or 0), row["Stage"]
        teams = tuple(sorted(sides))
        group = is_group(event, stage, len(teams)) or (event == "NIT" and stage in group_stages)
        final = len(teams) >= 2 and all(side["Status"] == "Final" for side in sides.values())
        winners = [key for key, side in sides.items() if side["Outcome"] == "Win"]
        winner = winners[0] if final and len(winners) == 1 else None
        if not final and 0 < week <= finished and len(teams) >= 2:
            # A completed week can precede the manual postseason refresh. Credit a clear
            # leader provisionally from the standard feed. Published results settle ties.
            points = scores.get((year, week), {})
            if all(team in points for team in teams):
                best = max(points[team] for team in teams)
                leaders = [team for team in teams if points[team] == best]
                if len(leaders) == 1:
                    winner = leaders[0]
        yield Game(event, week, stage, teams, winner, group, final)


def unique_games(games, membership):
    """Drop malformed fixtures and duplicates (same event, week and team slots)."""
    unique = {}
    issues = 0
    for game in games:
        if len(set(game.teams)) != len(game.teams) or any(
                league not in membership or not roster for league, roster in game.teams):
            issues += 1
            continue
        previous = unique.get(game.identity)
        if previous and previous != game:
            raise ValueError(f"Conflicting results for fixture {game.identity}")
        unique[game.identity] = game
    return unique, issues


def interconference(game):
    """A two-team game between conferences. Group pods (NIT groups, the 2020 playoff groups) and
    the 2020 four-team NIT semifinals have no single opponent, so they have no head-to-head record.
    (The Cup still credits a postseason win in those four-team semifinals; see scoring_events.)"""
    return not game.group and len(game.teams) == 2 and game.teams[0][0] != game.teams[1][0]


def season_games(year, active):
    """The Cup's postseason games for a season: the published archive, or the current feed."""
    archived = archive_games(year)
    if active or not archived:
        current = list(current_games(year, 0, {}))
        if current:
            return current
    return archived


def game_scores(year, active):
    """Standard-scoring points per side of each Cup game: {(event, week, team): points}."""
    out = {}
    path = DATA / "postseason" / f"{year}.json"
    if active or not path.is_file():
        for row in read_rows(DATA / "Postseason_Season.csv"):
            if int(row["Year"]) == year and row["Round"] in EVENTS and row["Points"] not in ("", None):
                out[row["Round"], int(row["Week"] or 0), team_key(row)] = float(row["Points"])
        if out or not path.is_file():
            return out
    for row in json.loads(path.read_text(encoding="utf-8"))["games"]:
        if row["event"] in EVENTS:
            for side in row["sides"]:
                if side["points"] is not None:
                    out[row["event"], row["week"], (side["league_id"], side["roster_id"])] = float(side["points"])
    return out


def scoring_events(games, membership, points, wildcard_fields=None):
    unique, issues = unique_games(games, membership)
    next_entries = {}
    for event in EVENTS:
        stage_members = defaultdict(set)
        for game in unique.values():
            if game.event == event:
                stage_members[game.week].update(game.teams)
        weeks = sorted(stage_members)
        next_entries.update({(event, week): stage_members[following]
                             for week, following in zip(weeks, weeks[1:])})

    for key, field in (wildcard_fields or {}).items():
        next_entries.setdefault(key, field)

    totals = {name: defaultdict(int) for name in sorted(membership.values())}

    def credit(team, metric):
        totals[membership[team[0]]][metric] += points[metric]

    for game in unique.values():
        win = game.winner
        if not win:
            continue
        interleague = any(team[0] != win[0] for team in game.teams)
        if not game.group and interleague:
            credit(win, "postseason_win")
        if game.event == "Bowl":
            credit(win, "bowl_victory")
        elif game.event == "Playoff":
            if game.title:
                credit(win, "national_title")
            elif not game.stage.startswith("Third Place"):
                credit(win, "playoff_advance")
        elif game.title:
            credit(win, "nit_title")
        else:
            credit(win, "nit_advance")
            if game.group:
                credit(win, "nit_group_win")
                for team in game.other_qualifiers:
                    credit(team, "nit_advance")
                advanced = next_entries.get((game.event, game.week), set())
                for team in (set(game.teams) & advanced) - {win, *game.other_qualifiers}:
                    credit(team, "nit_wildcard")
    return totals, unique.values(), issues


def provisional_wildcards(year, games, scores):
    """A complete group slate can identify wildcards until its next draw publishes."""
    nit = lcfg.cfg()["postseason"]["nit"]
    if year < nit.get("realigned_from", float("inf")):
        return {}
    rules = nit["realigned"]
    fields = {}
    for stage_no in (1, 2):
        stage = nit[f"group_stage_{stage_no}"]
        groups = [game for game in games if game.event == "NIT" and game.stage == stage["name"]]
        if not groups or not all(game.winner for game in groups):
            continue
        teams = {team for group in groups for team in group.teams}
        winners = {group.winner for group in groups}
        field = (rules["round2_field_small"] if len(teams) < rules["small_field_below"]
                 else rules["round2_field"]) if stage_no == 1 else 2 ** len(nit["bracket"]["rounds"])
        remaining = field - len(winners)
        week = stage["week"]
        week_scores = scores.get((year, week), {})
        if remaining <= 0 or not teams <= week_scores.keys():
            continue
        pool = sorted(teams - winners, key=lambda team: (-week_scores[team], team))
        if len(pool) > remaining and week_scores[pool[remaining - 1]] == week_scores[pool[remaining]]:
            continue  # Wait for the published draw to resolve the cutoff tiebreak.
        fields["NIT", week] = set(pool[:remaining])
    return fields


def regular_winners(year, regular_week, trailing_week, membership, rows):
    games = defaultdict(set)
    for row in rows:
        if int(row["Year"]) != year or not 1 <= int(row["Week"]) <= min(regular_week, trailing_week):
            continue
        league, roster = team_key(row)
        opponent = row.get("OpponentLeagueID")
        opposing_roster = row["OpponentRosterID"]
        if opponent not in membership or league not in membership or opponent == league:
            continue
        if not roster or not opposing_roster or row["Outcome"] not in ("Win", "Loss", "Tie"):
            continue
        teams = tuple(sorted(((league, roster), (opponent, opposing_roster))))
        games[int(row["Week"]), teams].add(row["Outcome"] if (league, roster) == teams[0]
                                          else {"Win": "Loss", "Loss": "Win", "Tie": "Tie"}[row["Outcome"]])
    for (_, teams), outcomes in sorted(games.items()):
        if len(outcomes) != 1:
            raise ValueError(f"Conflicting regular-season results for {year}: {teams}")
        result = next(iter(outcomes))
        if result != "Tie":
            winner = teams[0] if result == "Win" else teams[1]
            yield membership[winner[0]]


def score_index():
    scores = defaultdict(dict)
    for suffix in ("Historic", "Season"):
        for row in read_rows(DATA / f"ScoresStandard_{suffix}.csv"):
            value = row["PointsStandard"]
            if not value or not isfinite(float(value)):
                continue
            week = scores[int(row["Year"]), int(row["Week"])]
            key = team_key(row)
            score = float(value)
            if key in week and week[key] != score:
                raise ValueError(f"Conflicting standard scores for {row['Year']} week {row['Week']}: {key}")
            week[key] = score
    return scores


def roster_index(current, membership):
    rosters = defaultdict(set)
    for source in ("Standings_Historic", "Standings_Season"):
        for row in read_rows(DATA / f"{source}.csv"):
            year = int(row["Year"])
            team = team_key(row)
            if team[0] in membership.get(year, {}):
                rosters[year].add(team)
    current_leagues = {name: league for (year, name), league in league_ids().items() if year == current}
    teams = {(current_leagues[row["League"].strip()], row["Roster ID"])
             for row in read_rows(DATA / "Teams.csv") if row["League"].strip() in current_leagues}
    if teams:
        rosters[current] = teams
    return rosters


def all_play(weeks, membership, expected):
    """Accumulate half-wins as integers. Only compare full weeks of the same slate."""
    half_wins = defaultdict(int)
    comparisons = defaultdict(int)
    complete = 0
    if not expected or {league for league, _ in expected} != set(membership):
        return {}, complete
    for scores in weeks:
        if not expected <= scores.keys():
            continue
        complete += 1
        for (a, ap), (b, bp) in combinations(sorted((team, scores[team]) for team in expected), 2):
            if a[0] == b[0]:
                continue
            left, right = membership[a[0]], membership[b[0]]
            comparisons[left] += 1
            comparisons[right] += 1
            credit = 1 + (ap > bp) - (ap < bp)
            half_wins[left] += credit
            half_wins[right] += 2 - credit
    return {name: Fraction(half_wins[name], count * 2) for name, count in comparisons.items()}, complete


def ranked(rows):
    rows.sort(key=lambda row: (-row["coefficient"], row["conference"]))
    for i, row in enumerate(rows):
        row["rank"] = rows[i - 1]["rank"] if i and row["coefficient"] == rows[i - 1]["coefficient"] else i + 1
    return rows


def percentile(ordered, p):
    position = (len(ordered) - 1) * p
    index = int(position)
    return ordered[index] + (ordered[min(index + 1, len(ordered) - 1)] - ordered[index]) * (position - index)


def grade(score, thresholds):
    return next((letter for letter, minimum in thresholds if score >= minimum), "F")


def season_weight(reference, season, half_life):
    return 0.5 ** ((reference - season) / half_life)


def prestige(annual, config):
    (low, low_score), (high, high_score) = config["anchors"]
    thresholds = sorted(config["grades"].items(), key=lambda item: -item[1])
    snapshots = {}
    history = defaultdict(list)
    previous = {}
    for year, season in sorted(annual.items()):
        if season["provisional"]:
            continue
        rows = []
        for row in season["rows"]:
            conference = row["conference"]
            history[conference].append((year, row["coefficient"]))
            values = [(value, season_weight(year, y, config["half_life"])) for y, value in history[conference]]
            coefficient = fsum(value * weight for value, weight in values) / fsum(weight for _, weight in values)
            rows.append({"conference": conference, "coefficient": coefficient})
        if not rows:
            continue
        ranked(rows)
        coefficients = sorted(row["coefficient"] for row in rows)
        p_low, p_high = percentile(coefficients, low), percentile(coefficients, high)
        for row in rows:
            score = ((low_score + high_score) / 2 if p_low == p_high else
                     low_score + (high_score - low_score) * (row["coefficient"] - p_low) / (p_high - p_low))
            row["grade"] = grade(score, thresholds)
            prior = previous.get(row["conference"])
            row["previous_grade"] = prior["grade"] if prior else None
            row["change"] = row["coefficient"] - prior["coefficient"] if prior else None
            row["rank_change"] = prior["rank"] - row["rank"] if prior else None
        snapshots[year] = rows
        previous = {row["conference"]: row for row in rows}
    return snapshots


def calculate(cfg, finished_week=None):
    membership_by_year = index_membership()
    current = max(membership_by_year)
    processed_season, processed_week = week_gate.last()
    finished = max(finished_week or 0, processed_week - 1 if processed_season == str(current) else 0)
    scores = score_index()
    rosters = roster_index(current, membership_by_year)
    matches = [row for suffix in ("Historic", "Season") for row in read_rows(DATA / f"Matchups_{suffix}.csv")]
    regular_week = lcfg.last_regular_week()
    end_week = lcfg.cfg()["schedule"]["postseason_end_week"]
    annual = {}
    point_values = {key: Fraction(str(cfg["points"][key])) for key in POINT_LABELS}
    divisor = Fraction(str(cfg["annual_divisor"]))
    ap = cfg["all_play"]
    ap_scale = Fraction(str(ap["scale"])) * Fraction(str(ap["multiplier"]))
    baseline = Fraction(str(ap["baseline"]))
    for year, membership in sorted(membership_by_year.items()):
        if year < cfg["first_season"]:
            continue
        active = year == current
        archived = archive_games(year)
        games = list(current_games(year, finished if active else 0, scores)) if active or not archived else []
        games = games or archived
        wildcards = provisional_wildcards(year, games, scores) if active else None
        totals, events, unresolved = scoring_events(games, membership, point_values, wildcards)
        postseason_only = year <= cfg["postseason_only_through"]
        use_all_play = not postseason_only and year >= ap["first_season"]
        if use_all_play:
            through_week = min(regular_week, finished) if active else regular_week
            percentages, ap_weeks = all_play([scores.get((year, week), {}) for week in range(1, through_week + 1)],
                                             membership, rosters.get(year, set()))
        else:
            percentages, ap_weeks = {}, 0
        if not postseason_only:
            for conference in regular_winners(year, regular_week, finished if active else regular_week, membership, matches):
                totals[conference]["regular_win"] += point_values["regular_win"]
        titles = {game.event for game in events if game.final and game.winner and game.title}
        provisional = (bool(unresolved) or titles != {"Playoff", "NIT"} or
                       any(not game.final for game in events) or
                       (use_all_play and ap_weeks < regular_week) or
                       (active and finished < end_week))
        rows = []
        for name, points in totals.items():
            win_pct = percentages.get(name)
            ap_points = ap_scale * (win_pct - baseline) if win_pct is not None else 0
            total = sum(points.values()) + ap_points
            rows.append({"conference": name, "total": float(total), "coefficient": float(total / divisor),
                         "all_play": float(win_pct) if win_pct is not None else None, "ap_points": float(ap_points),
                         "points": {key: float(points[key]) for key in POINT_LABELS}})
        annual[year] = {"rows": ranked(rows), "provisional": provisional, "ap_weeks": ap_weeks,
                        "unresolved": unresolved}
    return {"annual": annual, "prestige": prestige(annual, cfg["prestige"])}
