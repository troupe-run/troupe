# Proposal

## Why

#929 (for #923): Dependabot's mypy 2.4.1 → 2.5.0 bump (#917) fails `mypy --strict` on every `check` leg (run 51484483455).
Run over the whole configured tree (all 1130 files: every package, plugin and `scripts/`), mypy 2.5.0 reports exactly
two errors, both in tests. This change fixes them with types that both versions accept, so it can land on main first
and #917 goes green once Dependabot rebases it.

## What Changes

- `packages/troupe-plugin-sdk/tests/unit/test_runner_types.py:104`: 2.5.0 reports the `# type: ignore[index]` on
  the `PAUSING` tools' `unique_by` lambda as unused. 2.4.1 needed it because the list strategy sat inside
  `st.fixed_dictionaries`, whose value types join to `Collection[str]`, and that context made the lambda's argument
  a `Collection[str]`. The tools strategy moves into its own `PAUSING_TOOLS: st.SearchStrategy[list[dict[str, Any]]]`,
  so the lambda's argument is a `dict[str, Any]` on both versions and the ignore goes. The strategy generates the same
  values.
- `scripts/tests/unit/test_capacity_legs.py:66`: 2.5.0 reports `capacity_step` as returning `Any` (the `next()` over
  the YAML's steps). `steps` is annotated `list[dict[str, Any]]`, so `next()` returns the declared type.
- No version bump: #917 makes it. No new `type: ignore`.

## Capabilities

### New Capabilities

(none)

### Modified Capabilities

(none: test typing only, no behaviour change; `skip_specs: true`)

## Impact

- Two test files. No source, protocol, schema, error-code, spec or dependency change. design.md is left out: nothing
  here needs a technical decision.
- The pull request says it unblocks #917 and leaves #923 open: the Dependabot flow closes #923 when #917 merges.
