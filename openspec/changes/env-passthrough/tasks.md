# Tasks

## 1. Contract

- [ ] 1.1 Add `env` to `protocol/schemas/config/actor.schema.json` and `theatre.schema.json` (design D1: name pattern, `maxItems` 64, `uniqueItems`, description saying names only), regenerate the models and the packaged copies. Verify: config tests for the actors and config-files scenarios (recorded, malformed name refused with `config.invalid` naming the path, a `NAME=value` item refused repeating no part of it).
- [ ] 1.2 Add the required `passthrough` object to `run-started.schema.json` (design D9) and its packaged copy. Verify: schema tests refuse a `Run.Started` without it, with a value-shaped name, and with an unknown field.
- [ ] 1.3 Add the error codes `runner-env.reserved`, `runner-env.duplicate`, `runner-env.credential`, `runner-env.too-short` (a new `error/runner-env.schema.json`) and `policy.runner-env-forbidden` (in `error/policy.schema.json`), each with the code that raises it. Verify: the error catalogue test passes.

## 2. Seams

- [ ] 2.1 Add `runner_env` to `core/settings.py` (design D2): comma-separated names, spaces trimmed, empty is absent, `settings.invalid-value` for an empty item, a malformed name or a duplicate ignoring case. Verify: settings tests for the settings spec scenarios, and a hypothesis property test that any list of well-formed unique names round-trips through join and read.
- [ ] 2.2 Add `runner_env_allowed` and `runner_env_forbidden` to `core/policy.py` (design D7), with a matcher that ignores case and treats a trailing `*` as a prefix. Verify: policy tests for the default, the env source and `policy.invalid-value` for `AWS_*_KEY`, `,`, `*X`; a hypothesis test that a name matches a pattern exactly when the case-folded name equals it or starts with its prefix.
- [ ] 2.3 Add `RUNNER_ENV_MIN_BYTES = 8` and `RUNNER_ENV_MAX_NAMES = 64` to `core/defaults.py`, with why. Verify: the defaults coverage check passes.

## 3. Resolution and refusal

- [ ] 3.1 Add `core/runs/passthrough.py`: `resolve(...)` returning a `Passthrough` (design D3), nearest set layer wins whole, the D6 refusals, the D7 policy check, the split into passed, unset and runner. Verify: unit tests for every run-runtime and policy scenario on resolution and refusal, each refusal naming the path or variable, the name and the fix, and a hypothesis test that no value of the source environment appears in any refusal's text or details.
- [ ] 3.2 Read the actor's and the theatre's `env` into each actor step's plan in `plan.py`, and resolve it in perform where the step's runtime is resolved, so a refusal records nothing and starts no runner. Verify: runs tests that a refused list records no event and starts no runner, for each code.
- [ ] 3.3 Pass the resolved names to the runner: `runner_environment` gains the passed names, the credential still added last. Verify: runs tests for the modified "Perform passes a runner only the variables it is known to need" scenarios with a real runner process (scripted), including the empty-value case.
- [ ] 3.4 Announce unset names once at the run's start (design D5). Verify: a runs test reads the notice naming the variable and the config path.

## 4. Record, carry-on and masking

- [ ] 4.1 Record `passthrough` in `Run.Started` and the runs aggregate, through the fixture helper (design D9). Verify: runs tests for the record scenarios (actor list, unset, runner-given, `env` overridden, `default`), and that no recorded event holds a passed value.
- [ ] 4.2 Approve and resume read the names from `Run.Started`, recheck D6 and D7 and read values from their own environment (design D4). Verify: tests for "A resumed run keeps its names" and "Policy rechecked when a run carries on".
- [ ] 4.3 Make `Masker` take several `(value, marker)` pairs, longest form first across all values; build it in the run host and the recorder from the credential and the passed values (design D8). Verify: the existing masking tests unchanged, new tests for the masking scenarios (log event, split stderr, JSON transcript record stays valid), and a hypothesis test over two overlapping values that neither appears after masking and JSON stays valid.

## 5. Rehearsal

- [ ] 5.1 Show the list in a rehearsal, and refuse as perform does (design D10). Verify: rehearsal tests for both scenarios, and that the rendered rehearsal holds no value.

## 6. Overlap with #753 and #657

- [ ] 6.1 When the coordinator says #753 or #657 has merged, rebase onto main, and if #753's layer-picking helper fits a list value, use it in `passthrough.resolve` (design D3). Verify: the full check passes after the rebase; the design records whether the helper was reused.

## 7. Docs

- [ ] 7.1 Document the agent's environment: what each runner gets, `env` on actors and the theatre, the layers, unset names, masking as `[env:<NAME>]`, the refusals, in `docs/the-company/performances-and-runs.md`, `docs/stagecraft/runtimes.md` and the actor and theatre reference; `TROUPE_SETTING_RUNNER_ENV` and the two policy variables beside the other settings and policy; `plugins/runner-claude-code/README.md`. Verify: the docs checks in `scripts/check.py` pass and the generated reference is current.
- [ ] 7.2 Write in the PR body what #748 should pick up if it hasn't landed. Verify: the PR body says it.

## 8. The whole check

- [ ] 8.1 With the slot from the coordinator, run `uv run scripts/check.py` in full in the background, keeping the log in a scratch file. Verify: every gate passes.

## Workflow follow-up

- Draft PR closing #754. Act on Claude's review, mark it ready, then archive on the branch before the owner queues it.
- After the merge: check #754 is closed and its card says Done, and comment with the PR and the archived change.
