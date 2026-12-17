"""check.py --shard runs every gate, narrows only the tests to one shard, and refuses a malformed
shard before any gate (spec: quality-check; windows-legs design D3).

Its tests that start a process are in integration/test_check_scope_integration.py."""

from pathlib import Path

import pytest

import check
import shard_pytest

Calls = list[tuple[list[tuple[str, list[str]]], shard_pytest.Shard | None]]

fulls: list[bool] = []
"""Whether main told each run_gates call its tests gate is a full run, beside `ran`."""


@pytest.fixture
def ran(monkeypatch: pytest.MonkeyPatch) -> Calls:
    """What main hands run_gates, with the hooks left alone."""
    calls: Calls = []
    fulls.clear()

    def run_gates(
        steps: list[tuple[str, list[str]]],
        cwd: Path,
        scopes: tuple[str, ...] = (),
        shard: shard_pytest.Shard | None = None,
        report: Path | None = None,
        full: bool = False,
    ) -> int:
        calls.append((steps, shard))
        fulls.append(full)
        return 0

    monkeypatch.setattr(check, "run_gates", run_gates)
    monkeypatch.setattr(check, "activate_git_hooks", lambda root: None)
    return calls


def test_a_shard_runs_every_gate_and_narrows_only_the_tests() -> None:
    full = dict(check.gates())
    sharded = dict(check.gates(shard=shard_pytest.parse_shard("1/2")))
    assert list(sharded) == list(full)
    for label in full:
        if label != "tests":
            assert sharded[label] == full[label]
    assert sharded["tests"] == [*full["tests"], "--shard", "1/2"]


def test_a_shard_of_a_scope_narrows_by_both() -> None:
    tests = dict(check.gates(("docs",), shard=shard_pytest.parse_shard("2/2")))["tests"]
    assert tests[-4:] == ["-m", "docs", "--shard", "2/2"]


def test_the_leg_measures_no_coverage_from_a_shard() -> None:
    steps = dict(check.gates(leg=True, shard=shard_pytest.parse_shard("1/2")))
    assert "--cov" not in steps["tests"]
    assert "not measured" in steps["coverage"][-1]


def test_main_hands_the_shard_to_the_gates(ran: Calls) -> None:
    assert check.main(["--shard", "2/2"]) == 0
    [(steps, shard)] = ran
    assert shard == shard_pytest.Shard(2, 2)
    assert dict(steps)["tests"][-2:] == ["--shard", "2/2"]
    assert fulls == [False]


def test_without_a_shard_the_tests_gate_is_unchanged(ran: Calls) -> None:
    assert check.main([]) == 0
    [(steps, shard)] = ran
    assert shard is None
    assert "--shard" not in dict(steps)["tests"]
    assert fulls == [True]


@pytest.mark.parametrize("value", ["3/2", "0/2", "2", "a/b"])
def test_a_malformed_shard_is_refused_before_any_gate_naming_it_and_the_form(
    ran: Calls, value: str
) -> None:
    with pytest.raises(SystemExit) as refused:
        check.main(["--shard", value])
    message = str(refused.value.code)
    assert repr(value) in message
    assert "K/N" in message
    assert ran == []


def test_delivery_with_a_shard_is_refused_saying_a_deliverys_checks_arent_split(
    ran: Calls,
) -> None:
    with pytest.raises(SystemExit) as refused:
        check.main(["--delivery", "--shard", "1/2"])
    message = str(refused.value.code)
    assert "--delivery" in message
    assert "a delivery's checks aren't split" in message
    assert "takes no --shard" in message
    assert ran == []
