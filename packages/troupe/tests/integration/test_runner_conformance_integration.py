"""The conformance suite, run against the scripted runner and any runner named in the environment.

Its tests that stay in their own process are in unit/test_runner_conformance.py."""

import asyncio
import json
import os
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

import anthropic_stand_in
import claude_stand_in
import ollama_stand_in
import openai_stand_in
from core_allowance import WITHIN
from runner_conformance_shared import (
    KEY,
    OPTIONS_VARIABLE,
    RUNNER_VARIABLE,
    RUNTIME_VARIABLE,
    SCRIPTED,
    conformance_target,
)
from troupe.core.runners.conformance import (
    CARRIED_ON_CHECK,
    FOREIGN_CHECK,
    PAUSED_CHECK,
    RESUME_CHECKS,
    CheckResult,
    check_runner,
)
from troupe.core.runners.host import RunnerCommand
from troupe.core.runners.limits import RunLimits
from troupe_plugin_sdk.runner import RunStartRuntime

TESTS_ROOT = next(p for p in Path(__file__).resolve().parents if p.name == "tests")
"""This suite's tests directory, found by name so the file can sit at any depth under it."""

FAKE = TESTS_ROOT / "fake_runner.py"
INIT = {
    "type": "init",
    "runner": {"name": "scripted", "version": "0.0.1"},
    "effects": "checked",
    "tools": [],
}
OK = {"type": "result", "status": "ok", "message": "done"}
LIMITS = RunLimits(start_timeout=WITHIN, cancel_grace=WITHIN, run_timeout=2 * WITHIN)
"""Generous limits, for checks a runner must pass in time: a real Python runner has to exit within
the grace on a loaded Windows worker (shorten-slow-tests design D1). They're the shared allowance,
which load can't exceed the way a fixed few seconds can (load-bound-flakes-sweep N10)."""

EXPIRING = RunLimits(start_timeout=10.0, cancel_grace=1.0, run_timeout=1.0)
"""Short limits, for fake runners whose checks fail by waiting a limit out: a shorter wait can't
make such a check pass, and these runners never send a result, so the whole run waits out
run_timeout. start_timeout stays generous, because the checks asserted here fail on what the
runner answers, not on how long it takes (design D1)."""


def _check(
    argv: list[str],
    options: dict[str, Any],
    workspace: Path,
    limits: RunLimits = LIMITS,
    env: dict[str, str] | None = None,
    runtime: RunStartRuntime | None = None,
    credential: str | None = None,
    resume_options: dict[str, Any] | None = None,
) -> dict[str, CheckResult]:
    results = asyncio.run(
        check_runner(
            RunnerCommand(argv, cwd=workspace, env=env or {}),
            options,
            workspace=workspace,
            limits=limits,
            runtime=runtime,
            credential=credential,
            resume_options=resume_options,
        )
    )
    return {result.name: result for result in results}


def _check_environment(
    env: Mapping[str, str], workspace: Path, limits: RunLimits = LIMITS
) -> dict[str, CheckResult]:
    """The checks for the runner ``env``'s TROUPE_CONFORMANCE_* variables name."""
    target = conformance_target(env)
    return _check(
        target.argv,
        target.options,
        workspace,
        limits,
        target.env,
        target.runtime,
        target.credential,
        target.resume_options,
    )


def _script(*steps: dict[str, Any]) -> dict[str, Any]:
    return {"script": {"steps": list(steps)}}


WAITS = _script(
    {"event": {**INIT, "tools": ["wait"]}},
    {"tool": {"name": "wait", "input": {"for": "1s"}, "callId": "c1"}},
    {"event": OK},
)
"""A script that calls wait, then ends ok: the resume checks' options for the scripted runner."""


def test_the_scripted_runner_passes_every_conformance_check(tmp_path: Path) -> None:
    results = _check(
        SCRIPTED,
        _script({"event": INIT}, {"wait": {"ms": 200}}, {"event": OK}),
        tmp_path,
        resume_options=WAITS,
    )
    failed = {name: r.problem for name, r in results.items() if not r.passed}
    assert failed == {}
    assert len(results) == 12
    assert "run/start with a character accepted" in results
    assert set(RESUME_CHECKS) <= set(results)


# Requirement: a runner that accepts resume is checked pausing and carrying on (runner-resume D13)


def test_a_runner_that_accepts_resume_but_doesnt_call_wait_fails_every_resume_check(
    tmp_path: Path,
) -> None:
    # No resume options: the resume checks run with its options, whose script never calls wait.
    results = _check(SCRIPTED, _script({"event": INIT}, {"event": OK}), tmp_path)
    problems = {name: results[name].problem for name in RESUME_CHECKS}
    assert not any(results[name].passed for name in RESUME_CHECKS)
    paused = problems[PAUSED_CHECK]
    assert paused is not None
    assert "ended succeeded, not paused on a call to wait" in paused
    assert problems[CARRIED_ON_CHECK] == "it didn't pause, so there was nothing to carry on"


def test_a_runner_that_carries_on_without_the_result_or_its_conversation_fails_those_checks(
    tmp_path: Path,
) -> None:
    results = _check([sys.executable, str(FAKE), "careless-resume"], {}, tmp_path)
    assert results[PAUSED_CHECK].passed
    carried = results[CARRIED_ON_CHECK]
    assert not carried.passed
    assert (
        carried.problem
        == "carried on, it sent init, result, not init then the tool_result for call 'c1'"
    )
    foreign = results[FOREIGN_CHECK]
    assert not foreign.passed
    assert foreign.problem is not None
    assert (
        "another runner wrote, the run ended succeeded, not refused at run/start" in foreign.problem
    )


def test_a_runner_that_doesnt_accept_resume_gets_no_resume_checks(tmp_path: Path) -> None:
    results = _check([sys.executable, str(FAKE), "ignore-options"], {}, tmp_path)
    assert not set(RESUME_CHECKS) & set(results)


def test_a_runner_whose_run_has_no_init_fails_the_whole_run_check(tmp_path: Path) -> None:
    results = _check(SCRIPTED, _script({"event": {**OK, "seq": 0}}), tmp_path)
    check = results["a whole run: init first, seq, result, shutdown"]
    assert not check.passed
    assert check.problem is not None
    assert "not 'init'" in check.problem


def test_a_runner_with_a_seq_gap_fails_the_whole_run_check(tmp_path: Path) -> None:
    results = _check(SCRIPTED, _script({"event": INIT}, {"event": {**OK, "seq": 2}}), tmp_path)
    check = results["a whole run: init first, seq, result, shutdown"]
    assert not check.passed
    assert check.problem is not None
    assert "should have been 1" in check.problem


def test_a_runner_that_ignores_an_unknown_option_fails_that_check(tmp_path: Path) -> None:
    results = _check([sys.executable, str(FAKE), "ignore-options"], {}, tmp_path, EXPIRING)
    check = results["unknown option refused"]
    assert not check.passed
    assert check.problem is not None
    assert "troupeConformanceUnknownOption" in check.problem


def test_a_runner_that_answers_a_second_initialize_fails_that_check(tmp_path: Path) -> None:
    results = _check([sys.executable, str(FAKE), "ignore-options"], {}, tmp_path, EXPIRING)
    check = results["second initialize refused"]
    assert not check.passed
    assert check.problem is not None
    assert "second initialize" in check.problem
    assert "runner.already-initialized" in check.problem


def test_a_runner_that_counts_a_refused_initialize_as_its_handshake_fails_that_check(
    tmp_path: Path,
) -> None:
    results = _check([sys.executable, str(FAKE), "early-initialized"], {}, tmp_path, EXPIRING)
    check = results["version refusal"]
    assert not check.passed
    assert check.problem is not None
    assert "after one it refused for its versions" in check.problem


def test_a_runner_that_does_not_exit_on_end_of_input_fails_that_check(tmp_path: Path) -> None:
    results = _check([sys.executable, str(FAKE), "ignore-eof"], {}, tmp_path, EXPIRING)
    check = results["exit on end of input"]
    assert not check.passed
    assert check.problem is not None
    assert "input closing" in check.problem


@pytest.mark.skipif(
    not os.environ.get(RUNNER_VARIABLE),
    reason="opt-in: set TROUPE_CONFORMANCE_RUNNER (and TROUPE_CONFORMANCE_OPTIONS, and "
    "TROUPE_CONFORMANCE_RUNTIME for a runner that needs a runtime) to check another runner",
)
def test_the_runner_named_in_the_environment_passes_every_conformance_check(
    tmp_path: Path,
) -> None:
    results = _check_environment(os.environ, tmp_path)
    assert {name: r.problem for name, r in results.items() if not r.passed} == {}


def test_a_runner_that_refuses_a_character_fails_that_check(tmp_path: Path) -> None:
    results = _check([sys.executable, str(FAKE), "refuse-character"], {}, tmp_path, EXPIRING)
    check = results["run/start with a character accepted"]
    assert not check.passed
    assert check.problem is not None
    assert "refused run/start" in check.problem


def test_a_credential_a_runner_echoes_in_a_refusal_is_masked_in_every_check(tmp_path: Path) -> None:
    # Spec: actor-runners, "The conformance suite masks the credential in every check"
    # (conformance-runtime D4).
    key = "sk-echoed-0123456789"
    results = asyncio.run(
        check_runner(
            RunnerCommand(
                [sys.executable, str(FAKE), "refuse-with-credential"],
                cwd=tmp_path,
                env={"TROUPE_RUNTIME_CREDENTIAL": key},
            ),
            {},
            workspace=tmp_path,
            limits=EXPIRING,
            runtime=RunStartRuntime(
                name="test", endpoint="http://127.0.0.1:9", model="m", credential=True
            ),
            credential=key,
        )
    )
    refused = [r for r in results if r.problem and "refused the key" in r.problem]
    assert refused, [r.problem for r in results]
    assert all("refused the key [credential]" in (r.problem or "") for r in refused)
    assert not [r.name for r in results if key in (r.problem or "")]


def test_the_claude_code_runner_passes_every_check_with_a_stand_in_claude(tmp_path: Path) -> None:
    # The resume checks included: offered wait, the stand-in defers its call through the runner's
    # own hook and is carried on from its kept session (claude-code-resume task 8.2).
    bin_dir = tmp_path / "bin"
    claude_stand_in.install(
        bin_dir,
        fixture=claude_stand_in.fixture("success-with-tools"),
        wait_ms="200",
        defer='["wait", {"for": "1s"}]',
    )
    env = {"PATH": str(bin_dir), "CLAUDE_CONFIG_DIR": str(tmp_path / "config")}
    env.update(
        {
            n: os.environ[n]
            for n in ("COMSPEC", "PATHEXT", "TEMP", "TMP", "TMPDIR")
            if n in os.environ
        }
    )
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    results = _check(
        [sys.executable, "-m", "troupe_runner_claude_code"],
        {},
        workspace,
        RunLimits(start_timeout=10.0, cancel_grace=10.0, run_timeout=30.0),
        env,
    )
    assert {name: r.problem for name, r in results.items() if not r.passed} == {}
    assert len(results) == 12
    assert not list((tmp_path / "config").glob("projects/*/*"))


def test_the_ollama_runner_passes_every_check_given_a_runtime_naming_a_stand_in(
    tmp_path: Path,
) -> None:
    # Spec: ollama-runner, "The runner conforms to the contract" (local-model-runner task 8.3,
    # ollama-uses-runtime D7).
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    with ollama_stand_in.answering(count=20, delay=0.2) as fake:
        results = _check(
            [sys.executable, "-m", "troupe_runner_ollama"],
            {},
            workspace,
            RunLimits(start_timeout=10.0, cancel_grace=10.0, run_timeout=30.0),
            {},
            RunStartRuntime(name="test", endpoint=fake.url, model="fake", credential=False),
        )
    assert {name: r.problem for name, r in results.items() if not r.passed} == {}
    assert len(results) == 9 + len(RESUME_CHECKS)  # it accepts resume


def test_the_openai_style_runner_passes_every_check_given_a_runtime_naming_a_stand_in(
    tmp_path: Path,
) -> None:
    # Spec: openai-runner, "The runner conforms to the contract" (openai-style-runner 8.2).
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    key = "sk-conformance-0123456789"
    with openai_stand_in.serving([openai_stand_in.text_reply("Done.")] * 20, waits=True) as fake:
        runtime = RunStartRuntime(
            name="test", endpoint=fake.endpoint, model="fake-model", credential=True
        )
        results = asyncio.run(
            check_runner(
                RunnerCommand(
                    [sys.executable, "-m", "troupe_runner_openai"],
                    cwd=workspace,
                    env={"TROUPE_RUNTIME_CREDENTIAL": key},
                ),
                openai_stand_in.TEST_LIMITS,
                workspace=workspace,
                limits=RunLimits(start_timeout=10.0, cancel_grace=10.0, run_timeout=30.0),
                runtime=runtime,
                credential=key,
            )
        )
        assert fake.requests
        assert {r.headers["authorization"] for r in fake.requests} == {f"Bearer {key}"}
    assert {r.name: r.problem for r in results if not r.passed} == {}
    assert len(results) == 9 + len(RESUME_CHECKS)  # it accepts resume


def test_the_anthropic_runner_passes_every_check_given_a_runtime_naming_a_stand_in(
    tmp_path: Path,
) -> None:
    # Spec: anthropic-runner, "The runner conforms to the contract" (anthropic-runner task 12.2).
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    key = "sk-ant-conformance-0123456789"
    with anthropic_stand_in.serving(
        [anthropic_stand_in.text_reply("Done.")] * 20, waits=True
    ) as fake:
        runtime = RunStartRuntime(
            name="test", endpoint=fake.endpoint, model="fake-model", credential=True
        )
        results = asyncio.run(
            check_runner(
                RunnerCommand(
                    [sys.executable, "-m", "troupe_runner_anthropic"],
                    cwd=workspace,
                    env={"TROUPE_RUNTIME_CREDENTIAL": key},
                ),
                anthropic_stand_in.TEST_LIMITS,
                workspace=workspace,
                limits=RunLimits(start_timeout=10.0, cancel_grace=10.0, run_timeout=30.0),
                runtime=runtime,
                credential=key,
            )
        )
        assert fake.requests
        assert {r.headers["authorization"] for r in fake.requests} == {f"Bearer {key}"}
    assert {r.name: r.problem for r in results if not r.passed} == {}
    assert len(results) == 9 + len(RESUME_CHECKS)  # it accepts resume


def test_the_mistralrs_runner_passes_every_check_with_the_engine_stand_in(tmp_path: Path) -> None:
    # Spec: mistralrs-runner, "The runner conforms to the contract" (in-process-runner task 9.1).
    # Each check starts its own runner process, which reads the stand-in's script afresh; each
    # answer takes a moment, so the checks that cancel a run part-way find it running.
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    plugin = TESTS_ROOT.parents[2] / "plugins" / "runner-mistralrs"
    glob = {
        "id": "c",
        "type": "function",
        "function": {"name": "Glob", "arguments": '{"pattern": "*"}'},
    }

    def answer(message: dict[str, Any], finish: str) -> dict[str, Any]:
        return {
            "id": "1",
            "object": "chat.completion",
            "created": 0,
            "model": "mistralrs",
            "system_fingerprint": "local",
            "choices": [{"index": 0, "finish_reason": finish, "message": message}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 5, "total_tokens": 105},
            "delay": 0.3,
        }

    calls = [answer({"role": "assistant", "content": "", "tool_calls": [glob]}, "tool_calls")]
    done = answer({"role": "assistant", "content": "Done."}, "stop")
    script = tmp_path / "script.json"
    wait = {
        "id": "w",
        "type": "function",
        "function": {"name": "wait", "arguments": '{"for": "1s"}'},
    }
    waits = answer({"role": "assistant", "content": "", "tool_calls": [wait]}, "tool_calls")
    script.write_text(
        json.dumps({"responses": [*calls * 3, done], "whenWaitOffered": waits}), encoding="utf-8"
    )
    results = _check(
        [sys.executable, str(plugin / "tests" / "stand_in_runner.py")],
        {},
        workspace,
        RunLimits(start_timeout=10.0, cancel_grace=10.0, run_timeout=30.0),
        {"TROUPE_MISTRALRS_STAND_IN": str(script)},
        RunStartRuntime(
            name="mistralrs",
            model=str(
                plugin / "src" / "troupe_runner_mistralrs" / "check_model" / "stories260K.gguf"
            ),
            credential=False,
        ),
    )
    assert {name: r.problem for name, r in results.items() if not r.passed} == {}
    assert len(results) == 9 + len(RESUME_CHECKS)  # it accepts resume


# Requirement: Any conforming runner can be checked: init says how the runner applies the effects
# (declared-effects)


def test_a_runner_whose_init_doesnt_say_how_it_applies_the_effects_fails_the_whole_run_check(
    tmp_path: Path,
) -> None:
    results = _check([sys.executable, str(FAKE), "init-without-effects"], {}, tmp_path, EXPIRING)
    check = results["a whole run: init first, seq, result, shutdown"]
    assert not check.passed
    assert check.problem is not None
    assert "InitEvent" in check.problem
    assert "effects" in check.problem


def test_the_env_driven_check_passes_the_openai_runner_given_a_runtime_and_a_credential(
    tmp_path: Path,
) -> None:
    # #299's case: with no runtime, 6 of 9 checks fail, the runner naming no runtime (design D5).
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    with openai_stand_in.serving([openai_stand_in.text_reply("Done.")] * 20, waits=True) as fake:
        env = {
            RUNNER_VARIABLE: json.dumps([sys.executable, "-m", "troupe_runner_openai"]),
            OPTIONS_VARIABLE: json.dumps(openai_stand_in.TEST_LIMITS),
            RUNTIME_VARIABLE: json.dumps(
                {"name": "openai", "model": "fake-model", "credential": {"env": "MY_OPENAI_KEY"}}
            ),
            "TROUPE_RUNTIME_OPENAI_ENDPOINT": fake.endpoint,
            "MY_OPENAI_KEY": KEY,
        }
        results = _check_environment(
            env, workspace, RunLimits(start_timeout=10.0, cancel_grace=10.0, run_timeout=30.0)
        )
        assert fake.requests
        assert {r.headers["authorization"] for r in fake.requests} == {f"Bearer {KEY}"}
    assert {name: r.problem for name, r in results.items() if not r.passed} == {}
    assert len(results) == 9 + len(RESUME_CHECKS)  # it accepts resume
