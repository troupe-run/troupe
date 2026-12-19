---
title: Read the lineage
description: Following the record.
status: written
prerelease: true
---

Every event troupe records carries its [lineage](../the-company/lineage.md): who, through what, when, why, and as
part of what. This page shows how to answer questions about runs from it today, including who let a run's work
through its [gate](../the-company/gates-and-decisions.md), in which role, and which person they were. Saying whether
they hold that role needs the rest of [roles](../the-company/roles-and-actors.md), which isn't built yet.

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
its audit found, and what happened at its gate. Add `--follow` to keep watching until the run ends.

## Who let its work through?

`troupe status <run>` shows a worktree run's approvers, with where they came from, and each step at its gate: a pass
when troupe couldn't keep the changes, the cue that asked a role, and the answer, with who gave it, in which role, and
why. troupe's own approval shows as `core@<host>`, troupe acting by itself. In the event files, the event that kept
the work carries the approval in its lineage's `approvals`.

## Which person was it?

Once your theatre lists [people](configure-roles.md), status and logs follow each person's id with the person it
matched when it was recorded:

```text
  started by: ada@personal.dev (person ada) at 2026-12-19T09:14:02.000Z
  gate: approved by bob@example.com (no person) as director at 2026-12-19T09:20:11.000Z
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
`troupe perform` led to, including an approval given later. No command shows that part yet.

## In git

The history is text in `.troupe/events/`, one event per line, committed with the rest of your theatre. So git's own
tools work on it too: `git log .troupe/events/` shows when each part of the history was committed, and by whom.

## Still to come

- **Whether an approver holds the role.** An approval records the role its cue was for, such as `qa`, who gave it,
  and the person they matched. Whether they hold that role isn't recorded yet
  ([#847](https://github.com/troupe-run/troupe/issues/847)).
