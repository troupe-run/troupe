"""Checking a source for a performance (spec: wait-for; wait-for design D2): which failures say the
pull request isn't there and which say the source couldn't answer, the subject the real checker
sends, what an answer is recorded as, and the fake source tests use."""

import asyncio
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

import pytest

from sourcetesting import FakeSource, failed, refused
from troupe.core.errors import TroupeError
from troupe.core.sources import host, observe
from troupe_plugin_sdk import source as s

NOW = datetime(2026, 12, 11, 10, 42, tzinfo=UTC)
TOKEN = "ghp_" + "a" * 36


# Which failures say the subject isn't there


@pytest.mark.parametrize("code", [s.SUBJECT_NOT_FOUND, s.REPO_UNKNOWN])
def test_a_source_that_can_t_find_the_pull_request_or_repository_is_the_subject(code: str) -> None:
    assert observe.kind_of(refused(code)) == "subject"


@pytest.mark.parametrize("code", ["source.no-remote", "source.unknown"])
def test_nothing_to_check_is_the_subject(code: str) -> None:
    assert observe.kind_of(failed(code)) == "subject"


@pytest.mark.parametrize(
    "code", [s.CREDENTIAL_REFUSED, s.UNAVAILABLE, s.UNSUPPORTED_TRANSITION, s.INVALID_PARAMS]
)
def test_a_source_that_refuses_for_any_other_reason_couldn_t_answer(code: str) -> None:
    assert observe.kind_of(refused(code)) == "operational"


@pytest.mark.parametrize(
    "code",
    [
        "source.timeout",
        "source.protocol-violation",
        "source.not-installed",
        "source.credential-invalid",
        "source.insecure-endpoint",
        "source.invalid-value",
    ],
)
def test_troupe_s_own_failures_to_ask_couldn_t_answer(code: str) -> None:
    assert observe.kind_of(failed(code)) == "operational"


# The real checker: the subject it sends, and failures as values


class _Checked:
    """``host.check`` replaced: what it was asked, answering ``answer``."""

    def __init__(self, answer: s.CheckResult | TroupeError) -> None:
        self.answer = answer
        self.params: list[s.CheckParams] = []
        self.credentials: list[str | None] = []

    async def __call__(
        self,
        name: str,
        endpoint: str,
        params: s.CheckParams,
        **given: Any,  # noqa: ANN401
    ) -> s.CheckResult:
        assert (name, endpoint) == ("github", "https://api.github.com")
        self.params.append(params)
        self.credentials.append(given["credential"])
        if isinstance(self.answer, TroupeError):
            raise self.answer
        return self.answer


MERGED = s.CheckResult.from_data(
    {
        "outcome": "reached",
        "subject": {"kind": "pull-request", "number": 12, "repo": "troupe-run/troupe"},
        "state": {"status": "merged", "observedAt": "2026-12-11T10:42:00Z"},
        "event": {"transition": "merged", "at": "2026-12-11T10:31:00Z", "by": {"name": "ada"}},
    }
)


def _check(
    monkeypatch: pytest.MonkeyPatch,
    asked: observe.Asked,
    answer: s.CheckResult | TroupeError = MERGED,
    *,
    remote: str | None = "https://ada:secret@github.com/troupe-run/troupe.git",
    env: Mapping[str, str] | None = None,
) -> tuple[observe.Checked, _Checked]:
    checked = _Checked(answer)
    monkeypatch.setattr(host, "check", checked)
    remotes = {"origin": remote} if remote is not None else {}
    made = observe.checker({}, env if env is not None else {"GITHUB_TOKEN": TOKEN}, remotes.get)
    return asyncio.run(made(asked)), checked


def test_a_named_repository_is_sent_as_the_subject(monkeypatch: pytest.MonkeyPatch) -> None:
    _, checked = _check(monkeypatch, observe.Asked("github", 12, "merged", "troupe-run/troupe"))
    [params] = checked.params
    assert params.subject.to_data() == {
        "kind": "pull-request",
        "number": 12,
        "repo": "troupe-run/troupe",
    }
    assert params.transition == "merged"
    assert checked.credentials == [TOKEN]


def test_without_a_repository_the_origin_remote_is_sent_without_its_user_info(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, checked = _check(monkeypatch, observe.Asked("github", 12, "merged"))
    [params] = checked.params
    assert params.subject.remote == "https://github.com/troupe-run/troupe.git"
    assert params.subject.repo is None


def test_the_last_observed_state_is_passed_on(monkeypatch: pytest.MonkeyPatch) -> None:
    last = {"status": "open", "observedAt": "2026-12-11T10:00:00Z"}
    _, checked = _check(monkeypatch, observe.Asked("github", 12, "closed", "o/n", last))
    [params] = checked.params
    assert params.last is not None
    assert params.last.to_data() == last


def test_an_answer_is_recorded_as_the_source_gave_it(monkeypatch: pytest.MonkeyPatch) -> None:
    found, _ = _check(monkeypatch, observe.Asked("github", 12, "merged", "troupe-run/troupe"))
    assert isinstance(found, observe.Observation)
    assert found.reached
    assert found.to_data() == {
        "source": "github",
        "outcome": "reached",
        "subject": {"kind": "pull-request", "number": 12, "repo": "troupe-run/troupe"},
        "transition": "merged",
        "state": {"status": "merged", "observedAt": "2026-12-11T10:42:00Z"},
        "event": {"transition": "merged", "at": "2026-12-11T10:31:00Z", "by": {"name": "ada"}},
    }
    assert observe.Observation.from_data(found.to_data()) == found


def test_no_origin_remote_is_a_subject_failure_and_nothing_is_started(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    found, checked = _check(monkeypatch, observe.Asked("github", 12, "merged"), remote=None)
    assert isinstance(found, observe.CheckFailed)
    assert (found.error.code, found.kind) == ("source.no-remote", "subject")
    assert checked.params == []


def test_a_source_s_refusal_comes_back_as_a_failure_not_raised(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    found, _ = _check(
        monkeypatch, observe.Asked("github", 99, "merged", "o/n"), refused(s.UNAVAILABLE)
    )
    assert isinstance(found, observe.CheckFailed)
    assert found.error.code == "source.refused"


def test_an_unknown_source_is_a_subject_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    found, checked = _check(monkeypatch, observe.Asked("gitlab", 12, "merged", "o/n"))
    assert isinstance(found, observe.CheckFailed)
    assert (found.error.code, found.kind) == ("source.unknown", "subject")
    assert checked.params == []


def test_a_malformed_credential_is_operational_and_nothing_is_started(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked = observe.Asked("github", 12, "merged", "o/n")
    found, checked = _check(monkeypatch, asked, env={"GITHUB_TOKEN": "a b"})
    assert isinstance(found, observe.CheckFailed)
    assert (found.error.code, found.kind) == ("source.credential-invalid", "operational")
    assert checked.params == []


# The fake source


def test_the_fake_source_answers_as_the_github_source_does() -> None:
    fake = FakeSource(clock=lambda: NOW)
    fake.open(12)
    open_ = fake.answer(observe.Asked("github", 12, "merged"))
    assert isinstance(open_, observe.Observation)
    assert (open_.outcome, open_.state) == (
        "not-yet",
        {"status": "open", "observedAt": "2026-12-11T10:42:00Z"},
    )
    fake.merge(12, "ada", "2026-12-11T10:31:00Z")
    merged = fake.answer(observe.Asked("github", 12, "merged"))
    assert isinstance(merged, observe.Observation)
    assert merged.event == {
        "transition": "merged",
        "at": "2026-12-11T10:31:00Z",
        "by": {"name": "ada"},
    }
    missing = fake.answer(observe.Asked("github", 99, "merged"))
    assert isinstance(missing, observe.CheckFailed)
    assert missing.kind == "subject"
