# Proposal

## Why

`protocol/schemas/error.schema.json` and its copy in the troupe package are 86,254 bytes each, over the size gate's
49,152-byte limit, and pass only through their `[size.allow]` ceilings of 88,064 (#471, #472). Every new error code
makes them larger. troupe#553 (flows) needs room to add `performance.elsewhere`, and the owner chose to split the
catalogue first, in its own pull request, with #553 rebasing onto it.

## What Changes

- `error.schema.json` stays the one entry point, at the same `$id`, holding the fields every error has
  (`$defs/fields`), the closed object, and a `oneOf` with one `$ref` per code family.
- Each code family (the code's first dotted segment: `config`, `run`, `events`, ...) moves to its own file,
  `protocol/schemas/error/<family>.schema.json`, `$id` `https://troupe.run/protocol/error/<family>.schema.json`,
  holding that family's `oneOf` branches unchanged apart from their references, which are rebased onto `error/`
  (`lineage.schema.json` becomes `../lineage.schema.json`, and `#`, the whole error, becomes `../error.schema.json`).
  25 files; the largest is about 18 KB.
- What validates doesn't change: every code, and every code's details schema, is exactly as before.
- `scripts/package_schemas.py` copies the new files into `packages/troupe/src/troupe/protocol/error/`, and the
  wheel ships them.
- Both `[size.allow]` entries for the error schema are removed from `quality-gates.toml`.
- Tests that read the catalogue (`catalogues.branches`, the protocol guard's branch selection) follow the family
  references. The runner plugins' test harnesses, which list the protocol files they load, load the family files.
- A test checks that the split schema and the same branches in one flat `oneOf` give the same verdict, over every
  error the test suite constructs and over generated ones.
- `protocol/README.md` describes the layout, and says a reader loads every schema file by its `$id`.
- Not `core/runs` or anything troupe#553 changes.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `protocol`: adds a requirement that the error catalogue keeps one entry point while each code family's
  branches live in their own file, and that the split doesn't change what validates.

## Impact

- `protocol/schemas/error.schema.json`, new `protocol/schemas/error/*.schema.json`, and their copies under
  `packages/troupe/src/troupe/protocol/`. A protocol consumer that loads schemas by `$id` must load the family
  files too, as it already loads `runner/` and `events/`. A protocol patch release (`fix(protocol)`).
- `quality-gates.toml` (two `[size.allow]` entries removed).
- Tests: `packages/troupe/tests/catalogues.py`, `protocol_guard.py`, a new differential test, and the six
  `plugins/runner-*/tests/*_harness.py` registries.
- Docs: `protocol/README.md`.
