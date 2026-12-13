# quality-check Specification

## Purpose

Capability: `cap:development`

What troupe's `scripts/check.py` runs, the scoped form that narrows its tests, and troupe's declaration of which
paths need which part of the check. The commit guard and CI read that declaration, and every test run keeps it true.

## Requirements

### Requirement: The declaration scopes OpenSpec artifacts and the docs
troupe SHALL declare in `scripts/check-paths.toml` a scope `openspec`, covering `openspec/**`, that no test is tagged
with, and a scope `docs`, covering `docs/**`, `contributing/**` and `plugins/runner-scripted/README.md`, with the
package and `scripts` scopes that the requirements below name. Any other path SHALL be in no group, so a change to it
runs the full check.

#### Scenario: A commit that stages only OpenSpec artifacts
- **WHEN** a commit stages only files under `openspec/`, such as an archive or a task tick
- **THEN** the commit guard runs `scripts/check.py --scope openspec`: every gate, the size gate included, and no tests

#### Scenario: A commit that stages only documentation
- **WHEN** a commit stages only files under `docs/` or `contributing/`, possibly with files under `openspec/`
- **THEN** the commit guard runs `scripts/check.py --scope docs` instead of the full check, with `--scope openspec`
  when it stages those too, and says so

#### Scenario: A commit that changes the scripted runner's README
- **WHEN** a commit stages only `plugins/runner-scripted/README.md`
- **THEN** the commit guard runs `scripts/check.py --scope docs --scope runner_scripted`, because the path is in both
  scopes

#### Scenario: A commit that stages anything else
- **WHEN** a commit stages a path in no scope, such as core code, a check or guard file, CI configuration, `protocol/`
  or the root `README.md`
- **THEN** the commit guard runs the full check

### Requirement: A scoped check runs every gate and narrows only the tests
`scripts/check.py` SHALL accept `--scope <name>`, one or more times. With scopes, it SHALL run every gate the full
check runs, in the same order, and SHALL narrow only the tests, to those tagged with any of the given scopes. Without
`--scope`, it SHALL run exactly what it runs today.

#### Scenario: The docs scope
- **WHEN** a developer runs `uv run scripts/check.py --scope docs`
- **THEN** ruff, mypy and the import contracts run as in the full check
- **AND** only the tests tagged `docs` run

#### Scenario: A scope named twice
- **WHEN** a developer runs `uv run scripts/check.py --scope docs --scope docs`
- **THEN** the check runs as it does for `--scope docs`

#### Scenario: A failing gate in a scoped check
- **WHEN** a scoped check runs and a lint, type or test gate fails
- **THEN** the check stops and fails, naming the gate, as the full check does

### Requirement: An undeclared scope is refused before any gate runs
`scripts/check.py` SHALL refuse a scope that `scripts/check-paths.toml` doesn't declare, before running any gate. The
refusal SHALL name the scope, the file, and the fix. A malformed declaration SHALL be refused the same way, with the
guard's message, never treated as absent.

#### Scenario: A mistyped scope
- **WHEN** a developer runs `uv run scripts/check.py --scope nope`
- **THEN** the check fails without running any gate, naming `nope` and `scripts/check-paths.toml`

#### Scenario: A malformed declaration with a scope requested
- **WHEN** `scripts/check-paths.toml` is malformed and a developer runs `uv run scripts/check.py --scope docs`
- **THEN** the check fails without running any gate, saying what is wrong with the file and how to fix it

### Requirement: A scope with no tagged tests passes and says so
When every other gate passes and no test is tagged with any of the requested scopes, a scoped check SHALL pass, and
SHALL say that there was nothing to test. The full check SHALL still fail if it collects no tests.

#### Scenario: No tests carry the tag
- **WHEN** `scripts/check.py --scope docs` runs, every other gate passes, and no test is tagged `docs`
- **THEN** the check passes and says no test is tagged `docs`

### Requirement: The documentation tests carry the docs tag
Every test that reads a file the `docs` scope covers SHALL be tagged `docs`. The tag SHALL go on whole modules
when every test in the module reads the docs, and on single tests otherwise, so a scoped run doesn't run tests that
read nothing the scope covers.

#### Scenario: The tests that check the docs against the code
- **WHEN** `scripts/check.py --scope docs` runs
- **THEN** the tests that compare `docs/` and `contributing/` with the code run, including the CLI reference, runs,
  runners, event store, exit codes and platform documentation tests, and the scripted runner's README options test
- **AND** the tests of the user docs' front matter, links, vocabulary, changelog page and generated regions run
- **AND** no other test runs

### Requirement: Every test run keeps the declaration true
Every pytest run in this repository, full or scoped, in one process or in parallel, SHALL fail a test that reads a file
under a scope's paths without that scope's tag. The failure SHALL name the test, the file, and the tag to add or the
skip entry it contradicts.

#### Scenario: A new doc test without its tag
- **WHEN** a test reads `contributing/runs.md` and isn't tagged `docs`
- **THEN** that test fails, naming itself, `contributing/runs.md` and the `docs` tag

#### Scenario: A test that reads another package's files untagged
- **WHEN** a test outside the scripted runner's reach reads a file under `plugins/runner-scripted/` and isn't tagged
  `runner_scripted`
- **THEN** that test fails, naming itself, the file and the `runner_scripted` tag

#### Scenario: A test that reads OpenSpec artifacts
- **WHEN** a test reads a file under `openspec/` and isn't tagged `openspec`
- **THEN** that test fails, naming the file and the `openspec` tag

#### Scenario: An untagged doc read in a parallel run
- **WHEN** the tests run in parallel and a test in any worker reads `contributing/runs.md` without the `docs` tag
- **THEN** that test fails, naming itself, `contributing/runs.md` and the `docs` tag, as it does in one process

#### Scenario: Tests from several packages selected by node id
- **WHEN** a developer runs pytest on tests from the git adapter's and the Ollama runner's suites, each named by its
  node id, in one process or across workers, and neither test reads the other package's files itself
- **THEN** both tests pass with no guard failure, although collecting them imported both suites' modules

#### Scenario: A real untagged read in a selection by node id
- **WHEN** the same kind of selection also names a test that reads `contributing/runs.md` without the `docs` tag
- **THEN** that test fails, naming itself, `contributing/runs.md` and the `docs` tag, and the other selected tests pass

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
- **WHEN** one test fails while the check runs the tests in parallel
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

### Requirement: Each package outside core has a scope
Each workspace package but core SHALL have a scope: `artifacts_local`, `identity_local`, `stage_local`, `store_text`,
`vcs_files`, `vcs_git`, `plugin_sdk` and `run` for `packages/troupe-<name>/`, and `runner_anthropic`,
`runner_claude_code`, `runner_mistralrs`, `runner_ollama`, `runner_openai` and `runner_scripted` for
`plugins/runner-<name>/`. Each SHALL cover its package's files but `pyproject.toml`. Core and every `pyproject.toml`
SHALL be in no scope, so changing them runs the full check.

#### Scenario: A commit that changes one leaf package
- **WHEN** a commit stages only files under `packages/troupe-stage-local/`, possibly with files under `openspec/`
- **THEN** the commit guard runs `scripts/check.py --scope stage_local`, with `--scope openspec` before it when it
  stages those too
- **AND** every gate runs, and the tests that run are the stage-local suite and the suites that reach it

#### Scenario: A commit that changes two packages
- **WHEN** a commit stages files under `packages/troupe-vcs-git/` and `packages/troupe-store-text/`
- **THEN** the commit guard runs `scripts/check.py --scope store_text --scope vcs_git`, and the tests that run are
  every suite that reaches either package

#### Scenario: A commit that changes core
- **WHEN** a commit stages any file under `packages/troupe/`, including core's shared test helpers
- **THEN** the commit guard runs the full check

#### Scenario: A commit that changes a package's pyproject.toml
- **WHEN** a commit stages `packages/troupe-stage-local/pyproject.toml`, which can change the package's dependencies
  or entry points and so what reaches it
- **THEN** the commit guard runs the full check

#### Scenario: A package added later
- **WHEN** a commit adds a new directory under `packages/` or `plugins/` that no scope names
- **THEN** the commit guard runs the full check

#### Scenario: A commit that changes the plugin SDK
- **WHEN** a commit stages only files under `packages/troupe-plugin-sdk/src/`
- **THEN** the commit guard runs `scripts/check.py --scope plugin_sdk`, and the tests that run are the SDK's suite
  and every suite that reaches it, core's and every runner's among them

#### Scenario: A commit that changes the Ollama runner
- **WHEN** a commit stages only files under `plugins/runner-ollama/src/`
- **THEN** the commit guard runs `scripts/check.py --scope runner_ollama`, and the tests that run are the Ollama
  runner's suite and the suites that reach it

#### Scenario: A commit that changes the OpenAI runner
- **WHEN** a commit stages only files under `plugins/runner-openai/src/`
- **THEN** the commit guard runs `scripts/check.py --scope runner_openai`, and the tests that run are the OpenAI
  runner's suite and the suites that reach it

#### Scenario: A commit that changes the Anthropic runner
- **WHEN** a commit stages only files under `plugins/runner-anthropic/src/`
- **THEN** the commit guard runs `scripts/check.py --scope runner_anthropic`, and the tests that run are the Anthropic
  runner's suite and the suites that reach it

### Requirement: The scripts have a scope that leaves out the check and the guard
troupe SHALL declare a scope `scripts` covering `scripts/tests/**` and each other file under `scripts/` by its exact
path, except `scripts/check.py`, `scripts/guard.py`, `scripts/guard_pytest.py`, `scripts/kinds_pytest.py`,
`scripts/quiet_servers_pytest.py`, `scripts/shard_pytest.py` and `scripts/check-paths.toml`, which SHALL be in no
scope. A file added under `scripts/` SHALL be in no scope until it is declared.

#### Scenario: A commit that changes a script and its tests
- **WHEN** a commit stages only `scripts/flake_hunt.py` and `scripts/tests/integration/test_flake_hunt.py`
- **THEN** the commit guard runs `scripts/check.py --scope scripts`
- **AND** every gate runs, and the only tests that run are those in the scripts suite

#### Scenario: A commit that changes the check or the guard
- **WHEN** a commit stages `scripts/check.py`, `scripts/guard.py`, `scripts/guard_pytest.py`,
  `scripts/kinds_pytest.py` or `scripts/quiet_servers_pytest.py`
- **THEN** the commit guard runs the full check

#### Scenario: A new script
- **WHEN** a commit adds `scripts/new_tool.py` and the declaration doesn't name it
- **THEN** the commit guard runs the full check

### Requirement: A scope runs exactly the suites that reach it
Each package and `scripts` scope SHALL name the test suites it runs, and a scoped check SHALL run every test in those
suites. A suite reaches a package when its tests or the helpers they use import the package, directly or through
other packages' imports and dependencies; when they use core code that loads an entry-point group the package
registers in; or when they name the package's module or command, or a path into its directory, written in the code.

#### Scenario: The core suite reaches every adapter
- **WHEN** a scoped check runs for any package scope
- **THEN** the core suite runs, because core loads every entry-point group and starts the scripted runner

#### Scenario: A suite that doesn't reach the package
- **WHEN** `scripts/check.py --scope stage_local` runs
- **THEN** the scripted runner's suite doesn't run, and of the scripts suite only the reach check runs

### Requirement: Every package scope runs the reach check
A scoped check for any package scope SHALL also run the check that the scopes agree with their reach, because a change
to a package can change what reaches it.

#### Scenario: A package change that alters its reach
- **WHEN** a commit changes only `packages/troupe-artifacts-local/`, and its tests start importing `troupe_vcs_git`
- **THEN** the commit guard's `--scope artifacts_local` run fails, naming `vcs_git` and the artifacts-local suite

### Requirement: A full run fails when a scope's suites disagree with their reach
A full test run SHALL fail when any package or `scripts` scope names a suite that doesn't reach it, or leaves out a
suite that does. The failure SHALL name the scope, each suite added or missing, and the corrected list to declare.

#### Scenario: A suite starts importing another package
- **WHEN** a test in the artifacts-local suite imports `troupe_vcs_git`, and the `vcs_git` scope doesn't name that
  suite
- **THEN** the full run fails, naming `vcs_git`, the artifacts-local suite as missing, and the list to declare

#### Scenario: A scope names a suite that no longer reaches it
- **WHEN** a scope names a suite whose tests no longer reach the scope's package
- **THEN** the full run fails, naming the scope and the suite to remove

### Requirement: A pull request's CI runs only what its changed paths need
CI SHALL work out the changed paths of a pull request that's ready for review, since the last push whose `check`
passed, or from its base when no earlier push passed, and ask the declaration in `scripts/check-paths.toml` what they
need, through the same decision the commit guard makes. Every leg of the test matrix SHALL then skip the check, run the
scoped check, or run the full check, as that answer says.

#### Scenario: A pull request that changes only OpenSpec artifacts
- **WHEN** a pull request's changes are all under `openspec/`, such as a change's archive and its task ticks
- **THEN** every leg runs `scripts/check.py --scope openspec`, which runs no test

#### Scenario: A pull request that changes only documentation
- **WHEN** a pull request's changes are all under `docs/`, possibly with files under `openspec/`
- **THEN** every leg runs `scripts/check.py --scope docs`, with `--scope openspec` when it changes those too

#### Scenario: A pull request that changes two packages
- **WHEN** a pull request changes files under `packages/troupe-vcs-git/` and `packages/troupe-store-text/` only
- **THEN** every leg runs `scripts/check.py --scope store_text --scope vcs_git`

#### Scenario: A pull request that changes anything else
- **WHEN** a pull request changes a path in no group, such as core code, CI configuration, `scripts/check-paths.toml`
  or the root `README.md`
- **THEN** every leg runs the full check

### Requirement: A push is checked against the last push that passed
When a push adds to an open pull request and the latest `check` on the previous head, reported by GitHub Actions,
passed, CI SHALL work out the changed paths by comparing the previous head's tree with the new head's. Otherwise it
SHALL use every path the pull request changes from its base.

#### Scenario: An archive push after a green code push
- **WHEN** a pull request's code changes passed `check`, and the next push only moves files under `openspec/`
- **THEN** every leg runs `scripts/check.py --scope openspec`, which runs no test

#### Scenario: A push after a run that didn't pass
- **WHEN** the previous head's `check` failed, was cancelled, hasn't finished or never ran, and the next push changes
  only files under `openspec/`
- **THEN** CI uses every path the pull request changes, and runs the check those paths need

#### Scenario: A docs-only push after a green code push
- **WHEN** a pull request's code changes passed `check`, and the next push changes only files under `docs/`
- **THEN** every leg runs `scripts/check.py --scope docs`

#### Scenario: A force push
- **WHEN** a pull request whose head passed `check` is force-pushed with a rewritten history, and the new head's tree
  differs from the old one only under `openspec/`
- **THEN** every leg runs `scripts/check.py --scope openspec`

#### Scenario: The previous head is gone
- **WHEN** the previous head can't be found in the repository
- **THEN** CI uses every path the pull request changes

#### Scenario: A check of the same name from another app
- **WHEN** the previous head has a passing check named `check` reported by an app other than GitHub Actions, and none
  from GitHub Actions
- **THEN** CI uses every path the pull request changes

#### Scenario: The previous head was only checked as a draft
- **WHEN** a draft is marked ready, and a push that changes only files under `openspec/` arrives before the ready
  run's `check` on the previous head has reported
- **THEN** CI uses every path the pull request changes, and runs the check those paths need

#### Scenario: The previous head passed once it was ready
- **WHEN** a draft was marked ready and the ready run's `check` passed on its head, and the next push changes only
  files under `openspec/`
- **THEN** every leg runs `scripts/check.py --scope openspec`

### Requirement: CI runs the full check when the changed paths are unknown
When CI can't work out a pull request's changed paths, or can't get an answer from the declaration, every leg SHALL
run the full check. A skip SHALL happen only when the changed paths are known and every one is skipped.

#### Scenario: The changed paths can't be worked out
- **WHEN** the step that lists a pull request's changed paths fails, or lists none
- **THEN** every leg runs the full check

#### Scenario: A malformed input to the decision
- **WHEN** a sha CI is given isn't a 40-character hexadecimal sha, or the event's action isn't one CI runs on
- **THEN** the step that decides fails, naming the input and what's valid, and every leg runs the full check

#### Scenario: A malformed declaration
- **WHEN** a pull request makes `scripts/check-paths.toml` malformed
- **THEN** every leg runs the full check, which fails, naming the file and what is wrong with it

### Requirement: A push to main skips a commit the merge queue passed
On a push to `main`, CI SHALL skip every leg when its own merge-queue run on that exact commit succeeded, and `check`
SHALL pass. Any other push to `main` SHALL run the full check on every leg. Finding out SHALL never fail CI's run:
when it can't be found out, every leg runs the full check.

#### Scenario: A merge through the queue
- **WHEN** the merge queue passes a merge group and its commit lands on `main`
- **THEN** CI's run on `main` runs no leg, `check` passes, and the run succeeds

#### Scenario: A commit that didn't come through the queue
- **WHEN** a commit reaches `main` with no merge-queue run of CI on it, such as a guard delivery
- **THEN** every leg runs the full check on `main`

#### Scenario: A merge-queue run on the commit that didn't pass
- **WHEN** CI's only merge-queue runs on the commit pushed to `main` failed or were cancelled
- **THEN** every leg runs the full check on `main`

#### Scenario: The merge-queue run is still finishing
- **WHEN** CI's merge-queue run on the commit hasn't completed when the push's run asks
- **THEN** CI waits for it for a bounded time, skips the legs if it succeeds in that time, and otherwise runs the full
  check

#### Scenario: The merge-queue runs can't be read
- **WHEN** reading CI's merge-queue runs fails, or answers in a shape CI doesn't recognise
- **THEN** CI warns, naming why, and every leg runs the full check
- **AND** the read itself doesn't fail the run

### Requirement: A draft pull request runs no legs until it's marked ready
On a draft pull request, CI SHALL run no leg, and `check` SHALL be skipped rather than pass. Marking the pull request
ready for review SHALL run what every path the pull request changes from its base needs.

#### Scenario: A push to a draft
- **WHEN** a draft pull request is opened, or a push adds to one, whatever it changes
- **THEN** no leg installs the project or runs `scripts/check.py`
- **AND** `check` is skipped, saying it runs when the pull request is marked ready

#### Scenario: A draft marked ready
- **WHEN** a draft whose changes include core code is marked ready for review
- **THEN** every leg runs the full check, judged on every path the pull request changes from its base

#### Scenario: A draft marked ready whose changes are all OpenSpec artifacts
- **WHEN** a draft whose changes are all under `openspec/` is marked ready for review
- **THEN** every leg runs `scripts/check.py --scope openspec`, and `check` passes when they do

### Requirement: Every merge group runs the full check
CI SHALL run on every merge group the merge queue creates for `main`, and SHALL run the full check there on every
leg, whatever its pull requests changed. No trigger filter or changed-path answer SHALL skip or narrow the check on a
merge group, since the queue lands only a commit whose required checks reported on it.

#### Scenario: A merge group of pull requests that change only OpenSpec artifacts
- **WHEN** the merge queue builds a merge group from pull requests whose changes are all under `openspec/`
- **THEN** every leg runs the full check on the merge group's commit
- **AND** `check` reports on that commit

#### Scenario: A merge group of pull requests that change code
- **WHEN** the merge queue builds a merge group from a pull request that changes core code
- **THEN** every leg runs the full check on the merge group's commit, and `check` passes only when every leg passed

#### Scenario: The workflow gains a path filter
- **WHEN** a change adds a path filter to any of CI's triggers, or lets the job that works out changed paths run on a
  merge group
- **THEN** the full check fails, naming the workflow and what would skip the check on the queue

### Requirement: One required check reports for every leg
CI SHALL report one check named `check` on every pull request that's ready for review, every merge group and every
push to `main`. It SHALL pass when every leg passed, or when every leg was skipped because the changed paths needed no
check or the merge queue had passed the commit. It SHALL fail when any leg failed or was cancelled, and when the legs
were skipped for any other reason.

#### Scenario: Every leg passes
- **WHEN** every leg runs and passes
- **THEN** `check` passes

#### Scenario: One leg fails
- **WHEN** every leg runs and one fails
- **THEN** `check` fails

#### Scenario: The legs are skipped because nothing needs checking
- **WHEN** the changed paths are all skipped, and so every leg is skipped
- **THEN** `check` passes

#### Scenario: The legs are skipped without that answer
- **WHEN** every leg is skipped, but the answer wasn't that nothing needs checking
- **THEN** `check` fails, saying the legs were skipped without a reason to skip them

#### Scenario: A merge group's legs pass
- **WHEN** every leg runs the full check on a merge group's commit and passes
- **THEN** `check` passes on that commit

#### Scenario: A push to main the merge queue passed
- **WHEN** every leg is skipped on a push to `main` because the merge queue passed that commit
- **THEN** `check` passes

### Requirement: Only the size gate reads OpenSpec artifacts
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

### Requirement: One CI leg measures coverage and audits the lock file
CI's Linux leg with Python 3.15 SHALL run the coverage gate on a full check and the dependency-audit gate, by setting
`QUALITY_GATES_LEG=true`. No other leg, and no local run, SHALL measure coverage: the check SHALL fail, naming the
variable, when it's set outside GitHub Actions or to anything but `true`. A scoped check on the leg SHALL say coverage
wasn't measured.

#### Scenario: The coverage leg
- **WHEN** a ready pull request changing a package's source runs CI
- **THEN** the Linux 3.15 leg prints every package's coverage against its baseline, and fails if one is below it by
  more than the tolerance

#### Scenario: Coverage asked for locally
- **WHEN** someone runs `QUALITY_GATES_LEG=true uv run scripts/check.py` on their machine
- **THEN** the check stops before any gate, saying coverage runs on CI's coverage leg only and to unset the variable

### Requirement: Advisories no gate blocks on are reported weekly
troupe SHALL audit `uv.lock` on `main` every week and keep one "Dependency advisories" issue up to date, opened, updated
and closed as troupe-run/infrastructure's quality-gates spec says, and SHALL put a newly opened one on the troupe
roadmap board.

#### Scenario: A moderate advisory appears
- **WHEN** the weekly audit finds a moderate advisory and no report issue is open
- **THEN** it opens one listing the advisory, and the board job adds it to the board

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

### Requirement: `check` names a leg that never got a runner
When any leg didn't pass, `check` SHALL name each leg GitHub couldn't get a runner for as "no runner (GitHub
capacity), not a test failure", with what happens next, before it decides, using the script delivered from
troupe-run/infrastructure. Naming SHALL NOT change whether `check` passes. A leg that ran and failed SHALL NOT be named.

#### Scenario: A leg never gets a runner on a pull request
- **WHEN** a pull request's macOS leg is cancelled because GitHub couldn't get it a runner, and every other leg passes
- **THEN** `check` fails with an error naming that leg as runner capacity, not a test failure, and saying the run is
  re-run automatically, and the delivered re-run workflow re-runs the run

#### Scenario: A leg never gets a runner in the merge queue
- **WHEN** a merge group's leg never gets a runner
- **THEN** `check` fails with an error naming that leg as runner capacity and giving the command to re-queue the pull
  request

#### Scenario: A leg fails its tests
- **WHEN** a leg runs and fails
- **THEN** `check` fails, and names no leg as runner capacity

#### Scenario: Every leg passes
- **WHEN** every leg passes, or every leg is skipped
- **THEN** `check` doesn't look for never-started legs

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

### Requirement: CI runs each Windows Python's tests as two shards
CI SHALL run each Windows leg as two jobs per supported Python, one for each shard of 2, named for the OS, the Python
and the shard. Each shard job SHALL run every gate the leg ran before, on the same base. Linux and macOS legs SHALL
stay one job per Python. The required `check` SHALL judge the shard jobs as legs.

#### Scenario: A full check on a pull request
- **WHEN** a pull request that's ready for review needs the full check
- **THEN** CI runs `check (windows-latest, Python 3.14, shard 1/2)`, `… shard 2/2`, and the same two for 3.15,
  beside one Linux and one macOS leg per Python

#### Scenario: One shard fails
- **WHEN** every leg passes but one Windows shard fails a test
- **THEN** `check` fails

#### Scenario: A scoped run
- **WHEN** a pull request changes only the docs, so the legs run `--scope docs`
- **THEN** each Windows shard job runs its shard of the `docs` tests

### Requirement: The declaration skips no file the size gate measures
`scripts/check-paths.toml` SHALL NOT skip a file the size gate measures, and a test SHALL fail when it does.

#### Scenario: An archive commit grows a main spec past the limit
- **WHEN** a commit stages only files under `openspec/`, among them a main spec grown past 49,152 bytes
- **THEN** the size gate fails, naming the spec, and the commit is refused

#### Scenario: A measured path is skipped
- **WHEN** `scripts/check-paths.toml` skips `openspec/**`
- **THEN** the test fails, naming a tracked main spec and the skip entry that covers it
