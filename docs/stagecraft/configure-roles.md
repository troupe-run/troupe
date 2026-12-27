---
title: Configure roles and people
description: Declaring the roles in your process, each with what it's for, and the people who hold them.
status: written
prerelease: true
---

A **role** is a job in your process, such as `qa` or `release-manager`. Questions and approvals are addressed to a
role, never to "the human" or a particular agent, so the process doesn't change when someone else takes the job on.
This page shows how to declare your theatre's roles, and how to list the people who hold them.

## Declare a role

A role is declared in config with a **description** of what it's for in this theatre:

```console
$ troupe config set roles.qa.description="Checks behaviour before release"
set roles.qa.description
wrote .troupe/roles/qa.yaml (for this change)
```

The description is required. "Engineering" means one thing in a software lifecycle and another in a metalworking
design, and the description is what people and agents read to decide whom to ask, so a role without one, or with a
blank one, is refused, naming `roles.qa.description`.

Each role has its own file, `.troupe/roles/<name>.yaml`, which you can also write or edit by hand
([Hand-edit config safely](hand-edit-config.md)):

```yaml
# yaml-language-server: $schema=https://troupe.run/protocol/0/config/role.schema.json
$schema: https://troupe.run/protocol/0/config/role.schema.json
description: Checks behaviour before release
```

A role's name follows the rule for every name in config: lowercase letters, digits and `-`, starting with a letter,
at most 64. A role holds only its description. Nothing in it says whether a person or an agent may hold it.

## director and troupe

- **`director` is built in.** It's always declared, whether or not config says anything about it, and it's still
  where questions go when nothing names another role, and what a conflicting landing waits for. Its built-in
  description is "Answers the questions no other role is asked about, and settles a landing that conflicts." Set `roles.director.description` to describe
  it for your theatre, and unset it (`troupe config unset roles.director`) to go back to the built-in one. Its file,
  `.troupe/roles/director.yaml`, is there only while you override it.
- **`troupe`, `discard` and `stop` are reserved.** `troupe` is troupe acting by itself, as at a flow's landing
  check, which lands work that applies cleanly ([Approvals and decisions](../the-company/approvals-and-decisions.md)),
  and `discard` and `stop` are
  the built-in ends of a flow. No role, actor or flow can take one of them.
- **A role's name isn't an actor's or a flow's.** Actors, roles and flows share one set of names, so a name means one
  of them. Declaring a role with an actor's or a flow's name is refused, naming both, and `director` counts as a
  role whether or not you override it. If config already holds both, rename one with `troupe config mv`, such as
  `troupe config mv roles.qa roles.quality`.

## Rename a role

```console
$ troupe config mv roles.qa roles.quality
```

renames the role in one change, and its history follows it, as an actor's does. The same change sets the `roles` of
every person and actor that holds it, and the `performer` of every step that names it. Moving its file by hand
(`git mv .troupe/roles/qa.yaml .troupe/roles/quality.yaml`) is read as the same rename. `director` is never renamed
to or from: `roles.director` only holds an override of the built-in description.

## Say who holds each role

Config lists the **people** who work in the theatre: each has a **handle**, the **emails** that are them, and the
**roles** they hold.

### Every email you list is visible to anyone who can read the repository

People are config, and config is committed: an email in `.troupe/people/` is in your repository's files and history
for anyone who can read it. For a public repository, list a no-reply address your host gives you, such as GitHub's
`123+sam@users.noreply.github.com`, and set it as your git `user.email` too
(`git config user.email 123+sam@users.noreply.github.com`), so it's the identity troupe sees when you act.

### List a person

```console
$ troupe config set 'people.sam.emails=["sam@example.com"]' 'people.sam.roles=["qa"]'
set people.sam.emails
set people.sam.roles
wrote .troupe/people/sam.yaml (for this change)
```

Each person has their own file, `.troupe/people/<handle>.yaml`, which you can also write or edit by hand:

```yaml
# yaml-language-server: $schema=https://troupe.run/protocol/0/config/person.schema.json
$schema: https://troupe.run/protocol/0/config/person.schema.json
emails:
  - ada@example.com
  - ada@personal.dev
roles:
  - director
  - qa
```

- **The handle is the person's name in config,** such as `ada`, following the same rule as every name. It's what
  troupe will show when it says who acted or who holds a role, and troupe never matches who is acting against it.
- **Only an email identifies a person.** A bare name, such as your login name on a computer (`ada`) or a username on
  a service, isn't unique, so it's refused in `emails`, naming the value. A service account is listed by the email
  registered with the service. Emails are compared without regard to case, and each email belongs to one person:
  listing one that someone else lists is refused, naming both.
- **A person with no emails is accepted,** and troupe tells you nobody acting can be matched to them until they list
  one.
- **`roles` names declared roles:** `director`, or a role config declares. Any other name, `troupe` among them, is
  refused, naming the roles there are. A role can't be unset while someone holds it; take it out of their `roles`
  first.
- **Roles are advisory.** A role says whom to ask, not who may answer. A role no step names may have no holder:
  nothing is refused because you remove its last holder, or because nobody holds `director`. A role a step names
  must keep a holder while people are configured ([below](#give-a-role-to-an-agent)). Answering for a role you don't
  hold takes `--override` ([below](#answer-for-a-role-you-dont-hold)).
- **Roles are claims for routing and attribution, not access control.** Anyone can set their git `user.email` or
  `TROUPE_ACTOR`, and anyone who can edit the repository can edit `.troupe/people/`. troupe uses people and roles to
  route work and to record who acted, not to keep anyone out. Enforcing who may answer comes later, with policies,
  and is stronger once identity is verified ([#12](https://github.com/troupe-run/troupe/issues/12),
  [#838](https://github.com/troupe-run/troupe/issues/838)).

### Rename a person

```console
$ troupe config mv people.ada people.ada-l
```

renames the person in one change, and their history follows. When someone's email changes, change only their
`emails`: their handle and history stay. Renaming a role (`troupe config mv roles.qa roles.quality`) changes every
person's `roles` that names it, in the same change.

## Give a role to an agent

An actor lists the roles it holds, as a person does:

```console
$ troupe config set --json actors.claude-editor.roles='["editor"]'
```

Each must be a declared role, named once. A built-in role, such as `director`, isn't an agent's: declare a role of
your own and list that.

A flow's step can then name the role rather than the agent, `performer: editor`, and the step runs the agent that
holds it ([Build a flow](build-a-flow.md#name-a-role-not-an-agent)). Swapping your editor agent is then one change to
the actors, and every flow follows. A role a step names is held by **exactly one agent and no person**, or **only by
people**: then the step is a person's to do ([Do a step yourself](do-a-step-yourself.md)). With no people configured, a
role nobody holds makes it a person's step too, which anyone may do.

- **A second agent, or a person, taking a role an agent performs is refused,** naming the step, the role and every
  holder. Its fix is the full command that takes the role back from the second holder; or name one agent as the
  step's performer instead.
- **Taking it from its only agent is refused** while a step names it and people are configured. To move it from one
  agent to another (here to `gpt-editor`, an actor you've already added), set both in one change:

  ```console
  $ troupe config set --json actors.claude-editor.roles='[]' actors.gpt-editor.roles='["editor"]'
  ```

- **A role nobody holds** can't be a step's performer while people are configured: it's refused, naming the step,
  with the fixes of giving the role to a person (`troupe config set --json people.<handle>.roles='["editor"]'`) or
  naming an actor. With no people configured, it's a person step anyone does.
- **Taking a step's role from its last holder is refused,** person or agent, naming the role and every step that
  names it. Give the role to someone else in the same change, as above, or change the steps.
- **A merge that leaves a role a step names with two holders, or with none,** say one branch names it while another
  gives it to a second agent or takes it from its last holder, is a conflict.

A role no step names can be held by any number of agents and people. Agents answering a role's questions is still to
come: questions and cues for a role go to the people who hold it, and `troupe status` lists only them.

## See what's yours

`troupe status` names who holds the role each open question and cue waits for, and lists the ones for roles you hold
first, marked `→`. You hold a role when your identity is one of the `emails` of a person whose `roles` name it:

```console
$ troupe status
→ 01JD6a2b  release  step sign-off asks qa (held by you, ada): "Ship 2.1?"
  01JD9c4d  review  step confirm asks director (held by ada): "Keep the v1 flag?"
```

- **Nothing is hidden.** Roles are advisory, so every open question and landing conflict is listed, whoever holds
  it.
  `troupe status --mine` lists only yours, or says `Nothing waits for you.`
- **A role nobody holds** says so: `asks qa (nobody holds qa)`.
- **With no people configured,** whoever runs troupe holds `director` and no other role, so questions and landing conflicts
  for `director` are yours, and read as they did before people existed. A person's step is anyone's to do, so it's
  yours too, and `--mine` lists it.
- **`troupe question`** names the holders beside the role it's for, and **`troupe perform`**, `answer` and `resume`
  name them where they stop: `waiting for an answer from qa (held by sam)`.
- **`--json`** gives each question and cue `holders` (handles, in order) and `yours`, and the result `you`, the handle
  of the person you are, when you are one.

## Answer for a role you don't hold

A role's holders are the ones asked, but anyone may answer in their place, as long as they say so. With `sam`
holding `qa`, ada answering a question for `qa` is refused, naming the role and who holds it, and nothing is
recorded:

```console
$ troupe answer 01JD6a2b yes --reason "tested it on staging"
troupe: 01JD6a2b is for qa (held by sam); you don't hold qa.
  Add --override to answer anyway: roles say whom to ask, and anyone may answer in their place, recorded as an
  override.
```

With `--override`, the answer is recorded:

```console
$ troupe answer 01JD6a2b yes --reason "tested it on staging" --override
```

A role nobody holds is refused the same way, saying `nobody holds qa`, and an identity no person lists holds no role, so it
always needs `--override` once people are listed. `--rehearse` makes the same check. An agent can't answer for a
role, with or without `--override`. A landing that conflicts is different: it waits for `director`, but anyone may
settle it with `troupe accept` or `troupe discard`, with no `--override`, and troupe records whether they hold
`director`.

Each answer, and each settling of a landing conflict, records the role and whether the person who gave it held it (`holder`), beside
the person their identity matched ([Lineage](../the-company/lineage.md#what-lineage-says)). Status and logs say an
override plainly:

```text
answered yes by ada@example.com (person ada), for qa, as an override, at 2026-12-18T10:42:00.000Z: tested it on staging
```

## Do a step for a role

A flow's step whose `performer` is a role only people hold is a person's step: troupe stops at it, on a branch of its
own, and tells the role's holders where to go. Whoever holds the role does the work and finishes it with
`troupe done`, picking its exit; someone who doesn't hold it can, with `--override`, recorded as not holding it, as
for an answer. [Do a step yourself](do-a-step-yourself.md) walks through one.

## Who you are, today

troupe records the raw identity of whoever acts, from the first of these that answers:

1. `TROUPE_ACTOR`, set to `human:<id>` or `agent:<id>`;
2. your git `user.email`;
3. your login name on the computer.

If none answers, or one is set but can't be used cleanly, the command fails rather than guessing. See
[Lineage](../the-company/lineage.md#who-the-actor-is). That identity is a person when it's an email someone in
`.troupe/people/` lists; a login name never is, so on a computer with no git email, set
`TROUPE_ACTOR=human:<email>`. Lineage records the person each event's identity matched when it was recorded, or
`none` ([Lineage](../the-company/lineage.md#what-lineage-says)), and status and logs show it beside the id.
