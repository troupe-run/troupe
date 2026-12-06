# Tasks

## 1. Cite the new spec

- [x] 1.1 Change every `(spec: runs, ...)` citation of the four moved requirements to `run-runtime`: the docstrings of
  `core/masking.py`, `tests/unit/test_masking.py`, `tests/unit/test_record_masking.py`,
  `tests/integration/test_perform_openai.py` and `tests/integration/test_perform_runtime.py` (which keeps `runs` too,
  for "A run uses the actor as config defines it"), and the comment in `tests/integration/test_cli_config.py`. Bare
  `# Requirement:` comments name no spec and stay as they are. Also the `runner-protocol`
  spec's masking cross-reference, as a direct edit to the main spec, since the citation is outside the requirement
  text. Verify that `git grep -n "spec: runs" -- ':!openspec/changes/archive'` lists none that cite masking, the
  runtime record, the rehearsal's runtime or the runner's variables, and that `git diff --stat` shows only comments
  and docstrings changed in `packages/`.
- [x] 1.2 Verify that `openspec validate split-runs-spec --strict` passes, and that `uv run scripts/check.py` passes
  (through the full-check slot).

## 2. Archive and check the result

- [x] 2.1 Archive the change on the branch (`/openspec-archive-change`). Verify that `openspec/specs/runs/spec.md` is
  under 40,000 bytes, that `openspec/specs/run-runtime/spec.md` exists with the Purpose from the delta (no `TBD`),
  and that each of the four requirements in it matches, byte for byte, its text in `git show origin/main:openspec/specs/runs/spec.md`.

## Workflow follow-up

- Open a pull request in troupe-run/infrastructure adding `run-runtime`'s Purpose to `oob/troupe-spec-purposes.json`,
  merged after this one.
