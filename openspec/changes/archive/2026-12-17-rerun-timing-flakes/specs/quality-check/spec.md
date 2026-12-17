## MODIFIED Requirements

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

## ADDED Requirements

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
