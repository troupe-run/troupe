"""What troupe discard says of each person's step's branch it reached, or would (person-steps
design D5): a deleted one, a rehearsal's would-delete or would-keep with why, and what's still
there afterwards."""

from collections.abc import Mapping, Sequence
from typing import Any, TextIO


def discarded_branches(branches: Sequence[Mapping[str, Any]], stdout: TextIO) -> str:
    """Print each person's step's branch the discard deleted (a kept one has its notice), and
    return what's still there, true for every run: troupe deletes no git state but those
    branches (person-steps design D5)."""
    deleted = [str(branch["name"]) for branch in branches if branch["deleted"]]
    for name in deleted:
        print(f"deleted branch {name}", file=stdout)
    if not deleted:
        return (
            "troupe: discarding removes files, not git state: any branches, tags, stashes, config "
            "or hooks the run made are still there (troupe status shows what it saw change)."
        )
    which = "branch" if len(deleted) == 1 else "branches"
    return (
        f"troupe: discarding removes files, and the person's step {which} above, which troupe "
        "made, but no other git state: any other branches, tags, stashes, config or hooks the "
        "run made are still there (troupe status shows what it saw change)."
    )


def rehearsed_branches(branches: Sequence[Mapping[str, Any]], stdout: TextIO) -> None:
    """Print what a rehearsed discard would do with each person's step's branch: delete it, or
    keep it and why, decided by the check the discard makes (D5)."""
    for branch in branches:
        name = branch["name"]
        if branch["deleted"]:
            print(f"would delete branch {name}", file=stdout)
        else:
            print(f"would keep branch {name}: {branch['reason']}", file=stdout)
