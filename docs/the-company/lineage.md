---
title: Lineage
description: Who did what, and when.
status: written
prerelease: true
---

Lineage is the record of where each change came from. Every event troupe records carries it, so any part of your
theatre's history can answer: who did this, through what, when, why, as part of what, and with whose approval?

## What lineage says

- **`actor`:** who made the change: a person (`human`) or an agent (`agent`), with an id and where the id came
  from, or troupe acting by itself (`system`), with an id naming troupe's core and the computer it ran on, such as
  `core@build-01`. What troupe sees through a [source](../stagecraft/sources.md), such as a pull request merging, is
  recorded by that source's own `system` actor, such as `github@build-01`, inside the command of the person whose
  `troupe perform` or `troupe resume` made the check. It's never empty. Where nobody can be known, such as a hand edit to a file, it says so explicitly
  (`unknown`) rather than guessing.
- **`actor.person`:** for a person, once your theatre lists [people](../stagecraft/configure-roles.md), who they
  were: the handle of the person whose emails hold the actor's id (`ada@personal.dev` from git → person `ada`), or
  `none` when nobody's do. Someone who matches nobody can still run every command. Before any people are listed,
  there's no `person` at all. An agent never has one.
- **`via`:** the surface it came through: the command line (`cli`), a file, a runner, or the run server.
- **`at`:** when troupe recorded it, in UTC.
- **`reason`:** why, in the actor's own words, when one was given.
- **`change`:** the id of the command that started it. Every event that follows from one command carries the same
  change id, including events recorded in reaction to it, so you can gather everything one command caused.
- **`cause`:** what made it happen: the command itself, or the event it reacted to.
- **`performance`:** the [performance](performances-and-runs.md) the event is part of. Every event of a run, and of
  its performance, names it, whoever recorded it, including an approval or an accept given later. An event that isn't
  part of a performance, such as a config change, has none.
- **`approvals`:** who approved it, and in which role. Only the event that lets a run's work through a
  [gate](gates-and-decisions.md) has one: keeping the work, or, between a [flow](flows.md)'s steps, letting it go on to
  the next step (`Run.ChangesApproved`). It's troupe's own, in role `troupe`, when the changes applied cleanly or a
  flow's step was let through, or a person's, in the role whose cue they answered, when they approved it. Each says
  whether its actor held the role (`holder`): `false` for an approval given with `--override`, `true` for troupe's
  own. A question's answer and a rejection at a gate record the same, beside their role, except troupe's own answer
  after a question's deadline, which records none. It says whether the actor held the role, never what kind of actor
  it is. The event that keeps a performance's work lists, before the gate's approval, the exit each step's run took
  on its way there, in order: the step, its visit, the exit, and who chose it (the agent, with Finish or by
  succeeding, or the person who answered an ask) and when. Every other event's is empty.
- **`vcs`:** the version-control state it was made in: the branch and commit, and for a change made from a file,
  the file and its contents before and after, by hash.
- **`stage`:** for an event a run recorded, the stage the actor ran on, whether troupe could enforce what it
  touched, and if not, the policy setting that allowed it to run.

The [events reference](../prompt-book/events.md#lineage) lists every field, generated from its schema.

## Who the actor is

troupe works out who you are from a chain of sources, in order, and the first that answers wins:

1. **`TROUPE_ACTOR`,** as `human:<id>` or `agent:<id>`, if it's set.
2. **Your git identity:** git's `user.email`, with a repository's own setting winning over the global one, as in
   git.
3. **Your login name** on the computer.

If none answers, the command fails before anything is recorded: troupe never records a guess. A source that finds
something it can't use cleanly fails the command too, rather than passing on to the next source and quietly
recording the wrong person: `TROUPE_ACTOR` set to anything else, or two `user.email` values in one git
configuration. Lineage records which source answered.

When troupe runs an agent, troupe gives it its identity, from the actor it runs. The agent never claims one.

## Large things are referenced, not copied

A run's transcript and its direction can be large, or hold what shouldn't be in git, such
as secrets an actor's tools read. troupe keeps them out of git, in the theatre's own store, and lineage refers to
each by the SHA-256 hash of its contents. The same contents always get the same reference, and reading one checks
it still matches.

## The person is who they were then

troupe works out the person when it records the event, from config as it stands then, and never again. If an email
later moves to someone else, or a person is renamed or removed, events already recorded still name the person they
named, and `troupe status` and `troupe logs` show that. Changing who's listed changes only what's recorded from then
on. So a `troupe config set` that adds you to people records no person on that change; your next command names you.

[Read the lineage](../stagecraft/read-the-lineage.md) shows how to answer questions from it.
