# Tasks

## 1. The bump

- [ ] 1.1 In `pyproject.toml`, raise `ruff>=0.17.6` to `ruff>=0.17.7`, then run `uv lock --upgrade-package ruff`.
  Verify: comparing `uv.lock` with `git show origin/main:uv.lock` package by package (name, version, source) shows
  ruff 0.17.6 → 0.17.7 as the only change, and the root package's ruff specifier as `>=0.17.7`. If anything else
  moved, reset `uv.lock` and redo it.
- [ ] 1.2 Run `uv sync` and confirm the tool's version. Verify: `uv run ruff --version` prints `ruff 0.17.7`.
- [ ] 1.3 Lint and format the repository with 0.17.7. Verify: `uv run ruff check .` reports no errors and
  `uv run ruff format --check .` reports nothing to reformat.

## 2. Checking it

- [ ] 2.1 `uv run scripts/check.py` passes, with the orchestrator's slot (the commit's guard runs it).

## Workflow follow-up

- Open the pull request as `chore(deps-dev): bump ruff from 0.17.6 to 0.17.7`, with `Closes #825` and a note that it
  supersedes #788. Don't comment on or close #788.
- Archive the change on the branch once the review is clean.
- After the merge, check whether Dependabot closed #788, and tell the orchestrator either way.
