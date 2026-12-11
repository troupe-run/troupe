# Design

## Context

See proposal.md, "Why". Today:

- `interim.runner_environment(runner, env)` selects the runner table's names from perform's environment through the
  platform seam's `EnvironmentPolicy`, which matches names as the platform does (case-insensitively on Windows).
  `perform._carry_out` adds `TROUPE_RUNTIME_CREDENTIAL` after it, so a same-named variable in perform's environment
  never passes.
- `core/masking.Masker` masks one value, the run's credential, as `[credential]`, in every run event, transcript
  record, byte of standard error and error. The run host (`runners/host.py`) and the recorder (`runs/recording.py`)
  each build one from the credential.
- The settings and policy seams (`core/settings.py`, `core/policy.py`) read only from the environment, with a source,
  and refuse a malformed value (`settings.invalid-value`, `policy.invalid-value`).
- Decision #752 sets the layers for user-settable values: per-run flag > step > actor > theatre > environment >
  built-in, policy capping every layer, each value recorded with its source, and an environment value a nearer layer
  overrode recorded too.
- #753 (PR #755, not merged) builds the first such resolution for run limits, with ceilings from the policy seam
  (its design D7). This change follows the same shape and doesn't take its code (D3).
- #286 (open, no decision yet) is about policy bounding which variables a *runtime's credential* may name. It says
  nothing about pass-through lists, so it adds no rule here. D6's built-in refusal of the credential's variable keeps
  the two from interacting.

## Goals / Non-Goals

**Goals:**

- One resolution of an actor's pass-through list, used by every new actor run (perform, and the steps approve and
  resume start) and by rehearse alike, and one re-check for a run that resume carries on.
- Names only in config, events and the record. No value ever leaves perform's environment except into the runner's.
- Every refusal names the input (config path or variable), the name and the fix. Nothing is skipped silently.

**Non-Goals:**

- Setting a variable to a value troupe chooses. Only names pass, with the person's own values.
- Tool steps (`tool:` steps run by troupe itself). Their environment is their adapter's policy, unchanged.
- Removing a name the runner table already gives a runner.
- House config (#63) and policy files (#71). Both arrive later through the same seams.

## Decisions

### D1. Config shape: `env` on the actor and the theatre

`actors.<name>.env` and `theatre.env`: a list of variable names, at most 64, unique. Absent means the layer doesn't
set one. `[]` is an explicit, empty list: it sets the layer, so an actor can opt out of the theatre's list.

A name matches `^[A-Za-z_][A-Za-z0-9_]{0,127}$`: the portable POSIX form, which every platform troupe supports
accepts. The schema enforces the form, so `troupe config set` refuses a malformed name with `config.invalid`, naming
the path, as for every value the schema refuses.

Top-level `env` rather than inside #753's `runs:` block: `runs` isn't on main, and the field is about the runner's
environment, not a limit. If the owner wants it under `runs` once #753 merges, it's a rename before this merges.

An item may also be `{name, mask}` (both required, nothing else), so a value that isn't secret can pass unmasked:
`env: [{name: CI, mask: false}, GITHUB_TOKEN]` (D8a). `mask: true` is the same as the name alone. The list stays a
list, so the order and the "nearest list wins whole" rule are unchanged, and the name alone stays the short form for
the common case. The schema keeps `uniqueItems`; a name listed in both forms (`CI` and `{name: CI, ...}`) is
`runner-env.duplicate` (D6), which the schema can't see. Config writes the object's keys sorted (`mask`, then
`name`), as it writes every nested group.

`TROUPE_SETTING_RUNNER_ENV` stays names only, so the environment layer always masks. Passing a value unmasked is a
choice made in committed config, where a reviewer sees it, not by a per-machine variable.

### D2. Layers: actor > theatre > environment > built-in. No flag, no step

The nearest layer that sets a list wins **whole**, as every other #752 value does. The lists don't merge. Merging would
make an actor unable to narrow the theatre's list, and least privilege matters more for secrets than convenience. An
actor that wants the theatre's names plus its own lists both.

- **Environment:** the setting `runner_env`, from `TROUPE_SETTING_RUNNER_ENV`, through the settings seam: names
  separated by commas, spaces around each ignored. Unset or empty is absent. A malformed one (an empty item, a
  malformed name, a duplicate) is `settings.invalid-value`, naming the variable, and is read for every perform,
  approve and resume that starts an actor run, so a typo never hides behind a nearer layer (#753 D5).
- **Built-in:** the empty list, source `default`.
- **No per-run flag.** `perform --env NAME` would hand a secret to an agent for one run with no review, which is
  what a committed list exists to stop. Nobody has asked for it, and it can be added later as the top layer without
  changing anything here.
- **No step-level list.** A flow's actor step runs an actor. Different variables for the same actor in two steps is
  two actors. A step list can be added later between flag and actor, also without breaking anything.

### D3. One resolver, standalone until #753 merges

`core/runs/passthrough.py` holds `resolve(actor, theatre, setting, policy, runner, credential_variable, environ)`.
It returns a `Passthrough`: the names, the source, `set_by` (the config path or the variable), `env` (the
environment's names when it set a list and a nearer layer won, else None), and the split of the names into `passed`
(with their values), `unset` and `runner` (already given by the runner table).

It is a list-valued twin of #753's `run_limits.resolve`. Once #753 merges (the coordinator says when), this branch
rebases, and if #753's layer-picking helper takes a generic "first layer that's set" over values with config paths,
`passthrough.resolve` uses it rather than its own loop. No code is taken from the unmerged branch.

Outcome: this change landed first (coordinator, 2026-12-11), before #753 or #657 merged, so `passthrough.resolve`
keeps its own loop. #753 reuses this resolver's layering when it rebases onto it.

### D4. Where it resolves, and when it refuses

`plan.py` reads the actor's and the theatre's `env` into each actor step's plan, as it reads question layers.
Perform resolves each actor step's list when it resolves the step's runtime, before anything is recorded, so any
refusal refuses the whole performance and rehearse refuses it too. A step that approve or resume starts as a new run
resolves its list the same way. Resume, carrying on a run paused mid-step as the same run, reads the names from its
`Run.Started` (so a config change mid-run doesn't change what the run gets), checks them against the current policy
and the D6 refusals again, and reads the values from its own environment. It does that when it
readies the re-entered step, with the flow's other checks, before the resume is recorded, and in place of resolving
today's list for that step: a name only today's list holds can't refuse a run that never passed it, and a refusal
leaves the run waiting where it paused (review of #756).

### D5. A listed name that's unset: recorded, not refused

A name that isn't set in perform's environment, or is set to the empty string, is passed as absent: the runner's
environment doesn't have it. The run's start records it under `unset`, perform announces it once at the run's start
("GITHUB_TOKEN, listed by actors.coder.env, isn't set, so the run doesn't get it"), and a rehearsal shows it.

Why not an error: the list is committed config shared by everyone who performs, while which variables are set depends
on the machine. `VIRTUAL_ENV` is set only in an activated environment, `GITHUB_TOKEN` on CI and not on a laptop.
Refusing would make every listed name mandatory on every machine, and the only fix would be to unlist it, which breaks
the machines that have it. "Unset" is the absent state the malformed-input rule lets fall through; a malformed name or
a forbidden one is still an error. It's never silent: the start records it and the notice says it.

Empty counts as unset, as it does for every variable troupe reads (settings, policy).

### D6. Refused whatever policy says

Each is refused before anything is recorded, with the config path or variable that listed it and the fix:

| Case | Code | Fix |
|---|---|---|
| A `TROUPE_*` name (ignoring case) | `runner-env.reserved` | troupe's own variables never pass. Remove it. |
| The same name twice, ignoring case | `runner-env.duplicate` | Remove one. Windows would treat them as one variable. |
| The variable the run's runtime credential is read from | `runner-env.credential` | The runner gets the credential only as `TROUPE_RUNTIME_CREDENTIAL` (run-runtime spec). Remove it. |
| A set value shorter than `RUNNER_ENV_MIN_BYTES` (8, the credential's minimum), listed to be masked | `runner-env.too-short` | It can't be masked usefully (D8). Unlist it, give it a longer value, or list it with `mask: false` if it isn't secret (D8a). Names the variable, the layer, the length and the minimum, never the value. |

The schema can't express "ignoring case" or "the runtime's variable", so these run in the resolver, which reports the
config path. The reserved prefix is also checked there, so the environment layer gets the same refusal.

The too-short rule stands, and a name listed with `mask: false` is exempt from it: owner decision, 2026-12-11 (option
C of the question on short values, through the coordinator). Values are masked by default; a short value that must
pass is listed unmasked, explicitly, in config (D8a).

### D7. Policy bounds the names, through the policy seam

Following #753 D7's shape: read through the policy seam, from the environment, now; an explicit value policy forbids
is refused, never dropped.

- `runner_env_allowed` (`TROUPE_POLICY_RUNNER_ENV_ALLOWED`): names or prefixes ending in `*`, separated by commas.
  Unset or empty: any name is allowed (source `default`).
- `runner_env_forbidden` (`TROUPE_POLICY_RUNNER_ENV_FORBIDDEN`): the same form. Unset: nothing is forbidden. `*`
  forbids every name.
- A name is allowed when it matches `allowed` and doesn't match `forbidden`. Matching ignores case on every platform,
  so a rule written on macOS holds on Windows.
- A malformed pattern (an empty item, a `*` anywhere but the end, a character a name can't hold) is
  `policy.invalid-value`, naming the variable and the item.
- A listed name policy doesn't allow is `policy.runner-env-forbidden`, naming the layer's path or variable, the name,
  and the rule: the forbidden variable and the pattern it matched, or the allowed variable and that it matched none.
  It applies to every layer, environment included, and is checked again for every new actor run and for a run
  resume carries on (D4).
- Policy reads only names a layer listed. The runner table's own names are troupe's, not config's, and aren't policed.
- `allow_unmasked_runner_env` (`TROUPE_POLICY_ALLOW_UNMASKED_RUNNER_ENV`, `true` or `false`, default `true`) says
  whether a list may name a variable with `mask: false` (D8a). When it's `false`, such a list is refused with
  `policy.runner-env-unmasked`, naming the layer's path, the name and the variable: refused, never quietly masked
  instead. A malformed value is `policy.invalid-value`. It's read with the other two, by every command that starts an
  actor run, and checked again for a run resume carries on.

The default allows any well-formed name. This keeps the owner's stance on #278: a theatre's config can name a variable,
and troupe makes that visible (the start's record, the notice for unset names, a rehearsal) until policy files (#71)
let a house restrict it. `TROUPE_POLICY_RUNNER_ENV_FORBIDDEN=*` restores today's behaviour on a machine that wants it.

### D8. Masking several values, with one marker

`Masker` takes the credential and the passed values, and masks every form of every one of them as it masks the
credential today, each reading `[credential]`. The host and the recorder each build one from the run's credential and
its passed values. The values reach the run host the way the credential does: a `repr=False` field of the request and
the runner's environment, never `run/start`.

Why one marker, not `[env:<NAME>]` per value as first proposed: the masker finds every character some form of a value
covers, in every writing of the text (raw, and JSON with and without escapes), and replaces each covered run with its
marker, treating its own marker as troupe's text. That is what keeps a value out when it's split by an escape, or when
two values meet or overlap in the text. A marker per value breaks it: masking one value at a time leaves the rest of a
second value that overlapped the first readable, and labelling the covered runs of one pass means reworking how the
masker recognises its own markers, in the code that keeps a run's secrets out of what troupe stores. A label is a
convenience and soundness isn't, so every masked value reads `[credential]`, and the docs say so. A per-name label can
come later as its own change if wanted.

Names the runner table already gives (`runner`) aren't masked: they're passed as today, and masking `PATH` would
mangle every transcript. A listed name that's also in the table is recorded under `runner`.

### D8a. A name listed with `mask: false` passes unmasked

Owner decision, 2026-12-11 (option C): passed values are masked by default, and a value under the minimum is refused
(D6). A name listed as `{name: CI, mask: false}` passes its value unmasked, so a short or non-secret value such as
`CI=1` can reach the runner. The value isn't masked or checked for length, so it appears in what troupe keeps
wherever the runner or a tool writes it; that is what `mask: false` asks for, and why it's for values that aren't
secret. troupe itself still never puts it in config or the start record: the start records the **name** under
`unmasked`. Policy can forbid it
(`allow_unmasked_runner_env`, D7), and then such a list is refused, not masked instead, since quietly changing what
the list asked for is the silent fall-through the refusal rule forbids. A run that resume carries on keeps its
recorded unmasked names, and policy is checked again.

### D9. What the run records

`Run.Started` gains `passthrough`, present exactly when the run is an actor's, as `on_context_full` is (a tool step's run records neither):

```json
"passthrough": {
  "names": ["VIRTUAL_ENV", "GITHUB_TOKEN"],
  "source": "actor",
  "set_by": "actors.coder.env",
  "env": ["AWS_PROFILE"],
  "unset": ["GITHUB_TOKEN"],
  "runner": [],
  "unmasked": []
}
```

`names` is the resolved list in the layer's order, `source` one of `actor`, `theatre`, `env`, `default`, `set_by` the
config path or `TROUPE_SETTING_RUNNER_ENV` (absent for `default`), `env` only when the environment set a list and a
nearer layer won, `unmasked` the names listed with `mask: false` (D8a). Names only, never a value. Pre-1.0, every actor run records it: there's no form of an actor's start without it.

### D10. A rehearsal shows the list

A rehearsed actor step shows the names, their source and what set them, and for each whether it's set, unset or
already given by the runner. Never a value. It runs D6 and D7, so it refuses what perform would.

The perform result's rehearsal carries it as `passthrough`, with the camelCase keys the client protocol uses
(`setBy`), not Run.Started's snake_case. Both schemas hold `setBy`/`set_by` exactly when the source isn't
`default`. `troupe perform --rehearse` prints it as one `env:` line: the names and what set them, then the ones not
set here.

## Risks / Trade-offs

- [A theatre's merged config names a secret and sends it to an agent] → Visible in the start record, rehearsal and
  docs. Policy can forbid it per machine now, and per house once #71 lands. Same accepted risk as #278's credential
  variable, which #286 is to close.
- [Masking a path-like value such as `VIRTUAL_ENV` masks it in tool output too, as `[credential]`] → Accepted:
  "values stay masked" is the rule, and `[credential]/bin/python` still reads. Docs say what the marker stands for.
- [The values are re-read on resume, so they can differ between parts] → The names can't change mid-run (D4), the
  values are the person's own and aren't recorded. Docs say so.
- [#753 also adds a required field to `Run.Started`] → Both fixtures go through one helper. Rebase when #753 merges;
  the conflict is mechanical.
- [A step's or flag's layer later] → D2 leaves room: both sit above actor, and adding either changes no field here.

## Migration Plan

Pre-1.0: no old records to read. The commit's `BREAKING CHANGE:` footer puts the run-started schema change in
`protocol/CHANGELOG.md`. Rolling back is reverting the change.
