"""perform with a pass-through list: the variables an actor's runs pass to their runner, how the
list resolves, what's refused before anything is recorded, what the run's start records, and the
values masked in everything troupe keeps (spec: run-runtime, policy, settings; env-passthrough
design D2-D9)."""

import json
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from perform_runtime_shared import _harness, _runner_commands
from perform_shared import configured, nothing_written
from runtesting import INIT, OK, Harness, request, script
from troupe.core.errors import TroupeError
from troupe.core.masking import MARKER
from troupe.core.runs.aggregate import STARTED

VENV = "/work/app/.venv"
TOKEN = "ghp_passthrough0123456789"  # noqa: S105 - a stand-in value, checked for where it's kept


def _start(harness: Harness, run_id: str) -> dict[str, Any]:
    [record] = [r for r in harness.stores[0].history(UUID(run_id)) if r.topic == STARTED]
    state: dict[str, Any] = json.loads(record.state)
    return state


def _records(harness: Harness, run_id: str) -> list[dict[str, Any]]:
    return [json.loads(r.state) for r in harness.stores[0].history(UUID(run_id))]


def _artifact(harness: Harness, ref: str) -> bytes:
    hex_ = ref.removeprefix("sha256:")
    path = harness.repo.path / ".troupe" / "local" / "artifacts" / "sha256" / hex_[:2] / hex_
    return path.read_bytes()


# Requirement: Perform passes a runner only the variables it is known to need


def test_a_listed_variable_reaches_the_runner_and_nothing_else_does(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    commands = _runner_commands(monkeypatch)
    unlisted = {"AWS_SECRET_ACCESS_KEY": "aws-0123456789"}  # a fake, never passed
    harness = _harness(tmp_path, VIRTUAL_ENV=VENV, **unlisted)
    harness.perform(request(script(INIT, OK), env=["VIRTUAL_ENV"]))
    [(command, _)] = commands
    assert dict(command.env) == {"VIRTUAL_ENV": VENV}


def test_a_listed_variable_that_is_empty_never_reaches_the_runner(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    commands = _runner_commands(monkeypatch)
    harness = _harness(tmp_path, GITHUB_TOKEN="")
    harness.perform(request(script(INIT, OK), env=["GITHUB_TOKEN"]))
    [(command, _)] = commands
    assert dict(command.env) == {}


# Requirement: An actor's pass-through list resolves by layer


def test_the_actor_s_list_wins_whole_over_the_theatre_s(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    commands = _runner_commands(monkeypatch)
    harness = _harness(tmp_path, VIRTUAL_ENV=VENV, GITHUB_TOKEN=TOKEN)
    result = harness.perform(
        request(script(INIT, OK), env=["VIRTUAL_ENV"], theatreEnv=["GITHUB_TOKEN", "VIRTUAL_ENV"])
    )
    [(command, _)] = commands
    assert dict(command.env) == {"VIRTUAL_ENV": VENV}
    assert _start(harness, result.run.run_id)["passthrough"]["source"] == "actor"


def test_the_theatre_s_list_when_the_actor_sets_none(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    commands = _runner_commands(monkeypatch)
    harness = _harness(tmp_path, GITHUB_TOKEN=TOKEN)
    result = harness.perform(request(script(INIT, OK), theatreEnv=["GITHUB_TOKEN"]))
    [(command, _)] = commands
    assert dict(command.env) == {"GITHUB_TOKEN": TOKEN}
    assert _start(harness, result.run.run_id)["passthrough"] == {
        "names": ["GITHUB_TOKEN"],
        "source": "theatre",
        "set_by": "theatre.env",
        "unset": [],
        "runner": [],
        "unmasked": [],
    }


def test_the_environment_s_list_and_its_record_when_config_overrides_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    commands = _runner_commands(monkeypatch)
    harness = _harness(
        tmp_path,
        TROUPE_SETTING_RUNNER_ENV="AWS_PROFILE",
        AWS_PROFILE="work-account",
        VIRTUAL_ENV=VENV,
    )
    first = harness.perform(request(script(INIT, OK)))
    second = harness.perform(request(script(INIT, OK), env=["VIRTUAL_ENV"]))
    assert [dict(command.env) for command, _ in commands] == [
        {"AWS_PROFILE": "work-account"},
        {"VIRTUAL_ENV": VENV},
    ]
    assert _start(harness, first.run.run_id)["passthrough"]["source"] == "env"
    assert _start(harness, second.run.run_id)["passthrough"]["env"] == ["AWS_PROFILE"]


def test_a_run_with_no_list_records_the_default(tmp_path: Path) -> None:
    harness = _harness(tmp_path)
    result = harness.perform(request(script(INIT, OK)))
    assert _start(harness, result.run.run_id)["passthrough"] == {
        "names": [],
        "source": "default",
        "unset": [],
        "runner": [],
        "unmasked": [],
    }


# Requirement: A pass-through list troupe can't honour is refused
# Requirement: A pass-through name policy doesn't allow is refused


@pytest.mark.parametrize(
    ("fields", "env", "code"),
    [
        pytest.param(
            {"env": ["TROUPE_POLICY_COMPACTION"]}, {}, "runner-env.reserved", id="reserved"
        ),
        pytest.param({"env": ["Path_Extra", "PATH_EXTRA"]}, {}, "runner-env.duplicate", id="twice"),
        pytest.param({"env": ["CI"]}, {"CI": "1"}, "runner-env.too-short", id="too short"),
        pytest.param(
            {"env": [{"name": "CI", "mask": False}]},
            {"CI": "1", "TROUPE_POLICY_ALLOW_UNMASKED_RUNNER_ENV": "false"},
            "policy.runner-env-unmasked",
            id="unmasked, which policy forbids",
        ),
        pytest.param(
            {"env": ["AWS_SECRET_ACCESS_KEY"]},
            {"TROUPE_POLICY_RUNNER_ENV_FORBIDDEN": "AWS_*"},
            "policy.runner-env-forbidden",
            id="forbidden",
        ),
        pytest.param(
            {"theatreEnv": ["GITHUB_TOKEN"]},
            {"TROUPE_POLICY_RUNNER_ENV_ALLOWED": "VIRTUAL_ENV"},
            "policy.runner-env-forbidden",
            id="not allowed",
        ),
        pytest.param(
            {"env": ["VIRTUAL_ENV"]},
            {"TROUPE_SETTING_RUNNER_ENV": "A,,B"},
            "settings.invalid-value",
            id="a malformed setting behind the actor's list",
        ),
        pytest.param(
            {"env": ["OPENAI_API_KEY"], "runtime": "openai", "model": "gpt-test"},
            {"OPENAI_API_KEY": "sk-0123456789abcdef"},
            "runner-env.credential",
            id="the credential's variable",
        ),
    ],
)
def test_a_refused_list_records_nothing_and_starts_no_runner(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fields: dict[str, Any],
    env: dict[str, str],
    code: str,
) -> None:
    commands = _runner_commands(monkeypatch)
    harness = _harness(tmp_path, **env)
    asked = request(script(INIT, OK), **fields)
    before = configured(harness, asked)
    with pytest.raises(TroupeError) as caught:
        harness.perform(asked)
    assert caught.value.code == code
    assert commands == []
    assert nothing_written(harness, before)
    shown = json.dumps(caught.value.to_data())
    for name, value in env.items():
        if not name.startswith("TROUPE_") and len(value) > 1:  # troupe's own rules are named
            assert value not in shown


# Requirement: A run's start records its pass-through list


def test_an_unset_name_is_recorded_announced_and_not_passed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    commands = _runner_commands(monkeypatch)
    harness = _harness(tmp_path, VIRTUAL_ENV=VENV)
    result = harness.perform(request(script(INIT, OK), env=["VIRTUAL_ENV", "GITHUB_TOKEN"]))
    [(command, _)] = commands
    assert dict(command.env) == {"VIRTUAL_ENV": VENV}
    started = _start(harness, result.run.run_id)
    assert started["passthrough"]["unset"] == ["GITHUB_TOKEN"]
    assert VENV not in json.dumps(started)
    notices = [
        r["notice"] for r in _records(harness, result.run.run_id) if r.get("notice") is not None
    ]
    [unset] = [n for n in notices if n["code"] == "run.passthrough-unset"]
    assert unset["details"] == {"names": ["GITHUB_TOKEN"], "setBy": "actors.tester.env"}


# Requirement: troupe masks passed values in everything it keeps from a run


def test_a_passed_value_is_masked_in_events_transcript_and_standard_error(tmp_path: Path) -> None:
    harness = _harness(tmp_path, GITHUB_TOKEN=TOKEN)
    log = {"event": {"type": "log", "level": "info", "message": f"token {TOKEN}"}}
    split = {"stderr": TOKEN[:9]}, {"wait": {"ms": 50}}, {"stderr": TOKEN[9:] + " after\n"}
    steps = (INIT, log, *split, {"transcript": json.dumps({"t": TOKEN})}, OK)
    result = harness.perform(request(script(*steps), env=["GITHUB_TOKEN"]))
    records = _records(harness, result.run.run_id)
    [logged] = [s["event"] for s in records if s.get("event", {}).get("type") == "log"]
    assert logged["message"] == f"token {MARKER}"
    [ended] = [record["outcome"] for record in records if "outcome" in record]  # Run.Ended's
    transcript = _artifact(harness, ended["transcript"])
    stderr = _artifact(harness, ended["stderr"])
    assert stderr == f"{MARKER} after\n".encode()
    for kept in (transcript, stderr, json.dumps(records).encode()):
        assert TOKEN.encode() not in kept
        assert TOKEN[:9].encode() not in kept
        assert TOKEN[9:].encode() not in kept


def test_two_passed_values_that_overlap_in_the_text_are_both_masked_whole(tmp_path: Path) -> None:
    first, second = "secret-AAAA1234", "1234-BBBB-token"
    harness = _harness(tmp_path, FIRST_VALUE=first, SECOND_VALUE=second)
    log = {"event": {"type": "log", "level": "info", "message": "secret-AAAA1234-BBBB-token"}}
    result = harness.perform(request(script(INIT, log, OK), env=["FIRST_VALUE", "SECOND_VALUE"]))
    records = _records(harness, result.run.run_id)
    [logged] = [s["event"] for s in records if s.get("event", {}).get("type") == "log"]
    assert logged["message"] == MARKER


# Requirement: A name listed with mask: false passes unmasked (owner decision on #754)


def test_a_name_listed_with_mask_false_reaches_the_runner_unmasked_and_is_recorded_so(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    commands = _runner_commands(monkeypatch)
    harness = _harness(tmp_path, CI="1", GITHUB_TOKEN=TOKEN)
    log = {"event": {"type": "log", "level": "info", "message": f"CI=1 token {TOKEN}"}}
    listed = [{"name": "CI", "mask": False}, "GITHUB_TOKEN"]
    result = harness.perform(request(script(INIT, log, OK), env=listed))
    [(command, _)] = commands
    assert dict(command.env) == {"CI": "1", "GITHUB_TOKEN": TOKEN}
    started = _start(harness, result.run.run_id)
    assert started["passthrough"]["unmasked"] == ["CI"]
    records = _records(harness, result.run.run_id)
    [logged] = [s["event"] for s in records if s.get("event", {}).get("type") == "log"]
    assert logged["message"] == f"CI=1 token {MARKER}"


# Requirement: A rehearsal shows the pass-through list


def test_a_rehearsal_shows_the_list_and_no_value(tmp_path: Path) -> None:
    harness = _harness(tmp_path, VIRTUAL_ENV=VENV)
    result = harness.perform_result(
        request(script(INIT, OK), rehearse=True, env=["VIRTUAL_ENV", "GITHUB_TOKEN"])
    )
    assert result.rehearsal is not None
    shown = result.to_data()
    assert result.rehearsal.passthrough is not None
    assert result.rehearsal.passthrough.to_data() == {
        "names": ["VIRTUAL_ENV", "GITHUB_TOKEN"],
        "source": "actor",
        "setBy": "actors.tester.env",
        "unset": ["GITHUB_TOKEN"],
        "runner": [],
        "unmasked": [],
    }
    assert VENV not in json.dumps(shown)


def test_a_rehearsal_refuses_what_perform_would(tmp_path: Path) -> None:
    harness = _harness(tmp_path)
    with pytest.raises(TroupeError) as caught:
        harness.perform_result(
            request(script(INIT, OK), rehearse=True, env=["TROUPE_POLICY_COMPACTION"])
        )
    assert caught.value.code == "runner-env.reserved"
