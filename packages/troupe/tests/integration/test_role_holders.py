"""Answering for a role, in process against a real git theatre: someone who doesn't hold a
question's role answers only with --override, and the record says whether the actor held
it (spec: questions, "Answering for a role you don't hold needs --override", "An agent can't answer
a question", "Answering can be rehearsed", "The question and its answer are events with lineage",
"Logs show the question and its answer"; landing-check, "Anyone may settle a landing conflict,
recorded for director"; role-holders design D2 to D6; remove-gates design D5)."""

from pathlib import Path
from typing import Any

import pytest

from configrecording import record_change
from flowtesting import actor, events, flow, run_flow, settle
from gitrepo import Repo
from run_workspaces_shared import Recording, write
from runtesting import ALLOW, INIT, OK, Harness, committed
from storetesting import git_service
from troupe.cli.render import render_run
from troupe.core.client import messages as m
from troupe.core.config.projection import flush
from troupe.core.config.stream import read as read_config
from troupe.core.errors import TroupeError
from troupe.core.runs.answer import answer
from troupe.core.runs.changes import accept, discard
from troupe.core.runs.queries import status

ADA = {"TROUPE_ACTOR": "human:ada@example.com", **ALLOW}
SAM = {"TROUPE_ACTOR": "human:sam@example.com", **ALLOW}
BOB = {"TROUPE_ACTOR": "human:bob@example.com", **ALLOW}
AGENT = {"TROUPE_ACTOR": "agent:bot", **ALLOW}
QA = {"description": "Checks behaviour before release"}
PEOPLE = {
    "ada": {"emails": ["ada@example.com"], "roles": ["director"]},
    "sam": {"emails": ["sam@example.com"], "roles": ["qa"]},
}
SHIP = {
    "headline": "Ship the writer's change?",
    "synopsis": "writer changed the CLI's flags.",
    "answer": {"type": "yes-no"},
}


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


def _set(repo: Repo, *operations: tuple[list[str], object]) -> None:
    store = git_service(repo, env=ADA)
    record_change(store, list(operations))
    flush(repo.path, read_config(store).config, {})


def _people(repo: Repo, people: dict[str, Any] = PEOPLE) -> None:
    """qa declared, and ``people`` (by default ada holding director, and sam holding qa)."""
    _set(repo, (["roles", "qa"], QA), *((["people", handle], p) for handle, p in people.items()))


def _refused(made: Harness, handler: Any, request: Any) -> TroupeError:  # noqa: ANN401
    with pytest.raises(TroupeError) as caught:
        settle(made, handler, request)
    return caught.value


# Questions


def _asking(repo: Repo, to: str = "qa", *, people: bool = True) -> tuple[Harness, str, str]:
    """A flow of writer, then an ask for ``to``: the harness (ada's), the performance and the ask
    run."""
    made = Harness(repo, env=ADA)
    if people:
        _people(repo)
    else:
        _set(repo, (["roles", "qa"], QA))
    actor(made, "writer", INIT, OK)
    flow(made, "release", [{"actor": "writer"}, {"tool": "ask", "with": {**SHIP, "to": to}}])
    asked = run_flow(made, "release")
    return made, asked.performance_id, asked.run_id


def _answering(perf: str, **fields: Any) -> m.AnswerRequest:  # noqa: ANN401
    return m.AnswerRequest.from_data({"run": perf[:8], "value": "yes", "reason": "ok", **fields})


def _answered(made: Harness, run: str) -> dict[str, Any]:
    [answered] = [state for topic, state in events(made, run) if topic == "Run.Answered"]
    return answered


def _still_asking(made: Harness, run: str) -> None:
    assert "Run.Answered" not in [topic for topic, _ in events(made, run)]


def test_answering_a_question_for_a_role_you_dont_hold_is_refused_naming_its_holders(
    repo: Repo,
) -> None:
    made, perf, run = _asking(repo)
    error = _refused(made, answer, _answering(perf))
    assert error.code == "question.not-held"
    assert error.details == {"role": "qa", "holders": ["sam"]}
    assert error.problem == f"{perf[:8]} is for qa (held by sam); you don't hold qa."
    assert "--override" in error.fix
    _still_asking(made, run)


def test_answering_anyway_records_the_role_not_held_beside_the_person(repo: Repo) -> None:
    made, perf, run = _asking(repo)
    result = settle(made, answer, _answering(perf, override=True))
    assert result.carried_on.performance is not None
    answered = _answered(made, run)
    assert (answered["role"], answered["holder"]) == ("qa", False)
    assert answered["_lineage"]["actor"]["person"] == {"kind": "person", "handle": "ada"}
    shown = "\n".join(render_run(settle(made, status, m.StatusRequest(run=run)).runs[0].to_data()))
    assert "answered yes by ada@example.com (person ada), for qa, as an override, at " in shown


def test_a_holder_answers_without_override_and_is_recorded_as_one(repo: Repo) -> None:
    _, perf, run = _asking(repo)
    sam = Harness(repo, env=SAM)
    settle(sam, answer, _answering(perf))
    assert _answered(sam, run)["holder"] is True


def test_a_question_for_a_role_nobody_holds_is_refused_saying_so(repo: Repo) -> None:
    made, perf, run = _asking(repo, people=False)
    error = _refused(made, answer, _answering(perf))
    assert (error.code, error.details["holders"]) == ("question.not-held", [])
    assert "(nobody holds qa)" in error.problem
    _still_asking(made, run)


def test_with_no_people_a_question_for_director_is_answered_as_its_holder(repo: Repo) -> None:
    made, perf, run = _asking(repo, "director", people=False)
    settle(made, answer, _answering(perf))
    assert _answered(made, run)["holder"] is True


def test_an_identity_nobody_lists_is_refused_for_director_once_people_are_configured(
    repo: Repo,
) -> None:
    _, perf, run = _asking(repo, "director")
    bob = Harness(repo, env=BOB)
    error = _refused(bob, answer, _answering(perf))
    assert error.details == {"role": "director", "holders": ["ada"]}
    _still_asking(bob, run)


@pytest.mark.parametrize("override", [False, True])
def test_an_agent_is_refused_as_not_a_holder_with_or_without_override(
    repo: Repo, override: bool
) -> None:
    _, perf, run = _asking(repo)
    agent = Harness(repo, env=AGENT)
    error = _refused(agent, answer, _answering(perf, **({"override": True} if override else {})))
    assert error.code == "question.not-a-holder"
    _still_asking(agent, run)


def test_rehearsing_an_answer_for_a_role_you_dont_hold_is_refused(repo: Repo) -> None:
    made, perf, run = _asking(repo)
    error = _refused(made, answer, _answering(perf, rehearse=True))
    assert error.code == "question.not-held"
    _still_asking(made, run)


# Landing conflicts: anyone may settle one, recorded for director with whether they hold it
# (remove-gates design D5); integration/test_landing_check.py records each settle.


def _conflicted(repo: Repo) -> tuple[Harness, str]:
    """A run of writer whose landing conflicts, ada editing src/a.txt while it ran: ada's
    harness and the performance."""
    made = Recording(repo, env=ADA)
    _people(repo)
    made.on_running = lambda: (repo.path / "src" / "a.txt").write_bytes(b"mine\n")
    actor(made, "writer", INIT, write("src/a.txt", "two\n"), OK)
    waiting = run_flow(made, "writer")
    assert waiting.changes is not None
    assert waiting.changes.state == "conflicted"
    return made, waiting.performance_id


@pytest.mark.parametrize("verb", ["accept", "discard"])
def test_someone_who_doesnt_hold_director_settles_a_conflict_with_no_override(
    repo: Repo, verb: str
) -> None:
    made, perf = _conflicted(repo)
    (repo.path / "src" / "a.txt").write_bytes(b"one\n")  # as committed, so it applies
    sam = Harness(repo, env=SAM)
    handler, request = (
        (accept, m.AcceptRequest) if verb == "accept" else (discard, m.DiscardRequest)
    )
    rehearsed = settle(sam, handler, request.from_data({"run": perf[:8], "rehearse": True}))
    assert rehearsed.rehearsed is True
    settle(sam, handler, request.from_data({"run": perf[:8]}))
    [run] = [r for r in made.status().runs if r.performance_id == perf]
    *_, (topic, settled) = events(made, run.run_id)
    assert topic == ("Run.ChangesAccepted" if verb == "accept" else "Run.ChangesDiscarded")
    assert (settled["role"], settled["holder"]) == ("director", False)
