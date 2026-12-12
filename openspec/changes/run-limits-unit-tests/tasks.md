# Tasks

## 1. `runners/limit_settings.py` (design D1, D2)

- [ ] 1.1 In `test_run_limit_settings.py`: each refusal's whole problem and `valid` (a non-text size and duration, a
  boolean that isn't true or false, a size that isn't one, zero bytes, never as a duration, a grace below the floor),
  every decimal unit's binary unit (kB, KB, MB, GB, TB), and `shown`, `shown_seconds` and `shown_bytes` at zero, a
  fraction, a whole binary unit and a boolean. Verify: the file passes.
- [ ] 1.2 Pragmas with their reasons on the four equivalent lines design D2 names. Verify: the file passes.

## 2. `runners/limit_layers.py` (design D1, D3)

- [ ] 2.1 In `test_run_limit_layers.py`: `__post_init__`'s message, the actor `given`, `with_value` and `resolve` carry,
  the environment value `with_value` and `_capped` keep, `LayerMalformed`'s and `PolicyExceeded`'s messages,
  `how_to_change` for every source and for a limit other than the run timeout, and `source_details`' `setBy`. Verify:
  the file passes.

## 3. `runs/run_limits.py` (design D1, D3)

- [ ] 3.1 In `test_run_limits.py`: `read_env` reads settings and policy, `resolved_for` passes a caller's limits on,
  "the actor" names a run of no actor in each refusal, the named actor otherwise, and `policy.limit-exceeded`'s problem,
  fix and ceiling for a start and for fail-fast. Verify: the file passes.

## 4. Config's checks, policy and settings (design D1, D2, D4)

- [ ] 4.1 In `test_config_run_limits.py`: two unknown fields and the unknown field's fix, a valid field before a
  malformed one, and a boolean given as text. In `test_config_kinds.py`: the theatre's other problems kept beside its
  `runs` group's. Verify: both files pass.
- [ ] 4.2 In `test_policy.py` and `test_settings.py`: `policy.invalid-value`'s whole problem and fix for fail-fast, and
  `settings.invalid-value`'s fix. A pragma with its reason on `read_run_ceilings`' `continue`. Verify: both files pass.

## 5. Checking it

- [ ] 5.1 With the orchestrator's slot, a local mutation run of each of the seven modules in turn, limited to the
  functions #760 lists for it: none of its survivors survives but those with a pragma. Verify: the run's survivors,
  filtered to #755's changed lines, are empty.
- [ ] 5.2 `uv run scripts/check.py` passes, with the slot.
