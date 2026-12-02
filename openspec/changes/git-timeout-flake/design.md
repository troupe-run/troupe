# Design

## Context

- The git adapter runs each call through `run_command` with `timeout=self.timeout`, whose default is
  `troupe_vcs_git.defaults.GIT_TIMEOUT_SECONDS` (10 s). Worktree commands have their own limit,
  `GIT_WORKTREE_TIMEOUT_SECONDS` (600 s). Production builds the adapter through the `troupe.vcs` entry point as
  `GitAdapter(theatre)`, and so does every test helper (`storetesting.git_service`, which `runtesting.Harness`, and
  through it `perform_child.py`, use). One test passes `timeout=60.0` itself (`test_git_worktrees.py`).
- In the failure (#613), the child's stderr shows `ProcessTimeoutError: git was still running after 10s` for
  `for-each-ref` in `_shorten_unborn`, raised while `Harness.configure` read the config stream. The test's own waits
  played no part: `Child.__init__` reads the first line with no bound, and got `""` because the child had exited.
- The other guards are longer: `LOCK_TIMEOUT_SECONDS` 30 s, `RUNNER_START_TIMEOUT_SECONDS` 30 s, and the tests'
  `WITHIN` 30 s. The git read limit is the shortest guard on the path, so a stall shows up there first.

### Which tests wait on a child's git under a fixed limit

Every test whose code under test runs a git read through the adapter is exposed, because the limit sits in
production code, not in the test:

- **`perform` children** (`run_queries_shared.Child`, used by `test_run_queries.py`, `test_cli_runs.py`,
  `test_run_workspaces.py`, `test_run_notices.py`): a stall kills the child before `STARTED`, which reads as `[]`.
- **CLI subprocesses** (`cli_runs_shared`, and the CLI tests that run `troupe` in another process): the command
  fails with `command.timeout`, and the test sees a non-zero exit.
- **Store children** (`troupe-store-text/tests/integration/test_processes.py`, `test_event_subscription.py`'s
  writer): the recording process fails.
- **In-process tests** (`Harness`, `git_service`, direct `GitAdapter(...)`): the test raises `TroupeError`.

The tests' own bounds on those waits (`WITHIN` 30 s, `communicate(timeout=60)`) are all longer than 10 s. So the 10 s
production limit, not a test's wait, is what turns a stall into a red test.

## Goals / Non-Goals

**Goals:**

- A stall in one git read makes a test (and a user's command) slower, not failed.
- A real hang still fails, naming the call and the limit. A test whose child never starts fails within a bound, and
  shows the child's state: its exit status and stderr, or its stack if it's still running.

**Non-Goals:**

- Changing `GIT_WORKTREE_TIMEOUT_SECONDS`, the lock or runner limits, or `RunLimits` in tests.
- Bounding every unbounded `readline()` in the suite. The ones listed by `grep` wait on helpers that don't run git
  through the adapter (locks, watchers, interrupts), apart from `Child`, which this change bounds.
- A per-test timeout (decided against before: a stuck test gets a stack dump at 300 s).

## Decisions

### D1. The git read limit is a hang guard of 60 s (owner decision pending)

Raise `GIT_TIMEOUT_SECONDS` to 60 s in production. The limit exists to stop a hang (a hook or fsmonitor holding
git's pipes, in the event-store design's words), not to demand speed. A git read normally takes milliseconds, and troupe
announces any call after 1 s, so a user is never left waiting silently. A user's machine that stalls for 10 s
(swap, an antivirus scan, a cold cache on a large repository) fails the same way CI did. That's the production half
of this bug, not only a test problem.

Alternatives, put to the owner:

- **B. A setting, `TROUPE_SETTING_GIT_TIMEOUT_SECONDS`**, read through the settings seam, default 10 s, with the test
  suite setting 60 s in its environment. This makes the design's "can be overridden" true. But the setting has to be
  passed from the session into `load_vcs` and the adapter, and tests then run a different limit from users.
- **C. Test-only**: give the harness's adapters a longer limit. CLI subprocess tests build their adapter through the
  entry point and would stay exposed, so it doesn't fix the general cause.

60 s rather than 30 s: twice the other guards, so a git read is never the first thing to give way, and still far
under the 300 s stall dump. A hang is still found, 50 s later than before.

### D2. `Child` waits for its start within a bound tied to the git limit

`START_WITHIN = GIT_TIMEOUT_SECONDS + WITHIN`, imported from the adapter's defaults so the two can't drift apart. The
first line is read on a thread and joined with that bound. The child's stderr goes to an unnamed temporary file
rather than a pipe, so a child that writes a lot can't block on it, and the test can read it back.

- If the child exits before `STARTED`, the test fails with its exit status and stderr. In #613 that would have
  shown the `command.timeout` straight away.
- If the child is still running at the bound, the test fails with its stderr, kills it (through `kill()`, which
  handles the Windows launcher), and fails.

### D3. A child that hasn't started dumps its own stack

The process's state for a hang means where it's stuck. No cross-platform way exists to read another process's stack,
so `perform_child.py` calls `faulthandler.dump_traceback_later(START_WITHIN)` when it starts and cancels the call at
`announce`. The test waits `START_WITHIN` plus a grace of `WITHIN` before reading stderr, so the dump is there. The
bound is passed to the child in `TROUPE_TEST_START_WITHIN`, so a test of the bound itself can make it short.

### D4. The differential tests use real failures and a real block

- **Never starts:** a new `TROUPE_TEST_STOP` value, `never`, blocks in the adapter's first `shared_state` read,
  before the run's first event. With a short start bound, the test checks that `Child` fails within the bound plus
  the grace, that the failure includes the child's stack (naming `perform_child.py`), and that the child is gone.
  Without D2 the same test blocks, so it's run against the old `Child` first, under a small outer bound.
- **Exits before starting:** a theatre that isn't a git repository fails `perform` before its first event. The test
  checks that the failure names the exit status and includes the child's `vcs.not-a-repository` error.

## Risks / Trade-offs

- [A real git hang is found after 60 s, not 10 s] → It is still bounded and announced after 1 s. Tests of the limit
  set their own short timeout (they already do).
- [A test that asserted the 10 s default] → Searched for at apply. Any such test is updated to read
  `GIT_TIMEOUT_SECONDS`.
- [Stalls longer than 30 s now meet the tests' `WITHIN` waits instead] → Those stalls fail on the test's own bound,
  which names what it waited for. That's the right place for a stall that long.
