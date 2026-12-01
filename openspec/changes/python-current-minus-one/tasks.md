# Tasks

## 1. The check knows every place (tests first, on today's 3.12–3.15)

- [x] 1.1 Add `test_each_place_moved_alone_is_named` to `scripts/tests/workspace/unit/test_python_versions.py`,
  parametrized over the root bound, a member's bound, each matrix, the coverage leg, a single-version workflow pin,
  `.python-version`, ruff, mypy, the README and the install page (design D2). Verify: with the new docs and pin checks
  disabled (main's checks), exactly the docs, coverage-leg, workflow-pin and Dockerfile cases fail; the rest pass.
- [x] 1.2 Add the two-version window to `python_versions.problems()` (D1), the docs check (D2) and the single-version
  pin check (D3), with tests for each message and the scenarios in the `python-support` delta. Verify: the new tests
  pass; `test_the_real_repository_has_no_problems` fails only on the window while the bound is still 3.12–3.15.
- [x] 1.3 Remove the duplicate docs checks from `test_install_docs.py` and core's `test_user_docs_pages.py`. Verify:
  `uv run pytest scripts/tests/workspace packages/troupe/tests/unit/test_user_docs_pages.py` passes apart from the
  window case.

## 2. Move to 3.14 and 3.15

- [x] 2.1 Set `requires-python = ">=3.14,<3.16"` in all 16 `pyproject.toml` files, the two matrices to
  `["3.14", "3.15"]`, `.python-version` to 3.14, ruff to `py314` (with `per-file-target-version` `py312` for the
  delivered and runner-`python3` scripts, derived and checked, D4), the models' generator to 3.14 and mypy to 3.14. Verify: `uv run pytest
  scripts/tests/workspace/unit/test_python_versions.py` passes, including the real repository.
- [x] 2.2 Re-lock with `uv lock` (no `--upgrade`) and diff `uv.lock` by package against main (D5). Verify: no
  package's version changes; `uv sync --locked` succeeds.
- [x] 2.3 Update the README, the install page, `contributing/flake-hunt.md`, `scripts/flake_hunt.Dockerfile`'s
  default, the mistralrs README and `openspec/config.yaml`'s stack line. Verify: `git grep -nE "3\.1[23]"` names
  only the kept items in design D6 and the runner-`python3` scripts.

## 3. Drop 3.12/3.13 compatibility and apply pyupgrade

- [x] 3.1 Remove the compatibility code in design D6 (the no-`waitid` branch, the `version_info` branch, the
  `process_cpu_count` getattr) and reword the kept items' 3.12/3.13 reasoning, renaming the coarse-clock test.
  Verify: `uv run ruff check` reports no UP036; the touched tests pass.
- [x] 3.2 Apply `uv run ruff check --fix` for UP037 (D7). Verify: `uv run ruff check` and `uv run mypy` are clean.
- [x] 3.3 Write the current − 1 rule in `contributing/releasing.md` next to the pre-1.0 policy, and point the
  window's message at it. Verify: the window test asserts the message names the section's file.

## 4. Verify

- [x] 4.1 `uv run scripts/check.py` passes on 3.14, and `uv run scripts/on.py 3.15 scripts/check.py` passes on 3.15.
- [x] 4.2 `uv run scripts/on.py 3.13 scripts/check.py` is refused, naming the bound and listing 3.14 and 3.15.

## Workflow follow-up

- Raise the troupe-run/infrastructure issue (on the roadmap board) to move its guard matrix to 3.14 and 3.15 (D8).
- Draft PR with `Closes #593`; CI shows 6 check legs. Archive before merge.
