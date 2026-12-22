"""An agent's pausing call mid-step, performed through troupe's command line with the scripted
runner: its own run records the pause and stops with exit 4, a malformed call pauses nothing, and
a wait already due is carried on in the same command (spec: pauses, "A mid-step wait recorded",
"Performing an actor that waits mid-step", "What tester's pause holds", "A malformed call doesn't
pause", "A mid-step pause already due carries on in the same command"; tools, "A mid-step wait is
due from when it's called"; runner-resume tasks 5.2, 5.3)."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from cli_runs_shared import cli, pin_clock, repo_fixture  # noqa: F401
from gitrepo import Repo
from storetesting import git_service
from troupe.core.exit_codes import ExitCode
from troupe.core.runs import acting
from troupe.core.runs.queries import _recordings

INIT = {"event": {"type": "init", "runner": {"name": "scripted", "version": "0.1.0"}, "tools": []}}
OK = {"event": {"type": "result", "status": "ok", "message": "done"}}
RUN_TOPIC = "troupe.core.runs.aggregate:Run."
PAUSED = "troupe.core.runs.aggregate:Run.Paused"
RESUMED = "troupe.core.runs.aggregate:Run.Resumed"
ENDED = "troupe.core.runs.aggregate:Run.Ended"
NOW = datetime(2026, 12, 11, 6, 0, tzinfo=UTC)
"""When tester waits, with the reader on the same clock: far from midnight in every zone, so its
15 minutes end the same day and the line shows the time alone (troupe#742)."""


def _tester(repo: Repo, *steps: dict[str, Any], tools: str = '["wait", "wait-until"]') -> None:
    """tester, on the scripted runner, in the theatre, offered ``tools``, playing ``steps``."""
    repo.write("README.md", "a theatre\n")
    repo.commit_all()
    code, _, err = cli(
        "config",
        "set",
        "actors.tester.runner=scripted",
        "actors.tester.expect=[]",
        f"actors.tester.options.script.steps={json.dumps(list(steps))}",
        f"actors.tester.tools={tools}",
    )
    assert code == 0, err


def _wait(given: dict[str, str], **more: Any) -> dict[str, Any]:  # noqa: ANN401
    return {"tool": {"name": "wait", "input": given, "callId": "c7", **more}}


def _history(repo: Repo) -> list[tuple[str, dict[str, Any]]]:
    """The one run's events, in recorded order, as (topic, state with its lineage)."""
    recorded = [each for each in _recordings(git_service(repo)) if each.topic.startswith(RUN_TOPIC)]
    assert len({str(each.stream) for each in recorded}) == 1
    return [
        (each.topic, {**json.loads(each.state), "lineage": each.lineage or {}}) for each in recorded
    ]


def _topics(repo: Repo) -> list[str]:
    return [topic.rsplit(":", 1)[1] for topic, _ in _history(repo)]


def test_performing_an_actor_that_waits_mid_step_records_its_pause_and_exits_4(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    pin_clock(monkeypatch, NOW)
    _tester(repo, INIT, _wait({"for": "15m"}), OK)
    code, out, err = cli("perform", "tester")
    assert code == ExitCode.WAITING, err
    [line] = [line for line in err.splitlines() if " called " in line]
    assert line == "troupe: tester called wait: waiting until 06:15."
    short = out.split()[1].rstrip(":")[:8]
    assert f"`troupe resume {short}` carries it on" in out
    topics = _topics(repo)
    assert topics[-1] == "Run.Paused"
    assert "Run.Ended" not in topics
    assert "Run.CueRaised" not in topics


def test_a_mid_step_wait_ending_after_midnight_is_shown_with_its_date(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Spec: pauses, "Performing an actor that waits mid-step"; pause-and-resume D11: an end on
    # another day than the reader's is shown with its date. Pinned, so it doesn't depend on when
    # the suite runs (troupe#742).
    pin_clock(monkeypatch, datetime(2026, 12, 11, 23, 50, tzinfo=UTC))
    _tester(repo, INIT, _wait({"for": "15m"}), OK)
    code, _, err = cli("perform", "tester")
    assert code == ExitCode.WAITING, err
    [line] = [line for line in err.splitlines() if " called " in line]
    assert line == "troupe: tester called wait: waiting until 2026-12-12 00:05."


def test_tester_s_pause_holds_the_call_the_conversation_and_the_part(repo: Repo) -> None:
    _tester(repo, INIT, _wait({"for": "15m"}), OK)
    cli("perform", "tester")
    [(_, paused)] = [(t, s) for t, s in _history(repo) if t == PAUSED]
    assert paused["call"] == {
        "callId": "c7",
        "tool": "wait",
        "input": {"for": {"type": "duration", "value": 900}},
    }
    assert paused["conversation"].startswith("sha256:")
    part = paused["part"]
    assert part["result"]["status"] == "paused"
    assert part["result"]["pause"] == {"callId": "c7", "tool": "wait", "input": {"for": "15m"}}
    assert part["transcript"].startswith("sha256:")
    assert part["stderr"].startswith("sha256:")
    assert part["activeMs"] >= 0
    assert paused["lineage"]["actor"]["kind"] == "agent"
    # A worktree run: the trees its diff and audit are taken from, kept with the worktree.
    assert paused["workspace"]["baseline"]
    [(_, started)] = [(t, s) for t, s in _history(repo) if t.endswith("Run.Started")]
    assert (repo.path / started["workspace"]["path"]).is_dir()
    # Its scratch directory is kept while it waits, where carrying it on runs again.
    assert Path(paused["scratch"]).is_dir()


def test_a_mid_step_wait_is_due_from_when_it_s_called(repo: Repo) -> None:
    _tester(repo, INIT, _wait({"for": "15m"}), OK)
    cli("perform", "tester")
    [(_, paused)] = [(t, s) for t, s in _history(repo) if t == PAUSED]
    at = datetime.fromisoformat(paused["timestamp"]["_data_"])
    until = datetime.fromisoformat(paused["cue"]["until"])
    assert timedelta(minutes=15) - timedelta(seconds=2) <= until - at <= timedelta(minutes=15)


def test_a_malformed_call_doesn_t_pause_and_tester_goes_on(repo: Repo) -> None:
    _tester(
        repo,
        INIT,
        {"tool": {"name": "wait-until", "input": {"until": "09:00"}, "isError": True}},
        OK,
    )
    code, _, err = cli("perform", "tester")
    assert code == ExitCode.OK, err
    topics = _topics(repo)
    assert "Run.Paused" not in topics
    assert topics[-2:] == ["Run.Ended", "Run.Exited"]


def test_a_zero_wait_is_paused_resumed_by_troupe_and_carried_on_in_the_same_command(
    repo: Repo,
) -> None:
    _tester(repo, INIT, _wait({"for": "0s"}, resumed={"early": "no"}), OK)
    code, _, err = cli("perform", "tester")
    assert code == ExitCode.OK, err
    history = _history(repo)
    topics = [topic.rsplit(":", 1)[1] for topic, _ in history]
    assert topics.count("Run.Paused") == 1
    assert topics.index("Run.Paused") < topics.index("Run.Resumed") < topics.index("Run.Ended")
    [(_, resumed)] = [(t, s) for t, s in history if t == RESUMED]
    assert resumed["lineage"]["actor"] == acting.troupe_actor().to_data()
    assert resumed["early"] is False
    [(_, ended)] = [(t, s) for t, s in history if t == ENDED]
    assert ended["outcome"]["outcome"] == "succeeded"
