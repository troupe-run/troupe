# Tasks

## 1. Read the pin

- [x] 1.1 `scripts/openspec_pinned.py` reads `OPENSPEC_VERSION` from `guard.OPENSPEC_PIN` as text (design D3):
  exactly one exact version, quotes and a trailing comment allowed. Verify: unit tests for one pin, a quoted pin, a
  commented pin, no file, no pin, two pins, `^2.0.0`, `latest` and an empty value, each refusal naming the file,
  what it found and troupe-run/infrastructure.

## 2. Find the pinned version and run the validation

- [x] 2.1 The runner takes `openspec` on PATH when its `--version` is the pin, otherwise
  `npx --yes --prefer-offline @fission-ai/openspec@<pin>` after its `--version` is the pin, with telemetry off and
  the named timeouts (design D4, D5). Verify: unit tests with stand-in executables for PATH at the pin, PATH at
  another version with npx, no npx, npx failing (its error's end in the message), npx printing another version, and
  a timeout; each failure names the pin and the fix, and none runs `validate`.
- [x] 2.2 The gate judges the run with `guard.openspec_strict` over everything (design D1, D2) and prints the
  guard's note on a pass. Verify: unit tests that a failing report fails naming the requirement, a valid one passes
  printing the version and count, and an unreadable report fails.
- [x] 2.3 On GitHub Actions the gate prints that the guard job validates OpenSpec and passes without running
  anything (design D6). Verify: a unit test with `GITHUB_ACTIONS=true` and no executables on PATH.

## 3. Wire it into the check

- [x] 3.1 `scripts/check.py` runs `openspec strict` after `bundle pins` and before `tests`, in full and scoped runs, not in
  `--delivery`; its docstring says so. Verify: `scripts/tests/unit/test_check_gates.py` asserts the gate's place in
  both forms and its absence from the delivery gates.
- [x] 3.2 End to end against the real pinned OpenSpec, with OpenSpec 2.4.0 on PATH: a requirement over 500
  characters in a main spec (as in #755) and in an active change each fail the gate, which reports OpenSpec 2.0.0
  and names the requirement; removed, the gate passes. Verify: run it and record the output in the PR. (On this
  machine 2.3.0 and 2.4.0 flag these examples too, so the version difference itself is covered by the unit test
  with a stand-in later version.)

## 4. Docs

- [x] 4.1 `contributing/quality-gates.md` names the gate, what it needs (Node or the pin on PATH), its cost and
  offline behaviour, and the fix for each refusal. Verify: the docs tests pass.

## 5. Spec size

- [x] 5.1 The gate's requirements are in a new spec, `openspec-gate`, so archiving leaves `quality-check` under the
  size limit (design D8). Verify: `openspec validate check-pinned-openspec --strict` at 2.0.0 passes, and after the
  archive `uv run scripts/quality_gates.py size` passes.

## 6. Check

- [ ] 6.1 `uv run scripts/check.py` passes in full, with the slot. Verify: its output ends `check: all gates passed`
  and shows the `openspec strict` gate passing.

## Workflow follow-up

- Tell the coordinator that website's and claude-plugins' `scripts/check.py` have the same gap (neither runs
  OpenSpec's validation), as a follow-up.
