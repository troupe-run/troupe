"""The shard plugin in real pytest runs, each in a child process (spec: quality-check; windows-legs
design D1, D2)."""

import re
from pathlib import Path

import pytest

import shard_pytest

pytest_plugins = ["pytester"]

SCRIPTS = Path(shard_pytest.__file__).resolve().parent
TESTS = 24
EVERY = {f"suite/test_a.py::test_each[{n}]" for n in range(TESTS)}
PASSED = re.compile(r"^PASSED (\S+)$")


@pytest.fixture(name="suite")
def suite_fixture(pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch) -> pytest.Pytester:
    """A project with one suite of 24 tests, run with the shard plugin and no other of troupe's."""
    monkeypatch.setenv("PYTHONPATH", str(SCRIPTS))
    monkeypatch.delenv("PYTEST_ADDOPTS", raising=False)
    pytester.makeini("[pytest]\ntestpaths = suite\naddopts = -p shard_pytest -p no:cacheprovider\n")
    pytester.mkdir("suite")
    pytester.path.joinpath("suite", "test_a.py").write_text(
        "import pytest\n\n\n"
        f"@pytest.mark.parametrize('n', range({TESTS}))\n"
        "def test_each(n):\n    pass\n",
        encoding="utf-8",
    )
    return pytester


def ran(result: pytest.RunResult) -> set[str]:
    """The node ids `-rA`'s summary lists as passed."""
    return {m[1] for line in result.outlines if (m := PASSED.match(line.strip()))}


@pytest.mark.parametrize("workers", [(), ("-n", "2")], ids=["one process", "two workers"])
def test_two_shards_run_disjoint_halves_whose_union_is_the_suite(
    suite: pytest.Pytester, workers: tuple[str, ...]
) -> None:
    first = suite.runpytest_subprocess("-rA", "--shard", "1/2", *workers)
    second = suite.runpytest_subprocess("-rA", "--shard", "2/2", *workers)

    assert first.ret == second.ret == pytest.ExitCode.OK
    assert ran(first)
    assert ran(second)
    assert ran(first).isdisjoint(ran(second))
    assert ran(first) | ran(second) == EVERY
    assert ran(first) == {n for n in EVERY if shard_pytest.shard_of(n, 2) == 1}


def test_the_tests_left_out_of_a_shard_are_counted_as_deselected(suite: pytest.Pytester) -> None:
    result = suite.runpytest_subprocess("-rA", "--shard", "2/2")

    outcomes = result.parseoutcomes()
    assert outcomes["passed"] + outcomes["deselected"] == TESTS
    assert outcomes["passed"] == len(ran(result))


def test_without_a_shard_every_test_runs(suite: pytest.Pytester) -> None:
    result = suite.runpytest_subprocess("-rA")

    assert ran(result) == EVERY
    assert "deselected" not in result.parseoutcomes()


def test_a_malformed_shard_stops_the_run_before_any_test_naming_it(
    suite: pytest.Pytester,
) -> None:
    result = suite.runpytest_subprocess("--shard", "2")

    assert result.ret == pytest.ExitCode.USAGE_ERROR
    assert "--shard '2' isn't a shard" in result.stderr.str()
    assert "K/N" in result.stderr.str()
    assert ran(result) == set()
