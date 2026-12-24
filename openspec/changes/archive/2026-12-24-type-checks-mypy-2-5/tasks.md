# Tasks

## 1. The fixes

- [x] 1.1 In `test_runner_types.py`, move the `PAUSING` tools strategy into
  `PAUSING_TOOLS: st.SearchStrategy[list[dict[str, Any]]]` and drop its `# type: ignore[index]`. Verify: `git diff`
  shows no `type: ignore` added anywhere, and `uv run pytest -p no:xdist -q
  packages/troupe-plugin-sdk/tests/unit/test_runner_types.py` passes.
- [x] 1.2 In `test_capacity_legs.py`, annotate `capacity_step`'s `steps` as `list[dict[str, Any]]`. Verify:
  `uv run pytest -p no:xdist -q scripts/tests/unit/test_capacity_legs.py` passes.

## 2. Both mypy versions

- [x] 2.1 mypy 2.4.1 (the lock's) passes. Verify: `uv run mypy` reports no issues in the 1130 configured files, and
  `uv run mypy scripts` none in scripts/.
- [x] 2.2 mypy 2.5.0 passes without changing the lock. Verify: `uv run --with mypy==2.5.0 mypy` (fresh
  `--cache-dir`) reports no issues in the 1130 files, and the same with `scripts`; `git diff origin/main -- uv.lock
  pyproject.toml` is empty.

## 3. Checking it

- [x] 3.1 `uv run scripts/check.py` passes, with the orchestrator's slot (the commit's guard runs it).

## Workflow follow-up

- Open the pull request as a draft, `test(types): type two tests so mypy 2.5.0 passes`, saying it unblocks #917 and
  that #923 stays open (the Dependabot flow closes it). No closing keyword before #923.
- Archive the change by amending the last commit once the review is clean.
- After the merge, tell the orchestrator so #917 can be rebased.
