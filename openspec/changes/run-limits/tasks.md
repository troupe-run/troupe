# Tasks

The run timeout goes end to end first (groups 1-5), then the other limits join the same path (group 6). D7's
policy ceilings (group 7) wait for the owner's answer to the question sent on 2026-12-11.

## 1. Forms and the field table

- [x] 1.1 `core/runners/limit_settings.py`: the field table (design D1: `runs` field, `RunLimits` field, form,
  variable), the duration, size and boolean parsers, `Malformed` (problem and valid form, never the value), and the
  cancel-grace floor `RUNNER_CANCEL_GRACE_FLOOR_SECONDS` in `core/defaults.py` (D6). The duration parse reuses the
  value types' (as `questions.limits.seconds` does, without `never`).
  - Tests: each form's accepted and refused values, decimal units refused with the binary unit named, the floor.
  - A hypothesis property test: every size `n` + unit parses to `n * unit` bytes and every duration the value types
    accept parses to its seconds; anything else is `Malformed`, never a value.

## 2. Resolution and sources (run timeout first)

- [x] 2.1 `core/runners/limit_layers.py`: `ResolvedLimit` / `ResolvedLimits` and `resolve(flag, step, actor,
  theatre, env)` (D3), building `RunLimits`; `RunLimits.to_data` gives way to the resolved form
  `{value, source, set_by?, env?}` for all nine limits (D8).
  - Tests: every row of the layer order for the run timeout (flag, step, actor, theatre, env, default), the `env`
    field recorded only when the environment set it and a nearer layer won, and a hypothesis property test that the
    source is always the nearest layer that sets the limit.
- [x] 2.2 The settings seam reads `TROUPE_SETTING_RUN_TIMEOUT` (D5): unset or empty is absent, malformed is
  `settings.invalid-value` naming the variable, the value and the form.
  - Tests: the settings spec's "The environment sets run limits" scenarios.

## 3. Config: the `runs` group

- [x] 3.1 Schemas: `runs` on `config/theatre.schema.json`, `config/actor.schema.json` and the flow's actor step in
  `config/flow.schema.json`, closed, with descriptions the generated config reference is built from. Regenerate the
  models (`scripts/generate_models.py`) and the docs reference (`scripts/docs_reference.py`).
  - Verify: the protocol strictness tests and the generated-file checks pass.
- [x] 3.2 Config's checks (`core/config/run_limit_checks.py`, called by `kinds`, `kind_checks` and `tool_steps`;
  `runs` in the files' field orders): each `runs` field's form through `limit_settings`, the floor,
  an unknown field, and `runs` on a tool step refused, naming the path and what's valid, never the value.
  - Tests: the config and run-limits spec scenarios for refusals at set time, and the hand-edit sweep refusing the
    same.

## 4. Perform: planning, the flag and recording

- [x] 4.1 `plan.py` carries each actor step's `runs` layers (step, actor, theatre) as `Asking` carries question
  layers; perform resolves each step with the session's environment and the flag before anything is recorded (D3),
  so perform and `--rehearse` refuse the same.
  - Tests: a hand-edited malformed `runs.timeout` refuses perform and rehearse with the config path; nothing is
    recorded.
- [x] 4.2 `perform --timeout` (D4): the CLI option, `PerformRequest.timeout`, `perform-request.schema.json`,
  `performance.timeout-refused` checked in the core before anything is recorded.
  - Tests: the cli spec's "Perform's timeout is a parameter of the command" scenarios, through the CLI.
- [x] 4.3 `Run.Started` records `limits` (required, run-started schema); `Run.Ended.limits` takes the same shape
  (run-ended schema); `Performance.Started` records `timeout` when given (performance-started schema).
  The commit's `BREAKING CHANGE:` footer puts each breaking change in `protocol/CHANGELOG.md`.
  - Tests: the recorded events validate against their schemas (the protocol guard checks every recorded payload
    in the tests); the run-limits recording scenarios.
- [x] 4.4 The resolved limits reach `run_actor` in place of `Backends.limits` (which stays the tests' override,
  D8); `parts.remaining` and `carry_on.remaining` use the limits a run's start recorded and the flag
  `Performance.Started` recorded.
  - Tests: an end-to-end perform with the scripted runner whose actor sets `runs.timeout` short times out with source
    `actor`; a paused run resumed after config changed keeps its recorded timeout less the time it ran; a flow
    carried on by approve keeps `--timeout`.

## 5. Messages that say how to change a limit

- [x] 5.1 One function builds a limit's fix from its `ResolvedLimit` (D9). `run.timeout` (`outcome.py`) uses it,
  with `source` and `path` or `variable` in its details.
  - Tests: the fix for each source names the right path, variable or `--timeout`, and never `RUN_TIMEOUT_SECONDS`.
- [x] 5.2 Docs: the limits table (D10) lists the run timeout, its default, `runs.timeout`, the variable and
  `--timeout`; `runs` in the config pages (`docs/the-company/roles-and-actors.md`, `flows.md`). If #748 hasn't
  landed, add the "how to change it" column.
  - Verify: the docs build and link checks in `scripts/check.py` pass.

## 6. The other limits

- [x] 6.1 The transcript cap (`transcriptMax`): resolution, `TROUPE_SETTING_RUN_TRANSCRIPT_MAX`, and
  `run.transcript-too-large`'s fix through 5.1's function.
  - Tests: a run passing a theatre-set transcript limit fails with the theatre's path and the actor's in its fix.
- [x] 6.2 The start timeout (`startTimeout`): resolution, variable, and `runner.start-timeout`'s fix in `host.py`.
  - Tests: an actor-set start timeout is the one its run records (perform), and a runner that doesn't answer within
    an actor-set start timeout is `could-not-start` with the actor's path in its fix (the run host, with a fake
    runner: the scripted runner answers its start inside a second, the shortest duration config takes).
- [x] 6.3 The silence announcement (`silenceAnnounce`), the standard-error cap (`stderrMax`) and auth fail-fast
  (`failFastOnAuthRetry`): resolution and variables.
  - Tests: each, set in config or the environment, takes effect in a perform (a quiet run announced after an
    actor-set second, standard error kept to an environment-set size, a retry with reason `authentication` not
    cancelling when the actor turns fail-fast off).
- [x] 6.4 The cancel grace (`cancelGrace`), with the floor (D6): resolution and variable.
  - Tests: an actor-set grace is the one its run holds (perform), and the run host kills a runner that ignores
    cancel once the grace it's given is over (test_run_host.py's existing tests: config's floor of 10s makes a
    real-time test of a config-set grace slower than the suite allows, and the host has no fake clock); 5s is
    refused at the actor, the theatre, a step and the environment.
- [x] 6.5 Docs: every limit in the limits table, and `contributing/runners.md` says the cancel grace's floor and
  why.
  - Verify: the docs checks pass.

## 7. Policy ceilings (owner's answer on D7, 2026-12-11)

- [x] 7.1 The ceilings as the owner decided (D7): `TROUPE_POLICY_MAX_*` and
  `TROUPE_POLICY_REQUIRE_FAIL_FAST_ON_AUTH_RETRY` through the policy seam, a set value beyond them refused with
  `policy.limit-exceeded`, a default taking the ceiling with source `policy`.
  - Tests: the run-limits spec's "Policy caps every run limit" scenarios, a value set beyond a ceiling at each
    layer, a caller's own limit capped, and malformed ceilings as `policy.invalid-value`.
- [x] 7.2 Docs: the policy variables in the limits docs and the policy tables.

## 8. Integration

- [ ] 8.1 `uv run scripts/check.py` passes in full (with the coordinator's slot), and every spec scenario in this
  change has a test named for what it checks.

## Workflow follow-up

- Draft PR closing #753; note in its body what #748 should pick up if it hasn't landed.
- Rebase onto main once the coordinator says #657 has merged.
- `/openspec-archive-change` on the branch before ready-to-queue.
