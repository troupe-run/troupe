# Tasks

## 1. The check accepts one version, or two in a transition (tests first)

- [ ] 1.1 In `scripts/tests/workspace/unit/test_python_versions.py`, add tests for the window (one passes, two
  passes, three fails naming `pyproject.toml`, the versions and `contributing/releasing.md`), the docs' words (D2:
  one version, a range left behind, one version left behind in a transition) and a delivered pin left on 3.14 under
  `>=3.15,<3.16`. Verify: run them on main's `python_versions.py`; the window-of-one and docs-for-one cases fail, the
  rest pass.
- [ ] 1.2 Change `python_versions.py`: the window (D1), the docs' words (D2), its docstring and messages. Verify:
  `uv run pytest scripts/tests/workspace/unit/test_python_versions.py` passes apart from the real-repository test.

## 2. Move to 3.15

- [ ] 2.1 Set `requires-python = ">=3.15,<3.16"` in all 16 `pyproject.toml` files, `.python-version` to 3.15, ruff to
  `py315`, mypy to `3.15`, the generator's target to 3.15 (regenerate the models), the Dockerfile's default and
  examples to 3.15. Verify: `uv run ruff check`, `uv run ruff format --check` and `uv run mypy` are clean; the
  regenerated models' diff, if any, is kept.
- [ ] 2.2 Re-lock with `uv lock` (no `--upgrade`) and compare `uv.lock` by package with main's (D6). Verify: no
  package's version changes; only `requires-python`, markers and 3.14 wheels move; `uv sync --locked` succeeds.
- [ ] 2.3 CI and release matrices to `["3.15"]`, and every `--python 3.14` in `ci.yml`, `release.yml` and
  `release-install-check.yml` to 3.15; update `scripts/tests/unit/test_ci_workflow.py`'s fixtures. Verify: the CI
  workflow tests pass; `actionlint` (if available) is clean.

## 3. Docs

- [ ] 3.1 README (the supported-version passage, the bound, `on.py` as a transition-only note), the install page,
  `contributing/releasing.md` ("Supported Python versions", linking #589's rule, D7),
  `contributing/working-on-a-pr.md`'s 3.15 example, `contributing/flake-hunt.md` if it names versions, and
  `openspec/config.yaml`'s Python constraint. Verify: `git grep -nE "3\.14|current CPython release and the one before"`
  outside archives, changelogs, fixtures and delivered files names only kept, factual mentions.

## 4. Verify

- [ ] 4.1 `uv run pytest scripts/tests/workspace/unit/test_python_versions.py` names only the delivered files' 3.14
  pins (until #589 lands). Record the output.
- [ ] 4.2 After rebasing onto main with #589's delivery: `uv run scripts/check.py` passes on 3.15 (with the slot), and
  `uv run scripts/on.py 3.14 scripts/check.py` is refused, naming 3.14, listing 3.15 and naming the bound.

## Workflow

- Draft PR with `Closes #822`, opened only after the coordinator confirms #589 has landed; archive before merge. The
  owner queues it (it touches workflows).
