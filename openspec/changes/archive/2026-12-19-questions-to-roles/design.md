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
  `questions.to` are too, so the generated models type it `Literal["director"]`. `Run.Answered`, the answer in a
  paused run's view, status's and logs' questions reach it by reference or as `Literal["director"]`, and
  `error/question.schema.json` (`question.not-a-holder`) enumerates it. An answer cue carries its role as its
  question's `to`; `client/run.schema.json#/$defs/role` (`troupe`, `director`) is a gate's cue's role, which this
  change and #846 both make a role's name (D2).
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
- Approvers naming declared roles (#846). Only the gate role's schema, which both changes need, is shared (D2).
- Bounding a role's description for prompts: descriptions are short by nature and written by the theatre, which
  troupe trusts as it trusts an actor's character.

## Decisions

### D1. One check: `to` names a role of the config it's asked in

`troupe_plugin_sdk.questions.problems` and `call_problems` take `roles: Collection[str]`, keyword-only and required:
the roles `to` may name. A `to` that isn't one is a problem at `<prefix>to`: "isn't a declared role", valid: the roles
in order (`director, qa`). It never repeats the value. `ROLES` goes from the SDK and from `troupe.core.questions`.

- A flow's `ask` step: `tools.checker("ask")` takes the config's role names, which `config.tool_steps` passes from
  the config being checked. So does `tools.mid_step_inputs`.
- The theatre's and an actor's `questions.to`: `question_settings_problems` no longer checks `to` (it checks only the
  limits). A whole-config check, `config.question_roles.problems`, which `kinds.problems` runs, checks each against
  `roles.names` of the config being checked, and says "it isn't a declared role: the roles declared are director,
  qa", fix: "Set <path> to one of them, or unset it; or declare the role first, with troupe config set
  roles.<name>.description=<what it's for>." A `to` shaped as a role's name relates to `roles.<name>`, so a merge
  that removes the role on one branch while the other names it conflicts.
- Because config is checked whole, unsetting (or renaming away, D5) a role that a `to` names leaves a `to` naming an
  undeclared role, so the change is refused at that `to`'s path with the same problem. That's the spec's "A role a
  question's to names can't be removed", with no separate rule: one place decides.

Making `roles` required, rather than defaulting to `("director",)`, means no caller can check against a stale list by
omission. The SDK is 0.x, so the removal is a minor bump; the proposal marks it breaking.

Alternative: the schema checks declared roles. A schema can't know the theatre's config, so the schema says only that
a role is a name (D2), and config's rule says it's declared.

### D2. Schemas: a role is a name, not an enum

- `question.schema.json#/$defs/role`: a role's name, the entity-name pattern (`^[a-z][a-z0-9-]{0,63}$`), with
  `not: {const: troupe}`, described as one the theatre declares in config, held or not.
- The actor's and theatre's `questions.to` already `$ref` it; their descriptions say it names a declared role. The
  generated models become `str` (the generator drops `not`; config's check refuses `troupe` as undeclared).
- `error/question.schema.json`'s `question.not-a-holder` role `$ref`s it; the client messages that typed a question's
  role as `Literal["director"]` (`AnsweredData`, `LoggedAnswer`, status's and logs' `to`) take a role's name.
- `client/run.schema.json#/$defs/role`, a gate's role, becomes a role's name too: the same pattern, without the
  `not`, since `troupe` is a gate's own approver. `error/run.schema.json`'s cue role `$ref`s it, and the client
  messages' `GateRole` is a `str` with the same pattern. #846 needs the same definition; this change's wording is the
  one both use (orchestrator, 2026-12-19), so the second to merge rebases without a conflict there. Which roles a
  gate may name stays #846's.
- The copies in `packages/troupe/src/troupe/protocol/` follow, as the protocol tests require.

The protocol change is a loosening (every value valid before stays valid), so it's a minor bump of the schemas that
carry a version.

### D3. Run start's `ask` carries the performance's roles

`tools.pausing_tool(name, roles=())` stays cached; `ask`, and only `ask`, takes `roles` (a tuple of `Role`), and comes
with:

- its `to` input's schema the shape's title, description and type, with `enum: [<names>]` in `declared`'s order in
  place of the rule for a name, so the model sees exactly what it may name;
- its description extended with the roles, one line each: "Roles you can ask, by what each is for:" then
  `- director: <description>` per role.

`plan.Asking` gains `roles: tuple[Role, ...]`, from `roles.declared(merged.config)` as at the performance's start, and
`perform._run_request` offers `ask` through `pausing_tool("ask", what.asking.roles)`. A resumed part's run start is built the
same way, so it offers the same roles (spec: "A role declared after the performance started").

Alternative: a new run-start field (`pausing.roles`). It would add a protocol field that says what the schema can
already say, and the model would still need the list in the tool's description. The schema enum is the field.

### D4. The SDK and the host read the offered roles from `ask`'s `to` schema

`PausingTool.roles()` in the SDK reads them: the `to` input's schema's `enum`. Reading run start checks it for `ask`: a
`to` input missing, or a schema without a non-empty list of role names as its `enum`, is a protocol error naming
`pausing.tools[i].inputs.to`, as a shaped input the SDK can't check is (spec: plugin-sdk, "The SDK offers a pausing
tool's shaped input with its schema"). `troupe_plugin_sdk.tools._ask_problems` checks a call's `to` against
`tool.roles()`, and the host uses the same reading: `runners.pausing.pause_problem` passes the offered `ask`'s roles to
`tools.mid_step_inputs(..., roles=...)`. `runs.parts` and `runners.conformance`, which read a pause the host has already
checked (or a wait), pass `roles=None`, which takes the call's `to` as it is.

### D5. A role's rename carries every `to`

`config.changes.rename`, for `roles`, adds an entry for each `to` naming the old name, in path order:
`theatre.questions.to`, `actors.<name>.questions.to`, and for each flow whose steps hold an `ask` step (`tool: ask`)
with `with.to` equal to the old name, one entry setting that flow's `steps` with those `to`s renamed, as an actor's
rename sets a flow's steps. A hand move goes through the same function (the sweep records a `Rename`), so it carries
them too. A `to` given by reference (`{input: ...}`) isn't a role's name and is left alone.

#846 adds approvers to the same function; whichever merges second keeps both.

### D6. Messages say what's possible, not what's coming

Every message and description this slice touches names the declared roles or says where roles are declared, and
nothing names an issue or a future slice. The SDK's `to` problem: "isn't a declared role", valid: "one of the declared roles: director, qa".
`ask.json`'s step `to`: "The role the question is for: one the theatre declares in config, such as director, whether
or not anyone holds it. Absent: …"; its mid-step `to`: "one of the roles this tool's description lists, by its
name".

## Risks / Trade-offs

- [#846 edits `changes.rename` and the config and actor specs at the same time] → the pieces are separable
  (questions' `to` here, approvers there); the second to merge rebases, and the orchestrator knows.
- [A theatre with many roles makes `ask`'s description long] → one line per role; a theatre's roles are few. Bounding
  it is left until a theatre needs it.
- [SDK API break for a third-party runner calling `problems` directly] → none exists outside this repo; the SDK is
  0.x, and the change is named in its changelog.
- [Role description text reaches the model] → it's the theatre's own config, trusted as an actor's character is.

## Migration Plan

None: every value accepted before (`director`) is still accepted, and nothing recorded changes shape.
