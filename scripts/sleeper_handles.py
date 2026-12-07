"""Sleeper @handles for league rosters, shared by the postseason matchup posts and the decided-game posts.

Usernames only (never display or real names). A roster with no owner (orphaned team), an account that
does not match, or a username Sleeper would not render as a mention gives "" (no mention)."""
import json
import re
import urllib.request

API = "https://api.sleeper.app/v1"


def fetch_json(url):
    with urllib.request.urlopen(url, timeout=20) as response:
        return json.load(response)


def lookup(fetch=None):
    """Return handle_for(league_id, roster_id) -> username or "", caching rosters and accounts per run."""
    fetch = fetch or fetch_json
    rosters, accounts = {}, {}

    def handle_for(league_id, roster_id):
        league_id, roster_id = str(league_id), str(roster_id).replace(".0", "")
        if league_id not in rosters:
            rosters[league_id] = {
                str(row["roster_id"]): str(row["owner_id"])
                for row in fetch(f"{API}/league/{league_id}/rosters") or []
            }
        owner = rosters[league_id].get(roster_id, "")
        if not owner.isdigit():
            return ""
        if owner not in accounts:
            accounts[owner] = fetch(f"{API}/user/{owner}") or {}
        account = accounts[owner]
        if str(account.get("user_id")) != owner:
            return ""
        handle = account.get("username") or ""
        return handle if re.fullmatch(r"[A-Za-z0-9_]+", handle) else ""

    return handle_for
