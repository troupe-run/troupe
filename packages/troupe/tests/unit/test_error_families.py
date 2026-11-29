"""The error catalogue split by code family (spec: protocol; split-error-schema design D1-D4).

error.schema.json is the entry point; each family's branches are in error/<family>.schema.json.
Splitting mustn't change what validates, so each check here compares the split catalogue with
``catalogues.flat``: the same branches in one oneOf, as the catalogue was before the split. The
protocol guard makes the same comparison on every error the test suite constructs.
"""

from pathlib import Path
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from catalogues import branches, code_of, detail_keys, family_codes, flat_validator, parts
from protocol_schemas import PROTOCOL_BASE, SCHEMAS, SHIPPED, load, validator_for

# Requirement: The error catalogue has one entry point, split by code family

CATALOGUE = "error.schema.json"
FAMILIES = SCHEMAS / "error"
CODES = branches(CATALOGUE)


def _verdicts(data: object) -> tuple[bool, bool]:
    """Whether ``data`` validates against the split catalogue, and against the flat one."""
    split = validator_for(PROTOCOL_BASE + CATALOGUE, SHIPPED).is_valid(data)
    return split, flat_validator(CATALOGUE, SHIPPED).is_valid(data)


@pytest.mark.parametrize("path", sorted(FAMILIES.glob("*.schema.json")), ids=lambda p: p.name)
def test_each_family_file_holds_only_codes_of_the_family_it_is_named_for(path: Path) -> None:
    family = path.name.removesuffix(".schema.json")
    strays = [code for code in map(code_of, family_codes(path)) if code.split(".")[0] != family]
    assert strays == [], f"{path.name} holds codes of another family: {strays}"


def test_the_catalogue_refers_to_every_family_file_and_holds_no_branch_in_place() -> None:
    referred = [path for path, _ in parts(CATALOGUE)]
    assert None not in referred
    assert sorted(map(str, referred)) == sorted(map(str, FAMILIES.glob("*.schema.json")))


def test_no_two_branches_share_a_code() -> None:
    codes = [code_of(branch) for _, family in parts(CATALOGUE) for branch in family]
    assert len(codes) == len(set(codes)) == len(CODES)


def _references(node: object) -> list[str]:
    if isinstance(node, dict):
        own = [node["$ref"]] if isinstance(node.get("$ref"), str) else []
        return own + [ref for value in node.values() for ref in _references(value)]
    if isinstance(node, list):
        return [ref for item in node for ref in _references(item)]
    return []


@pytest.mark.parametrize("path", sorted(FAMILIES.glob("*.schema.json")), ids=lambda p: p.name)
def test_every_reference_in_a_family_file_leads_out_of_error(path: Path) -> None:
    # A branch's references were written relative to protocol/; in error/ each is rebased onto
    # ../, and "#" (the whole error) became ../error.schema.json, not the family file.
    assert [ref for ref in _references(load(path)) if not ref.startswith("../")] == []


ERROR = {"code": "internal.unexpected", "problem": "p", "fix": "f"}

CASES: list[tuple[str, dict[str, Any], bool]] = [
    ("a code without details, bare", ERROR, True),
    (
        "a code's details",
        {**ERROR, "code": "usage.unknown-command", "details": {"command": "x"}},
        True,
    ),
    (
        "a whole error inside the details",
        {**ERROR, "code": "effects.audit-failed", "details": {"error": ERROR}},
        True,
    ),
    (
        "a list of whole errors inside the details",
        {**ERROR, "code": "effects.check-failed", "details": {"errors": [ERROR, ERROR]}},
        True,
    ),
    (
        "an inner error with a field errors don't have",
        {**ERROR, "code": "effects.audit-failed", "details": {"error": {**ERROR, "extra": 1}}},
        False,
    ),
    (
        "an inner error with an unlisted code",
        {
            **ERROR,
            "code": "effects.audit-failed",
            "details": {"error": {**ERROR, "code": "made.up"}},
        },
        False,
    ),
    ("an unlisted code", {**ERROR, "code": "made.up"}, False),
    ("no code", {"problem": "p", "fix": "f"}, False),
    ("a field errors don't have", {**ERROR, "extra": 1}, False),
    ("details on a code that allows none", {**ERROR, "details": {}}, False),
    ("a code's required details missing", {**ERROR, "code": "usage.unknown-command"}, False),
    (
        "a detail the code's schema doesn't define",
        {**ERROR, "code": "usage.unknown-command", "details": {"command": "x", "bogus": 1}},
        False,
    ),
    ("an empty path", {**ERROR, "path": ""}, False),
]


@pytest.mark.parametrize(("data", "valid"), [c[1:] for c in CASES], ids=[c[0] for c in CASES])
def test_the_split_and_the_flat_catalogue_give_the_expected_verdict(
    data: dict[str, Any], valid: bool
) -> None:
    assert _verdicts(data) == (valid, valid)


def _json() -> st.SearchStrategy[object]:
    scalars = st.none() | st.booleans() | st.integers() | st.text(max_size=5)
    return st.recursive(
        scalars,
        lambda inner: (
            st.lists(inner, max_size=3) | st.dictionaries(st.text(max_size=5), inner, max_size=3)
        ),
        max_leaves=6,
    )


@st.composite
def _errors(draw: st.DrawFn) -> dict[str, object]:
    code = draw(st.sampled_from([*sorted(CODES), "made.up", "config", "config.made-up"]))
    data: dict[str, object] = {
        "code": code,
        "problem": draw(st.sampled_from(["p", ""])),
        "fix": "f",
    }
    if draw(st.booleans()):
        data["path"] = draw(st.sampled_from(["/theatre", ""]))
    if draw(st.booleans()):
        keys = sorted(detail_keys(CODES.get(code, {}).get("properties", {}).get("details"))) or [
            "x"
        ]
        names = st.sampled_from([*keys, "notADetail"])
        data["details"] = draw(st.dictionaries(names, _json() | st.just(ERROR), max_size=4))
    if draw(st.integers(0, 9)) == 0:
        data["extra"] = 1
    return data


@given(_errors())
def test_the_split_and_the_flat_catalogue_agree_on_any_error(data: dict[str, object]) -> None:
    split, flat = _verdicts(data)
    assert split == flat
