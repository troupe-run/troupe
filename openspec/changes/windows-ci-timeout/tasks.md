# Tasks

## 1. Raise the Windows legs' limit

- [x] 1.1 In `.github/workflows/ci.yml`, job `check-legs`, set `timeout-minutes` to
  `${{ matrix.os == 'windows-latest' && 45 || 30 }}` (design D1).
- [x] 1.2 Rewrite the comment above it to cite both owner decisions (2026-12-03: keep 30, re-run a leg cancelled
  at the limit; 2026-12-06: Windows to 45, replacing it), the evidence in brief (#684), and troupe#683 as the
  speed-up follow-up.

## 2. Verify

- [x] 2.1 `actionlint` (via `uvx --from actionlint-py actionlint`) reports nothing new for `ci.yml` against main,
  and the file still parses as YAML with the expression as `check-legs`' `timeout-minutes`.
- [ ] 2.2 `uv run scripts/check.py` passes (with the full-check slot).
- [ ] 2.3 Once the PR is marked ready, its CI run starts every `check-legs` leg (the expression is accepted on all
  six legs and the coverage leg) and every job passes.

## Workflow follow-up

- Archive the change on the branch once 2.3 has passed.
- After the merge: re-run troupe#666's Windows 3.14 leg (after it rebases onto main) and confirm it finishes on its
  merits; comment on #684 with the PR and the archived change.
