"""Resume carrying an agent's run on after a mid-step pause, through troupe's command line with
the scripted runner: the same run goes on from its conversation, and resume refuses what it can't
carry on (spec: pauses, "Resume carries an agent's run on as the same run", "An agent that waits
twice", "Resume refuses what it can't carry on"; runner-resume task 6.2)."""

import json
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from cli_runs_shared import cli, pin_clock, repo_fixture  # noqa: F401
from client_schemas import check
from gitrepo import Repo
from storetesting import git_service
from troupe.core.exit_codes import ExitCode
from troupe.core.runs.queries import _recordings

INIT = {"event": {"type": "init", "runner": {"name": "scripted", "version": "0.1.0"}, "tools": []}}
OK = {"event": {"type": "result", "status": "ok", "message": "done"}}
RUN_TOPIC = "troupe.core.runs.aggregate:Run."
NOW = datetime(2026, 12, 11, 6, 0, tzinfo=UTC)
"""When tester waits, with the reader on the same clock (troupe#742)."""


def _tester(repo: Repo, *steps: dict[str, Any]) -> None:
    repo.write("README.md", "a theatre\n")
    repo.commit_all()
    code, _, err = cli(
        "config",
        "set",
        "actors.tester.runner=scripted",
        "actors.tester.expect=[]",
        f"actors.tester.options.script.steps={json.dumps(list(steps))}",
        'actors.tester.tools=["wait"]',
    )
    assert code == 0, err


def _wait(call_id: str = "c7") -> dict[str, Any]:
    return {"tool": {"name": "wait", "input": {"for": "15m"}, "callId": call_id}}


def _history(repo: Repo) -> list[tuple[str, dict[str, Any]]]:
    recorded = [each for each in _recordings(git_service(repo)) if each.topic.startswith(RUN_TOPIC)]
    assert len({str(each.stream) for each in recorded}) == 1, "one run, carried on"
    return [
        (each.topic.rsplit(":", 1)[1], {**json.loads(each.state), "lineage": each.lineage or {}})
        for each in recorded
    ]


def _perform(repo: Repo) -> str:
    code, out, err = cli("perform", "tester")
    assert code == ExitCode.WAITING, err
    return out.split()[1].rstrip(":")[:8]


def test_resume_now_carries_tester_on_as_the_same_run_and_ends_it(repo: Repo) -> None:
    _tester(repo, INIT, _wait(), OK)
    short = _perform(repo)
    code, out, err = cli("resume", short, "--now", "--reason", "the build is done")
    assert code == ExitCode.OK, err
    history = _history(repo)
    topics = [topic for topic, _ in history]
    assert topics.count("Run.Started") == 1
    paused_at = topics.index("Run.Paused")
    assert topics[paused_at + 1] == "Run.Resumed"
    assert topics[-2:] == ["Run.Ended", "Run.Exited"]
    [(_, resumed)] = [(t, s) for t, s in history if t == "Run.Resumed"]
    assert resumed["early"] is True
    assert resumed["lineage"]["reason"] == "the build is done"
    seqs = [s["seq"] for t, s in history if t == "Run.Reported"]
    assert seqs == list(range(len(seqs)))  # the resumed part numbers on from the paused result
    [(_, ended)] = [(t, s) for t, s in history if t == "Run.Ended"]
    assert ended["outcome"]["outcome"] == "succeeded"
    assert "succeeded" in out


def test_status_shows_tester_called_wait_and_its_cue_names_the_actor(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Spec: pauses, "A mid-step wait shown" (runner-resume D12). Both clocks pinned, so the wait
    # ends on the reader's day and its line shows the time alone (troupe#742).
    pin_clock(monkeypatch, NOW)
    _tester(repo, INIT, _wait(), OK)
    short = _perform(repo)
    code, out, err = cli("status", "--json")
    assert code == ExitCode.OK, err
    result = json.loads(out)
    check(result, "status-result.schema.json")
    [performance] = [p for p in result["performances"] if p["performanceId"].startswith(short)]
    cue = performance["cue"]
    assert {key: cue[key] for key in ("step", "seq", "actor", "tool", "kind")} == {
        "step": "tester",
        "seq": 1,
        "actor": "tester",
        "tool": "wait",
        "kind": "time",
    }
    assert datetime.fromisoformat(cue["until"]) == NOW + timedelta(minutes=15)
    code, out, err = cli("status")
    assert code == ExitCode.OK, err
    assert "  tester  tester called wait: waiting until 06:15\n" in out


def test_logs_show_the_pause_and_resume_among_tester_s_events(repo: Repo) -> None:
    # Spec: pauses, "Logs of a mid-step wait" (runner-resume D12).
    _tester(repo, INIT, _wait(), OK)
    short = _perform(repo)
    code, _, err = cli("resume", short, "--now", "--reason", "the build is done")
    assert code == ExitCode.OK, err
    code, out, err = cli("logs", short, "--json")
    assert code == ExitCode.OK, err
    result = json.loads(out)
    check(result, "logs-result.schema.json")
    kinds = [
        entry["event"]["type"] if entry["kind"] == "event" else entry["kind"]
        for entry in result["log"]
    ]
    assert kinds == [
        "init",
        "tool_call",
        "result",  # the paused part's
        "run-paused",
        "run-resumed",
        "init",  # the resumed part's
        "tool_result",  # the wait's output, the call's result
        "result",
    ]
    code, out, err = cli("logs", short)
    assert code == ExitCode.OK, err
    lines = out.splitlines()
    paused = next(i for i, line in enumerate(lines) if " paused on wait c7 until " in line)
    assert "tool_call: wait" in lines[paused - 2]
    assert lines[paused + 1].endswith("resumed by ada@example.com, cut short: the build is done")
    assert "init: scripted" in lines[paused + 2]
    assert sum(" paused on wait c7 " in line for line in lines) == 1  # not again after the events


def test_a_resumed_run_s_summary_lists_each_part_s_transcript_and_stderr(repo: Repo) -> None:
    # runner-resume D9 (owner, 2026-12-09): no --transcript flag; the run's summary, in status
    # and logs' closing lines, names each runner process's files under "part 1 of 2" and on.
    _tester(repo, INIT, _wait(), OK)
    short = _perform(repo)
    code, out, err = cli("status", short, "--json")
    assert code == ExitCode.OK, err
    [waiting] = json.loads(out)["runs"]
    assert len(waiting["parts"]) == 1  # the part before the pause
    code, _, err = cli("resume", short, "--now", "--reason", "now")
    assert code == ExitCode.OK, err
    code, out, err = cli("status", short, "--json")
    assert code == ExitCode.OK, err
    result = json.loads(out)
    check(result, "status-result.schema.json")
    [run] = result["runs"]
    [first, last] = run["parts"]
    assert first == waiting["parts"][0]
    assert (last["transcript"], last["stderr"]) == (run["transcript"], run["stderr"])
    for command in (("status", run["runId"]), ("logs", short)):
        code, out, err = cli(*command)
        assert code == ExitCode.OK, err
        lines = out.splitlines()
        at = lines.index("  part 1 of 2:")
        assert lines[at + 1].startswith(f"    transcript: {first['transcript']}")
        assert lines[at + 2] == f"    stderr: {first['stderr']}"
        assert lines[at + 3] == "  part 2 of 2:"
        assert lines[at + 4].startswith(f"    transcript: {last['transcript']}")
        assert not any(line.startswith("  transcript:") for line in lines)


def test_resume_before_the_wait_is_due_is_refused_and_tester_still_waits(repo: Repo) -> None:
    _tester(repo, INIT, _wait(), OK)
    short = _perform(repo)
    code, _, err = cli("resume", short)
    assert code != ExitCode.OK
    assert "which hasn't come yet" in err
    assert f"troupe resume {short} --now --reason" in err
    assert [topic for topic, _ in _history(repo)][-1] == "Run.Paused"


def test_an_agent_that_waits_twice_is_paused_twice_and_carried_on_twice(repo: Repo) -> None:
    _tester(repo, INIT, _wait("c7"), _wait("c8"), OK)
    short = _perform(repo)
    code, _, err = cli("resume", short, "--now", "--reason", "first")
    assert code == ExitCode.WAITING, err
    assert "tester called wait: waiting until" in err
    code, _, err = cli("resume", short, "--now", "--reason", "second")
    assert code == ExitCode.OK, err
    history = _history(repo)
    pauses = [state for topic, state in history if topic == "Run.Paused"]
    assert [pause["call"]["callId"] for pause in pauses] == ["c7", "c8"]
    assert [topic for topic, _ in history if topic in ("Run.Paused", "Run.Resumed")] == [
        "Run.Paused",
        "Run.Resumed",
        "Run.Paused",
        "Run.Resumed",
    ]
    assert [topic for topic, _ in history[-2:]] == ["Run.Ended", "Run.Exited"]


def test_the_call_s_result_carries_the_wait_s_output(repo: Repo) -> None:
    # The scripted runner ends its run with an error unless the result holds early: yes.
    waits = {"tool": {**_wait()["tool"], "resumed": {"early": "yes"}}}
    _tester(repo, INIT, waits, OK)
    short = _perform(repo)
    code, _, err = cli("resume", short, "--now", "--reason", "now")
    assert code == ExitCode.OK, err


def test_resume_refuses_a_run_whose_conversation_is_gone(repo: Repo) -> None:
    _tester(repo, INIT, _wait(), OK)
    short = _perform(repo)
    [(_, paused)] = [(t, s) for t, s in _history(repo) if t == "Run.Paused"]
    digest = paused["conversation"].removeprefix("sha256:")
    [stored] = [path for path in (repo.path / ".troupe").rglob("*") if digest in path.name]
    stored.unlink()
    code, _, err = cli("resume", short, "--now", "--reason", "now")
    assert code == ExitCode.FAILURE
    assert "can't be carried on: its conversation" in err
    assert f"troupe discard {short}" in err
    assert [topic for topic, _ in _history(repo)][-1] == "Run.Paused"
