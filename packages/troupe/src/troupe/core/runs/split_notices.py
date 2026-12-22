"""Status's notice of a performance whose history split across branches that were merged."""

from typing import Any

from troupe.core.client import messages as m
from troupe.core.notices import Notice


def split_notice(summary: m.PerformanceSummary) -> Notice:
    """Status's notice of a performance split across branches (owner, 2026-11-30)."""

    said = (
        m.lines_said([(line.phase, line.step, line.outcome) for line in summary.lines])
        if summary.lines
        else m.split_said(
            summary.outcome if summary.outcome != m.SPLIT else None,
            [end.outcome for end in summary.ends or []],
            [(part.seq, part.step, part.state) for part in summary.open or []],
        )
    )
    details: dict[str, Any] = {
        "performance": summary.performance_id,
        "open": [part.to_data() for part in summary.open or []],
    }
    if summary.ends:
        details["ends"] = [end.to_data() for end in summary.ends]
    elif summary.outcome is not None:
        details["outcome"] = summary.outcome
    return Notice(
        "performance.split",
        f"Performance {summary.performance_id} is split across branches whose histories were "
        f"merged: {said}. troupe picks none of them.",
        m.split_fix(
            summary.performance_id[:8],
            any(part.state == "running" for part in summary.open or []),
            summary.settle or [],
        ),
        details=details,
    )
