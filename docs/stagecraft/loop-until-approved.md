---
title: Loop until approved
description: A flow whose review sends the work back to its writer until it's approved, and the limit that stops it.
status: written
prerelease: true
---

A step's exit can lead back to an earlier step, so a review can send the work back to its writer until it's right.
This page builds such a flow, goes round the loop, approves it, and then shows what stops a loop that goes on too
long. [Flows](../the-company/flows.md#loops) says how loops work.

The writer runs on the scripted runner, which plays a script instead of running an agent. It comes with troupe, so
the page needs no account and no model. Allow the local stage first, as
[your first performance](../opening-night/first-performance.md#allow-the-local-stage-once) shows, if this shell
doesn't have it.

## Set up the theatre

Start in a new git repository:

```sh
mkdir troupe-loop
cd troupe-loop
git init
troupe init
```

Save two files in it. `writer` writes `POST.md`:

```yaml title="writer.yaml"
runner: scripted
options:
  script:
    steps:
      - event: {type: init, runner: {name: scripted, version: 0.1.0}, tools: [Write]}
      - writeFile: {path: POST.md, content: "Faster start-up.\n"}
      - event: {type: result, status: ok, message: wrote POST.md}
effects:
  write: [POST.md]
expect: []
```

The flow, `post`, runs `writer`, then asks `director` whether to publish. `approve` lands the work; `amend` sends it
back to `write`, which is the loop. `write` allows itself two visits:

```yaml title="post.yaml"
start: write
steps:
  write:
    performer: writer
    visits: 2
    next: review
  review:
    tool: ask
    with:
      headline: Publish the post?
      synopsis: writer wrote POST.md.
      answer:
        type: choice
        options:
          - label: approve
          - label: amend
    next: {approve: land, amend: write}
```

Set both in config, and commit:

```sh
troupe config set actors.writer=@writer.yaml flows.post=@post.yaml
git add .
git commit -m 'Add a flow that loops until approved'
```

The loop has a way out, `approve`, so config takes it. A loop that only `failed` or `timeout` could leave is
refused, naming the loop and the exit to route.

## Rehearse it

```sh
troupe perform post --rehearse
```

Each step's `visits` line says its limit and what set it: `write`'s own `visits`, and troupe's default of 10 for
`review`:

```text
would perform the flow post, 2 steps
start: write
step write: would perform writer
    ...
  exits: done → review, failed → ends failed, timeout → ends timed-out
  visits: at most 2 runs in one performance (set by the step's visits)
step review: would run the tool ask (answer choice: approve, amend, headline Publish the post?, synopsis writer wrote POST.md.)
    to: director (default)
    timeout: none
  exits: amend → write, approve → land, failed → ends failed, timeout → ends timed-out
  visits: at most 10 runs in one performance (troupe's default)
Rehearsal: nothing was started or recorded.
```

## Go round the loop

```sh
troupe perform post
```

`writer` writes `POST.md` in its own worktree, and the flow stops at the question, with exit 4:

```text
troupe: performance 2619f91d-e9a2-4c13-831e-8cbf11a07d37 (post, 2 steps) starting
troupe: step write: run 4ba5d731-ac57-4ed8-9e7a-b129bbf41298 starting; follow it from another terminal with `troupe logs 4ba5d731 --follow`
...
troupe: step review: run 2fcaf515-498f-4993-860a-3b4e4053e246 starting; follow it from another terminal with `troupe logs 2fcaf515 --follow`
troupe: step review (ask): waiting for an answer from director.
```

Send it back:

```sh
troupe answer 2619f91d amend --reason "Say what got faster."
```

`write` runs again, on the work so far, and troupe names its visit. Then `review` asks again:

```text
troupe: step write (visit 2): run 88430382-50c6-409f-b6da-b212d188a6f2 starting; follow it from another terminal with `troupe logs 88430382 --follow`
...
troupe: step review (visit 2): run ac3650eb-1955-4611-a57a-3d839d111f8f starting; follow it from another terminal with `troupe logs ac3650eb --follow`
troupe: step review (ask): waiting for an answer from director.
```

Each run has its own history folder, numbered by the order the runs ran, so `write`'s second visit finds
`.troupe/performance/1-write/` and `2-review/` in its worktree, and a step after it would find `3-write/` too. Each
folder's `step.json` says which visit it was (`"visit": 2` in `3-write/`).

## Approve it

```sh
troupe answer 2619f91d approve --reason "Reads well now."
```

`approve` routes to `land`, so troupe's landing check lands the work, and `POST.md` is in your files:

```text
troupe: run 88430382's changes landed, unstaged: POST.md.
performance 2619f91d-e9a2-4c13-831e-8cbf11a07d37: run ac3650eb-1955-4611-a57a-3d839d111f8f succeeded
```

`troupe status 2619f91d` lists every run, naming each one's visit from the second, `(step write, visit 2)`, with the
exit it took:

```text
run 88430382-50c6-409f-b6da-b212d188a6f2
  performance: 2619f91d-e9a2-4c13-831e-8cbf11a07d37 (step write, visit 2)
  ...
  exit: done on to review
  ...
run ac3650eb-1955-4611-a57a-3d839d111f8f
  performance: 2619f91d-e9a2-4c13-831e-8cbf11a07d37 (step review, visit 2)
  ...
  exit: approve ("Reads well now.") to land
  answered approve by ada@example.com, as director, at 2026-12-23T09:39:12.427Z: Reads well now.
```

In the event files, the event that landed the work lists every exit on the path in its lineage's
`approvals`, each with its visit: `write` visit 1 `done`, `review` visit 1 `amend`, `write` visit 2 `done`, then
`review` visit 2 `approve` ([Read the lineage](read-the-lineage.md)).

## When the loop goes on too long

Every step has a visit limit, so a loop can't go on for ever. `write`'s is 2. Perform the flow again, and answer
`amend` each time `review` asks, with `troupe answer 18db6554 amend --reason "Say what got faster."`. The second
`amend` would be `write`'s third visit, so it doesn't run: `review` exits `failed` instead, and troupe says why:

```text
troupe: Step review chose its exit amend, which goes to step write, but write has already run 2 times in this performance, its visit limit (set by write's visits in the flow post). So write doesn't run again, and review takes its failed exit instead (reason visit-limit).
  fix: To let write run more times, raise its limit: troupe config set flows.post.steps.write.visits <n> (TROUPE_SETTING_STEP_VISITS, 10 unless you set it, still caps it). To send the work somewhere else when the limit stops the loop, route review's failed exit: troupe config set flows.post.steps.review.next.failed <step, discard or stop>. troupe status 18db6554 shows where the performance is now.
```

`review` routes `failed` nowhere, so the performance ends `failed`, with its work held. `troupe status` shows the
stop as `review`'s exit:

```text
run 258a93ef-f0e9-43c4-b11f-c0da5db81135
  performance: 18db6554-1315-4f7b-899b-6eca095342a1 (step review, visit 2)
  ...
  exit: failed (it chose amend, but write had already run 2 times, its visit limit), ending the performance failed
```

Settle the held work as any failed flow's: `troupe accept <performance>` keeps it, and `troupe discard
<performance>` throws it away.

- **To allow more visits**, raise the step's `visits`, or `TROUPE_SETTING_STEP_VISITS` for every step (10 by
  default). The lower of the two wins, so a step's `visits` can only tighten the setting. A performance keeps the
  limits its start recorded, whatever the setting is when it's carried on.
- **To say where the work goes when the limit stops it**, route `review`'s `failed` exit: to a step that escalates,
  say, or to `discard`. If that step is past its own limit too, the performance ends `failed`.
