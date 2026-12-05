# Proposal: tool steps, and a performance that pauses and resumes

Issue: troupe-run/troupe#647, slice 2 of 0.6.0 ("Cues", under #640). It builds on #646's typed values
(`value-types`). The rules were decided by the owner on 2026-12-05, on #640:
[Q1](https://github.com/troupe-run/troupe/issues/640#issuecomment-7431690022) (every pause ends the command),
[Q3](https://github.com/troupe-run/troupe/issues/640#issuecomment-7431740203) (a tool step's output is its brief),
[Q4](https://github.com/troupe-run/troupe/issues/640#issuecomment-7431772013) (the four tools),
[Q5](https://github.com/troupe-run/troupe/issues/640#issuecomment-7431824218) (the time rules) and
[Q6](https://github.com/troupe-run/troupe/issues/640#issuecomment-7431858866) (cue and waiting).
[Q11](https://github.com/troupe-run/troupe/issues/640#issuecomment-7432246824) later added references between
steps on top of Q3; they're #649's, not this slice's: a tool step's output is still its brief.

## Why

Every step of a flow is an agent today, and a performance only ever stops at a gate. 0.6.0's cues (a time, an
answer, an outside event) all need the same two things first: a step that troupe runs itself, with a declared
contract, and a performance that can stop, record what it waits for, and be carried on later. `wait` is the
simplest cue, so it proves both before `wait-until`, `ask` and `wait-for` build on them.

## What Changes

- **The tool contract.** A published schema, `protocol/schemas/tool/declaration.schema.json`, says how a tool
  declares its name, a description, its typed inputs and outputs (as #646's type declarations) and whether it
  pauses. The 0.6.0 tools are built in, each declared in that shape as data a plugin's tool will use later.
- **Tool steps.** A flow's step names exactly one of `actor` or `tool`; a tool step's inputs go in `with`. When a
  flow is set or swept, a tool step is checked against its tool's declaration: an unknown input, a missing one or a
  malformed value is refused, naming the step, the field and what's valid.
- **The four tool names.** `wait`, `wait-until`, `ask` and `wait-for`; any other name is refused, naming the four.
  This slice builds `wait` alone, and a step naming one of the other three is refused as not available yet.
- **A tool step is a run** troupe runs itself, with no runner, stage or worktree: its own stream, from
  `Run.Started` (naming the tool and its inputs, not an actor) to `Run.Ended` (with its typed output). It changes no
  files, so it reaches no gate. Its output is its brief for the next step, and is saved as JSON beside the brief
  under `.troupe/performance/<n>-<tool>/`.
- **A tool step passes the work through** (owner, 2026-12-05), so a flow may end with tool steps. A step's gate
  happens at its end, before the next step starts. The work lands at the flow's end on its **last actor step's
  run**: approving that step before tool steps means "keep it when the flow ends", and troupe applies it once the
  flow's last step ends, checking again and passing a conflict to `director`. This partly reverses troupe#124's
  question 4 decision (and its follow-up) and question 5's item 4.
- **Pausing.** A tool that pauses records `Run.Paused` with its cue: for `wait`, the absolute instant it's due.
  `perform` then exits 4 (`WAITING`) straight away. Nothing wakes a paused performance by itself until the house.
- **`troupe resume <perf>`** carries a paused performance on in the foreground, printing and exiting as `perform`
  does. Before it's due it's refused, naming the time and `--now`. `--now --reason "…"` cuts the wait short. Both
  record `Run.Resumed`, with who resumed it, then the tool run's end, and the rest of the flow runs with config as it
  was at the performance's start. `--rehearse` checks and runs nothing. It works only in the performance's home.
- **Discarding a paused performance** throws its work away, ends the paused run `cancelled` and the performance
  `rejected`.
- **`wait`** takes `for`, a duration (`90s`, `10m`, `1h30m`, `2d`), with no upper limit.
- **Status and logs.** A waiting performance shows its cue: `step 2/3 wait: waiting until 14:32`, or
  `due since 14:32` once it's due. A tool run is listed by its tool where an actor run shows its actor. Logs show
  the pause and the resume.
- **The flow decider** gains the paused phase and the resume command, as its other phases and commands are
  decided (#124 D10's convention), not as checks beside it.
- **BREAKING** (protocol, pre-1.0 rule in `contributing/releasing.md`): new events `Run.Paused` and `Run.Resumed`;
  `Run.Started` and `Run.Ended` gain a tool run's form; a run summary's state gains `waiting` and a tool run's form;
  a waiting performance's summary carries its cue; the flow file's step gains `tool` and `with`; new client messages
  for `resume`; new error codes. Records an older troupe wrote still read, since nothing they hold changes meaning.
- **Docs:** flows and build-a-flow, the glossary (cue and waiting), the CLI reference and the events reference.

## Capabilities

### New Capabilities

- `tools`: the tool contract, the four tool names, tool steps in a flow (how they're written and checked), a tool
  step as a run with no runner, its output as the next step's brief, and the `wait` tool.
- `pauses`: a performance pausing on a cue, `perform` exiting 4, `troupe resume` with its refusal before it's due
  and `--now`, and how status and logs show a waiting performance.

### Modified Capabilities

- `flows`: a step names an actor or a tool; a tool step reaches no gate and passes the work on; a step's gate is part
  of the step; the landing is the last actor step's gate, kept at the flow's end and checked again there; the flow
  decider's phases and commands gain the paused phase and resume.
- `runs`: a run's start records an actor or a tool; a run's state gains `waiting`; a run approved to keep at the end
  is settled only at the landing.
- `client-protocol`: a run summary carries a tool run's form and its pause.
- `user-docs`: the glossary's cue and waiting entries.

## Impact

- `protocol/`: `schemas/tool/declaration.schema.json` (new); `events/run-paused` and `events/run-resumed` (new);
  `events/run-started`, `events/run-ended`; `client/run`, `client/status-result`, `client/perform-update`,
  `client/perform-result`, `client/resume-request` and `client/resume-result` (new); `config/flow`; error codes.
  The protocol's next release is a minor bump.
- `packages/troupe`: `tzdata` joins its dependencies (value-types design D9); a tools module (registry, the `wait` declaration, running a tool step); the run aggregate and
  projections; the flow decider (`core/runs/flow.py`); perform's driver; a resume handler beside approve's carry-on;
  config's flow checks; status, logs and the CLI's `resume` command.
- New specs, so troupe-run/infrastructure's `oob/troupe-spec-purposes.json` gains `tools`' and `pauses`' Purposes in
  a pull request merged after this one.
- Out of scope: `wait-until` (its own slice), references between steps (#649), questions (`ask`), agents pausing
  mid-step, `wait-for`, and the house waking a performance by itself (#63).
