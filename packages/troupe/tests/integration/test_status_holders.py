"""Status, question and perform name each waiting role's holders and put what's yours first, in a
real git theatre (spec: status-and-logs, "Status names the holders of each waiting item's role",
"Status lists what's yours first, and marks it", "Status --mine lists only what's yours", "Status's
JSON says who holds each waiting item's role", "Troupe question names the holders of the role it's
for", "Perform names the holders of the role it stops for"; questions, "Status lists open questions
first"; status-holders design D2 to D6)."""

import asyncio
import io
from pathlib import Path
from typing import Any

import pytest

from flowtesting import actor, flow, run_flow
from run_workspaces_shared import configured, write
from runtesting import ALLOW, INIT, OK, Harness, committed
from troupe.cli.commands import _performed, _waiting_lines
from troupe.cli.questions import question_lines
from troupe.core.client import messages as m
from troupe.core.client.dispatch import call
from troupe.core.client.session import Session
from troupe.core.events import EventStore
from troupe.core.runs.holding import with_waits
from troupe.core.runs.queries import status
from troupe.core.runs.questions import question
from troupe_plugin_sdk.messages import ProtocolError

SAM = {"TROUPE_ACTOR": "human:sam@example.com", **ALLOW}
ADA_ENV = {"TROUPE_ACTOR": "human:ada@example.com", **ALLOW}
QA = {"description": "Checks behaviour before release"}
PEOPLE = {
    "sam": {"emails": ["sam@example.com"], "roles": ["qa"]},
    "ada": {"emails": ["ada@example.com"], "roles": ["director"]},
}
EVERYWHERE = {"write": ["**"]}


def _ask(headline: str, to: str | None = None) -> dict[str, Any]:
    asked: dict[str, Any] = {
        "headline": headline,
        "synopsis": "Done.",
        "answer": {"type": "yes-no"},
    }
    return {"tool": "ask", "with": {**asked, **({"to": to} if to else {})}}


def _set(made: Harness, *operations: tuple[list[str], object]) -> None:
    ops = [{"path": path, "value": value} for path, value in operations]
    session = Session(theatre=made.repo.path, env=dict(ADA_ENV))
    asyncio.run(call("config-set", {"operations": ops}, session, lambda _: None))
    made.repo.commit_all("config")


def _theatre(tmp_path: Path, env: dict[str, str], *, people: bool = True) -> Harness:
    made = Harness(committed(tmp_path), env=env)
    _set(made, (["roles", "qa"], QA))
    if people:
        _set(made, *[(["people", handle], person) for handle, person in PEOPLE.items()])
    return made


def _status(made: Harness, **asked: Any) -> m.StatusResult:  # noqa: ANN401
    request = m.StatusRequest.from_data(asked)
    result = asyncio.run(status(request, made.session(), made.send, backends=made.backends()))
    assert isinstance(result, m.StatusResult)
    return result


def _two_flows(made: Harness) -> tuple[m.RunSummary, m.RunSummary]:
    """Flow release asks qa at its second step, ask; flow review then asks director at its first,
    ask."""
    actor(made, "writer", INIT, OK)
    flow(made, "release", [{"actor": "writer"}, _ask("Ship 2.1?", "qa"), {"actor": "writer"}])
    flow(made, "review", [_ask("Keep the v1 flag?"), {"actor": "writer"}])
    return run_flow(made, "release"), run_flow(made, "review")


# Requirement: Status names the holders of each waiting item's role; Status lists what's yours
# first, and marks it


def test_the_issues_example_lists_yours_first_marked_and_names_each_roles_holders(
    tmp_path: Path,
) -> None:
    made = _theatre(tmp_path, SAM)
    release, review = _two_flows(made)
    result = _status(made)
    # review asked last, so it's the newer question, but qa is sam's.
    assert [q.to for q in result.questions] == ["qa", "director"]
    assert _waiting_lines(result.to_data()) == [
        f'→ {release.performance_id[:8]}  release  step ask asks qa (held by you): "Ship 2.1?"',
        f"  {review.performance_id[:8]}  review  step ask asks director (held by ada): "
        '"Keep the v1 flag?"',
    ]


def test_a_role_you_hold_with_someone_else_names_you_first(tmp_path: Path) -> None:
    made = _theatre(tmp_path, SAM)
    _set(made, (["people", "ada", "roles"], ["director", "qa"]))
    release, _ = _two_flows(made)
    [line, _] = _waiting_lines(_status(made).to_data())
    assert line == (
        f'→ {release.performance_id[:8]}  release  step ask asks qa (held by you, ada): "Ship 2.1?"'
    )


def test_a_role_nobody_holds_says_so_and_nothing_is_marked_for_a_reader_who_is_nobody(
    tmp_path: Path,
) -> None:
    made = _theatre(tmp_path, {"TROUPE_ACTOR": "human:bob@example.com", **ALLOW})
    _set(made, (["people", "sam", "roles"], []))
    release, review = _two_flows(made)
    result = _status(made)
    assert [(q.to, q.holders, q.yours) for q in result.questions] == [
        ("director", ["ada"], False),
        ("qa", [], False),
    ]
    assert result.you is None
    assert _waiting_lines(result.to_data()) == [
        f"{review.performance_id[:8]}  review  step ask asks director (held by ada): "
        '"Keep the v1 flag?"',
        f'{release.performance_id[:8]}  release  step ask asks qa (nobody holds qa): "Ship 2.1?"',
    ]


def _conflicting(made: Harness) -> dict[str, Any]:
    """A worktree actor writing src/a.txt, which the reader then changes too, so its landing
    conflicts and waits for director (remove-gates D3)."""
    asked = configured(made, INIT, write("src/a.txt", "two\n"), OK, effects=EVERYWHERE)
    made.repo.write("src/a.txt", "mine meanwhile\n")
    return asked


def _conflicted(made: Harness) -> m.RunSummary:
    return made.perform(_conflicting(made)).run


def test_an_open_cue_names_its_roles_holders_and_yours_comes_before_anothers_question(
    tmp_path: Path,
) -> None:
    made = _theatre(tmp_path, ADA_ENV)
    release, _ = _two_flows(made)
    run = _conflicted(made)
    result = _status(made)
    [cue] = result.cues
    assert (cue.role, cue.files, cue.holders, cue.yours) == (
        "director",
        ["src/a.txt"],
        ["ada"],
        True,
    )
    # Your question, then your landing conflict, then the other question.
    lines = _waiting_lines(result.to_data())
    assert lines[0].startswith("→ ")
    assert " asks director (held by you)" in lines[0]
    assert lines[1].startswith(f"→ {run.performance_id[:8]}  ")
    assert lines[1].endswith(
        "waiting for director (held by you): the landing conflicts in src/a.txt: troupe accept "
        f"{run.performance_id[:8]} once it applies, or troupe discard {run.performance_id[:8]}"
    )
    assert lines[2].startswith(f"  {release.performance_id[:8]}  release  ")


def test_with_no_people_director_reads_as_before_and_another_role_says_nobody_holds_it(
    tmp_path: Path,
) -> None:
    made = _theatre(tmp_path, SAM, people=False)
    release, review = _two_flows(made)
    result = _status(made)
    assert [(q.to, q.holders, q.yours) for q in result.questions] == [
        ("director", [], True),
        ("qa", [], False),
    ]
    assert result.you is None
    assert _waiting_lines(result.to_data()) == [
        f'{review.performance_id[:8]}  review  step ask asks director: "Keep the v1 flag?"',
        f'{release.performance_id[:8]}  release  step ask asks qa (nobody holds qa): "Ship 2.1?"',
    ]


# Requirement: Status's JSON says who holds each waiting item's role; Status lists everything when
# it can't tell who's reading


def test_json_gives_holders_yours_and_you(tmp_path: Path) -> None:
    made = _theatre(tmp_path, SAM)
    _two_flows(made)
    data = _status(made).to_data()
    assert data["you"] == "sam"
    assert [(q["to"], q["holders"], q["yours"]) for q in data["questions"]] == [
        ("qa", ["sam"], True),
        ("director", ["ada"], False),
    ]


def _unidentified(store: EventStore) -> EventStore:
    store.identity_sources = []
    return store


def test_a_reader_troupe_cant_identify_still_sees_everything_and_nothing_is_theirs(
    tmp_path: Path,
) -> None:
    made = _theatre(tmp_path, SAM)
    _two_flows(made)
    made.store_wrapper = _unidentified
    result = _status(made)
    assert [(q.to, q.yours) for q in result.questions] == [("director", False), ("qa", False)]
    assert result.you is None
    assert result.runs


def test_with_no_people_director_is_yours_and_reads_as_before_when_nobody_can_be_identified(
    tmp_path: Path,
) -> None:
    made = _theatre(tmp_path, SAM, people=False)
    _, review = _two_flows(made)
    made.store_wrapper = _unidentified
    result = _status(made)
    assert [(q.to, q.yours) for q in result.questions] == [("director", True), ("qa", False)]
    assert _waiting_lines(result.to_data())[0] == (
        f'{review.performance_id[:8]}  review  step ask asks director: "Keep the v1 flag?"'
    )


# Requirement: Status --mine lists only what's yours


def test_mine_lists_only_yours_and_no_runs(tmp_path: Path) -> None:
    made = _theatre(tmp_path, SAM)
    _two_flows(made)
    _conflicted(made)  # for director, which ada holds
    result = _status(made, mine=True)
    assert [q.to for q in result.questions] == ["qa"]
    assert (result.cues, result.runs, result.performances) == ([], [], [])


def test_mine_with_no_people_lists_directors_alone(tmp_path: Path) -> None:
    made = _theatre(tmp_path, SAM, people=False)
    _two_flows(made)
    assert [q.to for q in _status(made, mine=True).questions] == ["director"]


@pytest.mark.parametrize("with_", [{"run": "0193b0a2"}, {"limit": 5}])
def test_mine_with_a_run_or_a_limit_is_an_invalid_request(with_: dict[str, Any]) -> None:
    with pytest.raises(ProtocolError, match="mine lists what waits for you, not runs"):
        m.StatusRequest.from_data({"mine": True, **with_})


# Requirement: Troupe question names the holders of the role it's for


def _question(made: Harness, performance: str) -> m.QuestionResult:
    request = m.QuestionRequest(run=performance[:8])
    return asyncio.run(question(request, made.session(), made.send, backends=made.backends()))


def test_troupe_question_names_the_holders_of_the_role_its_for(tmp_path: Path) -> None:
    made = _theatre(tmp_path, ADA_ENV)
    release, _ = _two_flows(made)
    result = _question(made, release.performance_id)
    assert (result.holders, result.yours, result.you) == (["sam"], False, "ada")
    assert "For: qa (the step's with.to); held by sam" in question_lines(result.to_data())


def test_troupe_question_for_director_with_no_people_reads_as_before(tmp_path: Path) -> None:
    made = _theatre(tmp_path, SAM, people=False)
    _, review = _two_flows(made)
    result = _question(made, review.performance_id)
    assert (result.holders, result.yours, result.you) == ([], True, None)
    assert "For: director (default)" in question_lines(result.to_data())


# Requirement: Perform names the holders of the role it stops for


def _shown(result: m.PerformResult) -> tuple[list[str], list[str]]:
    stdout, stderr = io.StringIO(), io.StringIO()
    _performed(result.to_data(), stdout, stderr, flow=True)
    return stdout.getvalue().splitlines(), stderr.getvalue().splitlines()


def _performed_flow(made: Harness, name: str) -> m.PerformResult:
    request = m.PerformRequest.from_data({"actor": name})
    session = made.session()
    result = asyncio.run(call("perform", request.to_data(), session, lambda _: None))
    return m.PerformResult.from_data(result)


def test_perform_stopping_at_a_question_names_its_holders(tmp_path: Path) -> None:
    made = _theatre(tmp_path, ADA_ENV)
    actor(made, "writer", INIT, OK)
    flow(made, "release", [{"actor": "writer"}, _ask("Ship 2.1?", "qa"), {"actor": "writer"}])
    result = _performed_flow(made, "release")
    assert result.waits == m.Waits(role="qa", holders=["sam"], yours=False)
    assert result.you == "ada"
    out, _ = _shown(result)
    assert out[0].endswith(": step ask: waiting for an answer from qa (held by sam)")


def test_answering_on_to_the_next_question_names_its_holders(tmp_path: Path) -> None:
    made = _theatre(tmp_path, SAM)
    flow(made, "release", [_ask("Ready?"), _ask("Ship 2.1?", "qa")])
    first = _performed_flow(made, "release")
    assert first.waits == m.Waits(role="director", holders=["ada"], yours=False)
    assert first.run is not None
    # Sam answers director's question, which is Ada's, so they say they're answering anyway.
    run = first.run.performance_id[:8]
    asked = {"run": run, "value": "yes", "reason": "ready", "override": True}
    answered = asyncio.run(call("answer", asked, made.session(), lambda _: None))
    carried = m.PerformResult.from_data(answered["carriedOn"])
    assert carried.waits == m.Waits(role="qa", holders=["sam"], yours=True)
    out, _ = _shown(carried)
    assert out[0].endswith(": step ask-2 (ask): waiting for an answer from qa (held by you)")


def test_perform_stopping_at_a_landing_conflict_names_its_holders(tmp_path: Path) -> None:
    # spec: status-and-logs, "Stopping at a landing conflict".
    made = _theatre(tmp_path, ADA_ENV)
    _set(made, (["people", "sam", "roles"], ["director"]), (["people", "ada", "roles"], []))
    asked = _conflicting(made)
    result = with_waits(made.perform_result(asked), made.event_store(made.session()))
    assert result.waits == m.Waits(role="director", holders=["sam"], yours=False)
    _, err = _shown(result)
    assert any(
        "the landing conflicts in src/a.txt, for director (held by sam): troupe accept " in line
        for line in err
    )


def test_perform_stopping_for_a_role_nobody_holds_says_so(tmp_path: Path) -> None:
    made = _theatre(tmp_path, ADA_ENV)
    _set(made, (["people", "sam", "roles"], []))
    flow(made, "release", [_ask("Ship 2.1?", "qa")])
    out, _ = _shown(_performed_flow(made, "release"))
    assert out[0].endswith("waiting for an answer from qa (nobody holds qa)")


def test_perform_stopping_for_director_with_no_people_reads_as_before(tmp_path: Path) -> None:
    made = _theatre(tmp_path, SAM, people=False)
    flow(made, "review", [_ask("Keep the v1 flag?")])
    result = _performed_flow(made, "review")
    assert result.waits == m.Waits(role="director", holders=[], yours=True)
    assert result.you is None
    out, _ = _shown(result)
    assert out[0].endswith(": step ask: waiting for an answer from director")
