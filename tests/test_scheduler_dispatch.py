"""Task 5.30b.1: a Worker dispatch with as_scheduled=true takes the scheduled path of
sleeper-postseason-matchups.yml (--scheduled, the token + LM-private secrets, persist-credentials).

Runs the workflow's own shell step with the python call swapped for printf, so the real argument logic is tested.
"""
import os
import re
import subprocess
from pathlib import Path

WF = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "sleeper-postseason-matchups.yml"
TEXT = WF.read_text(encoding="utf-8")


def _step_script(name):
    lines = TEXT.splitlines()
    start = next(i for i, l in enumerate(lines) if l.strip() == f"- name: {name}")
    run = next(i for i in range(start, len(lines)) if lines[i].strip() == "run: |")
    indent = len(lines[run + 1]) - len(lines[run + 1].lstrip())
    body = []
    for l in lines[run + 1:]:
        if l.strip() and len(l) - len(l.lstrip()) < indent:
            break
        body.append(l[indent:])
    return "\n".join(body)


def _args(event, as_scheduled="false", hold="", release=""):
    script = _step_script("Preview or deliver published matchups")
    script = script.replace("python -u scripts/sleeper_postseason_matchups.py", "printf '[%s]'")
    script = script.replace('| tee -a "$GITHUB_STEP_SUMMARY"', "")
    env = dict(os.environ, EVENT=event, AS_SCHEDULED=as_scheduled, HOLD_CODE=hold, RELEASE_CODE=release)
    p = subprocess.run(["bash", "-c", script], env=env, capture_output=True, text=True)
    return p.returncode, p.stdout


def test_input_declared_boolean_default_false():
    block = TEXT.split("as_scheduled:", 1)[1].split("\n\n", 1)[0]
    assert "type: boolean" in block and "default: false" in block


def test_schedule_and_as_scheduled_both_reach_scheduled():
    assert _args("schedule") == (0, "[--scheduled]")
    assert _args("workflow_dispatch", as_scheduled="true") == (0, "[--scheduled]")


def test_plain_dispatch_and_codes_unchanged():
    assert _args("workflow_dispatch") == (0, "[]")  # preview
    assert _args("workflow_dispatch", hold="abc") == (0, "[--hold][abc]")
    assert _args("workflow_dispatch", release="abc") == (0, "[--release][abc]")
    assert _args("workflow_dispatch", hold="a", release="b")[0] == 1
    assert _args("workflow_dispatch", as_scheduled="true", hold="a")[0] == 1


def test_secrets_and_credentials_follow_as_scheduled():
    for key in ("persist-credentials", "SLEEPER_SESSION_TOKEN", "DISCORD_WEBHOOK_LM_PRIVATE_DATA"):
        line = next(l for l in TEXT.splitlines() if l.strip().startswith(key + ":") and "event_name == 'schedule'" in l)
        assert re.search(r"github\.event_name == 'schedule' \|\| inputs\.as_scheduled \|\|", line), line
    assert "AS_SCHEDULED: ${{ inputs.as_scheduled == true }}" in TEXT
