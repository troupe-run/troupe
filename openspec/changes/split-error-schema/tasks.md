# Tasks

## 1. Split the schema

- [x] 1.1 Write `protocol/schemas/error/<family>.schema.json` for each of the 25 families and reduce
  `error.schema.json` to the entry point (D1, D2), written as `json.dumps(indent=2, ensure_ascii=False)` plus a
  newline; verify every file is under 49,152 bytes (`wc -c`)
- [x] 1.2 Check once that the flat schema built from the new files equals main's `error.schema.json` apart from
  branch order across families (a scratch script comparing code → branch maps and every other key); keep its
  output for the pull request
- [x] 1.3 Run `uv run scripts/package_schemas.py`, then `--check`; verify it exits 0 and the copy holds `error/`
- [x] 1.4 Remove both error-schema entries from `[size.allow]` in `quality-gates.toml`; verify
  `uv run scripts/quality_gates.py size` passes

## 2. Consumers

- [x] 2.1 `catalogues.branches` follows family references (D4); verify `test_errors`, `test_event_payloads` and
  `test_notices` pass
- [x] 2.2 The protocol guard selects the branch by (family, branch) index and checks the flat twin's verdict (D3,
  D4); verify the guard's message test in `test_errors` passes and a deliberately wrong twin fails the guard
- [x] 2.3 The six runner harnesses load `error/*.schema.json`; verify each runner plugin's tests pass
- [x] 2.4 Tests: the property test and named refusal cases comparing split and flat verdicts, each family file
  holding only its family's codes, and `error.schema.json` referring to exactly the files under `error/` (D3, D4);
  verify they pass, and that moving a branch into the wrong family file makes the family test fail
- [x] 2.5 Build the troupe wheel (`uv build --package troupe`) and verify it lists
  `troupe/protocol/error/*.schema.json`
- [x] 2.6 Describe the layout in `protocol/README.md` (`contributing/runners.md` describes only the shared fields a
  runner refers to, which don't move); verify the links resolve
- [x] 2.7 Time the unit suite before and after the twin check (interleaved runs) and note it in the pull request

## 3. Integration

- [x] 3.1 `uv run scripts/check.py` passes, with its output kept in a scratch log

## Workflow follow-up

- Draft PR closing #471 and #472; act on the review; mark ready; archive on the branch before merge.
- After the merge, check #471 and #472 are closed and their cards say Done.
