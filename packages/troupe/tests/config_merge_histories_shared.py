"""Config histories built in memory, for the merge's tests: recorded events as the store returns
them, two lines off a base, and a check that every order they can arrive in merges the same."""

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import merge_oracle
from troupe.core.config import aggregate
from troupe.core.config.changes import Rename, change
from troupe.core.config.merge import Merged, merge

TESTER: dict[str, Any] = {
    "runner": "scripted",
    "options": {"script": {"steps": [{"exit": 0}]}},
    "expect": [],
}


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


def history_id(seed: object) -> str:
    return "sha256:" + hashlib.sha256(repr(seed).encode()).hexdigest()


def changed_record(n: int, parents: Sequence[str], entries: list[dict[str, Any]]) -> Record:
    state = json.dumps({"changes": entries, "files": []}).encode()
    lineage = {"change": f"{n:026d}", "actor": {"kind": "unknown"}, "at": f"t{n}"}
    return Record(
        history_id(("change", n)), tuple(parents), aggregate.CHANGED, state, n, lineage=lineage
    )


def settled_record(n: int, parents: Sequence[str]) -> Record:
    return Record(history_id(("settle", n)), tuple(sorted(parents)), aggregate.SETTLED, b"{}", n)


def base_records() -> list[Record]:
    """A history of one change, making the actors tester and reviewer."""
    entries = change({}, [(("actors", name), dict(TESTER)) for name in ("tester", "reviewer")])
    return [changed_record(1, [], entries)]


def ancestry(records: Sequence[Record], tip: str) -> list[Record]:
    by_id = {r.id: r for r in records}
    wanted: set[str] = set()
    stack = [tip]
    while stack:
        event = stack.pop()
        if event not in wanted:
            wanted.add(event)
            stack.extend(by_id[event].parents)
    return [r for r in records if r.id in wanted]


def summary(merged: Merged | merge_oracle.Merged) -> tuple[object, ...]:
    return (
        json.dumps(merged.config, sort_keys=True),
        sorted((c.paths, sorted(x.id for x in c.changes), c.rule) for c in merged.conflicts),
        merged.heads,
    )


def step(records: list[Record], n: int, parent: str, operations: list[tuple[Any, object]]) -> str:
    """Record version ``n`` after ``parent``: ``operations`` worked out from its history."""
    state = merge(ancestry(records, parent)).config
    record = changed_record(n, [parent], change(state, operations))
    records.append(record)
    return record.id


def two_lines(
    left: list[list[tuple[Any, object]]], right: list[list[tuple[Any, object]]]
) -> list[Record]:
    """A base (tester and reviewer), then two lines off it, each a list of commands."""
    records = base_records()
    n = 2
    for line in (left, right):
        tip = records[0].id
        for operations in line:
            tip = step(records, n, tip, operations)
            n += 1
    return records


def rename(old: str, new: str) -> list[tuple[Any, object]]:
    return [(("actors", new), Rename(("actors", old)))]


def every_order(records: Sequence[Record]) -> list[list[Record]]:
    """Every order of ``records`` that keeps each parent before its children."""
    if not records:
        return [[]]
    placed = {r.id for r in records}
    ready = [r for r in records if not placed & set(r.parents)]
    return [
        [record, *rest]
        for record in ready
        for rest in every_order([r for r in records if r is not record])
    ]


def in_every_order(records: list[Record]) -> Merged:
    """The merge of ``records``, checked to be the same in every order they can arrive in."""
    first = merge(records)
    for order in every_order(records):
        assert summary(merge(order)) == summary(first)
    return first


CHARACTER: list[tuple[Any, object]] = [(("actors", "tester", "character"), "A")]
