# Tasks

## 1. `runners/limit_settings.py` (design D1, D2)

- [x] 1.1 In `test_run_limit_settings.py`: each refusal's whole problem and `valid` (a non-text size and duration, a
  boolean that isn't true or false, a size that isn't one, zero bytes, never as a duration, a grace below the floor),
  every decimal unit's binary unit (kB, KB, MB, GB, TB), and `shown`, `shown_seconds` and `shown_bytes` at zero, a
  fraction, a whole binary unit and a boolean. Verify: the file passes.
- [x] 1.2 Pragmas with their reasons on the four equivalent lines design D2 names. Verify: the file passes.

## 2. `runners/limit_layers.py` (design D1, D3)

- [x] 2.1 In `test_run_limit_layers.py`: `__post_init__`'s message, the actor `given`, `with_value` and `resolve` carry,
  the environment value `with_value` keeps, `LayerMalformed`'s and `PolicyExceeded`'s messages,
  `how_to_change` for every source and for a limit other than the run timeout, and `source_details`' `setBy`. Verify:
  the file passes.
- [x] 2.2 Drop the actor `resolve` gives its bottom layer and the environment value `_capped` gives a ceiling, and
  `unknown_fields`, which nothing calls (design D5). Verify: the run-limit unit tests pass.

## 3. `runs/run_limits.py` (design D1, D3)

- [x] 3.1 In `test_run_limit_layers.py`, beside its `run_limits` tests: `read_env` reads settings and policy,
  `resolved_for` passes a caller's limits on, "the actor" names a run of no actor in each refusal, the named actor
  otherwise, and `policy.limit-exceeded`'s problem, fix and ceiling for a start and for fail-fast. Verify: the file
  passes.

## 4. Config's checks, policy and settings (design D1, D2, D4)

- [x] 4.1 In `test_config_run_limits.py`: two unknown fields and the unknown field's fix, a valid field before a
  malformed one, a boolean given as text, and the theatre's other problems kept beside its `runs` group's
  (`test_config_kinds.py` is near the size gate). Verify: the file passes.
- [x] 4.2 In `test_policy.py` and `test_settings.py`: `policy.invalid-value`'s whole problem and fix for fail-fast, and
  `settings.invalid-value`'s fix. A pragma with its reason on `read_run_ceilings`' `continue`. Verify: both files pass.

## 5. Checking it

- [x] 5.1 With the orchestrator's slot, a local mutation run of each of the seven modules in turn, limited to the
  functions #760 lists for it: none of its survivors survives but those with a pragma. Verify: the run's survivors,
  filtered to #755's changed lines, are empty. Result (killed/survived): limit_settings 190/0, limit_layers 360/0,
  run_limits 139/0, run_limit_checks 59/0, policy's `read_run_ceilings` 59/0, settings' `read_run_limits` 33/0,
  kind_checks' `theatre_problems` 50/13, all 13 on lines older than #755 (its line 302 is killed).
- [x] 5.2 `uv run scripts/check.py` passes, with the slot (the commit's guard runs it).
