# Proposal

## Why

A test whose result depends on timing can fail once on a loaded machine and then pass, with no change to the code.
Today one such failure refuses the commit, and the commit waits for the full-check slot again. The 0.6.0 time sweep
(#824, 2026-12-16) found troupe commits held for about 36 hours (12-14 23:33 to 12-16 11:16) behind flaky timing tests
on a loaded Mac, and workers waited about 112 hours for the slot in that time. 25 flaky failures threw away about 4
hours of checks. A timing flake's fix should go out of band, as its own issue, without holding every commit.

## What Changes

- **A marker for timing-sensitive tests**: `@pytest.mark.timing_sensitive`, with an optional `issue=<n>` that names
  the test's open flaky-test issue. A small pytest plugin registers it and refuses a malformed one at collection. A
  test earns it when its result can change with the machine's load alone: it waits for a filesystem event, depends on
  how fast another process gets somewhere, or asserts a time bound that a loaded machine can miss.
- **A local check re-runs a marked test that fails, once.** When the tests gate of `scripts/check.py` fails off
  GitHub Actions, and every failure is a marked test, the check re-runs only those tests, once, in one process. If
  they all pass, the tests gate passes and the check goes on. The commit guard runs this same script, so a single
  flake no longer refuses a commit.
- **A flake is recorded where it's easy to read.** Each re-run that passes appends a line to a file in the clone's
  shared git directory, so every worktree's flakes land in one place. The line gives the time, the branch, the commit,
  the test, the issue the marker names, and the first lines of the failure. The check's output names the test and the
  file too. `uv run scripts/timing_reruns.py` prints the record grouped by test, with the most frequent flakes first.
- **A real failure still refuses.** A marked test that fails again on its re-run refuses the commit, and the message
  says to file a flaky-test issue for it on the roadmap, or names the issue its marker gives. An unmarked failure, a
  collection error, or any failure that pytest's report doesn't attribute to a marked test refuses at once, with no
  re-run.
- **CI and the merge queue are unchanged.** On GitHub Actions the check never re-runs: a marked test that fails there
  fails the leg, as now.
- **The timing-sensitive tests are marked**: the tests named by the open flaky-test issues (#559, #561, #780, #799,
  #805, #806, #807, #808, #820 and #830), each with its issue, and the other tests that meet the marker's rule, found by
  a scan of the suite's waits, bounds and watchers: 89 in all, listed in the design.
- **Documented**: `contributing/testing.md` says what the marker is, when a test earns it and when it doesn't, and what
  the local check does with it. `contributing/flake-hunt.md` and `contributing/working-on-a-pr.md` point there.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `quality-check`: a local check re-runs a failing timing-sensitive test once and records the flake; CI doesn't. The
  marker is declared in one place and refused when malformed. A failing unmarked test still fails the tests gate at
  once.

## Impact

- `scripts/check.py`: the tests gate asks the new plugin for a report of its failures, and, off GitHub Actions,
  re-runs the marked ones once and records a flake.
- New `scripts/timing_pytest.py`, loaded with the other pytest plugins from `pyproject.toml`: registers and checks the
  marker, and writes the failure report when the check asks for one. It does nothing otherwise, so pytest run directly
  and the flake hunt behave as before.
- New `scripts/timing_reruns.py`: reads the record and prints it grouped by test.
- Test modules across the suites gain the marker; no test's body changes.
- Tests in `scripts/tests/` for one flake passing and being recorded, a second failure refusing, an unmarked failure
  refusing at once, a mixed failure refusing at once, and CI never re-running.
- `contributing/testing.md`, `contributing/flake-hunt.md`, `contributing/working-on-a-pr.md`.
- Unchanged: `scripts/guard.py` (delivered from troupe-run/infrastructure), CI's workflows, the merge queue, and
  `scripts/flake_hunt.py`.
