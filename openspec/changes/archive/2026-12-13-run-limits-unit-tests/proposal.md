# Proposal

## Why

#760, from #755 (troupe#753, run limits): the mutation report of run 48967640464 left 255 mutants surviving on run
limits' changed lines. The owner queued #755 as it was on 2026-12-12, with these tests following straight after. 107 of
the survivors are in modules a unit test can drive directly; without tests that fail for them, a later change could
alter a refusal's wording, drop where a limit came from, or lose a problem in config's checks with nothing to notice.
This change answers those 107, as #763 (a sub-issue of #760) asks. The other 148, in modules only the integration tests reach (`host`, `scratch`,
`perform`, `plan`, `carry_on`, `reentry`, `recording`, `outcome`), follow in a second change, so each pull request
gets a quick review.

## What Changes

- **Unit tests for `runners/limit_settings.py`** (53 survivors, design D1, D2): each refusal's whole problem and
  what's valid, every decimal unit's binary unit, and `shown`, `shown_seconds` and `shown_bytes` at their edges (zero,
  a fraction, a whole binary unit, a boolean).
- **Unit tests for `runners/limit_layers.py`** (24, design D1, D3): what `ResolvedLimits.given`, `with_value`,
  `resolve` carry through (the actor, the environment's value), each exception's message,
  `how_to_change` for every source, and `source_details`' `setBy`.
- **Unit tests for `runs/run_limits.py`** (15, design D1, D3): `read_env` reading both settings and policy,
  `resolved_for` passing a caller's limits on, "the actor" when a run is of no actor, and `policy.limit-exceeded`'s
  wording for a start and for fail-fast.
- **Unit tests for `config/run_limit_checks.py`, `config/kind_checks.py`, `policy.py` and `settings.py`** (15,
  design D1, D4): every problem a `runs` group has is named, not only the first; a boolean given as text is refused
  in config; the theatre keeps its other problems beside its `runs` group's; and the two refusals' whole wording.
- **`# pragma: no mutate` on equivalent mutants** (design D2), each with its reason: no input can tell the mutant from
  the code.
- **What nothing reads is dropped** (design D5): the actor `resolve` gave its bottom layer, the environment's value
  `_capped` gave a ceiling (always None there), and `unknown_fields`, which nothing calls.

## Capabilities

### New Capabilities

(none)

### Modified Capabilities

(none: no behaviour changes; `skip_specs: true`)

## Impact

- `packages/troupe/tests/unit/`: tests added to `test_run_limit_settings.py`, `test_run_limit_layers.py` (which
  holds `run_limits`' tests too), `test_config_run_limits.py`, `test_policy.py` and `test_settings.py`.
- `packages/troupe/src/troupe/core/runners/limit_settings.py` and `policy.py`: pragma comments only.
  `runners/limit_layers.py`: two arguments that were never read, and a function nothing calls.
- No protocol, schema, error-code or spec change.
