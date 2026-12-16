## MODIFIED Requirements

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

## ADDED Requirements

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
