"""Shared league settings (config/league.json) for every Python script.

The browser pages read the same file, so a setting changed here changes both.
History-only rules (one-off fixes for past seasons) stay in the scripts that apply them.
"""
import collections
import csv
import datetime as dt
import functools
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TRANSACTIONS_CONFIG = ROOT / "config" / "transactions.json"


@functools.lru_cache(maxsize=None)
def cfg():
    return json.loads((ROOT / "config" / "league.json").read_text(encoding="utf-8"))


@functools.lru_cache(maxsize=None)
def _transactions_cfg(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def transaction_settings(name, defaults, overrides=None):
    """Resolve a section of config/transactions.json with nested per-key defaults."""
    def merge(base, values):
        values = values if isinstance(values, dict) else {}
        return {key: merge(default, values.get(key)) if isinstance(default, dict)
                else values.get(key, default) for key, default in base.items()}
    return merge(merge(defaults, _transactions_cfg(TRANSACTIONS_CONFIG).get(name)), overrides)


def selection_watch():
    """Return Selection Watch presentation and preview settings."""
    path = ROOT / "config" / "selection_watch.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    return data if isinstance(data, dict) else {}


def brand():
    return cfg()["brand"]


def term(plural=False, cap=False):
    """What one Sleeper league is called on pages/posts (config unit_term; NCAA 180: "conference").
    CW, 2026-11-07: use this on rebuilt pages instead of hard-coding "league"."""
    t = cfg().get("unit_term", {})
    w = t.get("plural" if plural else "singular", "leagues" if plural else "league")
    return w[:1].upper() + w[1:] if cap else w


def sleeper():
    """Sleeper API base, e.g. https://api.sleeper.app/v1."""
    return cfg()["api"]["sleeper"]


def sleeper_root():
    """Sleeper host without the version (projections live at /projections, not /v1)."""
    return sleeper().rsplit("/v1", 1)[0]


def espn():
    return cfg()["api"]["espn"]


def season(today=None):
    """Season label for today's date: Jan-Feb (before rollover_month) belong to last season."""
    today = today or dt.date.today()
    return today.year - 1 if today.month < cfg()["season"]["rollover_month"] else today.year


def lookup_user_id():
    return cfg()["sleeper"]["lookup_user_id"]


def observer_ids():
    return set(cfg()["sleeper"]["observer_ids"])


def eligibility():
    """{slot: set(positions)} for lineup slots."""
    return {k: set(v) for k, v in cfg()["eligibility"].items()}


def scheduled_run():
    """True for the weekly scheduled run, or a dispatch with as_scheduled (CW, 2026-12-01).

    GitHub drops many scheduled runs, so a dispatched run can stand in for one. Every
    "is this the scheduled run?" decision goes through here, never GITHUB_EVENT_NAME directly.
    """
    return (os.environ.get("GITHUB_EVENT_NAME") == "schedule"
            or os.environ.get("AS_SCHEDULED", "").strip().lower() == "true")


def last_regular_week():
    return int(cfg()["schedule"]["last_regular_week"])


def week_label(week, short=False):
    """Display label for a week (CW, 2026-11-17), same rule as ScoreboardCore.weekLabel in the browser:
    postseason.display.week_labels [long, short] per phase; {n} = NFL week, {p} = postseason week."""
    w, sch = int(week), cfg()["schedule"]
    ccg = int(sch["ccg_week"])
    start = int(sch.get("postseason_start_week", ccg + 1))
    phase = "ccg" if w == ccg else "post" if w >= start else "regular"
    pair = cfg()["postseason"]["display"]["week_labels"][phase]
    return pair[1 if short else 0].replace("{n}", str(w)).replace("{p}", str(w - start + 1))


@functools.lru_cache(maxsize=None)
def league_display():
    """{full Sleeper league name: display short name}, e.g. 'NCAA SEC' -> 'SEC'."""
    c = cfg()["league_names"]
    over = c.get("display_overrides", {})
    with open(ROOT / c["file"], encoding="utf-8-sig", newline="") as f:
        return {r["Full Name"].strip(): over.get(r["Short Name"].strip(), r["Short Name"].strip()) for r in csv.DictReader(f)}


def normalized(settings):
    return {k: round(float(v), 6) for k, v in settings.items() if isinstance(v, (int, float)) and v}


def standard_settings(scoring, overrides=None):
    """Standard ruleset: the season's majority league ruleset (as a whole) plus config overrides.

    scoring = {league_id: Sleeper scoring_settings}; overrides default to config scoring.overrides."""
    choices = collections.Counter(json.dumps(normalized(s), sort_keys=True) for s in scoring.values())
    key, count = choices.most_common(1)[0]
    if count <= len(scoring) / 2:
        raise ValueError("No majority scoring ruleset; review standard settings before building")
    return {**json.loads(key), **(cfg()["scoring"]["overrides"] if overrides is None else overrides)}


def accessibility():
    """Validated config/accessibility.json settings (separate approved subsystem)."""
    from accessibility_config import accessibility_config
    return accessibility_config()
