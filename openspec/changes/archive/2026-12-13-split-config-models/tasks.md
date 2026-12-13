# Tasks

## 1. A test of today's exports

- [x] 1.1 Add `packages/troupe/tests/unit/test_config_models_split.py`: the model names main's `models.py` defines
  (pinned list, from `ast.parse` of main's file), each importable from `troupe.core.config.models` and the same
  object as in its defining module. Verify it passes on main's `models.py` before the generator changes (design D5).

## 2. The generator splits its output

- [x] 2.1 In `scripts/generate_models.py`, place each generated class by design D2 (source's own, single user, or
  `shared`), keep the generator's order and each `model_rebuild()` with its class, add imports between modules, and
  refuse a module cycle naming the modules. Verify with unit tests of the placement on the real schemas
  (`ActorRunLimits`, `ActorPassedName`, `ActorPassedVariable` defined only in `actor`; `Tool` in `shared`, `Credential` in `runtime`;
  no class defined twice) and of the cycle refusal on a crafted module.
- [x] 2.2 `generate` returns every file by path; `models.py` re-exports every model with `__all__`; each file is
  formatted as itself (D3). Verify every generated file is under 48 KiB and its AST classes, together, equal main's
  `models.py` classes (same class source text, design D1).
- [x] 2.3 `--check` fails naming each stale, missing or extra file and the command; writing removes extra files (D4).
  Verify with integration tests: a schema change names the stale file; an extra `.py` in the package fails the check
  naming it; regenerating into a temporary root writes files the check then accepts and removes the extra one.
- [x] 2.4 Extend ruff's per-file ignores and the complexity exclusion to the generated package (D6); regenerate with
  `uv run scripts/generate_models.py`. Verify `--check` exits 0, the export test from 1.1 and
  `test_config_schemas.py` pass, and `ruff`, `mypy` and `lint-imports` are clean.

## 3. Check

- [x] 3.1 Run the full `uv run scripts/check.py` (with the slot) and verify it passes, including the size gate on
  every generated file.

## Workflow follow-up

- Draft PR closing #758; act on review; archive; ready-to-queue via the coordinator.
