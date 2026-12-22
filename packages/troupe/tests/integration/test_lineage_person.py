"""Lineage names the person a human identity maps to, as config stood when it was recorded, and
status and logs show it, in a real git theatre (spec: lineage, "A human actor names the person it
maps to", "The person is the one config named when the event was recorded"; status-and-logs,
"Status and logs name the person beside a human actor"; lineage-person design D2 to D5)."""

import asyncio
import json
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from flowtesting import actor, flow, run_flow, settle
from gitrepo import Repo, make_repo
from run_workspaces_shared import configured, write
from runtesting import ALLOW, INIT, OK, Harness, committed
from storetesting import ADA, git_service
from troupe.cli.render import render_gate, render_run
from troupe.core.client import messages as m
from troupe.core.client.dispatch import call
from troupe.core.client.session import Session
from troupe.core.config import aggregate
from troupe.core.events import EventStore
from troupe.core.identity import Identity
from troupe.core.runs import gate
from troupe.core.runs.answer import answer
from troupe.core.runs.queries import status
from troupe_identity_local import OsLoginSource

ADA_PERSON = {"kind": "person", "handle": "ada"}
NONE = {"kind": "none"}
EVERYWHERE = {"write": ["**"]}
BOB = {"TROUPE_ACTOR": "human:bob@example.com"}
NO_OVERRIDE = {"LANG": "C"}
"""An environment with no TROUPE_ACTOR, so git's user.email answers."""


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    made = make_repo(tmp_path, "theatre")
    (made.path / ".troupe").mkdir()
    return made


def _set(repo: Repo, env: dict[str, str], *operations: tuple[list[str], object]) -> None:
    ops = [{"path": path, "value": value} for path, value in operations]
    session = Session(theatre=repo.path, env=dict(env))
    asyncio.run(call("config-set", {"operations": ops}, session, lambda _: None))


def _last_actor(repo: Repo) -> dict[str, Any]:
    *_, last = git_service(repo).history(aggregate.STREAM)
    assert last.lineage is not None
    actor = last.lineage["actor"]
    assert isinstance(actor, dict)
    return actor


def _store(repo: Repo, env: dict[str, str], *, login: str | None = None) -> EventStore:
    store = git_service(repo, env=env)
    if login is not None:
        store.identity_sources = [("os-login", OsLoginSource(lambda: login))]
    return store


# Requirement: A human actor names the person it maps to


def test_a_git_email_in_another_case_names_the_person_who_lists_it(repo: Repo) -> None:
    _set(repo, ADA, (["people", "ada", "emails"], ["ada@personal.dev"]))
    repo.git("config", "user.email", "Ada@Personal.dev")
    _set(repo, NO_OVERRIDE, (["people", "ada", "roles"], ["director"]))
    assert _last_actor(repo) == {
        "kind": "human",
        "id": "Ada@Personal.dev",
        "source": "vcs",
        "person": ADA_PERSON,
    }


def test_an_overrides_email_names_the_person_on_every_event_the_command_records(
    repo: Repo,
) -> None:
    _set(repo, ADA, (["people", "ada", "emails"], ["ada@example.com"]))
    # One change that touches two files records two events, one command's.
    _set(
        repo,
        ADA,
        (["people", "ada", "roles"], ["director"]),
        (["people", "sam", "emails"], ["sam@example.com"]),
    )
    history = git_service(repo).history(aggregate.STREAM)
    change = history[-1].lineage and history[-1].lineage["change"]
    own = [r for r in history if r.lineage and r.lineage["change"] == change]
    assert own
    assert all(r.lineage and r.lineage["actor"]["person"] == ADA_PERSON for r in own)


def test_an_identity_nobody_lists_names_no_person(repo: Repo) -> None:
    _set(repo, ADA, (["people", "ada", "emails"], ["ada@example.com"]))
    _set(repo, BOB, (["people", "ada", "roles"], ["director"]))
    assert _last_actor(repo) == {
        "kind": "human",
        "id": "bob@example.com",
        "source": "env",
        "person": NONE,
    }


def test_an_os_login_never_names_a_person(repo: Repo) -> None:
    _set(repo, ADA, (["people", "ada", "emails"], ["ada@example.com"]))
    actor = _store(repo, NO_OVERRIDE, login="ada").command(via="cli").actor
    assert isinstance(actor, Identity)
    assert (actor.id, actor.source) == ("ada", "os-login")
    assert actor.person is not None
    assert actor.person.handle is None


def test_with_no_people_configured_a_human_actor_has_no_person(repo: Repo) -> None:
    _set(repo, ADA, (["roles", "qa", "description"], "Checks behaviour before release"))
    assert _last_actor(repo) == {"kind": "human", "id": "ada@example.com", "source": "env"}


def test_an_agent_override_names_no_person(repo: Repo) -> None:
    _set(repo, ADA, (["people", "ada", "emails"], ["ada@example.com"]))
    actor = _store(repo, {"TROUPE_ACTOR": "agent:ada@example.com"}).command(via="cli").actor
    assert isinstance(actor, Identity)
    assert actor.kind == "agent"
    assert actor.person is None


# Requirement: The person is the one config named when the event was recorded


def test_adding_yourself_names_no_person_on_that_change_and_you_on_the_next(repo: Repo) -> None:
    _set(repo, ADA, (["people", "ada", "emails"], ["ada@example.com"]))
    assert "person" not in _last_actor(repo)
    _set(repo, ADA, (["people", "ada", "roles"], ["director"]))
    assert _last_actor(repo)["person"] == ADA_PERSON


# Runs and gates, through the harness.


def _history(made: Harness, run_id: str) -> list[tuple[str, dict[str, Any]]]:
    store = made.backends().event_store(made.session())
    return [
        (event.topic.split(":")[1], {**json.loads(event.state), "_lineage": event.lineage})
        for event in store.history(UUID(run_id))
    ]


def _gated(made: Harness, people: dict[str, Any]) -> m.RunSummary:
    asked = configured(
        made,
        INIT,
        write("src/a.txt", "two\n"),
        OK,
        effects=EVERYWHERE,
        approvers=["director"],
        people=people,
    )
    return made.perform(asked).run


def _approve(made: Harness, run: str, *, override: bool = False) -> None:
    asked: dict[str, Any] = {"run": run, "reason": "fine"}
    if override:
        asked["override"] = True
    request = m.ApproveRequest.from_data(asked)
    asyncio.run(gate.approve(request, made.session(), made.send, backends=made.backends()))


def _summary(made: Harness, run_id: str) -> m.RunSummary:
    request = m.StatusRequest(run=run_id)
    result = asyncio.run(status(request, made.session(), made.send, backends=made.backends()))
    assert isinstance(result, m.StatusResult)
    [run] = result.runs
    return run


def _acceptance(made: Harness, run_id: str) -> dict[str, Any]:
    [*_, (topic, accepted)] = _history(made, run_id)
    assert topic == "Run.ChangesAccepted"
    lineage: dict[str, Any] = accepted["_lineage"]
    return lineage


def test_an_approval_names_the_person_and_a_later_move_of_the_email_doesnt_change_it(
    tmp_path: Path,
) -> None:
    made = Harness(committed(tmp_path))
    run = _gated(made, {"ada": {"emails": ["ada@example.com"], "roles": ["director"]}})
    _approve(made, run.run_id)
    lineage = _acceptance(made, run.run_id)
    [exited, approval] = lineage["approvals"]
    assert exited["exit"] == "done"  # the run's exit comes first (step-exits D12)
    assert lineage["actor"]["person"] == ADA_PERSON
    assert approval["actor"] == lineage["actor"]
    # The email moves from ada to sam: history isn't re-attributed.
    _set(
        made.repo,
        made.env,
        (["people", "ada", "emails"], []),
        (["people", "sam", "emails"], ["ada@example.com"]),
    )
    assert _acceptance(made, run.run_id)["actor"]["person"] == ADA_PERSON
    [*_, approved] = _summary(made, run.run_id).gate or []
    assert approved.to_data()["actor"]["person"] == ADA_PERSON
    shown = render_run(_summary(made, run.run_id).to_data())
    assert "  started by: ada@example.com (person ada) at " in "\n".join(shown)
    assert any(
        line.startswith("  gate: approved by ada@example.com (person ada) as director")
        for line in shown
    )


def test_an_unmatched_person_runs_and_stays_unmatched_after_being_added(tmp_path: Path) -> None:
    made = Harness(committed(tmp_path), env={**BOB, **ALLOW})
    run = _gated(made, {"ada": {"emails": ["ada@example.com"]}})
    humans = [
        e["_lineage"]["actor"]
        for _, e in _history(made, run.run_id)
        if e["_lineage"]["actor"]["kind"] == "human"
    ]
    agents = [
        e["_lineage"]["actor"]
        for _, e in _history(made, run.run_id)
        if e["_lineage"]["actor"]["kind"] == "agent"
    ]
    assert humans
    assert agents
    assert all(actor["person"] == NONE for actor in humans)
    assert all("person" not in actor for actor in agents)
    _set(made.repo, made.env, (["people", "bob", "emails"], ["bob@example.com"]))
    _approve(made, run.run_id, override=True)  # bob doesn't hold director: nobody does
    assert _acceptance(made, run.run_id)["actor"]["person"] == {"kind": "person", "handle": "bob"}
    started = _summary(made, run.run_id).started_by.to_data()
    assert started["person"] == NONE


# Requirement: Status and logs name the person beside a human actor


def _gate_lines(made: Harness, run_id: str) -> list[str]:
    return render_gate(_summary(made, run_id).to_data())


def test_status_shows_an_unmatched_approver_as_no_person(tmp_path: Path) -> None:
    made = Harness(committed(tmp_path), env={**BOB, **ALLOW})
    run = _gated(made, {"ada": {"emails": ["ada@example.com"]}})
    _approve(made, run.run_id, override=True)
    assert any(
        line.startswith(
            "  gate: approved by bob@example.com (no person) for director, as an override"
        )
        for line in _gate_lines(made, run.run_id)
    )


def test_with_no_people_status_shows_the_approver_by_id_alone(tmp_path: Path) -> None:
    made = Harness(committed(tmp_path))
    asked = configured(
        made, INIT, write("src/a.txt", "two\n"), OK, effects=EVERYWHERE, approvers=["director"]
    )
    run = made.perform(asked).run
    _approve(made, run.run_id)
    shown = "\n".join(render_run(_summary(made, run.run_id).to_data()))
    assert "  started by: ada@example.com at " in shown
    assert "  gate: approved by ada@example.com as director at " in shown


def test_troupes_own_approval_is_shown_by_its_id_alone(tmp_path: Path) -> None:
    made = Harness(committed(tmp_path))
    asked = configured(
        made,
        INIT,
        write("src/a.txt", "two\n"),
        OK,
        effects=EVERYWHERE,
        people={"ada": {"emails": ["ada@example.com"]}},
    )
    run = made.perform(asked).run
    lines = _gate_lines(made, run.run_id)
    assert any(line.startswith("  gate: approved by core@") for line in lines)
    assert not any("person" in line for line in lines if "core@" in line)


def test_a_questions_answer_names_the_person_in_the_run_summary(tmp_path: Path) -> None:
    sam = {"TROUPE_ACTOR": "human:sam@example.com", **ALLOW}
    made = Harness(committed(tmp_path), env=sam)
    actor(made, "writer", INIT, OK)
    _set(
        made.repo,
        sam,
        (["people", "sam", "emails"], ["sam@example.com"]),
        (["people", "sam", "roles"], ["director"]),
    )
    ask = {
        "tool": "ask",
        "with": {
            "headline": "Ship it?",
            "synopsis": "writer is done.",
            "answer": {"type": "yes-no"},
        },
    }
    flow(made, "review", [{"actor": "writer"}, ask])
    asked = run_flow(made, "review")
    request = m.AnswerRequest.from_data(
        {"run": asked.performance_id[:8], "value": "yes", "reason": "tested"}
    )
    settle(made, answer, request)
    shown = "\n".join(render_run(_summary(made, asked.run_id).to_data()))
    assert "answered yes by sam@example.com (person sam), as director" in shown
