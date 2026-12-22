# Design: shared-names

## Context

Config's rules are checked by `troupe.core.config.kinds.problems`, which every config change runs on the whole
config it would leave (`deciding.check`), and which a merge runs on the merged config (`merge`, "Conflicts from
validation"). Each rule is a `Problem`: a path, a rule, a fix, and `related` paths it spans, so a merge whose two
sides each touched one of them is a conflict. Today:

- `kind_checks.flow_problems` refuses a flow named like an actor, on the flow's path with `related` the actor's.
- `role_checks.role_problems` refuses a role named `troupe`, using `roles.TROUPE`, in two forms: typed
  (`roles.troupe`), and from inside a value (named by `roles`, as `_in_value` tells).
- Nothing stops an actor and a role sharing a name, or an actor or flow named `troupe`.
- `troupe config mv` runs `refuse_move`, then the same whole-config check, so a rule `problems` applies covers
  renames already (the rename spec's "Renaming a role to troupe" works that way).
- `perform` checks only the actor it runs (`kinds.check_actor`, actor problems alone). `plan.plan_steps` takes the
  flow when config has one with the name, and the actor otherwise.

## Goals / Non-Goals

**Goals:** one place for the reserved names that S2 can use for step ids; one check for names shared between kinds;
existing config that breaks either refused with a fix, on a change and on a perform.

**Non-Goals:** step ids (S2, #896), `performer` (S2), people (a handle isn't a performer, #839), runtimes and sources
(not named by a step or by `perform`).

## Decisions

### D1. The reserved names are one constant, `troupe.core.config.names.RESERVED`

A new module, `troupe/core/config/names.py`, holds `RESERVED: Mapping[str, str]`, each reserved name and what it's
reserved for:

| name | reserved for |
| --- | --- |
| `troupe` | troupe's own automatic approver |
| `discard` | a built-in end of a flow: the work is discarded |
| `stop` | a built-in end of a flow: the work is held |

It also holds `reserved_problem(kind, base, typed)`, the one `Problem` for a reserved name, in both forms the role
check has today (typed, and from inside a value). The role, actor and flow checks call it before their name-shape
check, so a reserved name gets one problem, not two. S2 calls it, or reads `RESERVED`, for step ids (orchestrator,
2026-12-22, Q2 (a)). `roles.TROUPE` stays the name the gates use for the approver; `RESERVED` holds it by that
constant, so the two can't disagree.

Alternatives: a frozenset of names, with each check writing its own reason. Rejected: the reason would be written
once per kind, and S2 would write it again.

The fix for a typed reserved name says to use another name, and, for one config already holds, gives
`troupe config mv <path> <kind>.<name>`. The check can't tell a new set from config recorded before the rule, so the
fix covers both.

### D2. Shared names are checked once, across kinds, in `names.shared_problems(config)`

`kinds.problems` calls `names.shared_problems(config)` once, after the per-kind checks. It collects the names each
of actors, roles and flows holds: the actors' and flows' keys that are names (a key that isn't one, or is reserved,
is its own kind's problem), and `roles.names(config)`, the declared roles, which always includes the built-in
`director` (Q1 (a)). For each name more than one kind holds, it reports a problem on each holder after the first, in
the order actors, roles, flows, with `related` the earlier holders' paths.

| config holds | problem on | related |
| --- | --- | --- |
| actor `qa`, role `qa` | `roles.qa` | `actors.qa` |
| actor `review`, flow `review` | `flows.review` | `actors.review` |
| role `editor`, flow `editor` | `flows.editor` | `roles.editor` |
| actor `director`, no roles | `actors.director` | `roles.director` |
| all three named `qa` | `roles.qa`, `flows.qa` | `actors.qa`; `actors.qa`, `roles.qa` |

`director` is the one exception to the order: the built-in role can't be renamed (`config.move-built-in`), so its
problem always sits on the actor or flow, and its fix renames that one. `related` holds `roles.director` even when
config doesn't declare it, so a branch that sets `roles.director.description` and one that sets the actor
`director` are a conflict when merged, by the merge's existing rule: two changes since the split touched a path
the problem spans.

The rule names both, and the fix renames the problem's own holder: `Rename one of them: troupe config mv roles.qa
roles.<name>`, or, for `director`, `Rename the actor: troupe config mv actors.director actors.<name>`.

The flow check's own actor-clash problem goes: `shared_problems` reports it, on the same path with the same
`related`. Its wording changes from "flows and actors share one namespace" to "actors, roles and flows share one
set of names".

Alternatives: each kind's check looks up the other two kinds. Rejected: three copies of one rule, and each clash
would be reported twice, once from each side.

### D3. Existing config is refused where it's used, not migrated

Pre-1.0, with no migration (#895). Two places refuse it:

- **A config change.** Every change runs `problems` on the config it would leave, so config that already breaks
  either rule refuses every change until it's renamed, with `config.invalid` naming the first problem and its fix.
  `troupe config mv` is itself a change, and the rename that fixes the clash leaves config with no problem, so it
  goes through. This is how config that breaks any rule behaves today.
- **A perform.** `plan_steps` first refuses, with `config.invalid`, a performed name that's reserved or held by two
  kinds (`names.check_performed(config, name)`, the problems from D1 and D2 on that name's paths). It runs before the
  flow or actor is picked, so `troupe perform review`, with an actor and a flow both named `review`, is refused rather
  than running the flow. `check_actor`, run on each actor a performance runs, adds the actor's own reserved-name and
  shared-name problems, so a flow step's actor named `troupe`, or shared with a role, is refused too.

Alternatives: refuse at every read of config (a status, a get). Rejected: a person has to be able to read config to
fix it, and the other rules aren't checked on reads either.

### D4. Docs

The config reference (`docs/prompt-book/config-schema.md`) is generated from the schemas' descriptions
(`uv run scripts/docs_reference.py`), so the actor, role and flow schemas' top-level descriptions say the name is
shared with the other two kinds and that `troupe`, `discard` and `stop` are reserved. Only descriptions change, so
no shape or generated type changes. `docs/stagecraft/configure-roles.md` and `docs/stagecraft/build-a-flow.md`
state the old rules, and say the new ones. The glossary's *performer* and *exit* are S2's and later slices' (#881,
question 1, "Docs").

## Risks / Trade-offs

- [A theatre with an actor and a role sharing a name can't change config or perform that name until it renames
  one] → The error names both and the exact `troupe config mv`, and the release notes' breaking line says so.
- [Problems from `shared_problems` and a kind's own check could repeat for one path] → A name that isn't a name, or
  is reserved, is left out of the shared check, so each path gets one problem for its name.
- [S2 builds on `RESERVED` while this change is open] → The orchestrator passes the constant's name to S2's worker
  once it's committed. Its home is fixed here.

## Migration Plan

None (pre-1.0). The breaking change is in the release notes, through the `feat!` commit.
