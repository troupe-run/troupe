# Tasks

## 1. The rename (design D1)

- [x] 1.1 In `packages/troupe-store-text/tests/integration/test_processes.py`, rename both `for event in events:` loops'
  variable to `polled_event`. Verify: `uvx ruff@0.17.7 check .` reports no errors on the repository, and
  `uvx ruff@0.17.7 format --check` passes on the file.
- [x] 1.2 Run the two tests. Verify: both pass.

## 2. Checking it

- [ ] 2.1 `uv run scripts/check.py` passes, with the orchestrator's slot (the commit's guard runs it).
