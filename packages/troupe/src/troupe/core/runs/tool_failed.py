"""A flow's tool step that failed (spec: questions, "Asking pauses the performance on its question";
questions design D5).

A tool fails when it can't do what its step asks, such as an ask whose recommendation a ``today``
bound has moved past. Its run records the notice that says why and ends ``failed``, with no
output, and the performance ends ``failed`` in the same batch, as after any failed step. The work
before it stays unsettled, for ``troupe accept`` or ``troupe discard``: nothing lands.
"""

from uuid import UUID

from troupe.core.events import Command, EventStore
from troupe.core.notices import Notice
from troupe.core.runs.aggregate import Run
from troupe.core.runs.performance import Performance


def record_failed(
    store: EventStore, troupe: Command, run: Run, performance_id: str, notice: Notice
) -> None:
    """Record the tool's notice and failed end, and the performance's failed end, as one batch."""
    run.notice(notice.to_data())
    run.end_tool({"outcome": "failed"}, None)
    performance = store.load(UUID(performance_id))
    if not isinstance(performance, Performance):
        raise TypeError(f"performance {performance_id}'s stream doesn't hold a performance")
    performance.end("failed")
    troupe.in_performance(performance_id).record(
        [*run.collect_events(), *performance.collect_events()]
    )
