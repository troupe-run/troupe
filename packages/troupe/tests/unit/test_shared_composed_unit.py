"""A run in parts' shared-state changes as one (spec: pauses, "A resumed run's changes and audit
cover the whole run"; runner-resume design D10): each part records what changed in its own
window, and the run's end composes them in order."""

import itertools

from hypothesis import given
from hypothesis import strategies as st

from troupe.core.vcs import Change, SharedChange, SharedChanges, SharedState
from troupe.core.workspaces import composed, shared_data, shared_from_data

BRANCH = "refs/heads/scratch"


def _refs(*changes: tuple[str, Change]) -> SharedChanges:
    return SharedChanges(refs=tuple(SharedChange(name, change) for name, change in changes))


def test_a_branch_made_in_an_earlier_part_and_left_is_added() -> None:
    assert composed([_refs((BRANCH, "added")), SharedChanges()]) == _refs((BRANCH, "added"))


def test_each_name_is_judged_by_before_its_first_part_and_after_its_last() -> None:
    cases: dict[tuple[Change, Change], Change | None] = {
        ("added", "changed"): "added",
        ("added", "removed"): None,
        ("changed", "changed"): "changed",
        ("changed", "removed"): "removed",
        ("removed", "added"): "changed",
        # The windows needn't meet: the person removed it while the run waited, and the run
        # made it again, so it was there before the run and is after.
        ("changed", "added"): "changed",
        ("added", "added"): "added",
    }
    for (first, then), expected in cases.items():
        found = composed([_refs((BRANCH, first)), _refs((BRANCH, then))])
        assert found == (_refs((BRANCH, expected)) if expected else SharedChanges()), (first, then)


def test_kinds_are_composed_apart() -> None:
    hook = SharedChanges(hooks=(SharedChange("pre-commit", "added"),))
    found = composed([hook, _refs(("pre-commit", "removed"))])
    assert found.hooks == (SharedChange("pre-commit", "added"),)
    assert found.refs == (SharedChange("pre-commit", "removed"),)


def test_a_record_reads_back_as_it_was_written() -> None:
    changes = SharedChanges(
        refs=(SharedChange(BRANCH, "added"),), config=(SharedChange("config", "changed"),)
    )
    assert shared_from_data(shared_data(changes)) == changes


_STATES = st.lists(
    st.dictionaries(st.sampled_from(["a", "b", "c"]), st.sampled_from(["1", "2"]), max_size=3),
    min_size=1,
    max_size=5,
)


@given(states=_STATES)
def test_parts_that_meet_compose_to_one_comparison_but_for_a_name_put_back(
    states: list[dict[str, str]],
) -> None:
    """Parts whose windows meet compose to the run's start compared with its end, except that a
    name changed and put back as it was is still named, as changed: no part's record says what a
    name held, only how it changed."""
    snapshots = [SharedState(refs=refs) for refs in states]
    windows = [before.compare(after) for before, after in itertools.pairwise(snapshots)]
    whole = snapshots[0].compare(snapshots[-1])
    found = composed(windows)
    direct = {change.name: change.change for change in whole.refs}
    named = {change.name: change.change for change in found.refs}
    for name, change in named.items():
        if name in direct:
            assert change == direct[name]
        else:
            assert change == "changed"
            assert states[0][name] == states[-1][name]
    assert set(direct) <= set(named)
