"""The brief the step after a wait-for reads: what troupe saw, in a sentence naming the pull
request, the transition, who and when, in UTC (spec: wait-for, "wait-for's output is typed and is
the next step's brief"; wait-for design D6). The outputs are made as a step's are, from a fake
source's answer."""

import zoneinfo
from datetime import UTC, datetime

import pytest

from sourcetesting import FakeSource, PullRequest
from troupe.core.runs.briefs import ToolBrief
from troupe.core.sources.observe import Observation
from troupe.core.tools import inputs, running, wait_for

NOW = datetime(2026, 12, 5, 10, 42, tzinfo=UTC)
AT = ("2026-12-05T10:31:00Z", "ada")


def said(pull: PullRequest, transition: str) -> str:
    fake = FakeSource(lambda: NOW)
    fake.pulls = {pull.number: pull}
    given = {"source": "github", "pr": pull.number, "transition": transition}
    asked = wait_for.asked(inputs("wait-for", given, NOW, lambda: zoneinfo.ZoneInfo("UTC")))
    observed = fake.answer(asked)
    assert isinstance(observed, Observation)
    output = running.output_data(wait_for.output(observed))
    return ToolBrief({"pr": {"type": "number", "value": pull.number}}, output).said()


def test_the_issues_example_merged_by_ada_at_10_31() -> None:
    assert said(PullRequest(12, "merged", merged=AT), "merged") == (
        "PR #12 merged by ada at 10:31 UTC on 2026-12-05."
    )


@pytest.mark.parametrize(
    ("pull", "transition", "expected"),
    [
        (PullRequest(12, "open", created=AT), "opened", "PR #12 opened by ada at 10:31 UTC"),
        (PullRequest(12, "open", ready=AT), "ready", "PR #12 marked ready by ada at 10:31 UTC"),
        (PullRequest(12, "closed", closed=AT), "closed", "PR #12 closed by ada at 10:31 UTC"),
    ],
    ids=["opened", "ready", "closed"],
)
def test_each_transition_is_said_with_who_and_when(
    pull: PullRequest, transition: str, expected: str
) -> None:
    assert said(pull, transition) == f"{expected} on 2026-12-05."


def test_blocked_is_seen_when_checked_with_its_reasons_and_no_one() -> None:
    pull = PullRequest(12, "open", blocked_by=["conflict", "failing-check"])
    assert said(pull, "blocked") == (
        "PR #12 seen blocked at 10:42 UTC on 2026-12-05: conflict, failing-check."
    )


def test_a_transition_the_host_names_no_one_for_has_no_by() -> None:
    observed = Observation(
        source="github",
        outcome="reached",
        subject={"kind": "pull-request", "number": 12, "repo": "troupe-run/troupe"},
        transition="merged",
        state={"status": "merged", "observedAt": "2026-12-05T10:42:00Z"},
        event={"transition": "merged", "at": "2026-12-05T10:31:00Z"},
    )
    output = running.output_data(wait_for.output(observed))
    assert ToolBrief({}, output).said() == "PR #12 merged at 10:31 UTC on 2026-12-05."


def test_a_wait_s_brief_is_unchanged() -> None:
    output = {
        "for": {"type": "duration", "value": 600},
        "due": {"type": "datetime", "value": "2026-12-05T10:52:00+00:00"},
        "resumed": {"type": "datetime", "value": "2026-12-05T10:52:00+00:00"},
        "early": {"type": "yes-no", "value": "no"},
    }
    pause = {"cue": {"kind": "time", "until": "2026-12-05T10:52:00+00:00"}}
    assert ToolBrief({}, output, pause).said().startswith("Due ")
