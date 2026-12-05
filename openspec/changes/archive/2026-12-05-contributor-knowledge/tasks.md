# Tasks

## 1. Check

- [x] 1.1 Re-check each claim from the review against `origin/main` (repository files, infrastructure's
      development-workflow.md, the org guide); record corrections and omissions in design.md D2 and D3.
- [x] 1.2 Confirm auto-merge is on in troupe and what the safe-PR rule requires (development-workflow.md "Auto-merge").
- [x] 1.3 Probe the OpenSpec traps against the pinned CLI (2.0.0) in a scratch directory; keep only what holds.

## 2. CLAUDE.md, config and README

- [x] 2.1 CLAUDE.md: steps 4-7, the commit line, "Several worktrees at once" with pointers, and the guardrail examples.
- [x] 2.2 `openspec/config.yaml`: the four new constraints and the oob merge order.
- [x] 2.3 README.md: the contributing row lists working-on-a-pr.md and testing.md.

## 3. Contributor docs

- [x] 3.1 New `contributing/working-on-a-pr.md`.
- [x] 3.2 New `contributing/testing.md`.
- [x] 3.3 `contributing/releasing.md`: "Changing release tooling" and "After the release pull requests merge".
- [x] 3.4 `contributing/quality-gates.md`: archive and spec size, tests-only mutation comment, local mutation runs.
- [x] 3.5 `contributing/commands.md`: a new error code lands with the code that raises it. (flake-hunt.md's item is
      left out: design.md D3.)

## 4. Verify

- [x] 4.1 Every relative link and anchor in the changed docs resolves; `uv run scripts/check.py` passes.
