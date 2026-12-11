# Tasks

## 1. Contract

- [x] 1.1 Add `env` to `protocol/schemas/config/actor.schema.json` and `theatre.schema.json` (design D1: name pattern, `maxItems` 64, `uniqueItems`, description saying names only), regenerate the models and the packaged copies. Verify: config tests for the actors and config-files scenarios (recorded, malformed name refused with `config.invalid` naming the path, a `NAME=value` item refused repeating no part of it).
- [x] 1.2 Add the `passthrough` object to `run-started.schema.json`, present exactly when the run is an actor's as `on_context_full` is (design D9), and its packaged copy. Verify: schema tests accept the recorded shape and refuse a value-shaped name, a source that isn't one, an unknown field, a missing `unset` and a name twice (`test_event_schemas.py`); that every actor run records it is task 4.1's test.
- [x] 1.3 Add the error codes `runner-env.reserved`, `runner-env.duplicate`, `runner-env.credential`, `runner-env.too-short` (a new `error/runner-env.schema.json`) and `policy.runner-env-forbidden` (in `error/policy.schema.json`), each with the code that raises it. Verify: the error catalogue test passes.

## 2. Seams

- [x] 2.1 Add `runner_env` to `core/settings.py` (design D2): comma-separated names, spaces trimmed, empty is absent, `settings.invalid-value` for an empty item, a malformed name or a duplicate ignoring case. A refusal shows a malformed item by its place, never its text, since it may be a pasted value. Verify: settings tests for the settings spec scenarios (`test_runner_env_seams.py`), and a hypothesis property test that any list of well-formed unique names round-trips through join and read.
- [x] 2.2 Add `runner_env_allowed` and `runner_env_forbidden` to `core/policy.py` (design D7), with a matcher that ignores case and treats a trailing `*` as a prefix. Verify: policy tests for the default, the env source and `policy.invalid-value` for `AWS_*_KEY`, `,`, `*X`; a hypothesis test that a name matches a pattern exactly when the case-folded name equals it or starts with its prefix.
- [x] 2.3 Add `RUNNER_ENV_MIN_BYTES = 8` and `RUNNER_ENV_MAX_NAMES = 64` to `core/defaults.py`, with why. Verify: `test_the_config_schemas_env_takes_the_names_and_count_troupe_reads` checks the schemas' `maxItems` and name pattern against them (there is no separate defaults coverage check).

## 3. Resolution and refusal

- [x] 3.1 Add `core/runs/passthrough.py`: `resolve(...)` returning a `Passthrough` (design D3), nearest set layer wins whole, the D6 refusals, the D7 policy check, the split into passed, unset and runner. Verify: unit tests for every run-runtime and policy scenario on resolution and refusal, each refusal naming the path or variable, the name and the fix, and a hypothesis test that no value of the source environment appears in any refusal's text or details.
- [x] 3.2 Read the actor's and the theatre's `env` into each actor step's plan in `plan.py`, and resolve it in perform where the step's runtime is resolved, so a refusal records nothing and starts no runner. Verify: runs tests that a refused list records no event and starts no runner, for each code.
- [x] 3.3 Pass the resolved names to the runner: `runner_environment` gains the passed names, the credential still added last. Verify: runs tests for the modified "Perform passes a runner only the variables it is known to need" scenarios with a real runner process (scripted), including the empty-value case.
- [x] 3.4 Announce unset names once at the run's start (design D5). Verify: a runs test reads the notice naming the variable and the config path.

## 4. Record, carry-on and masking

- [x] 4.1 Record `passthrough` in `Run.Started` and the runs aggregate, through the fixture helper (design D9). Verify: runs tests for the record scenarios (actor list, unset, runner-given, `env` overridden, `default`), and that no recorded event holds a passed value.
- [x] 4.2 Resume, carrying on a run paused mid-step, reads the names from `Run.Started`, rechecks D6 and D7 and reads values from its own environment (design D4); a step approve or resume starts as a new run resolves its own list through perform's path. Verify: tests for "A resumed run keeps its names" and "Policy rechecked when a run carries on".
- [x] 4.3 Make `Masker` take the passed values beside the credential, masking every form of every value with the one marker (design D8); build it in the run host and the recorder from the credential and the passed values. Move `_masked_message` and `_merged_keys` from `runners/host.py` into `masking.py` (as `Masker.message` and `merged_keys`) so the host stays under the size gate. Verify: the existing masking tests unchanged, new tests for the masking scenarios (log event, split stderr, JSON transcript record stays valid), and a hypothesis test over two overlapping values that neither appears after masking and JSON stays valid.

- [x] 4.4 Accept `{name, mask}` items in the actor and theatre `env` schemas; pass a name listed with `mask: false` unmasked and exempt from the length check, record it under `unmasked` in `Run.Started` and the rehearsal, keep it when resume carries a run on, and read `allow_unmasked_runner_env` through the policy seam, refusing an unmasked name with `policy.runner-env-unmasked` when it's false (owner decision 2026-12-11, design D8a). Verify: config tests for the object form and its malformed shapes; unit tests for unmasked passing, `mask: true`, unset and unmasked, the duplicate across forms, the policy refusal and a masked list under it, the carried run, the malformed flag and the too-short fix; a perform test that the runner gets `CI=1` unmasked while the token stays masked; a refusal case in the perform refusals; schema tests for `unmasked`.

## 5. Rehearsal

- [x] 5.1 Show the list in a rehearsal, and refuse as perform does (design D10). Verify: rehearsal tests for both scenarios, and that the rendered rehearsal holds no value.

## 6. Overlap with #753 and #657

- [x] 6.1 When the coordinator says #753 or #657 has merged, rebase onto main, and if #753's layer-picking helper fits a list value, use it in `passthrough.resolve` (design D3). Verify: the full check passes after the rebase; the design records whether the helper was reused. **Not reached:** neither #753 nor #657 had merged, and the coordinator chose for #756 to land first (2026-12-11), so there was no rebase and no helper to reuse; #753 reuses this change's resolver when it rebases (design D3).

## 7. Docs

- [x] 7.1 Document the agent's environment: what each runner gets, `env` on actors and the theatre, the layers, unset names, masking as `[credential]` (and why), the refusals, in `docs/the-company/performances-and-runs.md`, `docs/stagecraft/runtimes.md` and the actor and theatre reference; `TROUPE_SETTING_RUNNER_ENV` and the two policy variables beside the other settings and policy; `plugins/runner-claude-code/README.md`. Verify: the docs checks in `scripts/check.py` pass and the generated reference is current.
- [x] 7.2 Write in the PR body what #748 should pick up if it hasn't landed. Verify: the PR body says it.

## 8. The whole check

- [x] 8.1 With the slot from the coordinator, run `uv run scripts/check.py` in full in the background, keeping the log in a scratch file. Verify: every gate passes.

## Workflow follow-up

- Draft PR closing #754. Act on Claude's review, mark it ready, then archive on the branch before the owner queues it.
- After the merge: check #754 is closed and its card says Done, and comment with the PR and the archived change.
