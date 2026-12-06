# Writing tests that hold everywhere

Traps that have cost CI rounds. Each one passed locally and failed on CI or on a later commit. How the suites are laid
out (unit and integration, the stand-in servers) is in [the merge gates](quality-gates.md#unit-and-integration-tests),
and hunting a flaky test is in [hunting flaky tests](flake-hunt.md).

## Windows CI

- **Each Windows leg is two shards.** `check (windows-latest, Python 3.x, shard 1/2)` and `… 2/2` each run every gate
  but only half the tests, chosen by a hash of each test's node id, so a test is in the same shard on every machine.
  To rerun a failing shard's tests locally, run `uv run scripts/check.py --shard 2/2`, or
  `uv run pytest --shard 2/2` for the tests alone. A shard doesn't check that every catalogued code was raised; the
  Linux and macOS legs do (#683).
- **Write bytes when bytes matter.** `Path.write_text("x\n")` writes `x\r\n` on Windows. A test that writes a file
  and then checks its bytes or its hash uses `write_bytes` (#142).
- **A venv's `python.exe` is a launcher.** It runs the real interpreter as its own child, so `Popen(...).pid` is the
  launcher's. A test that needs the interpreter's pid has the child print `os.getpid()`.
- **The runner has SeDebugPrivilege enabled.** GitHub's Windows runner is elevated and can open any process, pid 4
  included. To get `ERROR_ACCESS_DENIED`, ask from a helper child that drops the privilege from its own token, as
  `test_a_windows_process_that_refuses_to_be_opened_reads_as_running` in
  `packages/troupe/tests/integration/test_platform_processes.py` does.
- **Assert the precondition outside any xfail.** A strict xfail can be satisfied by the setup failing, which looks
  like a reproduction. Put diagnostics (privileges, timings) in the assertion's message for when it doesn't hold
  (#92).
- **A directory that's a process's cwd can't be removed** (`WinError 32`). Open `monkeypatch.context()` inside the
  temporary directory's `with`, so the cwd is put back before the removal. Real git in each hypothesis example costs
  seconds on Windows, so keep `max_examples` small there (#141).
- **A terminated job's counts lie.** After `TerminateJobObject`, `ActiveProcesses` says the processes are gone while
  a grandchild is still ending. Take a `SYNCHRONIZE` handle to every pid in the job before terminating it, and wait
  on each (#55).
- **When a Windows process test flakes,** put timings and preconditions in the assertion message on the first
  failure rather than guessing again. After a flake of about 50%, one green run needs a rerun before it counts.
- **A child pytest on `tmp_path` needs `--confcutdir <tmp_path>`.** CI checks out on `D:` and the temporary directory
  is on `C:`, so without it pytest collects `conftest.py` files up to the drive root, and another test removing its
  temporary directory fails the collection (#226). It doesn't reproduce locally.
- **mypy sees a different typeshed on Windows.** `@pytest.mark.skipif` doesn't narrow the platform for mypy;
  `if sys.platform == "win32": pytest.skip(...)` at the top of the test does, and so does putting a Windows-only
  import under `if sys.platform == "win32":`. Before pushing platform-specific code, run
  `uv run mypy --platform win32` (and `--platform linux` for Windows-only code) (#240).

## Timeouts

There's no per-test timeout (no pytest-timeout). `faulthandler_timeout = 300` in `pyproject.toml` writes every
thread's stack to the output once a test has run for 5 minutes, but doesn't fail or stop it, so a stuck test runs on
until the CI leg's own timeout (`timeout-minutes` on `check-legs` in `.github/workflows/ci.yml`). Grep the job's log
for `Timeout (` to find the test that was stuck.

So a test that waits on a pipe, a thread or a process bounds the wait itself, with a named limit that fails the test
saying the limit ran out. `INPUT_OPEN_LIMIT` in `plugins/runner-scripted/tests/unit/test_scripted_runner_unit.py` is
one.

## Hypothesis

- **A saved failure fails every later commit.** Hypothesis replays a failing example from the checkout's
  `.hypothesis/examples`: every run in a checkout shares that one database, whichever directory pytest starts from
  (`packages/troupe/tests/hypothesis_profiles.py`), unless `HYPOTHESIS_STORAGE_DIRECTORY` is set. The commit check
  then fails every commit in that worktree, even one that changes only `tasks.md`, while CI, which keeps no database,
  stays green. Never clear `.hypothesis/` to get past it: that's a route round the guard. Fix the bug (or rebase onto
  its fix), and pin the drawn case as an explicit test, so it doesn't depend on the database.
- **An old `packages/troupe/.hypothesis/examples` is no longer read** (#538). Merge it into the root's with
  `cp -Rn packages/troupe/.hypothesis/examples/. .hypothesis/examples/`.
- **A slow failure is the shrinker at work.** A property run that fails once and takes many times longer than usual
  (16 seconds against 1.5 on #190) was shrinking a real counterexample. Re-running the seed may pass, since with the
  database a seed doesn't fix every draw. In a seed sweep, write each seed's whole output to its own file; never
  keep only the last line.

## Test reach

`scripts/check_paths_reach.py` counts any string literal that's a path into a workspace member
(`"packages/troupe-run"`) as reaching that package. `scripts/tests/conftest.py` imports `python_versions`, which
imports `release_config`, so a `packages/...` or `plugins/...` literal in either module makes the whole scripts suite
reach that package (for the bundle, `troupe-run`, every package), and the reach test fails at commit. Name the
distribution (`"troupe-run"`) and look its path up in `release-please-config.json`. Code under
`scripts/tests/workspace/` already reaches everything. `uv run scripts/check_paths_reach.py` shows each suite's reach
(#189).

## Sizing a regression check

When an issue asks for a check that fails if a fixed bug comes back, put the smallest check where the bug was, sized
to the bug. Fail rather than repair, cover the suite the bug lived in, and make the test that exposed it
deterministic. If the check grows OS-specific code, config exclusions or races of its own, stop and compare it with
the fix. On #276, a 650-line suite-wide leak ledger was replaced by about 15 lines in the fixture.
