# Tasks

## 1. The marker and its failure report

- [x] 1.1 Add `scripts/timing_pytest.py` (design D1, D2): registers `timing_sensitive`, refuses a malformed marker at
  collection naming the test, the argument and `issue=<positive whole number>`, adds the marked entry to each report's
  `user_properties`, and with `--timing-report PATH` writes the controller's JSON report of failures (node id, phase,
  marked, issue, first lines of the crash) and the exit status; load it from `pyproject.toml`'s `addopts`. Verify:
  unit tests for the marker's validation and the report's shape, and integration tests in pytester runs (one process
  and `-n 2`) for a marked failure, an unmarked failure, a setup error, a collection error, a malformed marker, and no
  report without the option.
- [x] 1.2 Confirm a run of explicit node ids doesn't count as a full run for the catalogued-codes check (quality-check,
  "A full run checks every catalogued code was raised"), so a re-run can't fail on codes it was never meant to raise.
  Verify: an integration test re-running one node id of a suite with a catalogued code that only another test raises
  passes.

## 2. The re-run in check.py

- [x] 2.1 In `scripts/check.py`, pass `--timing-report` to the tests gate off GitHub Actions only, and decide from its
  report: re-run the failed marked tests once with `pytest -n 0`, or refuse at once (design D3, D4). Verify: unit tests
  of the decision for every case (all marked, one unmarked beside marked, a collection error, no report, exit codes 2
  to 5, an empty failure list with exit 1), and a unit test that the gates' command lines on GitHub Actions are exactly
  what they were before the change, for the full, scoped, sharded and delivery forms.
- [x] 2.2 Name each twice-failing test with its marker's issue, or with the `gh issue create ... --project "troupe
  roadmap" --title "Flaky: ..."` to file one (D3). Verify: unit tests of both messages.
- [x] 2.3 End-to-end, in a throwaway project whose tests are run by check.py's tests gate: a marked test that fails
  once passes the gate and is recorded; one that fails twice refuses; an unmarked failure refuses at once with nothing
  re-run; with `GITHUB_ACTIONS=true` a marked failure refuses at once and nothing is recorded. Verify: those four
  integration tests pass.

## 3. The record and its reader

- [x] 3.1 Append each passing re-run to `<git common dir>/troupe-check/timing-reruns.jsonl`, one write per line, and
  fail the gate naming the file and the error when it can't (design D5). Verify: unit tests of the line's fields, an
  integration test that two worktrees of one clone write to the same file, and one that an unwritable directory fails
  the gate.
- [x] 3.2 Add `scripts/timing_reruns.py` (grouped by test, most re-runs first; `--since <days>`; a malformed line is an
  error naming the file and line) and list it in `check-paths.toml`'s `scripts` scope. Verify: unit tests of the
  grouping, `--since`, an empty or missing record, and a malformed line.

## 4. Marking the tests

- [x] 4.1 Mark every test in design D7's list, with `issue=<n>` for those an open flaky-test issue names, and #830's
  whole test (every case uses the 0.3 s idle timeout). Verify: `uv run pytest -m timing_sensitive --collect-only -q`
  lists exactly D7's tests, and no test body changed (`git diff` shows only decorators, imports and `pytestmark`).

## 5. Documentation

- [x] 5.1 `contributing/testing.md`: a "Timing-sensitive tests" section with the marker, when a test earns it and when
  it doesn't (D6), what the local check does with it, and where the record is and how to read it. Point to it from
  `contributing/flake-hunt.md` and from `contributing/working-on-a-pr.md`'s "raise a flaky-test issue" line. Verify:
  the docs tests pass under `--scope docs`.
- [x] 5.2 Update `check.py`'s docstring with the re-run (D3, D4). Verify: reading it against the code; `ruff` and
  `mypy --strict` pass.

## 6. Verification

- [ ] 6.1 Run the full check with the slot (`uv run scripts/check.py`), and mutation on the new unit-tested modules one
  at a time (`timing_pytest`, `timing_reruns`, check.py's new functions), unit tests only. Verify: the check passes,
  and every surviving mutant is killed or explained in the pull request.

## Workflow follow-up

- Draft pull request closing #824; act on Claude's review; archive by amending the last implementation commit; mark
  ready; send ready-to-queue to the coordinator (the owner queues: the change touches `scripts/`).
