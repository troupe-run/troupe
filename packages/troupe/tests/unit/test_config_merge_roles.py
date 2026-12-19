"""Merges where one line changes a role and another names it in approvers (spec: actors, "An actor's
approvers name troupe and declared roles"; gates-to-roles design D1, D2, Risks).

The histories are built in memory, as in test_config_merge_renames.py: a base declaring ``qa`` and
the actor ``tester``, then two lines off it.
"""

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from troupe.core.config import aggregate
from troupe.core.config.changes import UNSET, Rename, change
from troupe.core.config.kinds import problems
from troupe.core.config.merge import Merged, merge

TESTER: dict[str, Any] = {
    "runner": "scripted",
    "options": {"script": {"steps": [{"exit": 0}]}},
    "expect": [],
}
QA = {"description": "Checks behaviour before release"}
APPROVERS = ("actors", "tester", "approvers")
Operations = list[tuple[Any, object]]


@dataclass(frozen=True)
class Record:
    """A recorded event, as the store returns it."""

    id: str
    parents: tuple[str, ...]
    topic: str
    state: bytes
    version: int
    stream: str = str(aggregate.STREAM)
    path: Path = Path("segment.jsonl")
    line: int = 1
    lineage: dict[str, Any] | None = field(default=None)


def _changed(n: int, parents: Sequence[str], entries: list[dict[str, Any]]) -> Record:
    state = json.dumps({"changes": entries, "files": []}).encode()
    lineage = {"change": f"{n:026d}", "actor": {"kind": "unknown"}, "at": f"t{n}"}
    seed = "sha256:" + hashlib.sha256(repr(("change", n)).encode()).hexdigest()
    return Record(seed, tuple(parents), aggregate.CHANGED, state, n, lineage=lineage)


def _two_lines(left: Operations, right: Operations) -> Merged:
    base_ops: Operations = [(("actors", "tester"), dict(TESTER)), (("roles", "qa"), dict(QA))]
    base = _changed(1, [], change({}, base_ops))
    config = merge([base]).config
    records = [base, _changed(2, [base.id], change(config, left))]
    records.append(_changed(3, [base.id], change(config, right)))
    return merge(records)


NAMES_QA: Operations = [(APPROVERS, ["troupe", "qa"])]


def test_a_role_removed_on_one_line_and_named_on_the_other_is_a_conflict() -> None:
    merged = _two_lines([(("roles", "qa"), UNSET)], NAMES_QA)
    [conflict] = merged.conflicts
    assert conflict.paths == (("actors", "tester"),)
    assert len(conflict.changes) == 2
    assert "qa isn't a declared role" in (conflict.rule or "")


RENAMES_QA: Operations = [(("roles", "quality"), Rename(("roles", "qa")))]


def test_a_role_renamed_on_one_line_and_named_on_the_other_leaves_config_naming_it() -> None:
    # The precondition of the expected failure below, asserted outside it (testing.md).
    merged = _two_lines(RENAMES_QA, NAMES_QA)
    assert merged.config["actors"]["tester"]["approvers"] == ["troupe", "qa"]
    assert "qa" not in merged.config["roles"]
    assert any("qa isn't a declared role" in p.rule for p in problems(merged.config))


@pytest.mark.xfail(
    strict=True,
    reason="#855: a rename isn't a write, so merge doesn't count its line as touching the old name",
)
def test_a_role_renamed_on_one_line_and_named_on_the_other_is_a_conflict() -> None:
    merged = _two_lines(RENAMES_QA, NAMES_QA)
    assert [c.paths for c in merged.conflicts] == [(("actors", "tester"),)]
