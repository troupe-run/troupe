"""Asking a paused wait-for's source on ``troupe resume`` (spec: wait-for, "Resume checks it once,
and is refused while it's still waiting"; wait-for design D3, D5, D8).

A resume of a run paused on an event cue asks the source once, before the flow decider decides,
with config as at the performance's start and the state the run's last observation recorded.
What the source answers is recorded at once by the source's system actor, inside the person's
command, so a resume that's then refused still leaves the check in the record for status and logs.
A rehearsal asks too, and records nothing. A failed check records nothing: the decider refuses the
resume with its error. Nothing else resumes ask a source (wait-for design, must-stay 7).
"""

import asyncio
from uuid import UUID

from troupe.core.client.session import Session
from troupe.core.config.stream import config_at
from troupe.core.events.service import EventStore
from troupe.core.runs import acting
from troupe.core.runs.aggregate import Run
from troupe.core.runs.flow import FlowState
from troupe.core.runs.performance import Performance
from troupe.core.runs.projections import RunView
from troupe.core.sources.observe import Checked, Observation
from troupe.core.tools import wait_for
from troupe.core.tools.cues import EventCue, read_cue


def event_cue(view: RunView) -> EventCue | None:
    """The event cue ``view`` is paused on, if it's paused on one and hasn't been carried on."""
    pause = view.pause
    if pause is None or "resumed" in pause or view.ended is not None:
        return None
    if (pause.get("cue") or {}).get("kind") == "step":
        return None  # a person's step: nothing outside troupe to ask (person-steps D4)
    cue = read_cue(pause.get("cue") or {})
    return cue if isinstance(cue, EventCue) else None


async def observe_paused(
    session: Session, store: EventStore, state: FlowState, *, rehearse: bool
) -> Checked | None:
    """Ask the source of the wait-for ``state``'s latest run is paused on, once; record what it
    saw unless ``rehearse``. None when that run isn't paused on an event."""
    paused = state.latest
    cue = event_cue(paused)
    if cue is None:
        return None
    performance = await asyncio.to_thread(_performance, store, state.performance)
    merged = await asyncio.to_thread(config_at, store, performance.config)
    checker = session.sources(
        {"sources": merged.config.get("sources", {})}, session.env, store.vcs.remote_url
    )
    # Only this pause's: an actor's run's earlier pauses may have waited on another pull request.
    seen = paused.latest_observations
    last = seen[-1]["state"] if seen else None
    observed = await checker(wait_for.asked_of(cue, last))
    if isinstance(observed, Observation) and not rehearse:
        await asyncio.to_thread(_record, store, state.performance, paused.run_id, observed)
    return observed


def _performance(store: EventStore, performance_id: str) -> Performance:
    loaded = store.load(UUID(performance_id))
    if not isinstance(loaded, Performance):
        raise TypeError(f"performance {performance_id}'s stream doesn't hold a performance")
    return loaded


def _record(store: EventStore, performance_id: str, run_id: str, observed: Observation) -> None:
    """``observed`` on the run, by the source's system actor inside the person's command."""
    loaded = store.load(UUID(run_id))
    if not isinstance(loaded, Run):
        raise TypeError(f"run {run_id}'s stream doesn't hold a run")
    loaded.observe(observed.to_data())
    person = store.command(via="cli", performance=performance_id)
    seen = acting.source_command(store, person, observed.source)
    seen.in_performance(performance_id).record(loaded.collect_events())
