---
title: Configure roles and people
description: Declaring the roles in your process, each with what it's for.
status: written
prerelease: true
---

A **role** is a job in your process, such as `qa` or `release-manager`. Questions and approvals are addressed to a
role, never to "the human" or a particular agent, so the process doesn't change when someone else takes the job on.
This page shows how to declare your theatre's roles. Saying who holds each one comes next
([#843](https://github.com/troupe-run/troupe/issues/843)).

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
  where questions and approvals go when nothing names another role. Its built-in description is "Answers the
  questions and approves the work that no other role is asked about." Set `roles.director.description` to describe
  it for your theatre, and unset it (`troupe config unset roles.director`) to go back to the built-in one. Its file,
  `.troupe/roles/director.yaml`, is there only while you override it.
- **`troupe` is reserved.** It's troupe's own automatic approver, which keeps work that applies cleanly
  ([Gates and decisions](../the-company/gates-and-decisions.md)), so config can't declare a role with its name.

## Rename a role

```console
$ troupe config mv roles.qa roles.quality
```

renames the role in one change, and its history follows it, as an actor's does. Moving its file by hand
(`git mv .troupe/roles/qa.yaml .troupe/roles/quality.yaml`) is read as the same rename. `director` is never renamed
to or from: `roles.director` only holds an override of the built-in description.

## Not built yet

Until the rest of roles lands in this release:

- An actor's approvers can name any declared role, such as `approvers: [troupe, qa]`, but only one role after
  `troupe` for now, since a cued role can't pass a gate on yet
  ([Gates and decisions](../the-company/gates-and-decisions.md#who-approves)). Anyone may answer a cue for any role
  until troupe checks who holds it ([#847](https://github.com/troupe-run/troupe/issues/847)).
- Who holds a role is [#843](https://github.com/troupe-run/troupe/issues/843): people, each with a handle, the emails
  that are them and the roles they hold. Until then, whoever runs troupe holds `director`.

## Who you are, today

troupe records the raw identity of whoever acts, from the first of these that answers:

1. `TROUPE_ACTOR`, set to `human:<id>` or `agent:<id>`;
2. your git `user.email`;
3. your login name on the computer.

If none answers, or one is set but can't be used cleanly, the command fails rather than guessing. See
[Lineage](../the-company/lineage.md#who-the-actor-is).
