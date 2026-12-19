# Design: questions-to-roles

## Context

Base: #842's `roles-config` (55fa1232), which declares roles and gives `troupe.core.roles`: `declared(config)` (each
role's name, description and `built_in`), `names(config)`, `DIRECTOR`, `TROUPE`, `BUILT_IN`.

Today `director` is the only role a question can name, hard-coded in five places:

- `troupe_plugin_sdk.questions.ROLES = ("director",)`, which the SDK's question check (`problems`, `call_problems`)
  and `troupe.core.questions.ROLES` use. `problems` checks a flow's `ask` step (through `troupe.core.questions.shape`
  and `tools.checker`) and an agent's call (through the SDK's `Tools`, for every runner, Claude Code's pause hook
  included).
- `config.kind_checks.question_settings_problems`, for the theatre's and an actor's `questions.to`.
- The schemas: `question.schema.json#/$defs/role` is `enum: [director]`, and the actor and theatre config schemas'
  `questions.to` are too, so the generated models type it `Literal["director"]`. `client/run.schema.json#/$defs/role`
  (`troupe`, `director`) is the role of every cue, an answer cue included (`Run.CueRaised`), and
  `error/question.schema.json` (`question.not-a-holder`) and `error/run.schema.json` enumerate it too.
- `tools/ask.json`, whose `to` descriptions say "director".

Run start's `pausing` carries each pausing tool's description and inputs; a shaped input carries its shape's JSON
Schema, resolved (`tools.pausing_tool`, `@cache`d by name). The SDK gives the model that description and schema
(`_pausing_definition`), and checks a call with its own check for the tool. The host re-checks a paused `ask` with
`tools.mid_step_inputs` (`runners.pausing`, `runners.conformance`) before troupe records it.

An agent's layers (`plan.Asking`) are read from config as at the performance's start, and a tool step's
`theatre_to` likewise, so the same config can say which roles there are.

## Goals / Non-Goals

**Goals:**

- One rule for `to` everywhere: a role `troupe.core.roles.names(config)` gives, for the config the question is asked
  in.
- The agent's list of roles, and the SDK's check of its call, come from the same place in run start, so they can't
  disagree.

**Non-Goals:**

- Who may answer, `--override`, `holder: false` (#847); showing holders (#848); people (#843).
- Approvers naming declared roles (#846). This slice changes `client/run.schema.json#/$defs/role` only as far as a
  question's cue needs (D2); #846 changes approvers.
- Bounding a role's description for prompts: descriptions are short by nature and written by the theatre, which
  troupe trusts as it trusts an actor's character.

## Decisions

### D1. One check: `to` names a role of the config it's asked in

`troupe_plugin_sdk.questions.problems` and `call_problems` take `roles: Collection[str]`, keyword-only and required:
the roles `to` may name. A `to` that isn't one is a problem at `<prefix>to`: "isn't a declared role", valid: the roles
in order (`director, qa`). It never repeats the value. `ROLES` goes from the SDK and from `troupe.core.questions`.

- A flow's `ask` step: `tools.checker("ask")` takes the config's role names, which `config.tool_steps` passes from
  the config being checked. So does `tools.mid_step_inputs`.
- The theatre's and an actor's `questions.to`: `question_settings_problems` takes the role names, from the config
  being checked, and says "it isn't a declared role: the roles are director, qa", fix: "Declare it with troupe config
  set roles.<name>.description=..., or set it to one of them."
- Because config is checked whole, unsetting (or renaming away, D5) a role that a `to` names leaves a `to` naming an
  undeclared role, so the change is refused at that `to`'s path with the same problem. That's the spec's "A role a
  question's to names can't be removed", with no separate rule: one place decides.

Making `roles` required, rather than defaulting to `("director",)`, means no caller can check against a stale list by
omission. The SDK is 0.x, so the removal is a minor bump; the proposal marks it breaking.

Alternative: the schema checks declared roles. A schema can't know the theatre's config, so the schema says only that
a role is a name (D2), and config's rule says it's declared.

### D2. Schemas: a role is a name, not an enum

- `question.schema.json#/$defs/role`: a role's name, the entity-name pattern (`^[a-z][a-z0-9-]{0,63}$`), with
  `not: {const: troupe}`, described as "A role the theatre declares, such as director or qa. Whoever holds it is asked;
  roles are declared in config."
- The actor's and theatre's `questions.to`: `$ref` the question schema's role, or the same pattern if a cross-schema
  ref doesn't suit the generator, described as naming a declared role. The generated models become `str`.
- `client/run.schema.json#/$defs/role`: `troupe`, or a role's name (the same pattern), since an answer cue's role is
  the question's. Likewise the `role` enums in `error/run.schema.json` and `error/question.schema.json`.
- The copies in `packages/troupe/src/troupe/protocol/` follow, as the protocol tests require.

The protocol change is a loosening (every value valid before stays valid), so it's a minor bump of the schemas that
carry a version.

### D3. Run start's `ask` carries the performance's roles

`tools.pausing_tool(name)` stays the cached, config-free form. A new `tools.ask_tool(roles: Sequence[Role])` returns
it with:

- its `to` input's schema replaced by `{"title": "Role", "enum": [<names>]}`, in `declared`'s order, so the model sees
  exactly what it may name;
- its description extended with the roles, one line each: "Roles you can ask, by what each is for:" then
  `- director: <description>` per role.

`plan.Asking` gains `roles: tuple[Role, ...]`, from `roles.declared(merged.config)` as at the performance's start, and
`perform._run_request` offers `ask` through `ask_tool(what.asking.roles)`. A resumed part's run start is built the
same way, so it offers the same roles (spec: "A role declared after the performance started").

Alternative: a new run-start field (`pausing.roles`). It would add a protocol field that says what the schema can
already say, and the model would still need the list in the tool's description. The schema enum is the field.

### D4. The SDK and the host read the offered roles from `ask`'s `to` schema

`troupe_plugin_sdk.tools._ask_problems` takes the `ask` `PausingTool` and checks `to` against its `to` input's schema
`enum`. A run start whose `ask` has no `to` input, or whose `to` schema has no list of names as its `enum`, is refused
as a protocol error naming `pausing.ask`, as a shaped input the SDK can't check is (spec: plugin-sdk, "The SDK offers a
pausing tool's shaped input with its schema"). A helper `troupe_plugin_sdk.questions.offered_roles(tool)` does the
reading, so the host uses the same code: `runners.pausing` and `runners.conformance` pass the run start's `ask` to
`tools.mid_step_inputs(..., roles=...)`. `runs.parts`, which records a pause the host has already checked, passes the
same offered roles, from the part's run request.

### D5. A role's rename carries every `to`

`config.changes.rename`, for `roles`, adds an entry for each `to` naming the old name, in path order:
`theatre.questions.to`, `actors.<name>.questions.to`, and for each flow whose steps hold an `ask` step (`tool: ask`)
with `with.to` equal to the old name, one entry setting that flow's `steps` with those `to`s renamed, as an actor's
rename sets a flow's steps. A hand move goes through the same function (the sweep records a `Rename`), so it carries
them too. A `to` given by reference (`{input: ...}`) isn't a role's name and is left alone.

#846 adds approvers to the same function; whichever merges second keeps both.

### D6. Messages say what's possible, not what's coming

Every message and description this slice touches names the declared roles or says where roles are declared, and
nothing names an issue or a future slice. The SDK's `to` problem: "to isn't a declared role; valid: director, qa".
`ask.json`'s `to`: "The role the question is for: one the theatre declares, such as director. Absent: …".

## Risks / Trade-offs

- [#846 edits `changes.rename`, the config and actor specs and `client/run.schema.json` at the same time] → the
  pieces are separable (questions' `to` here, approvers there); the second to merge rebases, and the orchestrator
  knows.
- [A theatre with many roles makes `ask`'s description long] → one line per role; a theatre's roles are few. Bounding
  it is left until a theatre needs it.
- [SDK API break for a third-party runner calling `problems` directly] → none exists outside this repo; the SDK is
  0.x, and the change is named in its changelog.
- [Role description text reaches the model] → it's the theatre's own config, trusted as an actor's character is.

## Migration Plan

None: every value accepted before (`director`) is still accepted, and nothing recorded changes shape.
