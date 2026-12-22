"""The config merge when a rename on one line meets a change on another that names the old name
or the new one (spec: config-renames, "Renames that can't both hold are a conflict";
rename-reference-conflict design D1, D2). Each flow is written as its steps in the order they run
(``flowmaps.as_map``), a step named for its actor.

A rename moves its entity and changes none of its values, so it isn't a write: these check that a
rule broken between the two lines is still their conflict, and that a rename isn't drawn into one
it didn't help cause.
"""

from typing import Any

import pytest

from config_merge_histories_shared import (
    CHARACTER,
    TESTER,
    base_records,
    changed_record,
    in_every_order,
    rename,
    settled_record,
    step,
    two_lines,
)
from flowmaps import as_map
from troupe.core.config import merge as config_merge
from troupe.core.config.changes import UNSET, Rename, Tree, change
from troupe.core.config.kinds import Problem, problems
from troupe.core.config.merge import Conflict, Merged, merge

REFERS_TO_TESTER: list[tuple[Any, object]] = [(("flows", "review"), as_map([{"actor": "tester"}]))]


def _both_ways(
    left: list[list[tuple[Any, object]]], right: list[list[tuple[Any, object]]]
) -> list[Merged]:
    """The merge of two lines, each way round, checked to be the same in every arrival order."""
    return [in_every_order(two_lines(left, right)), in_every_order(two_lines(right, left))]


def _made(conflict: Conflict) -> list[tuple[str, ...]]:
    """The entity each change in ``conflict`` wrote first, or the name its rename took, sorted."""
    return sorted(tuple(c.entries[0]["path"][:2]) for c in conflict.changes)


def test_a_flow_naming_an_actor_another_line_renamed_conflicts_with_the_rename() -> None:
    # Each line is valid alone, and the merge leaves a step naming the actor by the name the
    # other line renamed it away from: the rename touched that name.
    for merged in _both_ways([REFERS_TO_TESTER], [rename("tester", "author")]):
        [conflict] = merged.conflicts
        assert conflict.paths == (("flows", "review"),)
        assert _made(conflict) == [("actors", "author"), ("flows", "review")]
        assert conflict.rule == "step tester's performer tester isn't an actor config has"
        assert merged.config["actors"]["author"] == TESTER


def test_a_reference_to_the_old_name_conflicts_after_the_line_renames_it_again() -> None:
    renames = [rename("tester", "author"), rename("author", "writer")]
    for merged in _both_ways([REFERS_TO_TESTER], renames):
        [conflict] = merged.conflicts
        assert conflict.paths == (("flows", "review"),)
        # The rename away from tester, not the second, which renamed author.
        assert _made(conflict) == [("actors", "author"), ("flows", "review")]


def test_a_flow_named_as_another_line_renames_an_actor_to_conflicts_with_the_rename() -> None:
    # Actors, roles and flows share one set of names: the rename touched its new name too.
    flow: list[tuple[Any, object]] = [(("flows", "author"), as_map([{"actor": "reviewer"}]))]
    for merged in _both_ways([flow], [rename("tester", "author")]):
        [conflict] = merged.conflicts
        assert conflict.paths == (("flows", "author"),)
        assert _made(conflict) == [("actors", "author"), ("flows", "author")]


def test_a_reference_to_the_old_name_and_its_removal_still_conflict_both_ways() -> None:
    removed: list[tuple[Any, object]] = [(("actors", "tester"), UNSET)]
    for merged in _both_ways([REFERS_TO_TESTER], [removed]):
        [conflict] = merged.conflicts
        assert conflict.paths == (("flows", "review"),)
        assert _made(conflict) == [("actors", "tester"), ("flows", "review")]


def test_a_flow_naming_the_new_name_another_line_renamed_to_merges_cleanly() -> None:
    # The flow's line made its own author; the rename on the other line goes elsewhere.
    flow: list[tuple[Any, object]] = [(("flows", "review"), as_map([{"actor": "author"}]))]
    actor: list[tuple[Any, object]] = [(("actors", "author"), TESTER)]
    for merged in _both_ways([actor, flow], [rename("tester", "qa")]):
        assert merged.conflicts == ()


def test_a_rename_with_a_change_elsewhere_on_the_other_line_merges_cleanly() -> None:
    # Nothing on the other line names either name: the rename alone breaks no rule.
    flow: list[tuple[Any, object]] = [(("flows", "review"), as_map([{"actor": "reviewer"}]))]
    for merged in _both_ways([flow, CHARACTER], [rename("tester", "author")]):
        assert merged.conflicts == ()
        assert merged.config["actors"]["author"] == {**TESTER, "character": "A"}


def test_a_rename_that_carried_a_flow_merges_cleanly_with_a_change_to_the_flow() -> None:
    # The flow named tester before the split, so the rename's own change set its step to the new
    # name; the other line giving the flow an input breaks no rule.
    records = base_records()
    with_flow = step(records, 2, records[0].id, REFERS_TO_TESTER)
    step(records, 3, with_flow, rename("tester", "author"))
    step(records, 4, with_flow, [(("flows", "review", "inputs"), {"delay": {"type": "duration"}})])
    merged = in_every_order(records)
    assert merged.conflicts == ()
    assert merged.config["flows"]["review"]["steps"] == {"tester": {"performer": "author"}}


def test_a_line_breaking_the_renamed_actor_alone_isnt_the_renames_conflict() -> None:
    # The rename changes none of the actor's own values, so a value the other line broke is that
    # line's alone: refused when it was recorded, never a merge's conflict.
    broken: list[tuple[Any, object]] = [(("actors", "tester", "character"), 5)]
    for merged in _both_ways([broken], [rename("tester", "author")]):
        assert merged.conflicts == ()


def test_a_rename_before_the_split_isnt_in_conflict_with_a_line_after_it() -> None:
    # Only one line since the split names the old name: it broke the rule alone.
    records = base_records()
    renamed = step(records, 2, records[0].id, rename("tester", "author"))
    step(records, 3, renamed, REFERS_TO_TESTER)
    step(records, 4, renamed, [(("actors", "reviewer", "character"), "A")])
    assert in_every_order(records).conflicts == ()


def test_a_rename_after_a_settled_fork_conflicts_with_a_reference_to_the_old_name() -> None:
    # A settle is in the history but isn't a change: the renames after it are still found.
    records = base_records()
    left = step(records, 2, records[0].id, [(("actors", "reviewer", "character"), "A")])
    right = step(records, 3, records[0].id, [(("actors", "tester", "character"), "B")])
    settle = settled_record(4, [left, right])
    records.append(settle)
    step(records, 5, settle.id, rename("tester", "author"))
    step(records, 6, settle.id, REFERS_TO_TESTER)
    [conflict] = in_every_order(records).conflicts
    assert conflict.paths == (("flows", "review"),)
    assert _made(conflict) == [("actors", "author"), ("flows", "review")]


def test_a_rename_after_another_entry_in_its_change_conflicts_like_one_alone() -> None:
    # troupe records a rename first in its change, but a change is data: one that sets a value
    # first and renames after is read the same way.
    records = base_records()
    state = merge(records).config
    renaming = change(state, rename("tester", "author"))
    setting = change(state, [(("actors", "reviewer", "character"), "A")])
    records.append(changed_record(2, [records[0].id], [*setting, *renaming]))
    step(records, 3, records[0].id, REFERS_TO_TESTER)
    [conflict] = in_every_order(records).conflicts
    assert conflict.paths == (("flows", "review"),)
    assert len(conflict.changes) == 2


def test_a_conflicts_changes_are_listed_in_the_historys_order() -> None:
    records = two_lines([rename("tester", "author")], [REFERS_TO_TESTER])
    [conflict] = merge(records).conflicts
    assert [c.id for c in conflict.changes] == [records[1].id, records[2].id]


ROLE_RULE = "names a role config doesn't have"


def _naming_roles(config: Tree) -> list[Problem]:
    """``problems``, and a stand-in for a rule that names a role from another entity: an actor's
    character naming a role by ``role:<name>``. No rule on main names a role yet."""
    found = list(problems(config))
    roles = config.get("roles", {})
    for name, actor in sorted(config.get("actors", {}).items()):
        character = actor.get("character", "") if isinstance(actor, dict) else ""
        if character.startswith("role:") and character[5:] not in roles:
            related = (("roles", character[5:]),)
            found.append(Problem(("actors", name), ROLE_RULE, "Name a role.", related=related))
    return found


def test_an_actor_naming_a_role_another_line_renamed_conflicts_with_the_rename(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The rename and the reference are found the same way for every kind.
    monkeypatch.setattr(config_merge, "problems", _naming_roles)
    role: list[tuple[Any, object]] = [(("roles", "qa"), {"description": "Checks behaviour."})]
    renamed: list[tuple[Any, object]] = [(("roles", "quality"), Rename(("roles", "qa")))]
    naming: list[tuple[Any, object]] = [(("actors", "tester", "character"), "role:qa")]
    for left, right in ((naming, renamed), (renamed, naming)):
        records = base_records()
        with_role = step(records, 2, records[0].id, role)
        step(records, 3, with_role, left)
        step(records, 4, with_role, right)
        merged = in_every_order(records)
        [conflict] = merged.conflicts
        assert conflict.paths == (("actors", "tester"),)
        assert conflict.rule == ROLE_RULE
        assert _made(conflict) == [("actors", "tester"), ("roles", "quality")]


def test_a_rule_spanning_the_renamed_entitys_own_values_isnt_the_renames_conflict() -> None:
    # An actor's approvers are refused whatever its other values (remove-gates design D1): the
    # rename changes nothing the refusal reads, so the other line broke it alone.
    records = base_records()
    in_theatre = step(records, 2, records[0].id, [(("actors", "tester", "workspace"), "theatre")])
    step(records, 3, in_theatre, rename("tester", "author"))
    step(records, 4, in_theatre, [(("actors", "tester", "approvers"), ["director"])])
    assert in_every_order(records).conflicts == ()


def test_a_name_a_rename_passed_through_isnt_the_renames_once_another_entity_has_it() -> None:
    # One line renames tester to author and on to writer; another makes a new author, and two
    # lines off it break a rule between them. The first line's author is gone: it isn't in it.
    records = base_records()
    to_author = step(records, 2, records[0].id, rename("tester", "author"))
    step(records, 3, to_author, rename("author", "writer"))
    made = step(records, 4, records[0].id, [(("actors", "author"), dict(TESTER))])
    step(records, 5, made, [(("actors", "author", "workspace"), "theatre")])
    step(records, 6, made, [(("flows", "review"), as_map([{"actor": "author"}]))])
    [conflict] = in_every_order(records).conflicts
    assert conflict.paths == (("flows", "review"),)
    assert _made(conflict) == [("actors", "author"), ("flows", "review")]


def test_a_name_a_rename_took_isnt_the_renames_once_its_line_removed_the_entity() -> None:
    # As above, but the first line removes author: the name is the new author's alone.
    records = base_records()
    to_author = step(records, 2, records[0].id, rename("tester", "author"))
    step(records, 3, to_author, [(("actors", "author"), UNSET)])
    made = step(records, 4, records[0].id, [(("actors", "author"), dict(TESTER))])
    step(records, 5, made, [(("actors", "author", "workspace"), "theatre")])
    step(records, 6, made, [(("flows", "review"), as_map([{"actor": "author"}]))])
    [conflict] = in_every_order(records).conflicts
    assert conflict.paths == (("flows", "review"),)
    assert records[1].id not in [c.id for c in conflict.changes]  # the rename


def test_a_rename_onto_a_name_its_entity_waits_for_isnt_in_a_conflict_over_that_name() -> None:
    # Two lines rename tester, so it falls back to tester, and a third renames reviewer onto
    # tester: config shows the first under the name, and reviewer's waits, hidden. A fourth line's
    # flow named tester clashes with the actor shown there, which that line already had: the
    # rename onto tester isn't shown under it, so it isn't in that conflict.
    records = base_records()
    step(records, 2, records[0].id, rename("tester", "qa"))
    step(records, 3, records[0].id, rename("tester", "checker"))
    step(records, 4, records[0].id, rename("reviewer", "tester"))
    step(records, 5, records[0].id, [(("flows", "tester"), as_map([{"actor": "tester"}]))])
    merged = in_every_order(records)
    assert [c.paths for c in merged.conflicts] == [(("actors", "tester"),)]


@pytest.mark.parametrize(
    "other",
    [rename("tester", "author"), [(("actors", "tester"), UNSET)]],
    ids=["renamed", "removed"],
)
def test_a_rename_left_out_by_a_name_conflict_isnt_in_conflict_with_its_own_line(
    other: list[tuple[Any, object]],
) -> None:
    # One line renames tester to qa and names qa in a flow; the other renames or removes tester.
    # The name conflict leaves the rename out, so the flow names nothing, but that's the name
    # conflict's to resolve: the rename isn't shown under qa, so it isn't in a second conflict.
    flow: list[tuple[Any, object]] = [(("flows", "review"), as_map([{"actor": "qa"}]))]
    to_qa = [rename("tester", "qa"), flow]
    for merged in _both_ways(to_qa, [other]):
        assert [c.paths for c in merged.conflicts] == [(("actors", "tester"),)]
