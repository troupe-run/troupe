# Tasks

## 1. Reproduce before fixing

- [x] 1.1 #775: hunt `test_processes.py`'s watch-only tests with `scripts/flake_hunt.py --workers auto --rounds N
  --load 2` (under the slot), with each failure recording whether a raw FSEvents watch on the same directory reported
  the write. Verify: the counts and the store-or-OS finding are in design D5
- [x] 1.2 #777 and #779: run each test repeated on Windows (the route the owner chooses), with the failure message
  recording the id's state, the image now holding it, and the namespace token at write and read. Verify: the counts,
  and either the reuse or the job-close race observed, are in design D1/D2
- [x] 1.3 D4: measure whether the boot time behind the macOS and Windows tokens moves while a machine runs (macOS
  locally, Windows in the same CI run). Verify: the result is in design D4, and it is raised with the owner if it
  moves

## 2. Tests hold the processes whose ids they use (design D3)

- [x] 2.1 Add `packages/troupe/tests/held_processes.py` with `ended_process()` and `HeldProcess`, with unit tests:
  the yielded id reads as ended for the whole block, and on Windows a handle to it is open until the block ends.
  Verify: its tests pass, and `mypy --platform win32` and `--platform linux` are clean
- [x] 2.2 #779: `test_performance_lease.py` uses `ended_process()`. Verify: the test passes locally, and a planted
  reuse (the id swapped for a live process's) turns it red with the documented `performance.running`, showing the
  test depends on the id being held
- [x] 2.3 The same exposure: `test_flows_races.py` and `test_run_queries.py` use `ended_process()`. Verify: they pass
- [x] 2.4 #777: the `stderr-held-open` fake mode ends on a release file, and the test's cleanup creates it instead of
  killing by id. Verify: the test passes. On POSIX the test waits for the holder to end (`is_running`) once the file
  is there, and it ended within one poll on macOS. On Windows the runner's job close has already ended it, so the
  test doesn't act on its id at all
- [x] 2.5 `run_queries_shared.Child` holds perform's process from `STARTED`, and `kill()` waits on it. Verify: the
  `test_cli_runs.py` tests that kill a perform pass

## 3. #775 (design D5)

- [x] 3.1 Settle D5 with the owner, using task 1.1's evidence, then implement the decided form with its test. Verify:
  the test passes, and a planted store that never delivers still fails it

## 4. #781: the quiet tests wait for the subscription's own start-up read (design D6)

- [x] 4.1 `test_a_listened_store_reads_a_segment_only_when_its_watch_reports_a_change` and `test_run_queries.py`'s
  quiet-follow test wait for a read on the `troupe-subscription` thread before `settle`. Verify: both pass, and with
  the subscription thread's start delayed by 2 s (a scratch patch) the old tests fail and the new ones pass
- [x] 4.2 Re-run task 1.1's hunt with the probe that exposed it. Verify: 0 failures of #781's test, counts in design D6

## 4a. #780: name the lock if the refusal comes back (design D7)

- [x] 4a.1 `test_two_answers_at_once_record_one_and_refuse_the_other_not_asking` records every `locks.hold` with its
  path, thread and stack, and a `lock.already-held` refusal fails with them. Verify: the test passes, and a planted
  plain `directory_lock` both answers take at once fails it naming the lock, the other thread's stack and the refusal's

## 4b. #783: every test that waits on the OS alone uses the OS's bound (design D8)

- [x] 4b.1 `OS_REPORT_WITHIN` and `os_silent()` in `storetesting.py`; the raw-watch tests (and the watcher child) wait
  for it and fail naming the OS; the store's subscription and first-event tests are held to `WITHIN` from the OS's
  own report on the nearest existing directory, which the witness follows toward `events/` (4e.1). Verify: the tests pass; a planted silent OS fails #783's test and both
  store tests naming the OS, and a planted store that never delivers fails both store tests as the store's

- [x] 4b.2 #798: following's watch-only test waits for each later event against the OS's own report, with the store's
  intervals past the test's length, the OS-report helpers moved to `storetesting.py`. Verify: the test passes; a
  planted silent OS fails it naming the OS, and a planted following that never shows a later event fails it as
  following's

## 4c. An OS silent past its bound skips the test, judged by a witness watch (design D9)

- [x] 4c.1 `within_os_report` skips naming `fseventsd` when its independent watch hears nothing for `OS_REPORT_WITHIN`;
  the raw-watch tests wait through `heard()`, held to a second watch of the same directory, and the 10,000-file test
  judges its child's QUIET by a witness in the parent. Verify: the tests pass; a planted silent OS skips the raw-watch,
  store and following tests naming the OS, and a planted watch, store or following that never delivers while the
  witness hears fails naming its own side

## 4d. The fastest delivery is timed from the OS's report (design D10)

- [x] 4d.1 `from_report()` and `OsReports.first()`; the raw append, store listener, port and following tests time each
  delay from the witness's first report; the port test counts a delivery by the report and the last notification
  before the write, and skips naming the OS's lag when no delivery could count; a unit test pins the macOS stream's latency 0 and `NoDefer`. Verify: the tests pass; a planted
  delivery 1 s late fails each of the four on its bound, a planted store that only polls still fails the port test,
  and a planted latency of 1 s fails the pinning test

## 4e. The witness follows the store, and a wait spans the removal (design D10, #803's review and CI)

- [x] 4e.1 `OsReports(..., toward=)` moves the witness's watch toward a directory not made yet, as
  `TextStore._rearm` does, looking again after each move and reporting each move before naming the new directory; the
  first-event and cross-process subscription tests use it. Verify: the tests pass; a unit test of the witness, judged
  by a second witness on the new directory, passes on Linux, macOS and Windows; a planted witness that never moves
  fails it, and so does one that moves and then hears nothing; a planted store that never delivers fails both store
  tests
- [x] 4e.2 The removed-directory unit test keeps one wait under way while the directory goes, held to the witness
  afterwards. Verify: the test passes; a planted watch that sleeps through the removal while the witness hears it
  fails

## 5. Prove it

- [x] 5.1 After the fix, run the same stress as task 1: the local hunt with the same rounds and load (with #783's,
  #798's and #801's test files added), and the Windows repeats. Verify: zero failures, with the counts reported in design.md and on the issues
- [x] 5.2 The full check passes (`uv run scripts/check.py`, under the slot)

## Workflow follow-up

- Draft PR closing #775, #777 and #779 (one per cause instead if they split). Act on the review, mark ready, archive,
  then send ready-to-queue to the coordinator.
