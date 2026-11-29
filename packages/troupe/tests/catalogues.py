"""The error and notice catalogues in protocol/, read for tests (spec: protocol; design D5).

A catalogue's ``oneOf`` holds its branches, one per code, in place (``notice.schema.json``) or in
files it refers to, one per code family (``error.schema.json``, whose families are in ``error/``,
each file's branches in its ``$defs/codes``: split-error-schema design D1). A family file's
references are written relative to ``error/``.
"""

from functools import cache
from pathlib import Path
from typing import Any

import jsonschema
from referencing import Resource
from referencing.jsonschema import DRAFT202012

from protocol_schemas import PROTOCOL_BASE, SCHEMAS, bound, load, registry

Branch = dict[str, Any]

FAMILY_CODES = "/$defs/codes"
"""Where a family file holds its branches, as a JSON pointer."""


def family_codes(path: Path) -> list[Branch]:
    """The branches the family file at ``path`` holds."""
    codes: list[Branch] = load(path)["$defs"]["codes"]["oneOf"]
    return codes


def parts(name: str) -> list[tuple[Path | None, list[Branch]]]:
    """Each entry of the ``name`` schema's ``oneOf``, in order: the family file it refers to and
    that file's branches, or None and the one branch held in place."""
    found: list[tuple[Path | None, list[Branch]]] = []
    for entry in load(SCHEMAS / name)["oneOf"]:
        if set(entry) == {"$ref"}:
            file, _, pointer = entry["$ref"].partition("#")
            if pointer != FAMILY_CODES:
                msg = f"{name}: {entry['$ref']!r} doesn't refer to a family file's #{FAMILY_CODES}"
                raise ValueError(msg)
            path = (SCHEMAS / name).parent / file
            found.append((path, family_codes(path)))
        else:
            found.append((None, [entry]))
    return found


def code_of(branch: Branch) -> str:
    code: str = branch["properties"]["code"]["const"]
    return code


def branches(name: str) -> dict[str, Branch]:
    """Each code in the ``name`` schema's catalogue, with its branch as its file holds it."""
    return {code_of(branch): branch for _, family in parts(name) for branch in family}


def positions(name: str) -> dict[str, tuple[int, ...]]:
    """Each code's place in the catalogue: its entry's index in the ``oneOf``, then, for a family
    file, its branch's index in that file's ``oneOf``."""
    return {
        code_of(branch): (entry,) if path is None else (entry, number)
        for entry, (path, family) in enumerate(parts(name))
        for number, branch in enumerate(family)
    }


def _unrebase(node: object, path: Path) -> object:
    """``node`` from the family file at ``path``, its references made relative to protocol/."""
    if isinstance(node, list):
        return [_unrebase(item, path) for item in node]
    if not isinstance(node, dict):
        return node
    copied = {key: _unrebase(value, path) for key, value in node.items()}
    ref = node.get("$ref")
    if isinstance(ref, str):
        if not ref.startswith("../"):
            msg = f"{path.name}: the reference {ref!r} doesn't start ../, as a family file's must"
            raise ValueError(msg)
        target = ref.removeprefix("../")
        top, _, fragment = target.partition("#")
        copied["$ref"] = f"#{fragment}" if top == "error.schema.json" else target
    return copied


def flat(name: str) -> dict[str, Any]:
    """The ``name`` catalogue with every family's branches in its own ``oneOf``, as one file: what
    the catalogue was before it was split (split-error-schema design D3). Its $id sits beside the
    catalogue's, so the references resolve the same way."""
    schema = load(SCHEMAS / name)
    branches = [
        branch if path is None else _unrebase(branch, path)
        for path, family in parts(name)
        for branch in family
    ]
    return {**schema, "$id": f"{PROTOCOL_BASE}flat-{name}", "oneOf": branches}


@cache
def flat_validator(name: str, runner: str | None) -> jsonschema.Draft202012Validator:
    """A validator for :func:`flat`, with ``runner`` bound as ``validator_for`` binds it."""
    schema = flat(name)
    resources = registry().with_resource(
        schema["$id"], Resource.from_contents(schema, default_specification=DRAFT202012)
    )
    root = bound(schema["$id"], runner) if runner is not None else {"$ref": schema["$id"]}
    return jsonschema.Draft202012Validator(root, registry=resources)


def detail_keys(node: object) -> set[str]:
    """Every property name under a details schema, however deeply nested."""
    if isinstance(node, dict):
        names = (
            set(node.get("properties", {})) if isinstance(node.get("properties"), dict) else set()
        )
        return names | {key for value in node.values() for key in detail_keys(value)}
    if isinstance(node, list):
        return {key for item in node for key in detail_keys(item)}
    return set()
