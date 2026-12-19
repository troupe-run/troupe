# Tasks: questions-to-roles

## 1. The schemas

- [x] 1.1 A role is a name (D2): `question.schema.json#/$defs/role`, the actor's and theatre's `questions.to`, the
  role in `error/question.schema.json` and the client messages typing a question's role, and the gate role
  `client/run.schema.json#/$defs/role` (with `error/run.schema.json`'s cue role and `GateRole`) as a role's name, as #846 defines it, with descriptions that say a role is one the theatre declares; package them and
  regenerate the models. Verify: the strict protocol tests, the schema copies' and models' drift checks, and the
  type/schema agreement tests pass.

## 2. One check against the declared roles

- [x] 2.1 The SDK (D1): `problems` and `call_problems` take `roles`; `ROLES` goes from the SDK and
  `troupe.core.questions`; the `to` problem names the roles. Verify: SDK unit tests for a declared role, an
  undeclared one naming every role and not the value, and `troupe`; the plugin-sdk "both ways" scenarios.
- [x] 2.2 Config (D1): `config.question_roles.problems` (the theatre's and actors' `questions.to`, with
  `question_settings_problems` left checking the limits) and the `ask` step check (`tools.checker`,
  `config.tool_steps`) take the roles of the config being checked. Verify: tests for each `config` and `questions` scenario: a declared
  role for the theatre, an actor and a flow step, declared and named in one change, undeclared (naming the roles, not
  the value), `troupe`, a hand-edited flow refused at `troupe sync`, and unsetting a role a `to` names refused while
  unsetting one nothing names is recorded; a merge removing a role the other branch names conflicts. The tool-refusals
  differential test puts the one deliberate wording change back, as it does wait-for's.

## 3. The agent is told the roles, and is checked against them

- [x] 3.1 `tools.pausing_tool("ask", roles)` (D3): `to`'s schema an enum of the names, and the description listing each role
  with its description; `ask.json`'s `to` descriptions (D6). Verify: unit tests for one role, two, and director's
  description overridden; the published `ask` declaration tests pass.
- [x] 3.2 `plan.Asking.roles`, from config as at the performance's start, and `perform` offering `ask_tool` (D3).
  Verify: a perform test where run start's `ask` lists `director` and `qa`; a resume test where a role declared after
  the start isn't offered; update `mid-step-unchanged.json` and `ask_pausing.json`.
- [x] 3.3 The SDK and the host read the offered roles from `ask`'s `to` schema (D4): `PausingTool.roles()`,
  `tools._ask_problems`, a run start whose `ask` `to` has no enum of names refused; `runners.pausing` passes them to
  `mid_step_inputs`. Verify: SDK tests (a call to `qa` pauses, to
  `reviewer` is an error result naming `to`, `director` and `qa`, a second call to `qa` pauses, the malformed run
  start refused); host tests (a paused `ask` to a role not offered is a protocol violation); an end-to-end perform with
  the scripted runner asking `qa` records the question for `qa`, source `call`, and one through the actor's
  `questions.to`, source `actor`.

## 4. Renames carry every `to`

- [x] 4.1 `changes.rename` for roles (D5). Verify: `config mv` tests for the theatre, an actor and a flow with two
  `ask` steps (only the one naming the role changes), a role nothing names, and a hand move of a role's file carrying
  an actor's `questions.to`.

## 5. Docs

- [x] 5.1 In one sweep: `docs/the-company/escalation.md` (asking any declared role, how the agent learns them),
  `docs/stagecraft/route-decisions.md`, `docs/stagecraft/configure-roles.md` (what's still to come no longer says
  questions), `docs/the-company/roles-and-actors.md` (`questions.to`), `docs/prompt-book/glossary.md` where it names
  roles, `contributing/config.md`, and the regenerated `docs/prompt-book/config-schema.md`; every other doc that says
  only `director` can be asked. Verify: `grep` finds no "only director can be asked" (or like wording) outside the
  archive and the changelog; the user docs page tests and link checks pass.

## 6. Finish

- [x] 6.1 Full `scripts/check.py`, after #850 merges and this branch is rebased onto main (ask the orchestrator for
  the slot first). Verify: it passes.
- [x] 6.2 Draft pull request closing #845; act on the review. Verify: the review of the last push leaves no must-fix
  or decision open.

## Workflow follow-up

- Archive by amending the last implementation commit once the review is clean, then mark the pull request ready.
