"""What each transition means on GitHub, against canned GraphQL answers (spec: github-source;
signal-sources design D4, D5)."""

from typing import Any

import pytest

from graphql_stand_in import (
    CREATED,
    check_run,
    checks,
    checks_page,
    data,
    event,
    pull_request,
    status,
)
from troupe_plugin_sdk import source as s
from troupe_source_github.repository import Repository
from troupe_source_github.transitions import CONTEXTS_PAGE, MAX_CHECK_PAGES, answer

NOW = "2026-12-05T10:10:00Z"
REPO = Repository("owner", "repo")


def _ask(
    transition: s.Transition, pull: dict[str, Any] | None, last: s.State | None = None
) -> s.CheckResult:
    params = s.CheckParams(
        subject=s.Subject(number=12, repo="owner/repo"), transition=transition, last=last
    )
    result = answer(params, REPO, data(pull), NOW)
    s.CheckResult.from_data(result.to_data())  # every answer keeps the contract
    return result


def _draft_at(observed_at: str) -> s.State:
    return s.State(status="draft", observed_at=observed_at)


# Requirement: Each transition means what GitHub shows


def test_merged_is_reached_with_githubs_time_and_merger() -> None:
    pull = pull_request(
        state="MERGED", merged=True, mergedAt="2026-12-05T10:31:00Z", mergedBy={"login": "ada"}
    )
    result = _ask("merged", pull)
    assert result.outcome == "reached"
    assert result.event == s.Event(
        transition="merged", at="2026-12-05T10:31:00Z", by=s.Actor("ada")
    )
    assert result.state == s.State(status="merged", observed_at=NOW)
    assert result.subject == s.ResolvedSubject(number=12, repo="owner/repo")


def test_an_open_pull_request_isnt_merged_yet() -> None:
    result = _ask("merged", pull_request())
    assert result.outcome == "not-yet"
    assert result.state.status == "open"


def test_opened_is_reached_when_it_was_created_by_its_author() -> None:
    result = _ask("opened", pull_request(isDraft=True))
    assert result.event == s.Event(transition="opened", at=CREATED, by=s.Actor("grace"))


def test_a_deleted_author_is_named_by_nobody() -> None:
    result = _ask("opened", pull_request(author=None))
    assert result.event is not None
    assert result.event.by is None


def test_a_draft_that_never_left_draft_isnt_ready_yet() -> None:
    result = _ask("ready", pull_request(isDraft=True))
    assert result.outcome == "not-yet"
    assert result.state.status == "draft"


def test_a_pull_request_never_a_draft_is_ready_from_when_it_was_opened_by_its_author() -> None:
    result = _ask("ready", pull_request())
    assert result.event == s.Event(transition="ready", at=CREATED, by=s.Actor("grace"))


def test_a_draft_closed_without_leaving_draft_isnt_ready() -> None:
    pull = pull_request(isDraft=True, state="CLOSED", closedAt="2026-12-05T10:00:00Z")
    result = _ask("ready", pull)
    assert result.outcome == "not-yet"
    assert result.state.status == "closed"


def test_a_closed_draft_that_was_ready_since_the_last_check_is_ready() -> None:
    pull = pull_request(
        isDraft=True,
        state="CLOSED",
        closedAt="2026-12-05T10:07:00Z",
        readyEvents=event("2026-12-05T10:05:00Z"),
    )
    result = _ask("ready", pull, last=_draft_at("2026-12-05T10:00:00Z"))
    assert result.event is not None
    assert result.event.at == "2026-12-05T10:05:00Z"


def test_ready_is_the_last_ready_for_review_event() -> None:
    result = _ask("ready", pull_request(readyEvents=event("2026-12-05T09:30:00Z", "ada")))
    assert result.event == s.Event(transition="ready", at="2026-12-05T09:30:00Z", by=s.Actor("ada"))


def test_closed_without_merging_is_reached_at_the_last_close_event() -> None:
    pull = pull_request(
        state="CLOSED", closedAt="2026-12-05T10:00:00Z", closeEvents=event("2026-12-05T10:00:00Z")
    )
    result = _ask("closed", pull)
    assert result.event == s.Event(
        transition="closed", at="2026-12-05T10:00:00Z", by=s.Actor("ada")
    )
    assert result.state.status == "closed"


def test_closed_after_merging_isnt_reached() -> None:
    pull = pull_request(
        state="MERGED",
        merged=True,
        mergedAt="2026-12-05T10:31:00Z",
        mergedBy={"login": "ada"},
        closedAt="2026-12-05T10:31:00Z",
        closeEvents=event("2026-12-05T10:31:00Z"),
    )
    result = _ask("closed", pull, last=s.State(status="open", observed_at="2026-12-05T10:00:00Z"))
    assert result.outcome == "not-yet"
    assert result.state.status == "merged"


def test_a_merged_pull_requests_state_isnt_blocked() -> None:
    pull = pull_request(state="MERGED", merged=True, mergedAt=NOW, mergeable="CONFLICTING")
    assert _ask("merged", pull).state.blocked_by is None


# Requirement: A transition undone between checks is still reached


def test_ready_then_back_to_draft_since_the_last_check_is_ready() -> None:
    pull = pull_request(isDraft=True, readyEvents=event("2026-12-05T10:05:00Z"))
    result = _ask("ready", pull, last=_draft_at("2026-12-05T10:00:00Z"))
    assert result.outcome == "reached"
    assert result.event is not None
    assert result.event.at == "2026-12-05T10:05:00Z"
    assert result.state.status == "draft"


def test_ready_and_back_before_the_last_check_isnt_ready() -> None:
    pull = pull_request(isDraft=True, readyEvents=event("2026-12-05T09:55:00Z"))
    assert _ask("ready", pull, last=_draft_at("2026-12-05T10:00:00Z")).outcome == "not-yet"


def test_ready_and_back_with_no_last_state_isnt_ready() -> None:
    pull = pull_request(isDraft=True, readyEvents=event("2026-12-05T10:05:00Z"))
    assert _ask("ready", pull).outcome == "not-yet"


def test_closed_then_reopened_since_the_last_check_is_closed() -> None:
    pull = pull_request(closeEvents=event("2026-12-05T10:05:00Z", "linus"))
    last = s.State(status="open", observed_at="2026-12-05T10:00:00Z")
    result = _ask("closed", pull, last=last)
    assert result.event == s.Event(
        transition="closed", at="2026-12-05T10:05:00Z", by=s.Actor("linus")
    )
    assert result.state.status == "open"


def test_closed_and_reopened_before_the_last_check_isnt_closed() -> None:
    pull = pull_request(closeEvents=event("2026-12-05T09:00:00Z"))
    last = s.State(status="open", observed_at="2026-12-05T10:00:00Z")
    assert _ask("closed", pull, last=last).outcome == "not-yet"


# Requirement: Blocked means GitHub won't merge it for one of three reasons


@pytest.mark.parametrize(
    "context",
    [
        check_run("FAILURE", required=True),
        check_run("TIMED_OUT", required=True),
        check_run("STARTUP_FAILURE", required=True),
        status("ERROR", required=True),
        status("FAILURE", required=True),
    ],
)
def test_a_failing_required_check_is_blocked(context: dict[str, Any]) -> None:
    result = _ask("blocked", pull_request(commits=checks(context)))
    assert result.event == s.Event(transition="blocked", reasons=["failing-check"])
    assert result.state.blocked_by == ["failing-check"]


def test_a_failing_check_that_isnt_required_isnt_blocked() -> None:
    result = _ask("blocked", pull_request(commits=checks(check_run("FAILURE", required=False))))
    assert result.outcome == "not-yet"
    assert result.state.blocked_by is None


@pytest.mark.parametrize(
    "context", [check_run(None, required=True), status("PENDING", required=True)]
)
def test_a_pending_required_check_isnt_blocked(context: dict[str, Any]) -> None:
    assert _ask("blocked", pull_request(commits=checks(context))).outcome == "not-yet"


def test_more_checks_than_one_page_is_unavailable_rather_than_a_guess() -> None:
    page = checks_page([check_run("SUCCESS", required=True)], more=True)
    with pytest.raises(s.SourceError) as error:
        _ask("blocked", pull_request(commits=page))
    assert error.value.code == s.UNAVAILABLE
    assert f"more than {CONTEXTS_PAGE * MAX_CHECK_PAGES} checks" in error.value.problem


def test_a_conflict_is_blocked() -> None:
    result = _ask("blocked", pull_request(mergeable="CONFLICTING"))
    assert result.event == s.Event(transition="blocked", reasons=["conflict"])


@pytest.mark.parametrize("decision", ["REVIEW_REQUIRED", "CHANGES_REQUESTED"])
def test_a_missing_review_is_blocked(decision: str) -> None:
    result = _ask("blocked", pull_request(reviewDecision=decision))
    assert result.event == s.Event(transition="blocked", reasons=["missing-review"])


def test_every_reason_is_listed() -> None:
    pull = pull_request(
        isDraft=True,
        mergeable="CONFLICTING",
        reviewDecision="CHANGES_REQUESTED",
        commits=checks(check_run("FAILURE", required=True)),
    )
    result = _ask("blocked", pull)
    assert result.state == s.State(
        status="draft",
        observed_at=NOW,
        blocked_by=["conflict", "failing-check", "missing-review"],
    )


@pytest.mark.parametrize("mergeable", ["UNKNOWN", "MERGEABLE"])
def test_anything_else_isnt_blocked(mergeable: str) -> None:
    assert _ask(
        "blocked", pull_request(mergeable=mergeable, reviewDecision="APPROVED")
    ).outcome == ("not-yet")


def test_a_closed_pull_request_isnt_blocked() -> None:
    pull = pull_request(state="CLOSED", mergeable="CONFLICTING", closedAt=NOW)
    assert _ask("blocked", pull).outcome == "not-yet"


# Requirement: GitHub's failures map to the contract's errors


def test_no_such_pull_request_is_subject_not_found() -> None:
    with pytest.raises(s.SourceError) as error:
        _ask("merged", None)
    assert error.value.code == s.SUBJECT_NOT_FOUND


def test_no_such_repository_is_subject_not_found() -> None:
    params = s.CheckParams(subject=s.Subject(number=12, repo="owner/repo"), transition="merged")
    with pytest.raises(s.SourceError) as error:
        answer(params, REPO, {"repository": None}, NOW)
    assert error.value.code == s.SUBJECT_NOT_FOUND


@pytest.mark.parametrize("field", ["isDraft", "state", "createdAt", "mergeable", "commits"])
def test_an_answer_missing_a_field_is_unavailable_naming_it(field: str) -> None:
    pull = pull_request()
    del pull[field]
    with pytest.raises(s.SourceError) as error:
        _ask("blocked", pull)
    assert error.value.code == s.UNAVAILABLE
    assert field in error.value.problem


@pytest.mark.parametrize(
    ("field", "value"),
    [("isDraft", "no"), ("merged", 0), ("createdAt", "yesterday"), ("state", "LOCKED")],
)
def test_an_answer_with_a_field_of_the_wrong_kind_is_unavailable(field: str, value: object) -> None:
    with pytest.raises(s.SourceError) as error:
        _ask("merged", pull_request(**{field: value}))
    assert error.value.code == s.UNAVAILABLE
