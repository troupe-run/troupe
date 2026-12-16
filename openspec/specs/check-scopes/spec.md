# check-scopes Specification

## Purpose

Capability: `cap:development`

troupe's declaration of which paths need which part of the check, its scopes for each package and the scripts, and the
scoped form of `scripts/check.py`, which runs every gate and narrows only the tests. The commit guard and CI read that
declaration, and every test run keeps it true.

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

### Requirement: Each package outside core has a scope
Each workspace package but core SHALL have a scope: `artifacts_local`, `identity_local`, `stage_local`, `store_text`,
`vcs_files`, `vcs_git`, `plugin_sdk` and `run` for `packages/troupe-<name>/`, and `runner_anthropic`,
`runner_claude_code`, `runner_mistralrs`, `runner_ollama`, `runner_openai` and `runner_scripted` for
`plugins/runner-<name>/`. Each SHALL cover its package's files but `pyproject.toml`. Core outside its test
directories, and every `pyproject.toml`, SHALL be in no scope.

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
- **WHEN** a commit stages any file under `packages/troupe/` outside `tests/unit/` and `tests/integration/`: its
  source, core's shared test helpers in `tests/`, `tests/fixtures/`, its README, CHANGELOG or `pyproject.toml`
- **THEN** the commit guard runs the full check

#### Scenario: A commit that changes only comments in core's source
- **WHEN** a commit stages a file under `packages/troupe/src/` whose only change is to `#` comments
- **THEN** the commit guard runs the full check, because it picks scopes from paths alone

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
`scripts/narrow_pytest.py`, `scripts/quiet_servers_pytest.py`, `scripts/shard_pytest.py` and
`scripts/check-paths.toml`, which SHALL be in no scope. A file added under `scripts/` SHALL be in no scope until it is
declared.

#### Scenario: A commit that changes a script and its tests
- **WHEN** a commit stages only `scripts/flake_hunt.py` and `scripts/tests/integration/test_flake_hunt.py`
- **THEN** the commit guard runs `scripts/check.py --scope scripts`
- **AND** every gate runs, and the only tests that run are those in the scripts suite

#### Scenario: A commit that changes the check or the guard
- **WHEN** a commit stages `scripts/check.py`, `scripts/guard.py`, `scripts/guard_pytest.py`,
  `scripts/kinds_pytest.py`, `scripts/narrow_pytest.py` or `scripts/quiet_servers_pytest.py`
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

### Requirement: The declaration skips no file the size gate measures
`scripts/check-paths.toml` SHALL NOT skip a file the size gate measures, and a test SHALL fail when it does.

#### Scenario: An archive commit grows a main spec past the limit
- **WHEN** a commit stages only files under `openspec/`, among them a main spec grown past 49,152 bytes
- **THEN** the size gate fails, naming the spec, and the commit is refused

#### Scenario: A measured path is skipped
- **WHEN** `scripts/check-paths.toml` skips `openspec/**`
- **THEN** the test fails, naming a tracked main spec and the skip entry that covers it

### Requirement: Core's test directories each have a scope
troupe SHALL declare a scope `troupe_unit`, covering `packages/troupe/tests/unit/**`, and a scope
`troupe_integration`, covering `packages/troupe/tests/integration/**`. Each SHALL run the tests in its own directory,
and the flake campaign's test that its selection, which names core's test files, matches the repository.

#### Scenario: A commit that changes only core unit tests
- **WHEN** a commit stages only files under `packages/troupe/tests/unit/`, possibly with files under `openspec/`
- **THEN** the commit guard runs `scripts/check.py --scope troupe_unit`, with `--scope openspec` too when it stages
  those

#### Scenario: A commit that changes unit and integration tests
- **WHEN** a commit stages files under both `packages/troupe/tests/unit/` and `packages/troupe/tests/integration/`
- **THEN** the commit guard runs `scripts/check.py --scope troupe_integration --scope troupe_unit`

#### Scenario: A commit that changes a core test and a core helper
- **WHEN** a commit stages a file under `packages/troupe/tests/unit/` and `packages/troupe/tests/storetesting.py`
- **THEN** the commit guard runs the full check

#### Scenario: A commit that changes a core test and a package
- **WHEN** a commit stages a file under `packages/troupe/tests/unit/` and one under `packages/troupe-store-text/src/`
- **THEN** the commit guard runs `scripts/check.py --scope store_text --scope troupe_unit`, and every core test runs,
  because `store_text`'s suites include core's

### Requirement: A core test scope runs only the changed test files
For `troupe_unit` and `troupe_integration`, a scoped check SHALL narrow those scopes' tests to the test modules in the
scope that the working tree changes, against `HEAD`. It SHALL say which files it narrowed to. A test that carries
another requested scope's tag SHALL still run. Every gate SHALL still run.

#### Scenario: A commit that changes one unit test module
- **WHEN** the commit guard runs `scripts/check.py --scope troupe_unit` for a commit that changes only
  `packages/troupe/tests/unit/test_policy.py`
- **THEN** every gate runs, and the tests that run are those in `test_policy.py` and the flake campaign's selection
  test
- **AND** the check names `test_policy.py` as the file it narrowed to

#### Scenario: A test elsewhere that reads a changed module
- **WHEN** a commit changes a unit test module and an integration test module, and a test in the integration
  directory carries `troupe_unit` because it reads that unit module
- **THEN** that test runs, with the two changed modules' tests

#### Scenario: Another requested scope's tests still run
- **WHEN** `scripts/check.py --scope store_text --scope troupe_unit` runs with one core unit test module changed
- **THEN** every test `store_text` selects runs, every core test among them, and so do that module's tests

### Requirement: A core test scope runs whole when the change can't be narrowed
A scoped check for `troupe_unit` or `troupe_integration` SHALL run every test in that scope on GitHub Actions, when
it can't list the working tree's changes, when no file in the scope is changed, or when a changed path in the scope
isn't an existing test module.

#### Scenario: Nothing in the scope is changed
- **WHEN** `scripts/check.py --scope troupe_unit` runs on a clean working tree
- **THEN** every test tagged `troupe_unit` runs

#### Scenario: A pull request's CI legs
- **WHEN** `scripts/check.py --scope troupe_unit` runs on GitHub Actions
- **THEN** every test tagged `troupe_unit` runs, whatever git would list as changed

#### Scenario: A deleted test module
- **WHEN** the working tree deletes or moves a test module under `packages/troupe/tests/unit/`
- **THEN** `scripts/check.py --scope troupe_unit` runs every test tagged `troupe_unit`

#### Scenario: A changed file that isn't a test module
- **WHEN** the working tree changes `packages/troupe/tests/unit/rehearse_actor_golden.json`
- **THEN** `scripts/check.py --scope troupe_unit` runs every test tagged `troupe_unit`

#### Scenario: The changes can't be listed
- **WHEN** `scripts/check.py --scope troupe_unit` runs where git can't list the working tree's changes
- **THEN** it says so, and runs every test tagged `troupe_unit`
