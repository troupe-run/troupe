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

Roles aren't built yet, but actors are. `troupe perform <actor>` runs an actor by name, and every event troupe
records names the actor that made it, in its [lineage](lineage.md):

- **A person** (`human`), identified by `TROUPE_ACTOR`, your git email or your login name, in that order.
- **An agent** (`agent`). troupe gives an agent its identity from the actor it runs: the agent never claims one.
- **Nobody knowable** (`unknown`), such as a hand edit to a file. troupe says so explicitly rather than guessing.

An actor's config lives in its own file, named for it: `actors/tester.yaml`, with `actors/tester.md` for its
character, is the actor `tester`. The file holds everything config sets for it: its runner and options, its effect
check and effects, its workspace, what it does when its context fills (`onContextFull`), and its runtime and model,
so a change to any of them shows in its diff.

An actor can declare **outputs**: typed values its runs hand on to later steps, such as the number of the pull
request it opened. Each is a type declaration, as a flow's inputs are, required unless it says `required: false`:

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
name, outcome, and typed inputs and outputs, or one step in full by its `id` or `#n`. Steps and Output come through
a runner that offers troupe's step tools. Every runner that comes with troupe does; `troupe perform` refuses an actor
that declares outputs on one that doesn't, before anything is recorded (`performance.runner-lacks-step-tools`).

An actor whose runner needs a runtime names one. Usually that's a service, defined once in config, with its
endpoint, its model and the variable its key is in, never the key. The `mistralrs` runner's runtime is in-process
instead: a model file on your machine, with no endpoint. See [Point actors at a service](../stagecraft/runtimes.md).

## Roles, when they come

This is decided, and not yet built ([#61](https://github.com/troupe-run/troupe/issues/61)):

- **Work goes to roles,** never to "the human" or a particular agent. [Gates](gates-and-decisions.md) and
  [escalations](escalation.md) are addressed to a role, and whoever holds it, a person or an agent, picks them up.
- **Config says who holds which role,** people and agents alike.
- **Lineage records which holder acted, and in which role.**
- **troupe can act by itself,** recorded as an actor of kind `system`: that's how lineage will show a change troupe
  observed, such as a merge.

The same person can arrive as different ids: a git email on one computer, a login name in a container,
`TROUPE_ACTOR` in CI. How those map to one person isn't decided yet: it's open in
[#44](https://github.com/troupe-run/troupe/issues/44).

The [cast](../prompt-book/glossary.md) is the actors assigned to a performance. [Configure roles and
people](../stagecraft/configure-roles.md) says more about setting roles up.
