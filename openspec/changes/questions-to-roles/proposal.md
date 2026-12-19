# Proposal: questions go to any declared role, and the agent is told what each is for

Issue: troupe-run/troupe#845, slice 4 of 0.7.0 ("Roles", under #148). The owner decided its rules on 2026-12-18:
[#148 question 5](https://github.com/troupe-run/troupe/issues/148#issuecomment-7836015263) (an agent may ask any
declared role; no per-actor list; 0.6.0's layers), questions 6 and 7 (timeouts unchanged, no routes, no passing on),
[#61 questions 1 to 3](https://github.com/troupe-run/troupe/issues/61#issuecomment-7836014727) (roles declared with a
description, kind-agnostic, advisory) and [#44](https://github.com/troupe-run/troupe/issues/44)'s closing decision and
amendment. It builds on #842 (`roles-config`), which declares roles and gives `troupe.core.roles`.

## Why

Roles can now be declared, each with a description of what it's for in this theatre, but a question can still only go
to `director`: the schemas, config's checks and the SDK's check of an agent's call all hard-code it. An agent that
needs QA's view, or ops', has no way to ask them, and no way to know which roles there are. This slice lets every
question go to any declared role, and tells an agent offered `ask` what each role is for, so it can choose.

## What Changes

- **`to` takes any declared role**, held or not, wherever it's set: an `ask` step's `with.to`, an agent's `ask` call,
  an actor's `questions.to` and the theatre's `questions.to`. The layers are unchanged (call or step, then actor, then
  theatre, then `director`). `director` stays the default, with no new special case; `troupe` is never a role a
  question goes to, since config can't declare it.

  ```yaml
  # .troupe/roles/qa.yaml
  description: Checks behaviour before release
  # .troupe/actors/writer.yaml
  questions:
    to: qa
  ```

- **An undeclared role is refused**, naming the roles there are. In a flow, an actor or the theatre, it's refused when
  config is set or swept, recording nothing, and so is removing (or renaming away) a role that a `to` still names. An
  agent's call naming one gets an error result listing the declared roles, so it can ask again; nothing is paused.
- **No per-actor list** of roles an agent may ask, and nothing is refused because nobody holds a role (roles are
  advisory).
- **The `ask` tool tells the agent each declared role and its description**, for example
  `qa: Checks behaviour before release`. troupe offers the roles in run start's `ask` tool, as the performance's
  config declares them, and the SDK checks a call's `to` against exactly those.
- **Renaming a role carries every `to` that names it**: `troupe config mv roles.qa roles.quality` sets the theatre's
  and each actor's `questions.to`, and each flow's `ask` steps' `with.to`, in the same change, as an actor's rename
  carries flows.
- **Timeouts are unchanged from 0.6.0**: one role per question, `onTimeout: recommendation | fail`.
- **Protocol**: a question's role, and the `question.not-a-holder` details that name it, become a role's name
  rather than the enum `director`; run start's `ask` lists the declared roles in its description and as its `to` input's schema.
  **BREAKING (plugin SDK)**: `troupe_plugin_sdk.questions.ROLES` goes; `problems` and `call_problems` take the roles
  to check `to` against.
- **Messages and docs** say plainly what a role is for and what can't be done yet, without naming issues: the
  question, actor and theatre schemas' descriptions, the `ask` tool's description, asking questions
  (`docs/the-company/escalation.md`, `docs/stagecraft/route-decisions.md`), configuring roles, the actors page and
  the config reference.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `questions`: an `ask` step's `to`, and the theatre's, name any declared role; removing a role a `to` names is
  refused.
- `agent-questions`: an agent's call may name any declared role, is told each role's description, and gets an error
  result naming the declared roles for one that isn't.
- `config`: the theatre's and an actor's `questions.to` take any declared role.
- `config-renames`: a role's rename carries every `to` that names it.
- `plugin-sdk`: the SDK checks a call's `to` against the roles run start's `ask` offers.
- `runner-protocol`: run start's `ask` carries the declared roles and their descriptions; the host re-checks a paused
  `ask` against them.

## Impact

- `protocol/schemas/question.schema.json`, `config/actor.schema.json`, `config/theatre.schema.json`,
  `error/question.schema.json`, and their copies under `packages/troupe/src/troupe/protocol/`; the generated config
  models and the client messages that typed a question's role.
- `troupe_plugin_sdk.questions` and `.tools` (the `ask` check); `troupe.core.questions`, `.tools` (`ask.json`, the
  pausing tool), `.config.kind_checks`, `.config.tool_steps`, `.config.changes` (renames), `.runs.plan` and
  `.runs.perform` (the roles a run offers), `.runners.pausing` and `.runners.conformance` (the host's re-check).
- Test fixtures holding the old wording (`config-tool-refusals.json`, `mid-step-unchanged.json`,
  `ask_pausing.json`).
- #846 (gates to roles) changes the same config and actors specs, `config.changes.rename`'s roles branch and
  `client/run.schema.json#/$defs/role` at the same time; whichever merges second rebases onto the other. The gate
  role's definition is the same in both, in this change's wording.
