"""troupe acting by itself, and a source reporting what it saw, inside a person's command (#15;
wait-for design D5).

troupe's steps (its landing check, a question's recommendation taken after its deadline, a
step's end it records for a tool) are recorded as troupe itself, a system actor, through cli, as
part of the person's command: they share its change id and performance, and its command is their
cause. Moved here from the gate modules when gates went (remove-gates design D4).
"""

from troupe.core.events import Command, EventStore
from troupe.core.events.lineage import System
from troupe.platform.processes import host_name


def troupe_actor() -> System:
    """troupe acting by itself: the core, on this host (#15)."""
    return System(id=f"core@{host_name()}")


def source_actor(source: str) -> System:
    """A source troupe asked, on this host, as the actor of what it saw (wait-for design D5):
    ``github@build-01``, as troupe's own is ``core@build-01``."""
    return System(id=f"{source}@{host_name()}")


def troupe_command(store: EventStore, person: Command, reason: str | None = None) -> Command:
    """troupe acting by itself within ``person``'s command: the same change id and performance,
    no stage, and ``reason`` when troupe gives one (a question's recommendation taken after its
    deadline, question-timeouts design D7)."""
    return Command(
        store,
        actor=troupe_actor(),
        via="cli",
        reason=reason,
        change=person.change,
        performance=person.performance,
    )


def source_command(store: EventStore, person: Command, source: str) -> Command:
    """The source ``source`` reporting what it saw within ``person``'s command: the same change
    id and performance, as troupe's own (wait-for design D5)."""
    return Command(
        store,
        actor=source_actor(source),
        via="cli",
        reason=None,
        change=person.change,
        performance=person.performance,
    )
