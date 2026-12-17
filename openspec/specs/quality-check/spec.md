# quality-check Specification

## Purpose

Capability: `cap:development`

What troupe's `scripts/check.py` runs and how: its gates, its tests run in parallel or as one shard, how a stuck
or slow test shows itself, and how troupe's tests are laid out as unit and integration.

## Requirements

### Requirement: The check runs the tests in parallel
`scripts/check.py` SHALL run the tests across several worker processes on Linux, macOS and Windows: one for each CPU
it may use, unless `PYTEST_XDIST_AUTO_NUM_WORKERS` names a count, which it then uses. A CI leg MAY set that count
above the runner's CPUs, where its tests mostly wait on processes and files. A scoped check SHALL run its tests the
same way. The tests gate SHALL pass or fail on the same results as a run in one process, with the same summary of
failures.

#### Scenario: The full check on a machine with several CPUs
- **WHEN** a developer runs `uv run scripts/check.py` on a machine that lets it use 4 CPUs, with
  `PYTEST_XDIST_AUTO_NUM_WORKERS` unset
- **THEN** the tests run in 4 worker processes, and the check passes only if every test passes

#### Scenario: A worker count the environment names
- **WHEN** the check runs with `PYTEST_XDIST_AUTO_NUM_WORKERS=8` on a runner with 4 CPUs
- **THEN** the tests run in 8 worker processes, and the check passes only if every test passes

#### Scenario: A scoped check
- **WHEN** a developer runs `uv run scripts/check.py --scope docs`
- **THEN** only the tests tagged `docs` run, across the worker processes

#### Scenario: A failing test in a parallel run
- **WHEN** one test that isn't marked timing-sensitive fails while the check runs the tests in parallel
- **THEN** the tests gate fails, the check stops naming that gate, and pytest's summary names the failing test

#### Scenario: A scope with no tagged tests in a parallel run
- **WHEN** a scoped check runs in parallel, every other gate passes, and no test carries the scope's tag
- **THEN** the check passes and says no test is tagged with that scope

### Requirement: Running pytest directly stays one process
Running pytest directly, without `scripts/check.py`, SHALL run the tests in one process, as before, unless the person
asks for workers themselves.

#### Scenario: One test run on its own
- **WHEN** a developer runs `uv run pytest packages/troupe/tests/unit/test_cli.py -k usage`
- **THEN** the selected tests run in the developer's own pytest process, with no worker processes

### Requirement: The check prints the slowest tests on every run
`scripts/check.py` SHALL have its tests gate print the 25 slowest test phases with their durations, in the full check
and in every scoped check, locally and in CI on Linux, macOS and Windows. It SHALL print them when the tests pass and
when they fail, and the durations SHALL NOT change whether the gate passes or fails.

#### Scenario: A full check that passes
- **WHEN** a developer runs `uv run scripts/check.py` and every gate passes
- **THEN** the tests gate's output lists the slowest 25 durations, each naming its test and how long it took

#### Scenario: A scoped check
- **WHEN** a developer runs `uv run scripts/check.py --scope docs`
- **THEN** the tests gate's output lists the slowest durations among the tests tagged `docs`

#### Scenario: A failing test
- **WHEN** a test fails while the check runs the tests in parallel
- **THEN** the tests gate fails as before, naming the failing test, and its output still lists the slowest durations

#### Scenario: A CI job
- **WHEN** the check runs in a CI job on any platform
- **THEN** the job's log lists the slowest 25 durations

### Requirement: A full run checks every catalogued code was raised, however it is split
A full pytest run (every test path, with no `-k`, `-m`, `--lf`, `--deselect` or `--shard`) SHALL fail when a
catalogued error or notice code was never constructed by troupe's own source, and SHALL name each such code. The check
SHALL consider every code raised in any worker process, and SHALL run once per run, never in each worker.

#### Scenario: Codes raised in different workers
- **WHEN** a full parallel run passes, and each catalogued code is raised by troupe's source in some worker, but no
  single worker raises them all
- **THEN** the run passes

#### Scenario: A code no worker raised
- **WHEN** a full parallel run passes its tests, and no worker's tests make troupe's source raise one catalogued code
- **THEN** the run fails once, naming that code as unexercised

#### Scenario: A partial run
- **WHEN** a run selects tests with `-k`, `-m`, `--lf`, `--deselect` or `--shard`, in one process or in parallel
- **THEN** the run does not check which codes were raised

### Requirement: Only two gates read OpenSpec artifacts
Only the size and OpenSpec gates of `scripts/check.py` SHALL read files under `openspec/`, so the `openspec` scope's
check fails only on a file's size or on OpenSpec.

#### Scenario: A badly formatted code block in an OpenSpec artifact
- **WHEN** a Markdown file under `openspec/` holds a Python code block that ruff would reformat
- **THEN** `scripts/check.py`'s format gate passes

#### Scenario: The same block in the documentation
- **WHEN** a Markdown file under `docs/` holds the same code block
- **THEN** the format gate fails, naming the file

### Requirement: A stuck test names itself in the check's output
When a single test has run longer than the stall limit, the tests gate SHALL write the stack of every thread in that
test's process to the check's output, including the test's own frame, so the output names the test. This SHALL hold
when the tests run in parallel, and in CI on Linux, macOS and Windows. The dump SHALL NOT end the test or change
whether the gate passes.

#### Scenario: A test stuck in a parallel run
- **WHEN** the check runs the tests in parallel and one test runs past the stall limit
- **THEN** the check's output holds a stack dump whose frames name that test's file and function, written while the
  test is still running

#### Scenario: A slow test that finishes
- **WHEN** a test runs past the stall limit and then passes
- **THEN** its stack dump is in the output, and the test and the gate still pass

#### Scenario: No test stalls
- **WHEN** every test finishes within the stall limit
- **THEN** the output holds no stack dump

#### Scenario: A CI job that stalls
- **WHEN** a test stalls in a CI job on any platform
- **THEN** the job's log names the test before the job's timeout stops it

### Requirement: The stall limit is set in one place
The stall limit SHALL be a named setting in the repository's pytest configuration, which every test run reads,
including runs the check starts and the flake hunt's rounds unless the hunt is given a limit of its own. It SHALL be
below the CI job's timeout by more than the time the suite takes, and above the slowest test's normal duration.

#### Scenario: The flake hunt without a limit of its own
- **WHEN** the flake hunt runs without `--stall`
- **THEN** its rounds dump a stuck test's stack at the limit the pytest configuration sets

#### Scenario: The flake hunt with a limit of its own
- **WHEN** the flake hunt runs with `--stall 60`
- **THEN** its rounds dump a stuck test's stack at 60 seconds

### Requirement: The check runs the complexity gate everywhere
`scripts/check.py` SHALL run the complexity gate (troupe-run/infrastructure spec: quality-gates) on every run, local
and on every CI leg, with the thresholds in `quality-gates.toml`. It SHALL accept `--base <commit>` to name what the
work is judged against; without it, the work is judged against where it left `origin/main`.

#### Scenario: A local commit adds a complex function
- **WHEN** the guard runs the check before a commit that adds a function whose complexity is above the limit
- **THEN** the check fails at the complexity gate, naming the function, and the commit is refused

#### Scenario: Every CI leg judges against the pull request's base
- **WHEN** a ready pull request's legs run the check
- **THEN** each leg passes the pull request's base, and the complexity gate passes or fails the same way on every OS

### Requirement: The check runs the size gate everywhere
`scripts/check.py` SHALL run the size gate (troupe-run/infrastructure spec: quality-gates) on every run, local and on
every CI leg, scoped or full, against the same base as the complexity gate, with troupe's limits in
`quality-gates.toml`: a note for each changed file above 32 KiB, and a failure for a file the work adds or makes larger
above 48 KiB or above its own ceiling in `[size.allow]`. Each `[size.allow]` entry SHALL name the issue that splits its
file.

#### Scenario: A commit grows a file past the limit
- **WHEN** the guard runs the check before a commit that makes a file larger than 49,152 bytes, and the file has no
  ceiling of its own
- **THEN** the check fails at the size gate, naming the file and its size, and the commit is refused

#### Scenario: A file with its own ceiling
- **WHEN** a change edits `contributing/runners.md`, still under its ceiling in `[size.allow]`
- **THEN** the size gate passes, noting the file is above the warning

#### Scenario: A file no longer needs its allowance
- **WHEN** a split brings a file named in `[size.allow]` under 49,152 bytes
- **THEN** the size gate fails until the change removes its entry

#### Scenario: A delivered file
- **WHEN** infrastructure's delivery grows `scripts/guard.py`
- **THEN** no gate in troupe measures it, because `.github/guard-delivery.json` lists it

### Requirement: Every test is unit or integration by its directory
Each suite's tests SHALL live in its `tests/unit/` or `tests/integration/` directory, and a test's directory SHALL be
its kind. Every pytest run SHALL tag each test `unit` or `integration` from its directory before `-m` selects, so each
test carries exactly one kind. A run that collects a test file outside both directories SHALL fail, whatever `-m`
selects and in one process or across workers, naming the file and the two directories.

#### Scenario: A test under unit
- **WHEN** pytest collects `packages/troupe/tests/unit/test_errors.py`
- **THEN** its tests carry the `unit` tag and not `integration`

#### Scenario: A new test file in neither directory
- **WHEN** a developer adds `packages/troupe/tests/test_new.py` and runs pytest
- **THEN** collecting the file fails, naming it and the suite's `tests/unit/` and `tests/integration/` directories,
  and the run fails, as it does with `-m unit`, `-m "not integration"` or across workers

#### Scenario: A hand-written kind
- **WHEN** a test is marked `pytest.mark.unit` or `pytest.mark.integration` by hand
- **THEN** that test fails, saying its directory gives its kind and the mark must go

### Requirement: Test modules share code only through helpers beside both kinds
No test module SHALL import another test module. Code that tests share SHALL live in helper modules in the suite's
`tests/` directory, beside `unit/` and `integration/`, so either kind can import it without depending on the other.
Every pytest run SHALL fail a test whose module imports a test module, naming both modules. A helper has no kind: a unit
test that reaches outside its process through a helper still fails as a unit test that reaches outside.

#### Scenario: A unit test module importing from an integration test module
- **WHEN** `tests/unit/test_a.py` has `from test_b import configured`, and `test_b.py` is under `tests/integration/`
- **THEN** the tests in `test_a.py` fail, naming `test_a.py` and `test_b`, and saying to move `configured` to a helper
  in `tests/`

#### Scenario: Two test modules of the same kind
- **WHEN** `tests/unit/test_a.py` imports `test_c`, and `test_c.py` is under `tests/unit/` too
- **THEN** the tests in `test_a.py` fail the same way

#### Scenario: A unit test that starts a process through a helper
- **WHEN** a test under `tests/unit/` calls a helper in `tests/` that runs git
- **THEN** it fails, naming a process running `git`

### Requirement: A unit test stays inside its process
Every pytest run, in one process or in parallel, SHALL fail a unit test that reaches outside its process, itself or
through a fixture it uses, even a fixture an earlier test set up. The failure SHALL name the test, what it reached
(each kind of access, with the program for a process), and the fix: move it to `tests/integration/`, or keep it
in-process. An integration test that reaches nothing SHALL pass.

#### Scenario: A unit test that runs git
- **WHEN** a test under `tests/unit/` builds a git theatre
- **THEN** it fails, naming itself, a process running `git`, and `tests/integration/`

#### Scenario: A unit test that talks to a stand-in server
- **WHEN** a test under `tests/unit/` sends a request to a stand-in server listening on loopback in a thread of the
  test's own process
- **THEN** it fails, naming itself and a socket

#### Scenario: Through a fixture set up earlier
- **WHEN** a session-scoped fixture started a process while an earlier test set it up, and a unit test uses it
- **THEN** that unit test fails too, naming the process

#### Scenario: A local socket pair
- **WHEN** a unit test makes a socket pair to wake a thread in its own process, on Linux, macOS or Windows
- **THEN** it passes: a socket pair links two ends in the same process

#### Scenario: An integration test that reaches nothing on this OS
- **WHEN** a test under `tests/integration/` starts a process only on Windows and runs on macOS
- **THEN** it passes

### Requirement: What reaching outside means is declared in one place
The kinds of access that make a test integration SHALL be declared in one place: starting a process, opening a
socket, network or Unix-domain, other than a socket pair, and being handed a git theatre. Adding a kind there SHALL make every unit test that uses it
fail on the next run, with no change to any test. Each declared kind SHALL have a test that a unit test using it fails
and an integration test using it passes.

#### Scenario: Every declared kind is caught
- **WHEN** the detector's own tests run
- **THEN** for each declared kind, a unit test using it fails naming the kind, and the same test under
  `tests/integration/` passes

### Requirement: The unit tests run on their own
A developer and a mutation run SHALL be able to run the unit tests alone: naming the suites' `tests/unit/`
directories, or selecting `-m unit` or `-m "not integration"`, which select the same tests. `scripts/check.py` and CI
SHALL still run both kinds, and no time limit SHALL apply to a unit test. Every run SHALL end by printing, for each
kind, how many of its tests ran and their summed time.

#### Scenario: Selecting the unit tests by tag
- **WHEN** a developer runs `uv run pytest -m unit`
- **THEN** every test under a `tests/unit/` directory runs, and no test under `tests/integration/` does
- **AND** the run ends by printing the number of unit tests that ran and their summed time

#### Scenario: The full check
- **WHEN** a developer runs `uv run scripts/check.py`
- **THEN** the unit and the integration tests both run

### Requirement: The size gate doesn't measure generated changelogs
The size gate SHALL NOT measure a `CHANGELOG.md` anywhere in the repository. release-please writes them, every release
makes them larger, and nobody edits them by hand. `quality-gates.toml` SHALL exclude them with `**/CHANGELOG.md` in
`[size] exclude`, beside fixtures, archived changes and `uv.lock`.

#### Scenario: A release grows core's changelog past the limit
- **WHEN** a release pull request grows `packages/troupe/CHANGELOG.md` from 48,910 to 49,990 bytes
- **THEN** the size gate passes, and doesn't name the file

#### Scenario: Other Markdown is still measured
- **WHEN** a change grows `contributing/releasing.md` past 49,152 bytes, and it has no ceiling of its own
- **THEN** the size gate fails, naming the file

### Requirement: Every test run shares one Hypothesis example database
Every pytest run of the repository's tests under Hypothesis's `default` profile SHALL save and replay examples in one
database, `.hypothesis/examples` at the repository root, whichever directory pytest is started from. When
`HYPOTHESIS_STORAGE_DIRECTORY` is set, Hypothesis SHALL use that directory instead. The `ci` profile SHALL keep no
database.

#### Scenario: A failure found from a package directory
- **WHEN** a Hypothesis test fails in a run started from `packages/troupe`
- **THEN** the check, run from the repository root, replays the saved example and fails

#### Scenario: A failure found from the root
- **WHEN** a Hypothesis test fails in a run started from the repository root
- **THEN** a run started from `packages/troupe` replays the saved example and fails

#### Scenario: A storage directory set in the environment
- **WHEN** a run has `HYPOTHESIS_STORAGE_DIRECTORY` set, as each flake hunt round does
- **THEN** its examples go to that directory, and the repository's database is unchanged

#### Scenario: A mutation tool's copy of a checkout under another directory
- **WHEN** the repository is checked out under another directory, and its tests run from a mutation tool's copy with
  the checkout's entries linked beside it, as the nightly mutation run lays them out
- **THEN** the database is the checkout's `.hypothesis/examples`, and the tests that check where it is pass

### Requirement: A stand-in server stays quiet about a client's reset and fails the test on any other error
Every pytest run SHALL give each socketserver-based stand-in server a handler for its request errors, unless the
server's class defines its own. A client resetting, aborting or breaking its connection SHALL print nothing. Any
other error a request handler raises SHALL fail the test running when it was raised, at its teardown, naming the
server, the client, the error and its traceback.

#### Scenario: A client resets its connection
- **WHEN** a test's stand-in HTTP server is reading a request and the client closes the connection with a reset
- **THEN** the test passes, and the run's output has no "Exception occurred during processing of request" and no
  traceback

#### Scenario: A client aborts the connection or the server writes to a closed one
- **WHEN** a stand-in's handler raises `ConnectionAbortedError` or `BrokenPipeError`
- **THEN** the test passes and nothing is printed

#### Scenario: A handler fails for another reason
- **WHEN** a stand-in's handler raises `ValueError` while a test runs, and the test itself passes
- **THEN** the test fails at teardown, naming the server's class, the client's address, `ValueError` and its
  traceback

#### Scenario: An error after the last test
- **WHEN** a stand-in's handler raises an error that isn't a client's reset after the last test has finished
- **THEN** the run fails, naming the error

#### Scenario: A server with its own handler
- **WHEN** a stand-in's server class defines `handle_error` itself
- **THEN** its own handler runs, and the run adds nothing to it

### Requirement: The check can run one shard of the tests
`scripts/check.py` and pytest SHALL accept `--shard K/N`. With it, every gate SHALL run as without it, and the tests
gate SHALL run only the collected tests in shard K of N. A test's shard SHALL depend only on its node id, so it's the
same on every OS, Python, process and run, and shards 1 to N SHALL together run every collected test exactly once.
`--shard` SHALL combine with `--scope`. Without `--shard`, the check SHALL run as before.

#### Scenario: Two shards of the full suite
- **WHEN** CI runs `uv run scripts/check.py --shard 1/2` and `uv run scripts/check.py --shard 2/2` on the same commit
- **THEN** every collected test runs in exactly one of the two runs, and each run's other gates run as in the full
  check

#### Scenario: The same test on another machine
- **WHEN** a developer runs pytest with `--shard 2/2` on macOS, and CI ran the same commit with `--shard 2/2` on
  Windows
- **THEN** both runs select the same tests

#### Scenario: A shard of a scope
- **WHEN** a developer runs `uv run scripts/check.py --scope docs --shard 1/2`
- **THEN** only the tests tagged `docs` that fall in shard 1 of 2 run

#### Scenario: A shard of a scope with no tests in it
- **WHEN** `scripts/check.py --scope docs --shard 2/2` runs, every other gate passes, and none of the tests tagged
  `docs` falls in shard 2 of 2
- **THEN** the check passes and says no test tagged `docs` falls in shard 2/2

#### Scenario: A shard of the full suite with no tests in it
- **WHEN** `scripts/check.py --shard 2/2` runs without `--scope` and the shard selects no tests
- **THEN** the tests gate fails, as the full check does when it collects no tests

### Requirement: A malformed shard is refused before any gate runs
`scripts/check.py` and pytest SHALL refuse a `--shard` value that isn't two whole numbers `K/N` with 1 ≤ K ≤ N,
before running any gate or test. The refusal SHALL name the value and the form. `scripts/check.py --delivery` SHALL
refuse `--shard`, since a delivery's checks aren't split.

#### Scenario: A shard past the count
- **WHEN** a developer runs `uv run scripts/check.py --shard 3/2`
- **THEN** the check fails without running any gate, naming `3/2` and the form `K/N` with 1 ≤ K ≤ N

#### Scenario: A shard that isn't a fraction
- **WHEN** a developer runs pytest with `--shard 2`
- **THEN** pytest fails before running any test, naming `2` and the form `K/N`

#### Scenario: A delivery check with a shard
- **WHEN** a developer runs `uv run scripts/check.py --delivery --shard 1/2`
- **THEN** the check fails without running any gate, saying a delivery's checks aren't split

### Requirement: Timing-sensitive tests carry one marker
troupe SHALL mark each test whose result can change with the machine's load alone with the `timing_sensitive` marker:
one that waits for a filesystem event, depends on how fast another process reaches a state, or asserts a time bound
that a loaded machine can miss. The marker MAY name the test's open flaky-test issue as `issue=<n>`. The marker SHALL
be declared in one place.

#### Scenario: A marked test with its issue
- **WHEN** a test carries `@pytest.mark.timing_sensitive(issue=830)`
- **THEN** it collects and runs like any other test

#### Scenario: pytest run directly
- **WHEN** a developer runs `uv run pytest` on a marked test, without `scripts/check.py`, and it fails
- **THEN** the run fails, as any failing test does, and nothing is re-run or recorded

### Requirement: A malformed timing-sensitive marker is refused
A test whose `timing_sensitive` marker has a positional argument, a keyword other than `issue`, or an `issue` that
isn't a positive whole number SHALL fail the collection of its module, as an import error does, naming the test, the
bad argument and the allowed form.

#### Scenario: An issue given as text
- **WHEN** a test carries `@pytest.mark.timing_sensitive(issue="830")`
- **THEN** the test's module fails to collect, naming the test, `issue='830'`, and the form
  `issue=<positive whole number>`, and the run fails

#### Scenario: A positional argument
- **WHEN** a test carries `@pytest.mark.timing_sensitive(830)`
- **THEN** the test's module fails to collect, naming the test and the positional argument, and the run fails

### Requirement: The contributor docs say when a test earns the marker
The contributor docs SHALL say what the `timing_sensitive` marker is, when a test earns it and when it doesn't, what
a local check does with a marked test that fails, and where its re-runs are recorded.

#### Scenario: Deciding whether to mark a test
- **WHEN** a contributor wonders whether a new test should carry the marker
- **THEN** the testing guide gives the rule, with what does and doesn't qualify

### Requirement: A local check re-runs a failing timing-sensitive test once
When the tests gate of `scripts/check.py` fails off GitHub Actions, and pytest's report attributes every failure to a
test marked `timing_sensitive`, the check SHALL re-run only those tests, once, in one process. If every one passes,
the tests gate SHALL pass and the check SHALL go on to the next gate.

#### Scenario: A marked test fails once in a local check
- **WHEN** a local check's tests gate fails with one failure, in a test marked `timing_sensitive`, and the test passes
  when re-run
- **THEN** the check re-runs only that test, the tests gate passes, the check goes on, and the flake is recorded

#### Scenario: The commit guard's check
- **WHEN** the commit guard runs `scripts/check.py`, or a scoped form of it, and a marked test fails once and then
  passes
- **THEN** the check passes, so the guard lets the commit go ahead

#### Scenario: A flake in a full local check
- **WHEN** a full local check's tests gate fails with one failure, in a test marked `timing_sensitive`, and the test
  passes when re-run
- **THEN** the tests gate passes, and the check says the catalogued-codes check didn't run in it, since neither the
  failed first run nor the re-run of node ids made it, and that CI's full run still makes it

### Requirement: A marked test that fails twice refuses and names its issue
When a re-run test fails again, the tests gate SHALL fail, and the check SHALL name each test that failed twice and
either name the issue its marker gives or say how to file a flaky-test issue for it on the roadmap.

#### Scenario: A marked test fails twice in a local check
- **WHEN** a local check's tests gate fails with one failure, in a test marked `timing_sensitive(issue=830)`, and the
  test fails again when re-run
- **THEN** the tests gate fails, and the check names the test and #830

#### Scenario: A marked test with no issue fails twice
- **WHEN** a marked test with no `issue` fails, and fails again when re-run
- **THEN** the tests gate fails, and the check names the test and the command to file a flaky-test issue on the
  roadmap

### Requirement: Any other failure refuses at once
The check SHALL NOT re-run anything when any failure is in an unmarked test, is a collection error, is an error pytest
doesn't attribute to a test, or pytest stopped without finishing. The tests gate SHALL then fail at once.

#### Scenario: An unmarked test fails in a local check
- **WHEN** a local check's tests gate fails with a failure in a test without the marker, alone or beside failures in
  marked tests
- **THEN** the tests gate fails at once, and nothing is re-run

#### Scenario: A collection error
- **WHEN** a local check's tests gate fails because a test module can't be imported
- **THEN** the tests gate fails at once, and nothing is re-run

### Requirement: CI never re-runs a test
On GitHub Actions the check SHALL never re-run a test, and its tests gate SHALL run exactly as it did before marked
tests could be re-run: CI's legs and the merge queue fail on a marked test's first failure.

#### Scenario: A marked test fails on CI
- **WHEN** the tests gate fails on GitHub Actions with one failure, in a test marked `timing_sensitive`
- **THEN** the tests gate fails at once, nothing is re-run, and nothing is recorded

### Requirement: Re-runs that pass are recorded in the clone
Each time a local check's re-run passes, the check SHALL append one line per re-run test to a file in the clone's
shared git directory, giving the time, the branch, the commit, the test, its marker's issue if any, and the first lines
of its failure. The check's output SHALL name each re-run test and the file. If the line can't be written, the tests
gate SHALL fail, naming the file and the error.

#### Scenario: Two worktrees of one clone
- **WHEN** two worktrees of the same clone each pass a check after re-running a marked test
- **THEN** both lines are in the same file

#### Scenario: The record can't be written
- **WHEN** a local check's re-run passes, and the record's file can't be written
- **THEN** the tests gate fails, naming the file and the error

### Requirement: The record reads grouped by test
A command SHALL print the record grouped by test, the most re-run first, with each test's count, last time and issue.
A line that isn't a valid record SHALL be an error naming the file and the line number.

#### Scenario: Reading the record
- **WHEN** the record holds two re-runs of one test and one of another, and a developer runs the command
- **THEN** it prints the first test with a count of 2, then the second with a count of 1, each with its last time and
  issue

#### Scenario: A malformed line
- **WHEN** a line of the record isn't valid JSON, or lacks a field
- **THEN** the command fails, naming the file and the line number
