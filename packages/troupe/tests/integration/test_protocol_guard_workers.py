"""The protocol guard's full-run check across pytest-xdist workers (spec: quality-check;
parallel-tests design D4).

The pytester runs are subprocesses: the guard's tally is module state, and this session's own
guard is filling it as these tests run.

Its tests that stay in their own process are in unit/test_protocol_guard_workers_unit.py."""

import os
from pathlib import Path

import pytest

from troupe.core import errors

TESTS_ROOT = next(p for p in Path(__file__).resolve().parents if p.name == "tests")
"""This suite's tests directory, found by name so the file can sit at any depth under it."""

pytest_plugins = ["pytester"]

HERE = TESTS_ROOT
UNEXERCISED = "protocol_guard: no test raised these codes"


@pytest.fixture
def suite(pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch) -> pytest.Pytester:
    """A full run's shape: testpaths set, two tests that make troupe raise nothing."""
    path = os.pathsep.join([str(HERE), os.environ.get("PYTHONPATH", "")])
    monkeypatch.setenv("PYTHONPATH", path)
    pytester.makeini("[pytest]\ntestpaths = tests\n")
    pytester.mkdir("tests")
    pytester.path.joinpath("tests", "test_nothing.py").write_text(
        "def test_one():\n    pass\n\n\ndef test_two():\n    pass\n", encoding="utf-8"
    )
    return pytester


def guarded(pytester: pytest.Pytester, *args: str) -> pytest.RunResult:
    return pytester.runpytest_subprocess("-p", "protocol_guard", "-p", "no:cacheprovider", *args)


def test_a_parallel_full_run_that_raises_no_codes_fails_once_naming_them(
    suite: pytest.Pytester,
) -> None:
    result = guarded(suite, "-n", "2")

    assert result.ret == pytest.ExitCode.TESTS_FAILED
    lines = [line for line in result.outlines if UNEXERCISED in line]
    assert len(lines) == 1, result.stdout.str()
    assert all(code in lines[0] for code in errors.CODES)


def test_a_parallel_run_narrowed_by_k_does_not_check_the_codes(suite: pytest.Pytester) -> None:
    result = guarded(suite, "-n", "2", "-k", "one")

    assert result.ret == pytest.ExitCode.OK
    assert UNEXERCISED not in result.stdout.str()


@pytest.mark.parametrize("workers", [(), ("-n", "2")], ids=["one process", "two workers"])
def test_a_run_given_a_shard_does_not_check_the_codes(
    suite: pytest.Pytester, workers: tuple[str, ...]
) -> None:
    # A stand-in for scripts/shard_pytest.py's option, which the guard reads by its dest, `shard`.
    # It selects nothing, so the run is the full run's shape in every way but the option.
    suite.makeconftest(
        "def pytest_addoption(parser):\n"
        "    parser.addoption('--shard', dest='shard', default=None)\n"
    )

    result = guarded(suite, "--shard", "1/2", *workers)

    assert result.ret == pytest.ExitCode.OK
    assert UNEXERCISED not in result.stdout.str()


def test_a_one_process_full_run_that_raises_no_codes_fails_once_naming_them(
    suite: pytest.Pytester,
) -> None:
    result = guarded(suite)

    assert result.ret == pytest.ExitCode.TESTS_FAILED
    lines = [line for line in result.outlines if UNEXERCISED in line]
    assert len(lines) == 1, result.stdout.str()
    assert all(code in lines[0] for code in errors.CODES)
