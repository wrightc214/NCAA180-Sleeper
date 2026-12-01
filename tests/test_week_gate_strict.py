"""Scheduled gate behavior from the regular-season finale onward."""
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import week_gate


@pytest.mark.parametrize(
    "active_week, behind, missing, expected",
    [
        (11, ["SEC"], ["ACC"], True),
        (12, ["SEC"], [], False),
        (12, [], ["ACC"], False),
        (12, [], [], True),
        (13, ["SEC"], [], False),
        (17, [], ["ACC"], False),
    ],
)
def test_scheduled_finale_and_postseason_wait_for_every_league(
    monkeypatch, active_week, behind, missing, expected,
):
    monkeypatch.setenv("GITHUB_EVENT_NAME", "schedule")
    monkeypatch.setattr(sys, "argv", ["week_gate.py", "check"])
    monkeypatch.setattr(week_gate, "state", lambda: ("2026", active_week, "regular"))
    monkeypatch.setattr(week_gate, "last", lambda: ("2026", active_week - 1))
    monkeypatch.setattr(week_gate, "past_deadline", lambda: True)
    monkeypatch.setattr(week_gate.lcfg, "last_regular_week", lambda: 11)
    monkeypatch.setattr(week_gate, "not_ready", lambda season, done: (behind, missing))
    monkeypatch.setattr(week_gate, "out", lambda run, why: run)

    assert week_gate.main() is expected


def _gate(monkeypatch, *, event, as_scheduled=None, script=None, processed=False):
    monkeypatch.setenv("GITHUB_EVENT_NAME", event)
    for key, value in (("AS_SCHEDULED", as_scheduled), ("SCRIPT_TO_RUN", script)):
        if value is None:
            monkeypatch.delenv(key, raising=False)
        else:
            monkeypatch.setenv(key, value)
    monkeypatch.setattr(sys, "argv", ["week_gate.py", "check"])
    monkeypatch.setattr(week_gate, "state", lambda: ("2026", 13, "regular"))
    monkeypatch.setattr(week_gate, "last", lambda: ("2026", 13 if processed else 12))
    monkeypatch.setattr(week_gate.lcfg, "last_regular_week", lambda: 11)
    monkeypatch.setattr(week_gate, "not_ready", lambda season, done: ([], []))
    monkeypatch.setattr(week_gate, "out", lambda run, why: run)
    return week_gate.main()


def test_manual_dispatch_still_skips_the_gate(monkeypatch):
    assert _gate(monkeypatch, event="workflow_dispatch", processed=True) is True
    assert _gate(monkeypatch, event="workflow_dispatch", as_scheduled="false", processed=True) is True


def test_as_scheduled_dispatch_gets_the_scheduled_checks(monkeypatch):
    assert _gate(monkeypatch, event="workflow_dispatch", as_scheduled="true", script="all") is True
    assert _gate(monkeypatch, event="workflow_dispatch", as_scheduled="true", script="all", processed=True) is False
    assert _gate(monkeypatch, event="workflow_dispatch", as_scheduled="true", script="", processed=True) is False


def test_as_scheduled_dispatch_refuses_a_single_script(monkeypatch):
    with pytest.raises(SystemExit) as stop:
        _gate(monkeypatch, event="workflow_dispatch", as_scheduled="true", script="scores")
    assert stop.value.code == 1


def test_scheduled_run_helper(monkeypatch):
    monkeypatch.delenv("AS_SCHEDULED", raising=False)
    monkeypatch.setenv("GITHUB_EVENT_NAME", "schedule")
    assert week_gate.lcfg.scheduled_run()
    monkeypatch.setenv("GITHUB_EVENT_NAME", "workflow_dispatch")
    assert not week_gate.lcfg.scheduled_run()
    monkeypatch.setenv("AS_SCHEDULED", "true")
    assert week_gate.lcfg.scheduled_run()


def test_workflow_treats_as_scheduled_like_schedule():
    wf = (Path(__file__).resolve().parents[1] / ".github/workflows/update-leagues.yml").read_text()
    bare = [line for line in wf.splitlines()
            if "github.event_name == 'schedule'" in line
            and "github.event_name == 'schedule' || github.event.inputs.as_scheduled == 'true'" not in line]
    assert not bare, bare
    assert "AS_SCHEDULED: ${{ github.event.inputs.as_scheduled == 'true' }}" in wf
