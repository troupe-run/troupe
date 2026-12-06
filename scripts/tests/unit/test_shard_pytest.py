"""The shard plugin's pure parts: reading `--shard K/N`, and which shard a node id falls in (spec:
quality-check; windows-legs design D1, D2). The plugin's behaviour in a real pytest run is in
integration/test_shard_pytest_runs.py."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

import shard_pytest


@pytest.mark.parametrize(("text", "index", "count"), [("1/1", 1, 1), ("1/2", 1, 2), ("2/2", 2, 2)])
def test_a_shard_is_read_as_its_index_and_count(text: str, index: int, count: int) -> None:
    shard = shard_pytest.parse_shard(text)

    assert (shard.index, shard.count) == (index, count)
    assert str(shard) == text


@pytest.mark.parametrize(
    "text",
    ["0/2", "3/2", "2", "a/b", "1/0", "-1/2", "1/2/3", "", " 1/2", "1 / 2", "½/2", "\u0661/\u0662"],
)
def test_a_value_that_isnt_k_of_n_is_refused_naming_it_and_the_form(text: str) -> None:
    with pytest.raises(shard_pytest.ShardError) as refused:
        shard_pytest.parse_shard(text)

    assert repr(text) in str(refused.value)
    assert "K/N" in str(refused.value)
    assert "1 ≤ K ≤ N" in str(refused.value)


node_ids = st.text(min_size=1, max_size=200)


@given(nodeid=node_ids, count=st.integers(min_value=1, max_value=8))
def test_every_node_id_falls_in_exactly_one_shard_and_always_the_same_one(
    nodeid: str, count: int
) -> None:
    holding = [k for k in range(1, count + 1) if shard_pytest.Shard(k, count).holds(nodeid)]

    assert len(holding) == 1
    assert holding == [shard_pytest.shard_of(nodeid, count)]


def test_a_node_ids_shard_is_fixed_across_releases() -> None:
    # The hash is the contract: a shard failing on CI reproduces locally only if every machine and
    # every later commit put the test in the same shard. A change here moves every test.
    nodeid = "packages/troupe/tests/unit/test_cli.py::test_a_trailing_separator_never_changes"

    assert [shard_pytest.shard_of(nodeid, n) for n in (1, 2, 3, 4)] == [1, 2, 1, 4]


def test_the_cases_of_one_parametrized_test_spread_over_the_shards() -> None:
    cases = [f"tests/integration/test_matrix.py::test_each[case {n}]" for n in range(10)]

    assert {shard_pytest.shard_of(case, 2) for case in cases} == {1, 2}
