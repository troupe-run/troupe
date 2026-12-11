# Proposal: wait-for, a run waits for a pull request transition

Issue: troupe-run/troupe#657, slice 12 of 0.6.0 ("Cues", under #641). The rules were decided by the owner on
2026-12-05: [#641 scoping question 11, part 1](https://github.com/troupe-run/troupe/issues/641#issuecomment-7432246439).
It builds on #647 (`pause-and-resume`: tool steps, `Run.Paused`, `troupe resume`), #652 (`question-timeouts`: a
time limit through layers, `onTimeout: fail`), #653 (`runner-resume`: pausing tools mid-step), #656
(`signal-sources`: the source contract and the GitHub source), #649 (`step-references`: `{step, output}`), #654
(`mid-step-ask`: an error result, a shaped pausing input, the actor layer) and #655 (`claude-code-resume`).

## Why

A flow can wait for a time or a person, but not for something that happens outside troupe. "Open a pull request,
then carry on once it's merged" needs a person to watch GitHub and resume by hand at the right moment. #656 built a
way to ask a source "has it happened yet?"; nothing calls it. This slice is `wait-for`, the fourth tool: the run
pauses on a pull request's transition, and `troupe resume` checks it and carries on once troupe sees it happened.

## What Changes

- **`wait-for` becomes available**, as a flow's tool step and mid-step for an actor whose `tools` list it. Its inputs
  are `source` (a source troupe knows: `github`), `pr` (the pull request's number), `transition` (`opened`, `ready`,
  `blocked`, `merged` or `closed`) and an optional `repo` (`owner/name`; the theatre's `origin` remote otherwise).
  `pr` may be a reference, such as `{step: write, output: pr}`.
- **It's checked when its step starts, and once on each `troupe resume`**, never in the background.
  - Already happened: the step carries on at once, and the next step starts.
  - Not yet: `perform` exits 4, and status shows `step 2/3 wait-for: waiting for PR #12 to merge (open, checked
    10:42)`. Mid-step: `step 1/2 writer called wait-for: …`.
  - `troupe resume` checks once. Still not happened: it's refused, `performance.still-waiting`, "still waiting for
    PR #12 to merge (open, checked 10:42)". Happened: it carries on.
  - `troupe status` and `troupe logs` show the last check from the record, never calling the source.
  - `--now` is refused: there's nothing to cut short.
- **Each answer the source gives is recorded** as `Run.Observed`, by a `system` actor naming the source and the
  machine (`github@<host>`), with the subject, the transition, the pull request's state and, once reached, what
  happened, when and who did it. This is the glossary's "a change troupe observed, such as a merge". (Recording a
  "not yet" answer was put to the owner as #657 question 1, who chose recording every check on 2026-12-10.)
- **The output is typed**: `pr`, `repo`, `transition`, `at` (when it happened), `by` (who did it, when the host
  names someone) and `reasons` (for `blocked`). The next step's brief says it: "PR #12 merged by ada at 10:31".
- **A time limit**: `timeout` and `onTimeout` beside `tool: wait-for`, resolved through layers as a question's are
  (#652). Past the deadline, a resume that still finds it hasn't happened fails the step (`wait-for.timed-out`).
  `onTimeout: recommendation` is refused for `wait-for`, which has nothing to recommend. A transition seen at a
  resume after the deadline still carries on.
- **Errors**: an unknown source is refused when the flow or actor is set, and is an error result to an agent. A pull
  request that doesn't exist (or a repository the source can't find) fails the flow's step, or is an error result
  to an agent, who carries on. A source that can't be reached or refuses the credential doesn't fail anything when
  the step starts: the step waits with a notice, and resume checks again.
- **Docs**: build-a-flow ("Wait for a pull request"), the CLI reference (status, resume), the events reference
  (`Run.Observed`) and the glossary (`system` actor's observations, `wait-for`).

Out of scope: triggers (an event starting a performance), CI checks and new issues (a follow-up Feature); polling
in the background (#63).

## Capabilities

### New Capabilities

- `wait-for`: the tool: its inputs, when it's checked, its output and brief, its time limit, its errors, the
  observation it records (`Run.Observed`, by the source's `system` actor) and how status and logs show it.

### Modified Capabilities

- `tools`: all four tool names are available; `wait-for` is declared in the contract's shape, and can be called
  mid-step.
- `pauses`: a new cue kind, an outside event, that resume checks rather than times; `--now` refused for it; status
  and logs show its last check.
- `actors`: `tools: [wait-for]` is accepted.

## Impact

- `protocol/`: `events/run-observed.schema.json` (new); `events/run-paused.schema.json` (the event cue);
  `client/status-result`, `client/run`, `client/perform-update`, `client/logs-*` (the event cue, the logged
  observation); `config/flow.schema.json` (`timeout`, `onTimeout` on a wait-for step), `config/actor.schema.json`
  and `config/theatre.schema.json` (a `waitFor` group each: owner question 2, A, 2026-12-10; design D9);
  `error/performance.schema.json` (`performance.still-waiting`), the notice catalogue (`wait-for.timed-out`,
  `wait-for.not-checked`, `wait-for.no-such-pr`).
- `packages/troupe`: `core/tools/wait-for.json` and `core/tools/wait_for.py`; `core/tools/cues.py` (`EventCue`);
  `core/tools/running.py` (an observing tool's check before start and resume); `core/sources/` (a checker the
  session carries); `core/runs/` (tool steps, mid-step parts, the paused phase's resume, the aggregate's
  `observe`, status, logs, briefs); the CLI's status, resume and logs lines.
- `packages/troupe-plugin-sdk`: nothing new; `wait-for`'s mid-step inputs are typed fields the SDK already checks.
- New spec, so troupe-run/infrastructure's `oob/troupe-spec-purposes.json` gains the `wait-for` Purpose in a pull
  request merged after this one.
