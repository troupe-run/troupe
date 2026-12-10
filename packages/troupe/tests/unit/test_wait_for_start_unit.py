"""wait-for's start from what its source answered, its output, and its event cue (spec: wait-for,
"wait-for is checked when its step starts", "Its output is what troupe saw, and the next step's
brief"; wait-for design D3, D4, D6, D7)."""

import zoneinfo
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest

from sourcetesting import FakeSource, PullRequest, failed, refused
from troupe.core import schemas
from troupe.core.notices import Notice
from troupe.core.sources.observe import CheckFailed, Observation
from troupe.core.tools import cues, wait_for
from troupe.core.tools import inputs as tools_inputs
from troupe_plugin_sdk import source as s
from troupe_plugin_sdk import values

NOW = datetime(2026, 12, 5, 10, 42, tzinfo=UTC)
PAUSED = "https://troupe.run/protocol/events/run-paused.schema.json"
NOTICE = "https://troupe.run/protocol/notice.schema.json"


def inputs(**given: object) -> Any:  # noqa: ANN401 - typed inputs, as recorded
    with_ = {"source": "github", "pr": 12, "transition": "merged"} | given
    return tools_inputs("wait-for", with_, NOW, lambda: zoneinfo.ZoneInfo("UTC"))


def context(observed: object) -> cues.ToolContext:
    return cues.ToolContext(
        NOW,
        lambda: zoneinfo.ZoneInfo("UTC"),
        None,
        "0193b0a2-7c3e-7b1a-9d2f-3a4b5c6d7e8f",
        observed=observed,  # type: ignore[arg-type]
    )


def source(**pulls: PullRequest) -> FakeSource:
    fake = FakeSource(lambda: NOW)
    fake.pulls = {pull.number: pull for pull in pulls.values()}
    return fake


def observe(fake: FakeSource, **given: object) -> object:
    return fake.answer(wait_for.asked(inputs(**given)))


def cue_errors(cue: cues.Cue) -> list[str]:
    paused = {
        "lineage": {},
        "timestamp": "2026-12-05T10:42:00.000000Z",
        "cue": cue.to_data(),
    }
    return [
        e.message
        for e in schemas.validator(PAUSED).iter_errors(paused)
        if e.path and e.path[0] == "cue"
    ]


def notice_errors(notice: Notice) -> list[str]:
    return [e.message for e in schemas.validator(NOTICE).iter_errors(notice.to_data())]


MERGED = PullRequest(12, "merged", merged=("2026-12-05T10:31:00Z", "ada"))


# design D3's table


def test_a_transition_already_reached_ends_the_step_with_what_troupe_saw() -> None:
    done = wait_for.start(inputs(), context(observe(source(pr=MERGED))))
    assert isinstance(done, cues.Done)
    assert done.output == {
        "pr": values.NumberValue(Decimal(12)),
        "repo": values.TextValue("troupe-run/troupe"),
        "transition": values.ChoiceValue(("merged",)),
        "at": values.DateTimeValue(datetime(2026, 12, 5, 10, 31, tzinfo=UTC)),
        "by": values.TextValue("ada"),
    }


def test_a_transition_not_yet_reached_pauses_on_an_event_cue_by_the_resolved_repository() -> None:
    paused = wait_for.start(inputs(), context(observe(source(pr=PullRequest(12)))))
    assert paused == cues.Pause(cues.EventCue("github", 12, "merged", "troupe-run/troupe"))
    assert cue_errors(paused.cue) == []


def test_a_source_that_couldnt_answer_pauses_unchecked_with_a_notice() -> None:
    fake = source()
    fake.failure = failed("source.timeout", "github didn't answer in 60s.", "Try again later.")
    paused = wait_for.start(inputs(), context(observe(fake)))
    assert isinstance(paused, cues.Pause)
    assert paused.cue == cues.EventCue("github", 12, "merged", None)
    assert paused.notice is not None
    assert paused.notice.code == "wait-for.not-checked"
    assert paused.notice.problem == (
        "github couldn't be asked about PR #12: github didn't answer in 60s."
    )
    assert paused.notice.fix == "Try again later. Then troupe resume checks it again."
    assert paused.notice.details == {"source": "github", "pr": 12, "error": "source.timeout"}
    assert notice_errors(paused.notice) == []
    assert cue_errors(paused.cue) == []


def test_a_pull_request_that_isnt_there_fails_the_step_naming_it_and_the_sources_problem() -> None:
    other = {"repo": "troupe-run/other"}
    found = wait_for.start(inputs(**other), context(observe(source(), **other)))
    assert isinstance(found, cues.Failed)
    notice = found.notice
    assert notice.code == "wait-for.no-such-pr"
    assert notice.problem == (
        "wait-for can't wait for PR #12 in troupe-run/other: The github source refused "
        "source/check: pull request #12 isn't in troupe-run/other"
    )
    assert notice.details == {
        "source": "github",
        "pr": 12,
        "repo": "troupe-run/other",
        "error": "source.refused",
        "sourceError": s.SUBJECT_NOT_FOUND,
    }
    assert notice_errors(notice) == []


@pytest.mark.parametrize(
    "error",
    [failed("source.no-remote"), failed("source.unknown"), refused(s.REPO_UNKNOWN)],
    ids=["no origin", "unknown source", "repository unknown"],
)
def test_every_subject_error_fails_the_step(error: Any) -> None:  # noqa: ANN401
    found = wait_for.start(inputs(), context(CheckFailed.of(error)))
    assert isinstance(found, cues.Failed)
    assert found.notice.code == "wait-for.no-such-pr"
    assert notice_errors(found.notice) == []


@pytest.mark.parametrize(
    "error",
    [
        failed("source.not-installed"),
        failed("source.credential-invalid"),
        failed("source.protocol-violation"),
        refused(s.UNSUPPORTED_TRANSITION),
    ],
)
def test_every_operational_error_leaves_the_step_waiting(error: Any) -> None:  # noqa: ANN401
    found = wait_for.start(inputs(), context(CheckFailed.of(error)))
    assert isinstance(found, cues.Pause)
    assert found.notice is not None
    assert found.notice.code == "wait-for.not-checked"


def test_a_start_with_nothing_observed_is_a_fault() -> None:
    with pytest.raises(ValueError, match="once the source has been asked"):
        wait_for.start(inputs(), context(None))


# design D6: each transition's output


@pytest.mark.parametrize("transition", ["opened", "merged", "closed", "ready"])
def test_each_transition_reached_outputs_when_and_who_by(transition: str) -> None:
    pull = PullRequest(
        12,
        "closed" if transition == "closed" else "merged",
        created=("2026-12-05T08:00:00Z", "writer"),
        merged=("2026-12-05T10:31:00Z", "ada") if transition == "merged" else None,
        closed=("2026-12-05T10:31:00Z", "ada") if transition == "closed" else None,
        ready=("2026-12-05T10:31:00Z", "ada") if transition == "ready" else None,
    )
    done = wait_for.start(
        inputs(transition=transition), context(observe(source(pr=pull), transition=transition))
    )
    assert isinstance(done, cues.Done)
    assert done.output["transition"] == values.ChoiceValue((transition,))
    at = datetime(
        2026,
        12,
        5,
        8 if transition == "opened" else 10,
        0 if transition == "opened" else 31,
        tzinfo=UTC,
    )
    assert done.output["at"] == values.DateTimeValue(at)
    assert done.output["by"] == values.TextValue("writer" if transition == "opened" else "ada")
    assert "reasons" not in done.output


def test_blocked_outputs_its_reasons_when_it_was_seen_and_no_by() -> None:
    pull = PullRequest(12, blocked_by=["conflict", "failing-check"])
    done = wait_for.start(
        inputs(transition="blocked"), context(observe(source(pr=pull), transition="blocked"))
    )
    assert isinstance(done, cues.Done)
    assert done.output["reasons"] == values.ChoiceValue(("conflict", "failing-check"))
    assert done.output["at"] == values.DateTimeValue(NOW)
    assert "by" not in done.output


def test_an_event_the_host_names_nobody_for_has_no_by() -> None:
    observed = Observation(
        "github",
        "reached",
        {"kind": "pull-request", "number": 12, "repo": "o/n"},
        "merged",
        {"status": "merged", "observedAt": "2026-12-05T10:42:00Z"},
        {"transition": "merged", "at": "2026-12-05T21:31:00+11:00"},
    )
    found = wait_for.output(observed)
    assert "by" not in found
    assert found["at"] == values.DateTimeValue(datetime(2026, 12, 5, 10, 31, tzinfo=UTC))


def test_an_output_is_made_only_from_a_transition_reached() -> None:
    observed = Observation(
        "github",
        "not-yet",
        {"kind": "pull-request", "number": 12, "repo": "o/n"},
        "merged",
        {"status": "open", "observedAt": "2026-12-05T10:42:00Z"},
    )
    with pytest.raises(ValueError, match="transition reached"):
        wait_for.output(observed)


# design D4: the event cue


def test_an_event_cue_reads_back_as_recorded() -> None:
    for cue in (
        cues.EventCue("github", 12, "merged", "troupe-run/troupe"),
        cues.EventCue("github", 7, "blocked"),
    ):
        assert cues.read_cue(cue.to_data()) == cue
        assert cue_errors(cue) == []


def test_an_event_cue_is_recorded_with_its_subject() -> None:
    assert cues.EventCue("github", 12, "merged", "o/n").to_data() == {
        "kind": "event",
        "source": "github",
        "subject": {"kind": "pull-request", "number": 12, "repo": "o/n"},
        "transition": "merged",
    }


def test_an_event_cue_without_a_subject_isnt_read() -> None:
    with pytest.raises(ValueError, match="holds its subject"):
        cues.read_cue({"kind": "event", "source": "github", "transition": "merged"})


def test_the_schema_refuses_an_event_cue_that_takes_a_recommendation_on_timeout() -> None:
    data = cues.EventCue("github", 12, "merged").to_data() | {
        "limit": {
            "timeout": 60,
            "timeoutSource": "step",
            "until": "2026-12-05T10:43:00+00:00",
            "onTimeout": "recommendation",
            "onTimeoutSource": "step",
        }
    }
    paused = {"lineage": {}, "timestamp": "2026-12-05T10:42:00.000000Z", "cue": data}
    assert any(e.path and e.path[0] == "cue" for e in schemas.validator(PAUSED).iter_errors(paused))


def test_each_transition_has_its_phrase_and_its_words() -> None:
    assert set(wait_for.PHRASES) == set(wait_for.SAID) == set(s.Transition.__args__)  # type: ignore[attr-defined]
