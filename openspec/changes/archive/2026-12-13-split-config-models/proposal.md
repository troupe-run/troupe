# Proposal

## Why

#758: `packages/troupe/src/troupe/core/config/models.py`, generated from the config schemas by
`scripts/generate_models.py`, is about 47 KB, against the size gate's 48 KiB limit
([quality gates: size](../../../contributing/quality-gates.md#size)). The next schema addition of any size will fail
the gate. #755 already stopped copying shared definitions into each schema's models, so there's little left to win
that way. Owner decision (2026-12-13): split the generated output. The generator writes one module per schema, and
`models.py` re-exports them, so existing imports keep working and every file stays under the gate. Generated files
aren't exempted, and no `[size.allow]` ceiling is added.

## What Changes

- `scripts/generate_models.py` still generates the models once, from one bundled schema, then places each model in a
  module of its own schema under a new generated package, `troupe.core.config.generated`: `actor`, `runtime`, `flow`,
  `source`, `theatre`, `config_changed`, and `shared` for copied-in definitions more than one schema uses. A model is
  generated once, in one module; a module that uses another's model imports it.
- `troupe.core.config.models` becomes a generated module that re-exports every model, with `__all__`. Every model
  importable from it today still is, as the same class.
- `--check` compares every generated file, and fails naming each one that's stale, missing, or in the generated
  package without being generated. Regenerating writes each file and removes any the schemas no longer generate.
- The generator refuses, naming the modules, when the placement would make two generated modules import each other.
- A test pins the names `troupe.core.config.models` exports on main, and checks each is the class in its new module.
- Ruff's per-file ignores and the complexity gate's exclusion for the generated models cover the new package.

## Capabilities

### New Capabilities

(none)

### Modified Capabilities

- `config`: a new requirement, "Config's generated types may span files, each type in one": each type generated
  once, every type importable from the one module, every generated file checked, and a file the schemas don't
  generate fails the check.

## Impact

- `scripts/generate_models.py`; `packages/troupe/src/troupe/core/config/models.py` (regenerated, re-exports only);
  new `packages/troupe/src/troupe/core/config/generated/` (generated).
- `packages/troupe/tests/`: the generator's tests, and a new export test.
- `pyproject.toml` (ruff per-file ignores), `quality-gates.toml` (complexity exclusion).
- No schema, protocol, event or behaviour change: the models accept exactly what they accepted. No release note
  beyond a `refactor`.
