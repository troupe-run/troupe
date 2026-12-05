"""Checking a source in one call, against stand-in sources that keep the contract and that break
it on purpose (spec: source-protocol, "troupe checks a source in one call" and "troupe refuses a
source that breaks the contract"; sources, "A source's credential appears nowhere troupe writes";
signal-sources design D8)."""

import asyncio
import json
import sys
from pathlib import Path
from typing import Any

import pytest

from protocol_schemas import check_error
from source_schemas import validate_exchange
from troupe.core.errors import TroupeError
from troupe.core.sources import host
from troupe_plugin_sdk import source as s

TESTS_ROOT = next(p for p in Path(__file__).resolve().parents if p.name == "tests")
STAND_IN = TESTS_ROOT / "source_stand_in.py"
SECRET = "ghp-stand-in-secret-0123456789"  # noqa: S105 - a stand-in value, checked for where it is masked
FAST = host.SourceLimits(start=10, check=1.5, shutdown=1.5)
MERGED = s.CheckParams(subject=s.Subject(number=1, repo="owner/repo"), transition="merged")


def _check(
    mode: str,
    params: s.CheckParams = MERGED,
    *,
    credential: str | None = None,
    environment: dict[str, str] | None = None,
    limits: host.SourceLimits = FAST,
) -> tuple[s.CheckResult, list[dict[str, Any]], list[dict[str, Any]]]:
    sent: list[dict[str, Any]] = []
    received: list[dict[str, Any]] = []

    def on_message(direction: str, message: Any) -> None:  # noqa: ANN401 - a decoded message
        (sent if direction == "sent" else received).append(dict(message))

    command = host.SourceCommand((sys.executable, str(STAND_IN), mode), environment or {})
    result = asyncio.run(
        host.check(
            "stand-in",
            "https://api.example.com",
            params,
            command=command,
            credential=credential,
            limits=limits,
            on_message=on_message,
        )
    )
    return result, sent, received


def _refused(mode: str, **kwargs: Any) -> TroupeError:  # noqa: ANN401 - _check's options
    with pytest.raises(TroupeError) as error:
        _check(mode, **kwargs)
    check_error(error.value.to_data())
    return error.value


# Requirement: troupe checks a source in one call


def test_a_conforming_source_answers_the_event() -> None:
    result, sent, received = _check("conforming", credential=SECRET)
    assert result.outcome == "reached"
    assert result.event is not None
    assert result.event.transition == "merged"
    assert [m["method"] for m in sent] == ["initialize", "source/check", "shutdown"]
    validate_exchange(sent, received)


def test_troupe_offers_exactly_version_0() -> None:
    _, sent, _ = _check("conforming")
    assert sent[0]["params"]["protocolVersions"] == [0]


def test_the_handshake_says_whether_theres_a_credential() -> None:
    _, with_one, _ = _check("conforming", credential=SECRET)
    _, without, _ = _check("conforming")
    assert with_one[0]["params"]["connection"] == {
        "endpoint": "https://api.example.com",
        "credential": True,
    }
    assert without[0]["params"]["connection"]["credential"] is False


def test_not_yet_is_answered_with_the_state() -> None:
    params = s.CheckParams(
        subject=s.Subject(number=2, remote="https://x/y.git"), transition="merged"
    )
    result, _, _ = _check("conforming", params)
    assert result.outcome == "not-yet"
    assert result.state.status == "open"
    assert result.subject.repo == "stand-in/repo"


def test_no_message_holds_the_credential() -> None:
    _, sent, received = _check("conforming", credential=SECRET)
    assert SECRET not in json.dumps([sent, received])


def test_the_source_gets_the_credential_and_its_named_variables_and_nothing_else() -> None:
    error = _refused(
        "record-environment", credential=SECRET, environment={"HTTPS_PROXY": "http://proxy:1"}
    )
    names = set(error.problem.split("environment: ", 1)[1].split())
    assert {"TROUPE_SOURCE_CREDENTIAL", "HTTPS_PROXY"} <= names
    assert "GITHUB_TOKEN" not in names
    assert "HOME" not in names


def test_a_source_that_never_answers_the_check_is_stopped_and_refused() -> None:
    error = _refused("silent-check")
    assert error.code == "source.timeout"
    assert error.details == {"source": "stand-in", "step": "source/check", "seconds": FAST.check}
    assert "source/check" in error.problem


def test_a_source_that_doesnt_exit_after_shutdown_is_stopped_and_refused() -> None:
    error = _refused("never-exits")
    assert error.code == "source.timeout"
    assert error.details is not None
    assert error.details["step"] == "shutdown"


def test_a_command_that_cant_be_found_is_not_installed() -> None:
    command = host.SourceCommand(("troupe-no-such-source-command",), {}, "troupe_no_such")
    with pytest.raises(TroupeError) as error:
        asyncio.run(host.check("stand-in", "https://x", MERGED, command=command, credential=None))
    assert error.value.code == "source.not-installed"
    check_error(error.value.to_data())


# Requirement: troupe refuses a source that breaks the contract


def test_a_result_with_no_state_is_a_violation_naming_state() -> None:
    error = _refused("no-state")
    assert error.code == "source.protocol-violation"
    assert "state" in error.problem


def test_a_source_error_answer_is_refused_carrying_it() -> None:
    error = _refused("not-found")
    assert error.code == "source.refused"
    assert error.details is not None
    assert error.details["error"]["code"] == "source.subject-not-found"


def test_a_source_that_echoes_the_credential_has_it_masked() -> None:
    error = _refused("echo-credential", credential=SECRET)
    assert error.code == "source.refused"
    assert SECRET not in json.dumps(error.to_data())
    assert "[credential]" in error.details["error"]["problem"]


def test_a_source_that_exits_before_answering_is_a_violation_quoting_its_stderr() -> None:
    error = _refused("exit-early")
    assert error.code == "source.protocol-violation"
    assert "initialize" in error.problem
    assert "something went wrong before the handshake" in error.problem


def test_a_notification_from_a_source_is_a_violation() -> None:
    error = _refused("notifies")
    assert error.code == "source.protocol-violation"
    assert "source/progress" in error.problem


def test_an_event_for_another_transition_is_a_violation() -> None:
    error = _refused("wrong-transition")
    assert error.code == "source.protocol-violation"
    assert "'closed'" in error.problem


def test_a_source_error_with_details_its_code_doesnt_have_is_a_violation() -> None:
    error = _refused("bad-details")
    assert error.code == "source.protocol-violation"
    assert "details" in error.problem


def test_a_source_that_writes_much_to_stderr_is_still_answered() -> None:
    result, _, _ = _check("chatty-stderr")
    assert result.outcome == "reached"


def test_a_credential_cut_at_the_start_of_the_stderr_tail_is_not_quoted() -> None:
    error = _refused("split-credential-in-stderr", credential=SECRET)
    assert error.code == "source.protocol-violation"
    assert "[credential]" in error.problem
    assert SECRET[-10:] not in error.problem
