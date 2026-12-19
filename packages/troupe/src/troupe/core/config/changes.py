"""Config's values and the changes between them (spec: config; config-model design D2; #135).

Config is a tree: an object is a group of values, and anything else (a string, number, boolean or
list) is one value, replaced and compared whole, never merged inside (#135). A path is the list of
keys from the top, such as ``["actors", "tester", "runner"]``.

A change is a list of entries, one per value it changes:

- ``{"path": [...], "before": "sha256:...", "after": value}``: ``before`` is the hash of the old
  value's canonical JSON, absent when there was none; ``after`` is the new value, absent when it's
  removed, and never an object.
- A group is removed as one entry addressed to the group: its ``before`` hashes the whole group.
- A whole actor, runtime, flow, role or person is renamed as one entry: ``{"path": [kind, new],
  "renamedFrom": [kind, old], "before": <the group's hash>}``, with no ``after`` (config-mv design
  D1). A runtime's rename carries the actors that name it, each as an ordinary entry setting its
  ``runtime``, an actor's the flows that name it, each flow's steps as one entry, and a role's the
  people who hold it, each person's roles as one entry.

Entries are sorted by path, so the same change is always written the same way, and an entry that
changes nothing is never written.
"""

import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from troupe.core import strict_json
from troupe.core.config_paths import shown
from troupe.core.errors import TroupeError

Tree = dict[str, Any]
Path = tuple[str, ...]
Entry = dict[str, Any]


def value_hash(value: object) -> str:
    """``sha256:`` and the SHA-256 of ``value``'s canonical JSON, the form event ids hash."""
    return "sha256:" + hashlib.sha256(strict_json.dumps(value).encode("utf-8")).hexdigest()


def get(tree: Mapping[str, Any], path: Sequence[str]) -> object:
    """The value or group at ``path``, or None when there's nothing there."""
    node: object = tree
    for key in path:
        if not isinstance(node, Mapping) or key not in node:
            return None
        node = node[key]
    return node


def leaves(tree: Mapping[str, Any], prefix: Path = ()) -> dict[Path, object]:
    """Every value in ``tree``, by its path. An empty group holds no value, so it has none."""
    found: dict[Path, object] = {}
    for key, node in tree.items():
        path = (*prefix, key)
        if isinstance(node, Mapping):
            found.update(leaves(node, path))
        else:
            found[path] = node
    return found


def _entry(path: Path, old: object, new: object) -> Entry | None:
    entry: Entry = {"path": list(path)}
    if old is not None:
        entry["before"] = value_hash(old)
    if new is not None:
        entry["after"] = new
    if old is not None and new is not None and value_hash(old) == value_hash(new):
        return None
    if old is None and new is None:
        return None
    return entry


def set_value(tree: Mapping[str, Any], path: Sequence[str], value: object) -> list[Entry]:
    """The entries that set ``path`` to ``value``. An object is set as a whole group: each value
    under the path that it adds, changes or removes gets its own entry."""
    path = tuple(path)
    _refuse_null(path, value)
    if isinstance(value, Mapping):
        old = get(tree, path)
        before = leaves(old, path) if isinstance(old, Mapping) else {}
        entries = [_removal_of_value_ancestor(tree, path)]
        if old is not None and not isinstance(old, Mapping):
            entries.append(_entry(path, old, None))
        after = leaves(value, path)
        for leaf in sorted(before.keys() | after.keys()):
            entries.append(_entry(leaf, before.get(leaf), after.get(leaf)))
        return _sorted(entries)
    return _sorted([_removal_of_value_ancestor(tree, path), _entry(path, get(tree, path), value)])


def unset(tree: Mapping[str, Any], path: Sequence[str]) -> list[Entry]:
    """The entry that removes the value or group at ``path``, or none when there's nothing there."""
    return _sorted([_entry(tuple(path), get(tree, path), None)])


UNSET = object()
"""In ``change``'s operations, the value that removes a path."""


RENAMED_FROM = "renamedFrom"


@dataclass(frozen=True)
class Rename:
    """In ``change``'s operations, the value that renames the group at ``source`` to the
    operation's path, a whole actor, runtime, flow, role or person of the same kind (config-mv
    design D1)."""

    source: tuple[str, ...]


def is_rename(entry: Mapping[str, Any]) -> bool:
    """Whether ``entry`` renames a group rather than changing a value."""
    return RENAMED_FROM in entry


def rename(tree: Mapping[str, Any], path: Sequence[str], source: Sequence[str]) -> list[Entry]:
    """The entries that rename the group at ``source`` to ``path``: the rename entry and, for a
    runtime, an entry setting ``runtime`` to the new name on each actor that names the old one, in
    name order; for an actor, an entry setting the steps of each flow that names it (spec:
    config-renames, "An actor's rename carries the flows that name it"); for a role, an entry for
    each ``to`` and each approvers list that names it, a flow's steps in one entry
    (``_role_references``), and an entry setting the roles of each person who holds it ("A role's
    rename carries the people who hold it"). None when there's no group at ``source``; the caller
    refuses that first."""
    from troupe.core.config.kinds import ACTORS, FLOWS, ROLES, RUNTIMES

    group = get(tree, source)
    if not isinstance(group, Mapping):
        return []
    entries: list[Entry] = [
        {"path": list(path), RENAMED_FROM: list(source), "before": value_hash(group)}
    ]
    if source[0] == RUNTIMES:
        found = tree.get(ACTORS)
        actors: Mapping[str, Any] = found if isinstance(found, Mapping) else {}
        for name in sorted(actors):
            actor = actors[name]
            if isinstance(actor, Mapping) and actor.get("runtime") == source[1]:
                at = (ACTORS, name, "runtime")
                entry = _entry(at, source[1], path[1])
                if entry is not None:
                    entries.append(entry)
    if source[0] == ACTORS:
        found = tree.get(FLOWS)
        flows: Mapping[str, Any] = found if isinstance(found, Mapping) else {}
        for name in sorted(flows):
            flow = flows[name]
            steps = flow.get("steps") if isinstance(flow, Mapping) else None
            if not isinstance(steps, list):
                continue
            renamed = [
                {**step, "actor": path[1]}
                if isinstance(step, Mapping) and step.get("actor") == source[1]
                else step
                for step in steps
            ]
            entry = _entry((FLOWS, name, "steps"), steps, renamed)
            if entry is not None:
                entries.append(entry)
    if source[0] == ROLES:
        entries += _role_references(tree, source[1], path[1])
        entries += _carried_holders(tree, source[1], path[1])
    return entries


def _carried_holders(tree: Mapping[str, Any], old: str, new: str) -> list[Entry]:
    """An entry setting each person's roles that name ``old`` to name ``new`` in its place, in
    handle order (people-config design D6)."""
    from troupe.core.config.kinds import PEOPLE
    from troupe.core.people import ROLES as HELD

    found = tree.get(PEOPLE)
    people: Mapping[str, Any] = found if isinstance(found, Mapping) else {}
    entries: list[Entry] = []
    for handle in sorted(people):
        person = people[handle]
        held = person.get(HELD) if isinstance(person, Mapping) else None
        if not isinstance(held, list) or old not in held:
            continue
        entry = _entry(
            (PEOPLE, handle, HELD), held, [new if role == old else role for role in held]
        )
        if entry is not None:
            entries.append(entry)
    return entries


def _renamed_in(approvers: object, old: str, new: str) -> object:
    """``approvers`` with ``old`` replaced by ``new`` in place, when it's a list naming it; else
    as it is."""
    if isinstance(approvers, list) and old in approvers:
        return [new if name == old else name for name in approvers]
    return approvers


def _role_references(tree: Mapping[str, Any], old: str, new: str) -> list[Entry]:
    """The entries a role's rename carries (spec: config-renames, "A role's rename carries every
    to that names it", "A role's rename carries the approvers that name it"; questions-to-roles
    design D5, gates-to-roles design D6): the theatre's and each actor's ``questions.to`` naming
    ``old``, each actor's ``approvers`` naming it, and the steps of each flow with an ``ask`` step
    whose ``with.to`` or a step whose approvers name it, with those renamed, in path order. A
    flow's steps are rewritten in one pass, so a flow naming the role both ways gets one entry."""
    from troupe.core.config.kinds import ACTORS, FLOWS, THEATRE

    entries: list[Entry] = []
    holders: list[tuple[str, ...]] = [(THEATRE,)]
    found = tree.get(ACTORS)
    actors: Mapping[str, Any] = found if isinstance(found, Mapping) else {}
    holders += [(ACTORS, name) for name in sorted(actors)]
    for base in holders:
        at = (*base, "questions", "to")
        if get(tree, at) == old:
            entry = _entry(at, old, new)
            if entry is not None:
                entries.append(entry)
    for name in sorted(actors):
        actor = actors[name]
        approvers = actor.get("approvers") if isinstance(actor, Mapping) else None
        entry = _entry((ACTORS, name, "approvers"), approvers, _renamed_in(approvers, old, new))
        if entry is not None:
            entries.append(entry)
    found = tree.get(FLOWS)
    flows: Mapping[str, Any] = found if isinstance(found, Mapping) else {}
    for name in sorted(flows):
        flow = flows[name]
        steps = flow.get("steps") if isinstance(flow, Mapping) else None
        if not isinstance(steps, list):
            continue
        renamed = [_step_renamed(step, old, new) for step in steps]
        entry = _entry((FLOWS, name, "steps"), steps, renamed)
        if entry is not None:
            entries.append(entry)
    return entries


def _step_renamed(step: object, old: str, new: str) -> object:
    """``step``, with ``old`` renamed to ``new`` where it names the role: an ``ask`` step's
    ``with.to``, and its approvers."""
    step = _ask_renamed(step, old, new)
    if isinstance(step, Mapping) and "approvers" in step:
        return {**step, "approvers": _renamed_in(step["approvers"], old, new)}
    return step


def _ask_renamed(step: object, old: str, new: str) -> object:
    """``step``, with its ``with.to`` set to ``new`` when it's an ``ask`` step asking ``old``."""
    if not isinstance(step, Mapping) or step.get("tool") != "ask":
        return step
    given = step.get("with")
    if not isinstance(given, Mapping) or given.get("to") != old:
        return step
    return {**step, "with": {**given, "to": new}}


def change(
    tree: Mapping[str, Any], operations: Sequence[tuple[Sequence[str], object]]
) -> list[Entry]:
    """The entries of one command that sets each path to its value, or unsets it (``UNSET``), in
    order. A path changed twice keeps its first ``before`` and its last ``after``, and an entry
    that ends where it began is left out, so the command records its net change."""
    current: Tree = _copy(tree)
    net: dict[Path, Entry] = {}
    for path, value in operations:
        if isinstance(value, Rename):
            entries = rename(current, path, value.source)
        elif value is UNSET:
            entries = unset(current, path)
        else:
            entries = set_value(current, path, value)
        for entry in entries:
            key = tuple(entry["path"])
            first = net.get(key)
            merged: Entry = {"path": entry["path"]}
            if is_rename(entry):
                merged[RENAMED_FROM] = entry[RENAMED_FROM]
            before = first.get("before") if first is not None else entry.get("before")
            if before is not None:
                merged["before"] = before
            if "after" in entry:
                merged["after"] = entry["after"]
            net[key] = merged
        current = apply(current, entries)
    kept = [
        entry
        for entry in net.values()
        if not ("after" in entry and entry.get("before") == value_hash(entry["after"]))
        and ("before" in entry or "after" in entry)
    ]
    return _sorted(kept)


def apply(tree: Mapping[str, Any], entries: Sequence[Mapping[str, Any]]) -> Tree:
    """``tree`` after ``entries``, as a new tree. Empty groups are left out.

    Entries are applied in path order, except that a rename applies where it stands in the list:
    the entries before it first, then the move, then those after it. One change's entries never
    touch the names its rename moves between (config-mv design D1), so within a change order
    doesn't matter; across changes, callers pass the entries in the order they were made."""
    result: Tree = _copy(tree)
    run: list[Mapping[str, Any]] = []
    for entry in [*entries, None]:
        if entry is not None and not is_rename(entry):
            run.append(entry)
            continue
        for value in sorted(run, key=lambda e: tuple(e["path"])):
            path = tuple(value["path"])
            if "after" in value:
                _put(result, path, value["after"])
            else:
                _remove(result, path)
        run = []
        if entry is not None:
            group = get(result, entry[RENAMED_FROM])
            _remove(result, tuple(entry[RENAMED_FROM]))
            if isinstance(group, Mapping):
                _put(result, tuple(entry["path"]), _copy(group))
    return _prune(result)


def _removal_of_value_ancestor(tree: Mapping[str, Any], path: Path) -> Entry | None:
    """When a value sits where ``path`` needs a group (``actors.tester`` is a string, and
    ``actors.tester.runner`` is set), the entry that removes it."""
    for depth in range(1, len(path)):
        node = get(tree, path[:depth])
        if node is not None and not isinstance(node, Mapping):
            return _entry(path[:depth], node, None)
    return None


def _sorted(entries: Sequence[Entry | None]) -> list[Entry]:
    return sorted((e for e in entries if e is not None), key=lambda e: tuple(e["path"]))


def _refuse_null(path: Path, value: object) -> None:
    """Refuse a null at ``path`` or anywhere inside its value. One inside a group is named by
    ``path``, the path the person typed, never by the keys inside the value that lead to it: they're
    part of the value, which may hold a password (spec: config-commands, "A refused config value is
    repeated nowhere"; config-set-json-redacts design D7, review of #384)."""
    if value is None or (not isinstance(value, Mapping) and _holds_null(value)):
        raise TroupeError(
            "config.invalid",
            problem=f"{shown(path)} is null: config has no null values.",
            fix=f"To remove {shown(path)}, unset it (troupe config unset {shown(path)}).",
            details={"path": list(path), "rule": "config has no null values"},
        )
    if isinstance(value, Mapping) and _holds_null(value):
        raise TroupeError(
            "config.invalid",
            problem=f"{shown(path)}: a value inside it is null, and config has no null values.",
            fix=f"Leave that field out of the value for {shown(path)}, or unset the field.",
            details={"path": list(path), "rule": "config has no null values"},
        )


def _holds_null(value: object) -> bool:
    if value is None:
        return True
    if isinstance(value, list):
        return any(_holds_null(item) for item in value)
    if isinstance(value, Mapping):
        return any(_holds_null(item) for item in value.values())
    return False


def _copy(tree: Mapping[str, Any]) -> Tree:
    return {k: _copy(v) if isinstance(v, Mapping) else v for k, v in tree.items()}


def _put(tree: Tree, path: Path, value: object) -> None:
    node = tree
    for key in path[:-1]:
        child = node.get(key)
        if not isinstance(child, dict):
            child = {}
            node[key] = child
        node = child
    node[path[-1]] = value


def _remove(tree: Tree, path: Path) -> None:
    node: object = tree
    for key in path[:-1]:
        if not isinstance(node, dict) or key not in node:
            return
        node = node[key]
    if isinstance(node, dict):
        node.pop(path[-1], None)


def _prune(tree: Tree) -> Tree:
    pruned: Tree = {}
    for key, node in tree.items():
        if isinstance(node, dict):
            node = _prune(node)
            if not node:
                continue
        pruned[key] = node
    return pruned
