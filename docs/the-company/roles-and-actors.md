---
title: Roles and actors
description: Roles, and who holds them.
status: written
prerelease: true
---

A **role** is a job in your process, such as product owner, engineer or reviewer. An **actor** is whoever holds a
role: an agent or a person. Agents and people hold roles the same way, so your process doesn't change when a person
takes over from an agent, or an agent from a person.

## Actors today

A theatre can declare its roles and list the people who hold them ([below](#roles)): questions, and so the flow steps that approve, can
name a role, and someone who doesn't hold a role answers for it only with `--override`. Actors are
built.
`troupe perform <actor>` runs an actor by name, and every event troupe records names the actor that made it, in its
[lineage](lineage.md):

- **A person** (`human`), identified by `TROUPE_ACTOR`, your git email or your login name, in that order.
- **An agent** (`agent`). troupe gives an agent its identity from the actor it runs: the agent never claims one.
- **Nobody knowable** (`unknown`), such as a hand edit to a file. troupe says so explicitly rather than guessing.

An actor's config lives in its own file, named for it: `actors/tester.yaml`, with `actors/tester.md` for its
character, is the actor `tester`. The file holds everything config sets for it: its runner and options, its effect
check and effects, its workspace, what it does when its context fills (`onContextFull`), its runtime and model, and
its [run limits](performances-and-runs.md#a-runs-limits) (`runs`), so a change to any of them shows in its diff.

An actor can declare **outputs**: typed values its runs hand on to later steps, such as the number of the pull
request it opened. Each is a type declaration ([Value types](../prompt-book/value-types.md) lists the types and
their fields), as a flow's inputs are, required unless it says `required: false`:

```yaml
outputs:
  pr:
    type: number
    description: The pull request it opened.
  summary:
    type: text
    required: false
```

Its agent sets each with the **Output** tool, which checks the value against its type as it's set, so the agent can
fix a mistake. troupe checks them again at the run's end: a required output that isn't set, or a value its
declaration refuses, fails the run, naming the output. Only a run that succeeds keeps its outputs. A later step reads
them back, and a later tool step's input can name one ([Build a flow](../stagecraft/build-a-flow.md#an-actors-outputs)).

Every agent also gets the **Steps** tool, which reads back every earlier step of its performance: each one's kind,
name, outcome, and typed inputs and outputs, or one step in full by its `id` or `#n`. An agent at a flow's step of
several exits also gets the **Finish** tool, with which it chooses the exit its work calls for, and says why
([Build a flow](../stagecraft/build-a-flow.md#let-the-agent-choose-the-finish-tool)). Steps, Output and Finish come
through a runner that offers troupe's step tools. Every runner that comes with troupe does; `troupe perform` refuses
an actor that declares outputs, or performs a step of several exits, on one that doesn't, before anything is
recorded (`performance.runner-lacks-step-tools`).

An actor can list **tools** its agent may call mid-step to pause its own run. In this release they're `wait`,
`wait-until`, `ask` and `wait-for`, the same tools a flow's [tool steps](flows.md#tool-steps) run:

```yaml
tools: [wait]
```

A tester that has started a slow build can then call `wait` with `for: 15m`. Its run pauses: `troupe perform` stops
with exit 4, and `troupe status` shows `tester called wait: waiting until 14:32`. Once the wait is due,
`troupe resume <performance>` carries the same run on, with the agent's whole conversation, and the call's result is
the wait's outputs (`for`, `due`, `resumed` and `early`). `troupe resume <performance> --now --reason TEXT` cuts it
short, and `troupe discard <performance>` ends it, removing the work so far. While it waits, its worktree and scratch
directory are kept. An agent can wait as often as it needs, one wait at a time; a wait of `0s` carries straight on.

The run stays one run. Its changes, audit and usage cover every part, its [time limit](performances-and-runs.md#a-runs-limits) counts only the time it was
running, and its outputs are the ones its agent sets after its last wait. Each part is a separate runner process,
so `troupe status <run>` lists each part's transcript and standard error (`part 1 of 2`, `part 2 of 2`), and
`troupe logs` shows the pause and the resume among its events.

An agent offered `ask` can ask a role a question when it reaches a decision that isn't its own, and its run pauses
until someone answers it with `troupe answer`; then the same run carries on with the answer as the call's result.
[Escalation](escalation.md#an-agent-asking-mid-step) says how. An actor's **questions** settings say who its agent's
questions go to and how long they wait, ahead of the theatre's:

```yaml
tools: [ask]
questions:
  to: director
  timeout: 2d
  onTimeout: recommendation
```

Each is optional, and each is checked when it's set: `to` is a role the theatre declares, `timeout` a duration
or `never`, and `onTimeout` `recommendation` or `fail`. They apply only to the agent's own questions, never to a
flow's `ask` step, whose deadline takes its `timeout` exit.

With no `tools`, an agent is offered none. A name troupe has no tool for, or a name listed twice, is refused when it's
set. Pausing needs a runner that can carry a conversation on, and every runner troupe ships can: `claude-code`,
`ollama`, `openai`, `anthropic`, `mistralrs` and `scripted`. On a runner that can't, `troupe perform` refuses an actor
that lists tools, before anything is recorded (`actor.cannot-pause`). A `claude-code` actor that lists tools needs
Claude Code 2.1.296 or later, which the runner checks as the run starts (`claude-code.cannot-pause` names the version
it found). A flow's step can give its actor different tools
([Build a flow](../stagecraft/build-a-flow.md#let-an-actor-wait-mid-step)).

An actor whose runner needs a runtime names one. Usually that's a service, defined once in config, with its
endpoint, its model and the variable its key is in, never the key. The `mistralrs` runner's runtime is in-process
instead: a model file on your machine, with no endpoint. See [Point actors at a service](../stagecraft/runtimes.md).

**An agent's tools don't see your whole environment.** A run's runner gets only the variables troupe knows it needs,
and the tools its agent runs, such as `Bash(uv run pytest *)`, get only what the runner has. So `GITHUB_TOKEN`,
`AWS_*`, `DATABASE_URL` or your virtual environment's `VIRTUAL_ENV` don't reach them unless a pass-through list
names them: the actor's `env`, by name (`env: [VIRTUAL_ENV, GITHUB_TOKEN]`), else the theatre's `env`, else your
`TROUPE_SETTING_RUNNER_ENV`. That way a secret in your shell reaches an agent only when you name it.
[What a run's runner gets](performances-and-runs.md#what-a-runs-runner-gets) has the rules.

## Roles

A theatre declares its roles in config, each with a description of what it's for in this theatre, such as
`roles.qa.description="Checks behaviour before release"`. `director` is built in and always declared. Roles share
one set of names with actors and flows, so a role can't take an actor's or a flow's name, and `troupe` (troupe's own
actor, which records its landing check), `discard` and `stop` are reserved.

Config also lists the **people** in the theatre, each by a handle, with the emails that are them and the roles they
hold, such as `.troupe/people/sam.yaml` holding `emails: [sam@example.com]` and `roles: [qa]`. Only an email
identifies a person, and every email listed is visible to anyone who can read the repository. An agent holds a role
the same way, by its actor's `roles`, such as `roles: [editor]`, and a flow's step whose performer is that role runs
the agent. A role a step names is held by exactly one agent and no person, or only by people: then it's a person's
step, which whoever holds the role does and finishes with `troupe done` ([Do a step yourself](../stagecraft/do-a-step-yourself.md)).
With no people configured, a role nobody holds makes it a person's step too, which anyone may do.
[Configure roles and people](../stagecraft/configure-roles.md) shows how.

Declaring roles, listing who holds them, and answering for one are built. How troupe uses them
([#61](https://github.com/troupe-run/troupe/issues/61)):

- **Work goes to roles,** never to "the human" or a particular agent. [Approvals](approvals-and-decisions.md) and
  [escalations](escalation.md) are addressed to a role, and whoever holds it picks them up. A question can already go
  to any declared role, and an agent offered `ask` is told each role's description. A landing that conflicts waits
  for `director`.
- **Roles are advisory claims for routing and attribution, not access control.** A role says whom to ask, not who
  may answer: its holders are asked first, and anyone else who answers says so with `--override`, and it's recorded
  ([Configure roles and people](../stagecraft/configure-roles.md#answer-for-a-role-you-dont-hold)). Anyone who can
  edit the repository can edit the people list, so enforcing who may answer comes later, with policies and verified
  identity. A role's description says what it's for, never who may hold it, so agents and people hold roles the same
  way.
- **Lineage records who acted, in which role, and whether they held it.** An answer names the role and
  says `holder: true` or `false`, beside the person the actor matched. A step done by an agent for its role records
  the exit as the agent's, in the role, with `holder: true`. A person's step records it as the person's, with
  `holder: false` when they finished it with `--override`.
- **troupe can act by itself,** recorded as an actor of kind `system`: that's how lineage shows a change troupe
  observed, such as a merge, by the source's own actor (`github@<host>`).

The same person can arrive as different ids: a git email on one computer, a login name in a container,
`TROUPE_ACTOR` in CI. Config lists each person by a handle, with the emails that are them
([#44](https://github.com/troupe-run/troupe/issues/44)), so each of their emails is them; a login name never
identifies anyone.

The [cast](../prompt-book/glossary.md) is the actors assigned to a performance. [Configure roles and
people](../stagecraft/configure-roles.md) says more about setting roles up.
