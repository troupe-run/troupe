# Proposal

## Why

`troupe perform` gives a runner only the variables in troupe's runner table (`core/interim.py`), so an agent whose
allowed tools run `uv run pytest`, `gh` or `aws` never sees `VIRTUAL_ENV`, `GITHUB_TOKEN`, `AWS_*` or `DATABASE_URL`,
and nothing in config can add them (#754). Decision #752 (owner, 2026-12-10) fixed how user-settable values layer, so
this can now be built on the same rule.

## What Changes

- An actor MAY list variable **names** to pass through to its runner, and so to its tools:
  `troupe config set 'actors.coder.env=["VIRTUAL_ENV","GITHUB_TOKEN"]'`. The theatre MAY list a default for every
  actor: `theatre.env`. Names only, never values.
- The list resolves by #752's layers: actor > theatre > environment (`TROUPE_SETTING_RUNNER_ENV`, read through the
  settings seam) > built-in (none). The nearest layer that sets a list wins whole. No per-run flag and no step-level
  list in this change (design D2 says why, and how either can be added later).
- Policy bounds which names may be listed, through the policy seam, from the environment:
  `TROUPE_POLICY_RUNNER_ENV_ALLOWED` and `TROUPE_POLICY_RUNNER_ENV_FORBIDDEN` (names, or prefixes ending in `*`).
  A listed name policy refuses fails the performance with `policy.runner-env-forbidden`, naming the layer, the name
  and the rule. It's never dropped silently. Unset policy allows any well-formed name.
- Refused whatever policy says, each an error naming the input and the fix: a malformed name, a name listed twice
  (ignoring case), a `TROUPE_*` name, the variable that holds the run's runtime credential, and a value to be masked
  that's too short to mask.
- A listed name that isn't set (or is empty) in perform's environment is **recorded as unset** and announced at the
  run's start, not an error (design D5 says why).
- troupe masks every passed value in everything it keeps from the run, as it masks the credential (`[credential]`; design D8 says why one marker).
- A name listed as `{name: CI, mask: false}` passes its value unmasked, so a short or non-secret value can reach the
  runner; the run records the name as unmasked. Policy can forbid it (`TROUPE_POLICY_ALLOW_UNMASKED_RUNNER_ENV`,
  default allowed), refusing such a list with `policy.runner-env-unmasked` (owner decision, 2026-12-11; design D8a).
- **BREAKING** (protocol, pre-1.0): `Run.Started` gains `passthrough`, on every actor run: the names, their source, what set
  them, any environment list a nearer layer overrode, and which names were unset or already given by the runner. Never
  a value.
- A rehearsal shows the same, names only, and refuses what perform would refuse.
- Docs: the agent's environment on the runs and runtimes pages, the actor and theatre reference, the settings and
  policy variables, and the Claude Code runner's README.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `run-runtime`: perform also passes the variables an actor's resolved `env` list names; the run's start records the
  list and its source; masking covers passed values; a rehearsal shows the list.
- `actors`: an actor MAY have `env`, a list of variable names, refused when malformed.
- `config-files`: the theatre's settings file MAY hold `env`, the default list for every actor.
- `settings`: the setting `runner_env`, from `TROUPE_SETTING_RUNNER_ENV`.
- `policy`: the settings `runner_env_allowed` and `runner_env_forbidden`, and the refusal of a listed name they
  forbid.

## Impact

- Protocol: `protocol/schemas/config/actor.schema.json` and `theatre.schema.json` (`env`), the run-started event
  schema (`passthrough`), generated models, the error catalogue (`policy.runner-env-forbidden` and the
  `runner-env.*` refusals). `protocol/CHANGELOG.md` through the commit's `BREAKING CHANGE:` footer.
- Core: `core/settings.py`, `core/policy.py`, `core/defaults.py`, a new `core/runs/passthrough.py` (resolution),
  `core/runs/perform.py` and `plan.py`, `core/runs/recording.py`, `core/runners/host.py` and `core/masking.py`
  (several values), the rehearsal.
- Overlap: #753 (PR #755) adds `limits` to `Run.Started` and a layering helper; #657 touches run start. This builds
  from main and rebases when either merges, reusing #753's helper where it fits (design D3).
- Docs: `docs/the-company/performances-and-runs.md`, `docs/stagecraft/runtimes.md`, the actor and theatre reference,
  `plugins/runner-claude-code/README.md`. #748 (open) documents today's stripped environment; the PR says what it
  should pick up.
