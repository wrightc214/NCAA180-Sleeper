"""sleeper_custom_post.py -- one-off image announcements to league chats (CW, 2026-12-25).

A spec (data/announcements/<name>.json) names one committed PNG and one caption per league:
  {"key": "2026-guillotine-final", "image": "data/announcements/x.png",
   "posts": [{"league_id": "...", "caption": "text with {mentions}", "mentions": [["Team", "RosterID"], ...]}]}
"{mentions}" becomes "Team & @handle · Team & @handle" for that league's rosters (no handle -> team only).

  python scripts/sleeper_custom_post.py SPEC --dry-run   print every caption
  python scripts/sleeper_custom_post.py SPEC --test      first post to the test league only (no ledger)
  python scripts/sleeper_custom_post.py SPEC             send; ledger data/SleeperCustomPosts.json
Each league is sent once per key: a sent or pending row is never resent (a pending one means check the chat).
"""
import argparse
import json
import os
import subprocess
import time
import uuid
from pathlib import Path

import sleeper_handles
from sleeper_post import send as send_photo

LEDGER = Path("data/SleeperCustomPosts.json")
TEST_LEAGUE = "1432137859359313920"
DELAY_SECONDS = 15


def captions(spec, handle_for):
    out = []
    for post in spec["posts"]:
        named = []
        for team, roster in post.get("mentions", []):
            handle = handle_for(post["league_id"], str(roster))
            named.append(f"{team} & @{handle}" if handle else team)
        out.append((post["league_id"], post["caption"].replace("{mentions}", " · ".join(named))))
    return out


def save(records, message):
    LEDGER.write_text(json.dumps(records, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    subprocess.run(["git", "add", str(LEDGER)], check=True)
    subprocess.run(["git", "-c", "user.name=github-actions[bot]",
                    "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com",
                    "commit", "--only", "-m", message, "--", str(LEDGER)], check=True)
    subprocess.run(["git", "push", "origin", "HEAD:refs/heads/main"], check=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("spec")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--test", action="store_true")
    a = ap.parse_args()
    spec = json.loads(Path(a.spec).read_text(encoding="utf-8"))
    image = Path(spec["image"])
    if not image.is_file():
        raise SystemExit(f"Image not found: {image}")
    plan = captions(spec, sleeper_handles.lookup())
    if a.dry_run:
        for league_id, caption in plan:
            print(f"--- {league_id}\n{caption}\n")
        return
    token = os.environ.pop("SLEEPER_SESSION_TOKEN", "")
    if not token:
        raise SystemExit("The SLEEPER_SESSION_TOKEN Actions secret is missing.")
    year = spec["key"].split("-")[0]
    if a.test:
        league_id, caption = plan[0]
        mid = send_photo(year, TEST_LEAGUE, image, caption, token=token,
                         client_id=str(uuid.uuid4()))
        print(f"Test post {mid} (as {league_id}):\n{caption}")
        return
    records = json.loads(LEDGER.read_text(encoding="utf-8")) if LEDGER.exists() else {}
    problems = 0
    for i, (league_id, caption) in enumerate(plan):
        key = f"{spec['key']}/{league_id}"
        if records.get(key, {}).get("status") in ("sent", "pending"):
            print(f"{key}: already {records[key]['status']}; skipped.")
            continue
        if i:
            time.sleep(DELAY_SECONDS)
        records[key] = {"status": "pending"}
        save(records, f"Reserve Sleeper custom post {key}")
        try:
            mid = send_photo(year, league_id, image, caption, token=token, client_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"ncaa180.custom/{key}")))
        except SystemExit as error:
            print(f"{key}: {error}. Check the league chat before retrying.")
            problems += 1
            continue
        records[key] = {"status": "sent", "message_id": str(mid)}
        save(records, f"Confirm Sleeper custom post {key}")
        print(f"{key}: sent\n{caption}\n")
    if problems:
        raise SystemExit(f"{problems} post(s) need review.")


if __name__ == "__main__":
    main()
