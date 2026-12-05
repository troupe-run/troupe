# Tasks

## 1. The schema

- [x] 1.1 Add `protocol/schemas/value.schema.json` (design D1, D2): `$defs/declaration` and `$defs/value`, one
  branch per type, with the shared pieces. Verify: core's protocol tests (strictness, `$id`, draft 2020-12) pass with
  the new file, run as `uv run pytest packages/troupe/tests/unit/test_protocol_strict.py`.
- [x] 1.2 Add its row to `protocol/README.md`'s table. `protocol/CHANGELOG.md` is written by release-please from the
  commit, so it isn't edited by hand. Verify: the README test suites pass (`uv run pytest -k readme`).

## 2. Zones on every platform

- [x] 2.1 Add `tzdata` to the workspace's dev group (design D9), updating `uv.lock` for that package alone. Verify:
  `uv lock --check` passes, and the lockfile's package diff is only `tzdata`.

## 3. The SDK: declarations and refusals

- [x] 3.1 `troupe_plugin_sdk/values.py`: `Refused`, `DeclarationRefused`, `ValueRefused` (design D5) and
  `Recording` (D4). Test: each refusal carries field, value, problem and valid, and its message names all four.
- [x] 3.2 `read_declaration` and each declaration's `to_data` for the eight types: unknown or missing type, unknown
  fields, wrong field types, bounds of the wrong form, `min` above `max`, precision of bounds, zone names (the
  database-missing case included, D9), choice options (fewer than two, repeated ignoring case, label whitespace),
  `consequences` and `other`. Tests: one per scenario in the spec's declaration requirements, and a property test that
  every declaration the SDK writes validates against `$defs/declaration` and reads back equal.

## 4. The SDK: parsing values

- [x] 4.1 `parse` for `text`, `number` (D6, D7), `duration` and `yes-no`. Tests: the spec's scenarios, a property test
  that any duration written in the form parses to its seconds and that `Nm` equals the `h`/`m` spelling of the same
  length, and a property test that any string outside the number form is refused.
- [x] 4.2 `parse` for `date`, `time` and `datetime`, with `Recording` (D4), today-relative bounds (D8), declared and
  machine zones, and skipped or repeated local times (D10). Tests: the spec's scenarios on fixed instants, Sydney's
  2026 clock changes, and a bound worked out on a different day giving a different answer.
- [x] 4.3 `parse` for `choice`: exact labels, `several` (declared order, no repeats, at least one) and `Other` (D12).
  Tests: the spec's scenarios.

## 5. The SDK: checking and recorded values

- [x] 5.1 `check` for a typed value against a declaration: type mismatch, bounds, precision, options, `other`,
  `several` and a time's zone against a declared zone. Tests: the spec's scenarios, and a property test that every
  value `parse` returns passes `check` against the same declaration.
- [x] 5.2 `read_value` and each value's `to_data` (D2). Tests: a property test that every value round-trips and
  validates against `$defs/value`; a recorded value the schema refuses (a fractional duration, an unknown type, a
  choice with both `value` and `other`) is refused, naming where.
- [x] 5.3 Export the module in the SDK's README and its `__init__` docstring. Verify: the SDK's README test passes.

## 6. Integration

- [x] 6.1 `uv run scripts/check.py` passes in full, including mypy `--strict`, the import contracts and the SDK's
  no-dependencies check, and the package's schema copy (`scripts/package_schemas.py`). Run `mypy --platform win32` on
  the new module and its tests.
- [x] 6.2 `openspec validate value-types --strict` passes.

## Workflow follow-up

- Draft pull request closing #646; act on Claude's review of the last push; mark ready once it's clean.
- Infrastructure pull request adding `value-types`' Purpose to `oob/troupe-spec-purposes.json`, merged after this one.
- Archive the change on the branch before merging, then run `quality_gates.py size`; tell the orchestrator it's ready
  to queue. After the merge: comment on #646, close it, and check its card says Done.
