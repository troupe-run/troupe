## RENAMED Requirements

- FROM: `### Requirement: The declaration skips OpenSpec artifacts and scopes the docs`
- TO: `### Requirement: The declaration scopes OpenSpec artifacts and the docs`

- FROM: `### Requirement: No gate reads OpenSpec artifacts`
- TO: `### Requirement: Only the size gate reads OpenSpec artifacts`

## MODIFIED Requirements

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

### Requirement: Only the size gate reads OpenSpec artifacts
No gate in `scripts/check.py` but the size gate SHALL read a file under `openspec/`, so the `openspec` scope's check
fails only on a file's size.

#### Scenario: A badly formatted code block in an OpenSpec artifact
- **WHEN** a Markdown file under `openspec/` holds a Python code block that ruff would reformat
- **THEN** `scripts/check.py`'s format gate passes

#### Scenario: The same block in the documentation
- **WHEN** a Markdown file under `docs/` holds the same code block
- **THEN** the format gate fails, naming the file

## ADDED Requirements

### Requirement: The declaration skips no file the size gate measures
`scripts/check-paths.toml` SHALL NOT skip a file the size gate measures, and a test SHALL fail when it does.

#### Scenario: An archive commit grows a main spec past the limit
- **WHEN** a commit stages only files under `openspec/`, among them a main spec grown past 49,152 bytes
- **THEN** the size gate fails, naming the spec, and the commit is refused

#### Scenario: A measured path is skipped
- **WHEN** `scripts/check-paths.toml` skips `openspec/**`
- **THEN** the test fails, naming a tracked main spec and the skip entry that covers it
