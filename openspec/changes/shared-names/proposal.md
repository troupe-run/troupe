# Proposal: shared-names

## Why

In 0.8.0 a flow is a map of steps, and each step's `performer` names an actor or a role (#881; owner decisions,
2026-12-22, [question 1](https://github.com/troupe-run/troupe/issues/881#issuecomment-7933134824)). For that name to
mean one thing, actors, roles and flows have to share one set of names. Today only flows and actors do (spec: flows,
"Flows and actors share one namespace"), so config can hold the actor `qa` and the role `qa` side by side. The flow's
two built-in ends, `discard` and `stop` (question 2), need reserved names too, as `troupe` is today for roles alone.
This is slice S1 of 0.8.0: troupe-run/troupe#895.

## What Changes

- **One set of names.** An actor, a role and a flow never share a name. Setting one with another's name is refused,
  naming both, and a merge that leaves both is a conflict. This takes over today's rule for flows and actors.
- **The built-in role `director` counts while it exists.** An actor or flow named `director` clashes with it, even
  when config doesn't declare `roles.director` (orchestrator, 2026-12-22, Q1 (a), from the owner's decisions). S6
  (#884) drops `director` later.
- **Reserved names: `troupe`, `discard` and `stop`.** No actor, role or flow may take one. `troupe` is troupe's own
  automatic approver, and `discard` and `stop` are the built-in ends a step's exit can name. They are defined once,
  so every name check uses the same set, and S2 (#896) applies it to step ids (Q2 (a)). **BREAKING**: an actor or flow
  named `troupe` was allowed and is now refused.
- **Existing config that breaks it is refused** with a clear error and its fix, pre-1.0, with no migration
  (**BREAKING**). Any change to such config is refused with `config.invalid`, naming the clash or the reserved name
  and the `troupe config mv` that fixes it. Performing a name that's held twice, or reserved, is refused the same way,
  before anything is recorded.
- **Renames** (`troupe config mv`) are checked by the same rule: a new name taken by another kind, or reserved, is
  refused.
- **Docs:** the config reference (generated from the config schemas' descriptions), and the how-to pages that state
  the old rule (`docs/stagecraft/configure-roles.md`, `docs/stagecraft/build-a-flow.md`).

Out of scope: `performer` itself and steps as a map (S2, #896), reserving step ids (S2, using this set), roles as
performers (S7, S8), and `performer: <flow>`.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `config`: adds "Actors, roles and flows share one set of names" and "Some names are reserved", including config
  recorded before either rule.
- `flows`: removes "Flows and actors share one namespace", which the shared names in `config` replace.
- `roles`: removes "troupe is reserved", which the reserved names in `config` replace, with its scenarios.
- `config-renames`: "Only a whole actor, runtime, flow, role or person can be renamed" checks a new name against the
  shared names and the reserved ones.

## Impact

- Code: `troupe.core.config` (a new module for the reserved names and the shared-name check, used by the actor, role
  and flow checks and by `kinds.problems`), and `troupe.core.runs.plan` (perform checks the performed name).
- Schemas: the descriptions of `actor.schema.json`, `role.schema.json` and `flow.schema.json` under
  `protocol/schemas/config/`, which the config reference is generated from. No shape changes.
- Users: a theatre whose config holds an actor and a role with one name, or an actor or flow named `troupe`,
  `discard`, `stop` or `director`, renames one with `troupe config mv` before any other config change or perform.
