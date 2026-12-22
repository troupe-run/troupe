---
title: Walk a flow through every cue
description: One flow that waits, asks, watches a pull request and conflicts as it lands, performed from start to finish.
status: written
prerelease: true
---

A performance that waits stops at a [cue](../prompt-book/glossary.md): a time a wait is due, a question for a role,
a pull request it waits on, or a landing that conflicts with your files. This page builds one flow that stops at each of them and carries it through to
the end, showing what troupe prints at each stop. [Build a flow](build-a-flow.md) says what each step can do.

The actors run on the scripted runner, which plays a script instead of running an agent. It comes with troupe, so
the walkthrough needs no account and no model. Allow the local stage first, as
[your first performance](../opening-night/first-performance.md#allow-the-local-stage-once) shows, if this shell
doesn't have it.

## Set up the theatre

Start in a new git repository:

```sh
mkdir troupe-cues
cd troupe-cues
git init
troupe init
```

Save three files in it. `writer` writes `CHANGES.md`, and sets its output `settle`: how long its change needs before
anyone checks it.

```yaml title="writer.yaml"
runner: scripted
options:
  script:
    steps:
      - event: {type: init, runner: {name: scripted, version: 0.1.0}, tools: [Write, Output]}
      - writeFile: {path: CHANGES.md, content: "Faster start-up.\n"}
      - tool: {name: Output, input: {name: settle, value: 10m}}
      - event: {type: result, status: ok, message: wrote CHANGES.md}
outputs:
  settle:
    type: duration
    description: How long the change needs before it's checked.
effects:
  write: [CHANGES.md]
expect: []
```

`reviewer` reads `writer`'s step with the `Steps` tool, then waits mid-step for its build with `wait`, which its
`tools` lets it call. Then it writes `REVIEW.md`.

```yaml title="reviewer.yaml"
runner: scripted
options:
  script:
    steps:
      - event: {type: init, runner: {name: scripted, version: 0.1.0}, tools: [Write, Steps, wait]}
      - tool: {name: Steps, input: {step: write}}
      - tool: {name: wait, input: {for: 15m}}
      - writeFile: {path: REVIEW.md, content: "Looks right.\n"}
      - event: {type: result, status: ok, message: wrote REVIEW.md}
tools: [wait]
effects:
  write: [REVIEW.md]
expect: [REVIEW.md]
```

The flow, `release`, takes the number of a pull request as its input. Its steps are a map by id, starting at `write`,
and each step's `next` names the step after it. It runs `writer`, waits as long as `writer` says, asks `director`
whether to ship, waits for the pull request to merge, then runs `reviewer`. `review` has no `next`, so its work lands
when it's done:

```yaml title="release.yaml"
inputs:
  pr:
    type: number
start: write
steps:
  write:
    performer: writer
    next: settle
  settle:
    tool: wait
    with:
      for: {step: write, output: settle}
    next: confirm
  confirm:
    tool: ask
    with:
      headline: Ship the writer's change?
      synopsis: writer wrote CHANGES.md.
      answer:
        type: choice
        options:
          - label: ship
          - label: hold
      recommendation:
        answer: ship
        rationale: it's one line
    next: merge
  merge:
    tool: wait-for
    with:
      source: github
      repo: octo-org/my-app
      pr: {input: pr}
      transition: merged
    next: review
  review:
    performer: reviewer
```

Set all three in config, and commit:

```sh
troupe config set actors.writer=@writer.yaml actors.reviewer=@reviewer.yaml flows.release=@release.yaml
git add .
git commit -m 'Add a theatre that uses every cue'
```

## A wait for an earlier step's output

Perform the flow, giving it the pull request's number:

```sh
troupe perform release --input pr=12
```

`writer` runs and sets `settle` to 10 minutes. The step `settle` takes its `for` from that output, so the flow waits
10 minutes, and `troupe perform` stops with exit 4: waiting, not failed.

```text
performance 3f2a9c1e-5b7d-4e8f-9a0b-1c2d3e4f5a6b: step settle (wait): waiting until 10:10; `troupe resume 3f2a9c1e` carries it on
troupe: step settle (wait): waiting until 10:10.
```

`<performance>` below is the id it prints, or its first 8 characters. `troupe status` shows where it is:

```sh
troupe status
```

```text
3f2a9c1e-5b7d-4e8f-9a0b-1c2d3e4f5a6b  release  step settle (wait): waiting until 10:10
```

Once it's due, `troupe resume <performance>` carries it on. To carry it on now, say why:

```sh
troupe resume <performance> --now --reason "The change is small"
```

The flow moves on to its question, and stops again with exit 4:

```text
performance 3f2a9c1e-5b7d-4e8f-9a0b-1c2d3e4f5a6b: step confirm (ask): waiting for an answer from director
  Ship the writer's change?
  see it whole: troupe question 3f2a9c1e
  answer it:    troupe answer 3f2a9c1e <value> --reason TEXT
```

## A question

`troupe question` shows the question whole:

```sh
troupe question <performance>
```

```text
Ship the writer's change?

writer wrote CHANGES.md.

Answer: one of ship, hold
  ship
  hold
Recommended: ship, because it's one line

For: director (default)
Asked by: flow release, step confirm, at 10:00

Answer it:
  troupe answer 3f2a9c1e --choice LABEL --reason TEXT
  troupe answer 3f2a9c1e --recommended --reason TEXT
```

An answer that isn't one of its options is refused, with exit 1, and the question keeps waiting:

```sh
troupe answer <performance> maybe --reason "Not sure yet"
```

```text
troupe: That answer isn't an option: valid answers are ship, hold.
  fix: Answer with one it takes: troupe answer 3f2a9c1e <value> --reason TEXT (troupe question 3f2a9c1e shows the question).
```

Answer it with one it takes, given as a value, with `--choice`, or with `--recommended` to take the recommendation:

```sh
troupe answer <performance> ship --reason "It's one line"
```

The flow carries on to the step `merge`, which asks GitHub about the pull request. It's still open, so the flow
stops with exit 4:

```text
performance 3f2a9c1e-5b7d-4e8f-9a0b-1c2d3e4f5a6b: step merge (wait-for): waiting for PR #12 to merge (open, checked 10:00); `troupe resume 3f2a9c1e` checks it again
```

## A pull request

While the flow waits, `troupe diff` shows its work so far: `writer`'s change, which isn't in your files yet.

```sh
troupe diff <performance>
```

```text
diff --git a/CHANGES.md b/CHANGES.md
new file mode 100644
--- /dev/null
+++ b/CHANGES.md
@@ -0,0 +1 @@
+Faster start-up.
```

troupe doesn't watch the pull request. Each `troupe resume` asks GitHub once, and is refused, with exit 1, while it
hasn't merged:

```sh
troupe resume <performance>
```

```text
troupe: Performance 3f2a9c1e-5b7d-4e8f-9a0b-1c2d3e4f5a6b is paused at step merge, wait-for: still waiting for PR #12 to merge (open, checked 10:05 UTC).
  fix: troupe status shows the last check; troupe resume 3f2a9c1e checks it again later; troupe discard 3f2a9c1e ends it.
```

Merge the pull request, then resume again:

```sh
troupe resume <performance>
```

This time troupe sees it merged, and the flow runs `reviewer`.

## An agent's own wait

`reviewer` reads `writer`'s step with `Steps`, as an agent would before starting. Then it waits for its build:
its run pauses, and the flow with it, with exit 4. That resume printed, among its lines:

```text
troupe: step review: run 7c41d2e0-8a9b-4c3d-b2e1-f0a9b8c7d6e5 starting; follow it from another terminal with `troupe logs 7c41d2e0 --follow`
     2 2026-12-14T10:40:00.000Z tool_result: ok write (#1): performer writer, succeeded, exit done, changes went-on
troupe: step review: reviewer called wait: waiting until 10:55.
```

While it waits, save a `CHANGES.md` of your own in the theatre, beside your other files:

```markdown title="CHANGES.md"
Slower start-up.
```

Then cut its wait short, as for the wait step:

```sh
troupe resume <performance> --now --reason "The build passed"
```

The same run carries on where it stopped, and writes `REVIEW.md`. Then the flow lands, and your `CHANGES.md` is in
the way:

```text
performance 3f2a9c1e-5b7d-4e8f-9a0b-1c2d3e4f5a6b: run 7c41d2e0-8a9b-4c3d-b2e1-f0a9b8c7d6e5 succeeded
performance 3f2a9c1e-5b7d-4e8f-9a0b-1c2d3e4f5a6b: the landing conflicts in CHANGES.md: troupe accept 3f2a9c1e once it applies, or troupe discard 3f2a9c1e
```

## A landing that conflicts

`review` has no `next`, so once `reviewer` is done the flow lands: troupe's
[landing check](../the-company/approvals-and-decisions.md#the-landing-check) applies the whole flow's work to your
files, all or nothing. But you saved your own `CHANGES.md` while the flow waited, and the flow's work adds one too.
So nothing is applied, the flow waits for `director`, and the resume exits 4. `troupe status` names the file:

```sh
troupe status
```

```text
3f2a9c1e-5b7d-4e8f-9a0b-1c2d3e4f5a6b  release  waiting for director: the landing conflicts in CHANGES.md
```

Anyone may settle it: `troupe accept` once the work applies, or `troupe discard` to throw it away. Remove your own
`CHANGES.md`, see the flow's work, and keep it. `troupe accept` names the run that held the flow's work, `reviewer`'s:

```sh
git clean -f CHANGES.md
troupe diff <performance>
troupe accept <performance>
```

```text
run 7c41d2e0-8a9b-4c3d-b2e1-f0a9b8c7d6e5 accepted, unstaged:
  CHANGES.md
  REVIEW.md
```

The lineage keeps every stop. `troupe logs` shows the wait cut short and why, the question and its answer, each time
GitHub was asked about the pull request and what it said, the landing's conflict, and who settled it:

```sh
troupe logs <performance>
```

Both files are now in the theatre, unstaged. Commit them as you would your own:

```sh
git add CHANGES.md REVIEW.md
git commit -m 'Faster start-up'
```

## Stop a performance instead

`troupe discard` ends a performance wherever it waits, and removes its work: the worktrees of its runs. Perform the flow again, and discard it at
its first wait:

```sh
troupe perform release --input pr=12
troupe discard <performance>
```

```text
troupe: discarding removes files, not git state: any branches, tags, stashes, config or hooks the run made are still there (troupe status shows what it saw change).
```

```sh
troupe status
```

```text
5378a22f-27e5-485e-9fc7-38bed341292a  release  rejected at step settle
```

## With a real pull request

The flow's `wait-for` step asks GitHub. To run it for real:

- **Name your repository** in the step's `repo`, in place of `octo-org/my-app`, and give a pull request's number in
  it to `--input pr=`.
- **Give the source a token.** If you've run `gh auth login`, there's nothing to do. Otherwise set `GITHUB_TOKEN`.
  [Watch GitHub for a flow](sources.md) says how, and how to point it at GitHub Enterprise.

troupe's own docs check runs every command on this page as it's written, on Linux, macOS and Windows, with a stand-in
for GitHub's API in place of GitHub.
