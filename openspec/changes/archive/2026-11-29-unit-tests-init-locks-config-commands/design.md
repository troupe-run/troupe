# Design

## Context

See proposal.md for why. `troupe.core.init` and `troupe.core.config.commands` open the session's event store with
`open_event_store`, and init checks the repository with `load_vcs`, both by the name in `troupe.core.defaults.VCS`,
which is `git`. A unit test may not start a process or use a git theatre (the kinds detector,
`scripts/kinds_pytest.py`). The `files` version control (`troupe-vcs-files`) needs neither: its
`check_repository` accepts any directory, and `storetesting.files_service` builds a real event store over it.

init's own code starts nothing, but two things it calls can: the git version control's checks, and `warm_up`,
which starts a runner that has a warm-up (mistralrs). `troupe.platform.locks` sends no signal and starts nothing;
it takes `flock` (or `msvcrt.locking`) and sleeps.

## Goals / Non-Goals

**Goals:**

- Every branch of the three modules runs in a unit test, in-process, through the module's own entry points
  (`init` and `methods`; `hold`; each command and `methods`).
- A test fails when what a command refuses, records, writes or reports changes, or when how a lock waits does.

**Non-Goals:**

- Testing the sweep, the write-back, syncing, the abandoned-edit rules or the runner warm-up: their own tests do.
- Starting a process, sending a signal or using a git theatre in a unit test.

## Decisions

### D1. The `files` version control by name

The tests set `troupe.core.defaults.VCS` to `files` (monkeypatched), so `open_event_store` and `load_vcs` open the
real files adapter and the real text store, exactly as troupe opens git: no command's code is replaced. Alternative
considered: replacing `open_event_store` in each module, which would leave init's `load_vcs(...)` call and the
store's name untested.

### D2. Stand in only for what starts a process

init's `warm_up` is replaced in `troupe.core.init` by a stand-in that records its arguments and returns the notices
a test picks, so a runner with a warm-up (mistralrs) exercises the warming notice and nothing starts. Recording
failing before anything is recorded is made by a stand-in `record_change` that raises (after writing an event, for
the case where the theatre must stay).

### D3. Locks: a stand-in attempt and clock

`_acquire`'s timing is checked by replacing `locks._try_lock` with a scripted sequence (refused n times, then
taken) and `time.monotonic`/`time.sleep` in the module with a fake clock: `monotonic` answers the times the test
scripts, in turn (a stall is a jump between two of them), and `sleep` records each delay without advancing
anything. Each test then asserts the exact sleeps, when `on_wait` is called and with what, and what
`LockTimeoutError` carries. One test takes a real `flock` on a second descriptor of the lock file to check `hold`
really waits for another holder, POSIX only (Windows locks per process handle the same way through `msvcrt`, which
the integration suite covers).

### D4. Tests by module, one commit each

Order: init (#548), locks (#551), config commands (#547), as the task asks. New files
`test_init_command_unit.py`, `test_platform_locks_wait_unit.py`, `test_config_commands_unit.py` (split further if a
file nears the size gate's warning). What two files share goes in a helper beside the suites.

### D5. Measured locally, one module at a time

With the local mutation slot granted each time: mutmut in a throwaway clone with this branch's tests, the unit
tests only, scoped to one module, at most 2 children, `scripts/mutation.json`'s settings, with the clone's copy
setting `mutant_memory_mb` to null (macOS refuses `RLIMIT_AS`, which would count every mutant caught), memory
watched. The repository's copy is unchanged. CI's mutation-pr is the judge.

## Risks / Trade-offs

- A fake clock could drift from how `time` behaves → its times only move forward, as the test scripts them;
  the real-contention test and the integration suite keep running real waits.
- CI's mutation-pr mutates only changed source files, so for a tests-only PR the local scores are recorded in the PR
  body, and the next nightly run confirms them.
