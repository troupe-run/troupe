"""Reading open questions back: ``troupe question``'s whole question, and status's list of every
open question that can be answered here (spec: questions, "Troupe question shows the whole
brief", "Status lists open questions first"; client-protocol, "Question and answer are protocol
calls", "Status and perform's updates carry an open question"; questions design D13).

A question is open while its performance's latest step is an ask whose run waits on its answer.
Status lists it only in the performance's home, where it can be answered; ``troupe question``
shows it wherever its events are, since reading it changes nothing.
"""

import asyncio
from datetime import datetime
from pathlib import Path
from typing import Any

from troupe.core.client import messages as m
from troupe.core.client.dispatch import Send
from troupe.core.client.session import Session
from troupe.core.events import EventStore
from troupe.core.questions.limits import Limit
from troupe.core.runs import flow_asking
from troupe.core.runs.backends import Backends
from troupe.core.runs.flow import step_name, step_of
from troupe.core.runs.handling import read_state, resolve_command
from troupe.core.runs.holding import Reader, reader
from troupe.core.runs.projections import RunView
from troupe.core.runs.queries import (
    home_here,
    performance_runs,
    read_performances,
    run_state,
)
from troupe.core.runs.routes import TIMEOUT, Routes, route_data


async def question(
    request: m.QuestionRequest, session: Session, send: Send, *, backends: Backends | None = None
) -> m.QuestionResult:
    """The open question the performance ``request.run`` names asks, whole."""
    del send  # question has no updates
    return await asyncio.to_thread(_question, request, session, backends or Backends())


def _question(request: m.QuestionRequest, session: Session, backends: Backends) -> m.QuestionResult:
    store = backends.event_store(session)
    resolved = resolve_command(store, request.run)
    performance = resolved.ref.performance
    state, _ = read_state(store, session.theatre, performance, runs=resolved.runs)
    if state.phase != "asking":
        raise flow_asking.not_asking_refusal(state).error()
    asking = state.latest
    performed = _performed(store, performance)
    asked = dict(_cue(asking)["question"])
    who = reader(store)
    holding = who.holding(str(asked["to"]))
    return m.QuestionResult(
        question=asked,
        performance=performance,
        run=asking.run_id,
        performed=m.Performed.from_data(performed),
        step=step_name(asking),
        seq=step_of(asking),
        steps=state.steps,
        holders=holding.holders,
        yours=holding.yours,
        asked_at=str((asking.pause or {})["pausedAt"]),
        actor=asked_by(asking),
        you=who.you,
        timeout_route=_routed(state.routes, step_name(asking), asked.get("limit")),
    )


def _routed(routes: Routes | None, step: str, limit: object) -> m.Route | None:
    """Where an ask step's timeout exit goes, when its question's limit leaves it to that exit
    (step-exits design D9); None for no limit, or one whose onTimeout says what resume does."""
    if routes is None or not isinstance(limit, dict) or "onTimeout" in limit:
        return None
    return m.Route.from_data(route_data(TIMEOUT, routes.route(step, TIMEOUT)))


def asked_by(view: RunView) -> str | None:
    """The actor whose agent asked the question ``view`` waits on; None for a flow's ask step."""
    return view.name if view.tool is None else None


def _performed(store: EventStore, performance: str) -> dict[str, Any]:
    view = read_performances(store).get(performance)
    if view is None:
        raise TypeError(f"performance {performance} has no recorded start")
    return dict(view.performed)


def _cue(view: RunView) -> dict[str, Any]:
    return dict((view.pause or {}).get("cue") or {})


def _limit(question: dict[str, Any]) -> dict[str, Any] | None:
    limit = question.get("limit")
    return dict(limit) if isinstance(limit, dict) else None


def open_questions(
    store: EventStore, runs: dict[str, RunView], theatre: Path, now: datetime, who: Reader
) -> list[m.OpenQuestion]:
    """Every open question that can be answered here, newest first: each open performance whose
    latest step's run waits on an answer, in its home, with its role's holders as ``who`` reads
    them (status-holders design D3), and its limit as of ``now`` when it has one
    (question-timeouts design D9)."""
    found: list[m.OpenQuestion] = []
    for performance, view in read_performances(store).items():
        if view.outcome is not None:
            continue
        mine = [runs[run_id] for run_id in performance_runs(performance, runs)]
        if not mine:
            continue
        latest = max(mine, key=step_of)
        cue = _cue(latest)
        if cue.get("kind") != "answer" or run_state(latest, theatre) != "waiting":
            continue
        if not home_here(mine, theatre):
            continue
        question = cue["question"]
        limit = _limit(question)
        holding = who.holding(str(question["to"]))
        found.append(
            m.OpenQuestion(
                performance=performance,
                run=latest.run_id,
                performed=m.Performed.from_data(dict(view.performed)),
                step=step_name(latest),
                seq=step_of(latest),
                steps=view.steps,
                to=question["to"],
                holders=holding.holders,
                yours=holding.yours,
                headline=question["headline"],
                asked_at=str((latest.pause or {})["pausedAt"]),
                actor=asked_by(latest),
                until=limit["until"] if limit else None,
                on_timeout=limit.get("onTimeout") if limit else None,
                timeout_route=_routed(view.routes, step_name(latest), limit),
                overdue=Limit.read(limit).overdue(now) if limit else None,
            )
        )
    return sorted(found, key=lambda open_: open_.asked_at, reverse=True)


def open_steps(
    store: EventStore, runs: dict[str, RunView], theatre: Path, now: datetime, who: Reader
) -> list[m.OpenStep]:
    """Every person's step waiting here for someone who holds its role, newest first, with its
    role's holders as ``who`` reads them, where the person works, its exits, and its deadline as
    of ``now`` when it has one (person-steps design D4, D7, D16). Beside the open questions, as
    both are a performance waiting for a person."""
    found: list[m.OpenStep] = []
    for performance, view in read_performances(store).items():
        if view.outcome is not None:
            continue
        mine = [runs[run_id] for run_id in performance_runs(performance, runs)]
        if not mine:
            continue
        latest = max(mine, key=step_of)
        cue = _cue(latest)
        if cue.get("kind") != "step" or latest.ended is not None or latest.person is None:
            continue
        if not home_here(mine, theatre):
            continue
        until = cue.get("until")
        holding = who.step_holding(str(cue["role"]))
        workspace = latest.workspace
        found.append(
            m.OpenStep(
                performance=performance,
                run=latest.run_id,
                performed=m.Performed.from_data(dict(view.performed)),
                step=step_name(latest),
                seq=step_of(latest),
                steps=view.steps,
                role=str(cue["role"]),
                holders=holding.holders,
                yours=holding.yours,
                branch=str(workspace["branch"]),
                worktree=str(workspace["path"]),
                exits=list(cue["exits"]),
                waiting_since=str((latest.pause or {})["pausedAt"]),
                until=str(until) if until else None,
                timeout_route=_routed(view.routes, step_name(latest), {}) if until else None,
                overdue=datetime.fromisoformat(str(until)) <= now if until else None,
            )
        )
    return sorted(found, key=lambda open_: open_.waiting_since, reverse=True)
