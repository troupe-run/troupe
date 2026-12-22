---
title: Read the lineage
description: Following the record.
status: written
prerelease: true
---

Every event troupe records carries its [lineage](../the-company/lineage.md): who, through what, when, why, and as
part of what. This page shows how to answer questions about runs from it today, including who chose each
[approval](../the-company/approvals-and-decisions.md)'s exit that let a flow's work land, in which role, which person
they were, and whether they held that [role](../the-company/roles-and-actors.md).

## Who ran this, and on what?

```sh
troupe status <run>
```

`troupe status` with a run's id, or its first 8 characters, shows the run: its performance, its actor, who started it, its runner,
its stage, its state, its outcome and error, what the audit of its changes found, how many events it has, its times,
and references to its transcript and standard error. Without an id, it lists the most recent performances, newest first, each with its run. A
run whose `troupe perform` was killed before it recorded an end shows as `interrupted`
([A run's state](../the-company/performances-and-runs.md#a-runs-state)).

## What happened, in order?

```sh
troupe logs <run>
```

`troupe logs` shows each of a run's events in order, with when troupe recorded it, then the run's outcome, what
its audit found, its exit, and how its work landed. Add `--follow` to keep watching until the run ends.

## Who let its work through?

`troupe status <performance>` shows each step's exit, with who chose it, in which role, and why, and how its work
landed: troupe's landing check, `clean`, or a conflict with its files and who settled it. An answer from someone who
didn't hold the role says so: `answered keep by ada@example.com (person ada) for qa, as an override`. troupe's own
landing shows as `core@<host>`, troupe acting by itself. In the event files, the event that landed the work carries
the approvals in its lineage's `approvals`: every exit chosen on its path, each with `holder` saying whether its actor
held the role, then troupe's landing outcome.

## Which person was it?

Once your theatre lists [people](configure-roles.md), status and logs follow each person's id with the person it
matched when it was recorded:

```text
  started by: ada@personal.dev (person ada) at 2026-12-19T09:14:02.000Z
  answered keep by bob@example.com (no person) as director at 2026-12-19T09:20:11.000Z
```

`(no person)` means people were listed and nobody's emails held that id, such as an OS login name or a colleague not
yet added. Before any people are listed, status shows the id alone. The person is recorded with the event, so a later
change to people doesn't change what an earlier event says ([Lineage](../the-company/lineage.md#the-person-is-who-they-were-then)).

## The whole record

Add `--json` to either command to get its answer in full, in the shape troupe's
[client protocol](https://github.com/troupe-run/troupe/tree/main/protocol/schemas/client/) gives it, for a script or
another tool to read. `troupe status <run> --json` includes who started the run (`startedBy`, with where their id
came from) and its `stage`: whether troupe could enforce what the actor touched and, if it couldn't, the policy
setting that let it run anyway.

```sh
troupe status <run> --json
```

Each event's full lineage is in the event files themselves, in `.troupe/events/`, one JSON record per line. There,
every event of a run carries the same `change` id, so you can tell what one command caused, and each event's `cause`
says whether the command made it directly or it was recorded in reaction to another event. Every event of a run, and
of the performance it's part of, names that performance in its `performance`, so you can gather everything one
`troupe perform` led to, including an answer given later. No command shows that part yet.

## In git

The history is text in `.troupe/events/`, one event per line, committed with the rest of your theatre. So git's own
tools work on it too: `git log .troupe/events/` shows when each part of the history was committed, and by whom.
