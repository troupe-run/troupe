"""The words every split performance is said in: status's notice, every split refusal and the
CLI's line say what each branch left, and what settles it, alike (owner, 2026-11-30; #553). Split
from ``messages``, which re-exports every name here, so a caller still reads them as
``messages.X``; a module of its own only to keep each small enough to review in one read."""

from collections.abc import Sequence

SPLIT = "split"
"""The outcome of a performance ended differently on more than one branch, all merged: it holds
every end, and none is picked (owner, 2026-11-30, "One idea: 'split'")."""


def _count(n: int) -> str:
    return {1: "one", 2: "two", 3: "three"}.get(n, str(n))


def split_said(
    outcome: str | None, ends: Sequence[str], open_parts: Sequence[tuple[int, str, str]]
) -> str:
    """What each branch left, as status and every split refusal say it: "rejected on one; step
    review waiting on two" (owner, 2026-11-30). ``ends``: every end's outcome, when there's
    more than one; ``open_parts``: (seq, step id, changes state) of each run left open, said
    in the order its steps ran."""
    parts: list[str] = [f"{end} on one" for end in ends]
    if not ends and outcome is not None:
        parts.append(outcome)
    grouped: dict[tuple[int, str, str], int] = {}
    for part in open_parts:
        grouped[part] = grouped.get(part, 0) + 1
    for (_, step, state), n in sorted(grouped.items()):
        parts.append(f"step {step} {state} on {_count(n)}")
    return "; ".join(parts) if parts else "every branch settled"


def split_fix(short: str, running: bool, settle: Sequence[str], quote: str = "") -> str:
    """What settles a split performance, said alike by status's notice and the CLI's line
    (#553 review r15, N5): a step still running here is followed, then discarded; else discard,
    when it would go through; else nothing more. ``quote`` marks each command (the CLI's)."""
    if running:
        return (
            f"A step is still running here: follow it with {quote}troupe logs {short} --follow"
            f"{quote}, and {quote}troupe discard {short}{quote} once it stops."
        )
    if "discard" in settle:
        return f"{quote}troupe discard {short}{quote} discards the work every branch left."
    return "Nothing more can be done with it: your files hold whatever your merge kept."


def lines_said(lines: Sequence[tuple[str, str, str | None]]) -> str:
    """What each branch of a split performance left, from its own line: "rejected on one; step
    review's work went on and never landed on one" (#553 review r8). ``lines``: (phase, step id,
    outcome) of each."""

    def one(phase: str, step: str, outcome: str | None) -> str:
        return {
            "in-step": f"step {step} stopped in its run",
            "waiting": f"step {step} waiting at its gate",
            "gone-on": f"step {step}'s work went on and never landed",
            "pending-last": f"step {step}'s work pending",
            "ended-unsettled": f"{outcome} at step {step}, its work left",
            "nothing-kept": "completed with nothing to keep",
            "paused": f"step {step} paused",
            "asking": f"step {step} asking a question",
            "landing": f"its work waiting to land after step {step}",
        }.get(phase, outcome or "settled")

    counted: dict[str, int] = {}
    for phase, step, outcome in lines:
        said = one(phase, step, outcome)
        counted[said] = counted.get(said, 0) + 1
    return "; ".join(f"{said} on {_count(n)}" for said, n in counted.items())
