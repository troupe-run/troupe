"""troupe's landing check at a flow's end (spec: landing-check; remove-gates design D2, D3).

When a flow ends by landing, troupe applies the work so far, held by the path's latest worktree
run, to the person's files, all or nothing. Clean, it records its acceptance, with its own
``clean`` entry in the approvals, and the performance ends ``completed``. When part of it doesn't
apply, no file changes: troupe records ``Run.LandingConflicted`` with the files, the open cue for
director, and the performance waits for an accept or a discard, by anyone (D5).

troupe's steps are recorded as troupe itself (a system actor), through cli, as part of the
perform command: they share its change id, and its command is their cause.
"""

from collections.abc import Callable
from pathlib import Path
from uuid import UUID

from troupe.core.errors import TroupeError
from troupe.core.events import Command, EventStore
from troupe.core.files import directory_lock
from troupe.core.notices import Notice
from troupe.core.runs import acting, flow_turns
from troupe.core.runs.changes import performance_of, settle_lock
from troupe.core.runs.projections import fold_runs


def land(
    store: EventStore,
    theatre: Path,
    data: bytes,
    run_id: str,
    person: Command,
    announce: Callable[[Notice], None],
) -> None:
    """troupe's landing check on ``run_id``'s work so far (``data``, the diff), as the flow engine
    decides it (``flow_turns.decide_landing``): land it, ending the performance completed, or,
    when it conflicts with the person's files, record the conflict (``decide_conflict``). Under
    the run's settle lock, so a person's accept or discard can't race it."""
    from troupe.core.events.decider import run_effects
    from troupe.core.runs.handling import Effects, checked_record, read_state, record
    from troupe.core.runs.path_approvals import landing_approvals

    command = acting.troupe_command(store, person)
    with directory_lock(settle_lock(theatre, run_id)):
        # This run's own events: the landing check doesn't depend on any other run in the store.
        [view] = fold_runs(store.history(UUID(run_id))).values()
        state, _ = read_state(store, theatre, performance_of(view))
        decided = flow_turns.decide_landing(
            view,
            performance_ended=state.outcome is not None,
            split=state.phase == "split",
            exits=landing_approvals(state.runs),
        )
        if decided is None:
            return  # settled meanwhile, ended, or split: nothing to do
        if not decided.effects:
            record(store, decided.emits, {}, {"troupe": command})
            return
        work = str(decided.effects[0].arguments["diff"])
        effects = Effects(store, theatre, None, None, state, announce, work={work: data})
        try:
            ready, write = checked_record(store, decided.emits, {"troupe": command})
            run_effects(decided, effects.do, write, effects.notice, ready=ready)
        except TroupeError as error:
            if error.code != "run.changes-conflict":
                raise
            files = [str(f) for f in error.details["files"]]
            conflicted = flow_turns.decide_conflict(view, files)
            # No checked plan, on purpose: this record has no effect before it (the apply that
            # conflicted changed no file), so there's nothing for a check to guard (review r13).
            record(store, conflicted.emits, {}, {"troupe": command})
