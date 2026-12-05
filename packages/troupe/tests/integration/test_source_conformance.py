"""The source conformance suite, run against stand-in sources (spec: source-protocol, "Any source
can be checked for conformance"; signal-sources design D12)."""

import asyncio
import sys
from pathlib import Path

import pytest

from troupe.core.sources import conformance, host
from troupe_plugin_sdk import source as s

TESTS_ROOT = next(p for p in Path(__file__).resolve().parents if p.name == "tests")
STAND_IN = TESTS_ROOT / "source_stand_in.py"
SECRET = "ghp-conformance-secret-0123456789"  # noqa: S105 - a stand-in value, checked for where it is masked
LIMITS = host.SourceLimits(start=5, check=2, shutdown=2)
SUBJECT = s.CheckParams(subject=s.Subject(number=1, repo="owner/repo"), transition="merged")


def _suite(mode: str, credential: str | None = None) -> dict[str, conformance.ConformanceCheck]:
    command = host.SourceCommand((sys.executable, str(STAND_IN), mode))
    checks = asyncio.run(
        conformance.check_source(
            command, "https://api.example.com", SUBJECT, credential=credential, limits=LIMITS
        )
    )
    return {check.name: check for check in checks}


def _failed(checks: dict[str, conformance.ConformanceCheck]) -> dict[str, str | None]:
    return {name: check.problem for name, check in checks.items() if not check.passed}


@pytest.mark.parametrize("mode", ["conforming", "merged-only"])
def test_a_conforming_source_passes_every_check(mode: str) -> None:
    checks = _suite(mode, SECRET)
    assert _failed(checks) == {}
    assert len(checks) == 9


def test_a_source_that_answers_a_second_handshake_fails_naming_it() -> None:
    failed = _failed(_suite("second-handshake"))
    problem = failed["second initialize refused"]
    assert problem is not None
    assert "second initialize" in problem
    assert "source.already-initialized" in problem


def test_a_source_that_names_a_transition_twice_fails_naming_the_handshakes_transitions() -> None:
    failed = _failed(_suite("merged-twice"))
    problem = failed["handshake: a version offered, transitions each named once"]
    assert problem is not None
    assert "handshake's transitions" in problem
    assert "merged" in problem


def test_a_source_that_never_answers_the_check_fails_that_check() -> None:
    failed = _failed(_suite("silent-check"))
    assert "a check's result" in failed


def test_a_source_that_echoes_its_credential_has_it_masked_in_the_problem() -> None:
    failed = _failed(_suite("echo-credential", SECRET))
    problem = failed["a check's result"]
    assert problem is not None
    assert SECRET not in problem
    assert "[credential]" in problem


def test_a_source_that_writes_much_to_stderr_passes() -> None:
    assert _failed(_suite("chatty-stderr")) == {}


def test_a_line_longer_than_the_limit_fails_that_check_naming_the_limit() -> None:
    command = host.SourceCommand((sys.executable, str(STAND_IN), "long-line"))
    limits = host.SourceLimits(start=5, check=2, shutdown=2, max_message_bytes=4096)
    checks = asyncio.run(
        conformance.check_source(command, "https://api.example.com", SUBJECT, limits=limits)
    )
    # The raw stand-in fails other checks too; the check's result is the one with the long line.
    problems = {check.name: check.problem for check in checks}
    assert problems["a check's result"] == "it wrote a line longer than 4096 bytes"


def test_an_empty_credential_is_offered_as_none() -> None:
    assert _failed(_suite("conforming", "")) == {}
