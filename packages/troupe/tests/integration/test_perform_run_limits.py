"""perform resolves each run's limits through the layers and records them (spec: run-limits,
including "Perform's timeout is a parameter of the command"; run-limits design D3, D4, D8, D9)."""

import asyncio
import json
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from configrecording import record_change
from flowtesting import actor, events, flow, run_flow, runs_of, settle
from perform_shared import configured, nothing_written
from run_workspaces_shared import write
from runtesting import ADA, INIT, OK, Harness, committed, request, script, theatre
from storetesting import WITHIN, git_service, snapshot
from troupe.core.artifacts import ArtifactStore, load_store
from troupe.core.client import messages as m
from troupe.core.config.projection import flush
from troupe.core.config.stream import read as read_config
from troupe.core.errors import TroupeError
from troupe.core.runners.limits import RunLimits
from troupe.core.runs.aggregate import ENDED, STARTED
from troupe.core.runs.perform import perform
from troupe.core.runs.resume import resume

SHORT = RunLimits(start_timeout=WITHIN, cancel_grace=WITHIN, run_timeout=2 * WITHIN)
"""The harness's own limits, which stand below every layer (design D8). The start, the exit after
shutdown and the run itself get the shared allowance: none of them is what these tests are about,
and load can stretch each (load-bound-flakes-sweep N5)."""


def recorded(harness: Harness, stream: str, topic: str) -> dict[str, Any]:
    store = harness.backends().event_store(harness.session())
    found: list[dict[str, Any]] = [
        json.loads(record.state)
        for record in store.history(UUID(stream))
        if record.topic.split(":")[-1] == topic.split(":")[-1]
    ]
    assert len(found) == 1, f"{topic}: {len(found)} recorded"
    return found[0]


def artifacts(harness: Harness) -> ArtifactStore:
    return load_store("local", harness.repo.path / ".troupe" / "local" / "artifacts")


def refused(harness: Harness, asked: dict[str, Any]) -> TroupeError:
    with pytest.raises(TroupeError) as caught:
        harness.perform_result(asked)
    return caught.value


def test_an_actors_short_timeout_times_its_run_out_naming_the_actors_field(
    tmp_path: Path,
) -> None:
    harness = Harness(theatre(tmp_path), limits=SHORT)
    run = harness.perform(request(script(INIT, {"hang": True}), runs={"timeout": "1s"})).run
    assert run.outcome == "timed-out"
    started = recorded(harness, run.run_id, STARTED)["limits"]["run_timeout"]
    assert started == {"value": 1.0, "source": "actor", "set_by": "actors.tester.runs.timeout"}
    error = recorded(harness, run.run_id, ENDED)["outcome"]["error"]
    assert error["code"] == "run.timeout"
    assert error["details"]["source"] == "actor"
    assert error["details"]["setBy"] == "actors.tester.runs.timeout"
    assert "actors.tester.runs.timeout" in error["fix"]
    assert "RUN_TIMEOUT_SECONDS" not in json.dumps(error)


def test_perform_timeout_beats_the_actors_and_is_recorded_on_both_starts(tmp_path: Path) -> None:
    harness = Harness(theatre(tmp_path), limits=SHORT)
    asked = request(script(INIT, OK), runs={"timeout": "2h"}, timeout="3h")
    run = harness.perform(asked).run
    assert run.outcome == "succeeded"
    limit = recorded(harness, run.run_id, STARTED)["limits"]["run_timeout"]
    assert limit == {"value": 10800.0, "source": "flag", "set_by": "--timeout"}
    assert recorded(harness, run.performance_id, "Performance.Started")["timeout"] == 10800.0


def test_an_overridden_environment_value_is_recorded(tmp_path: Path) -> None:
    harness = Harness(theatre(tmp_path), limits=SHORT)
    harness.env["TROUPE_SETTING_RUN_TIMEOUT"] = "30m"
    run = harness.perform(request(script(INIT, OK), runs={"timeout": "2h"})).run
    limit = recorded(harness, run.run_id, STARTED)["limits"]["run_timeout"]
    assert limit == {
        "value": 7200.0,
        "source": "actor",
        "set_by": "actors.tester.runs.timeout",
        "env": 1800.0,
    }


def test_the_environment_sets_a_limit_no_layer_does(tmp_path: Path) -> None:
    harness = Harness(theatre(tmp_path), limits=SHORT)
    harness.env["TROUPE_SETTING_RUN_STDERR_MAX"] = "4MiB"
    run = harness.perform(request(script(INIT, OK))).run
    limit = recorded(harness, run.run_id, STARTED)["limits"]["stderr_max_bytes"]
    assert limit == {"value": 4194304, "source": "env", "set_by": "TROUPE_SETTING_RUN_STDERR_MAX"}


def test_every_limit_is_recorded_with_its_source(tmp_path: Path) -> None:
    harness = Harness(theatre(tmp_path), limits=RunLimits())
    run = harness.perform(request(script(INIT, OK))).run
    limits = recorded(harness, run.run_id, STARTED)["limits"]
    assert sorted(limits) == sorted(RunLimits().to_data())
    assert {limit["source"] for limit in limits.values()} == {"default"}


@pytest.mark.parametrize("rehearse", [False, True], ids=["perform", "rehearse"])
def test_a_timeout_that_isnt_a_duration_is_refused_before_anything_is_recorded(
    tmp_path: Path, rehearse: bool
) -> None:
    harness = Harness(theatre(tmp_path), limits=SHORT)
    asked = request(script(INIT, OK), timeout="3hours", rehearse=rehearse)
    before = configured(harness, asked)
    error = refused(harness, asked)
    assert error.code == "performance.timeout-refused"
    assert "--timeout" in error.problem
    assert "1h30m" in error.fix
    assert "3hours" not in error.problem
    assert nothing_written(harness, before)


def test_a_zero_timeout_refuses_a_rehearsal(tmp_path: Path) -> None:
    harness = Harness(theatre(tmp_path), limits=SHORT)
    error = refused(harness, request(script(INIT, OK), timeout="0s", rehearse=True))
    assert error.code == "performance.timeout-refused"


@pytest.mark.parametrize("rehearse", [False, True], ids=["perform", "rehearse"])
def test_a_hand_edited_malformed_timeout_refuses_before_anything_is_recorded(
    tmp_path: Path, rehearse: bool
) -> None:
    harness = Harness(theatre(tmp_path), limits=SHORT)
    asked = request(script(INIT, OK), runs={"timeout": "2h"}, rehearse=rehearse)
    configured(harness, asked)
    actor = harness.repo.path / ".troupe" / "actors" / "tester.yaml"
    text = actor.read_text(encoding="utf-8")
    assert "timeout: 2h" in text
    actor.write_text(text.replace("timeout: 2h", "timeout: soon"), encoding="utf-8")
    before = snapshot(harness.repo.path / ".troupe")
    parsed = m.PerformRequest.from_data({"actor": "tester", "rehearse": rehearse})
    with pytest.raises(TroupeError) as caught:
        asyncio.run(perform(parsed, harness.session(), harness.send, backends=harness.backends()))
    said = f"{caught.value.problem} {caught.value.fix}"
    assert "actors.tester.runs.timeout" in said
    assert "1h30m" in said
    assert "soon" not in said
    assert nothing_written(harness, before)


# A flow's steps: a step's own limits, and --timeout carried on with the performance.


def _flow_of_two(made: Harness, first: dict[str, Any]) -> None:
    """writer then reviewer: the first step with ``first``."""
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "reviewer", INIT, OK)
    flow(made, "review", [{"actor": "writer", **first}, {"actor": "reviewer"}])


def _started(made: Harness, run: str) -> dict[str, Any]:
    [started] = [state for topic, state in events(made, run) if topic == "Run.Started"]
    return started


def test_a_steps_timeout_beats_its_actors(tmp_path: Path) -> None:
    made = Harness(committed(tmp_path), limits=SHORT)
    # A step's timeout is its run's (flow-steps-map D2: it replaces the step's runs.timeout).
    _flow_of_two(made, {"timeout": "2h"})
    last = run_flow(made, "review")
    writer, reviewer = runs_of(made, last.performance_id)
    limit = _started(made, writer)["limits"]["run_timeout"]
    assert (limit["value"], limit["source"]) == (7200.0, "step")
    assert _started(made, reviewer)["limits"]["run_timeout"]["source"] == "caller"


def test_a_flow_carried_on_by_resume_keeps_its_timeout(tmp_path: Path) -> None:
    made = Harness(committed(tmp_path), limits=SHORT)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "reviewer", INIT, OK)
    flow(
        made,
        "review",
        [{"actor": "writer"}, {"tool": "wait", "with": {"for": "10m"}}, {"actor": "reviewer"}],
    )
    parsed = m.PerformRequest.from_data({"actor": "review", "timeout": "3h"})
    result = asyncio.run(perform(parsed, made.session(), made.send, backends=made.backends()))
    assert result.run is not None
    waiting = result.run
    assert waiting.state == "waiting"
    asked = m.ResumeRequest.from_data({"run": waiting.performance_id, "now": True, "reason": "go"})
    settle(made, resume, asked)
    writer, _, reviewer = runs_of(made, waiting.performance_id)
    for run in (writer, reviewer):
        limit = _started(made, run)["limits"]["run_timeout"]
        assert limit == {"value": 10800.0, "source": "flag", "set_by": "--timeout"}


# The other limits, each set in config or the environment, take effect in a run (task group 6).


def _theatre_runs(harness: Harness, runs: dict[str, Any]) -> None:
    store = git_service(harness.repo, env={**ADA, **harness.env})
    record_change(store, [(["theatre", "runs"], runs)])
    flush(harness.repo.path, read_config(store).config, {})


def test_a_theatre_set_transcript_limit_fails_the_run_naming_both_fields(tmp_path: Path) -> None:
    harness = Harness(theatre(tmp_path), limits=SHORT)
    _theatre_runs(harness, {"transcriptMax": "1KiB"})
    run = harness.perform(request(script(INIT, {"transcript": "x" * 2000}, OK))).run
    assert run.outcome == "failed"
    error = recorded(harness, run.run_id, ENDED)["outcome"]["error"]
    assert error["code"] == "run.transcript-too-large"
    assert (error["details"]["source"], error["details"]["setBy"]) == (
        "theatre",
        "theatre.runs.transcriptMax",
    )
    assert "theatre.runs.transcriptMax" in error["fix"]
    assert "actors.tester.runs.transcriptMax" in error["fix"]


def test_an_actor_set_start_timeout_is_the_one_its_run_holds(tmp_path: Path) -> None:
    # The scripted runner answers its start within a second, the shortest duration config takes,
    # so the start timeout's error with an actor's source is test_run_host.py's.
    harness = Harness(theatre(tmp_path), limits=SHORT)
    run = harness.perform(request(script(INIT, OK), runs={"startTimeout": "45s"})).run
    limit = recorded(harness, run.run_id, STARTED)["limits"]["start_timeout"]
    assert limit == {"value": 45.0, "source": "actor", "set_by": "actors.tester.runs.startTimeout"}


def test_an_actor_set_silence_announcement_announces_a_quiet_run(tmp_path: Path) -> None:
    harness = Harness(theatre(tmp_path), limits=SHORT)
    asked = request(script(INIT, {"wait": {"ms": 1800}}, OK), runs={"silenceAnnounce": "1s"})
    run = harness.perform(asked).run
    assert run.outcome == "succeeded"
    codes = [u["notice"]["code"] for u in harness.updates if u.get("kind") == "notice"]
    assert "run.silent" in codes


def test_an_environment_set_standard_error_cap_keeps_only_that_much(tmp_path: Path) -> None:
    harness = Harness(theatre(tmp_path), limits=SHORT)
    harness.env["TROUPE_SETTING_RUN_STDERR_MAX"] = "64B"
    run = harness.perform(request(script(INIT, {"stderr": "e" * 1000}, OK))).run
    assert run.outcome == "succeeded"
    stderr = recorded(harness, run.run_id, ENDED)["outcome"]["stderr"]
    kept = artifacts(harness).read(stderr).decode("utf-8")
    assert kept.startswith("e" * 32 + "\n")
    assert kept.endswith("\n" + "e" * 32)
    assert "936 bytes of standard error left out" in kept


def test_with_fail_fast_turned_off_by_the_actor_an_auth_retry_carries_on(tmp_path: Path) -> None:
    harness = Harness(theatre(tmp_path), limits=SHORT)
    retry = {"type": "retry", "attempt": 1, "maxAttempts": 3, "delayMs": 1}
    asked = request(
        script(INIT, {"event": {**retry, "reason": "authentication"}}, OK),
        runs={"failFastOnAuthRetry": False},
    )
    run = harness.perform(asked).run
    assert run.outcome == "succeeded"
    limit = recorded(harness, run.run_id, STARTED)["limits"]["fail_fast_on_auth_retry"]
    assert (limit["value"], limit["source"]) == (False, "actor")


def test_an_actor_set_cancel_grace_is_the_one_its_run_holds(tmp_path: Path) -> None:
    # What the host does with a grace it's given is test_run_host.py's; this is that config's
    # value is the one given.
    harness = Harness(theatre(tmp_path), limits=SHORT)
    run = harness.perform(request(script(INIT, OK), runs={"cancelGrace": "30s"})).run
    limit = recorded(harness, run.run_id, STARTED)["limits"]["cancel_grace"]
    assert limit == {"value": 30.0, "source": "actor", "set_by": "actors.tester.runs.cancelGrace"}


def test_a_cancel_grace_below_the_floor_from_the_environment_fails_every_perform(
    tmp_path: Path,
) -> None:
    harness = Harness(theatre(tmp_path), limits=SHORT)
    harness.env["TROUPE_SETTING_RUN_CANCEL_GRACE"] = "5s"
    asked = request(script(INIT, OK))
    before = configured(harness, asked)
    error = refused(harness, asked)
    assert error.code == "settings.invalid-value"
    assert "TROUPE_SETTING_RUN_CANCEL_GRACE" in f"{error.problem} {error.fix}"
    assert "10s" in f"{error.problem} {error.fix}"
    assert nothing_written(harness, before)


# Policy caps every run limit (spec: run-limits; run-limits design D7).


def test_a_timeout_flag_beyond_policys_ceiling_is_refused_before_anything_is_recorded(
    tmp_path: Path,
) -> None:
    harness = Harness(theatre(tmp_path), limits=SHORT)
    harness.env["TROUPE_POLICY_MAX_RUN_TIMEOUT"] = "2h"
    asked = request(script(INIT, OK), timeout="3h")
    before = configured(harness, asked)
    error = refused(harness, asked)
    assert error.code == "policy.limit-exceeded"
    for named in ("--timeout", "3h", "2h", "TROUPE_POLICY_MAX_RUN_TIMEOUT"):
        assert named in f"{error.problem} {error.fix}"
    assert nothing_written(harness, before)


def test_a_default_beyond_policys_ceiling_takes_the_ceiling(tmp_path: Path) -> None:
    harness = Harness(theatre(tmp_path), limits=RunLimits())
    harness.env["TROUPE_POLICY_MAX_RUN_TIMEOUT"] = "30m"
    run = harness.perform(request(script(INIT, OK))).run
    limit = recorded(harness, run.run_id, STARTED)["limits"]["run_timeout"]
    assert limit == {
        "value": 1800.0,
        "source": "policy",
        "set_by": "TROUPE_POLICY_MAX_RUN_TIMEOUT",
    }


def test_policy_requiring_fail_fast_refuses_an_actor_that_turns_it_off(tmp_path: Path) -> None:
    harness = Harness(theatre(tmp_path), limits=SHORT)
    harness.env["TROUPE_POLICY_REQUIRE_FAIL_FAST_ON_AUTH_RETRY"] = "true"
    asked = request(script(INIT, OK), runs={"failFastOnAuthRetry": False})
    before = configured(harness, asked)
    error = refused(harness, asked)
    assert error.code == "policy.limit-exceeded"
    said = f"{error.problem} {error.fix}"
    assert "actors.tester.runs.failFastOnAuthRetry" in said
    assert "TROUPE_POLICY_REQUIRE_FAIL_FAST_ON_AUTH_RETRY" in said
    assert nothing_written(harness, before)


def test_a_malformed_ceiling_fails_perform(tmp_path: Path) -> None:
    harness = Harness(theatre(tmp_path), limits=SHORT)
    harness.env["TROUPE_POLICY_MAX_TRANSCRIPT"] = "2GB"
    error = refused(harness, request(script(INIT, OK)))
    assert error.code == "policy.invalid-value"
    assert error.details["variable"] == "TROUPE_POLICY_MAX_TRANSCRIPT"
