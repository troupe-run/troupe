# Tasks

## 1. Reproduce before fixing

- [ ] 1.1 #775: hunt `test_processes.py`'s watch-only tests with `scripts/flake_hunt.py --workers auto --rounds N
  --load 2` (under the slot), with each failure recording whether a raw FSEvents watch on the same directory reported
  the write. Verify: the counts and the store-or-OS finding are in design D5
- [ ] 1.2 #777 and #779: run each test repeated on Windows (the route the owner chooses), with the failure message
  recording the id's state, the image now holding it, and the namespace token at write and read. Verify: the counts,
  and either the reuse or the job-close race observed, are in design D1/D2
- [ ] 1.3 D4: measure whether the boot time behind the macOS and Windows tokens moves while a machine runs (macOS
  locally, Windows in the same CI run). Verify: the result is in design D4, and it is raised with the owner if it
  moves

## 2. Tests hold the processes whose ids they use (design D3)

- [ ] 2.1 Add `packages/troupe/tests/held_processes.py` with `ended_process()` and `HeldProcess`, with unit tests:
  the yielded id reads as ended for the whole block, and on Windows a handle to it is open until the block ends.
  Verify: its tests pass, and `mypy --platform win32` and `--platform linux` are clean
- [ ] 2.2 #779: `test_performance_lease.py` uses `ended_process()`. Verify: the test passes locally, and a planted
  reuse (the id swapped for a live process's) turns it red with the documented `performance.running`, showing the
  test depends on the id being held
- [ ] 2.3 The same exposure: `test_flows_races.py` and `test_run_queries.py` use `ended_process()`. Verify: they pass
- [ ] 2.4 #777: the `stderr-held-open` fake mode ends on a release file, and the test's cleanup creates it instead of
  killing by id. Verify: the test passes. The holder ends within one poll of the file on macOS (checked with a held
  handle on Windows, or `is_running` on POSIX, in the test)
- [ ] 2.5 `run_queries_shared.Child` holds perform's process from `STARTED`, and `kill()` waits on it. Verify: the
  `test_cli_runs.py` tests that kill a perform pass

## 3. #775 (design D5)

- [ ] 3.1 Settle D5 with the owner, using task 1.1's evidence, then implement the decided form with its test. Verify:
  the test passes, and a planted store that never delivers still fails it

## 4. Prove it

- [ ] 4.1 After the fix, run the same stress as task 1: the local hunt with the same rounds and load, and the Windows
  repeats. Verify: zero failures, with the counts reported in design.md and on the issues
- [ ] 4.2 The full check passes (`uv run scripts/check.py`, under the slot)

## Workflow follow-up

- Draft PR closing #775, #777 and #779 (one per cause instead if they split). Act on the review, mark ready, archive,
  then send ready-to-queue to the coordinator.
