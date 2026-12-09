# Proposal: runner-resume, an agent pauses mid-step and carries on with its conversation

Issue: troupe-run/troupe#653, slice 8 of 0.6.0 ("Cues", under #640). It builds on #647 (`pause-and-resume`: tool
steps, `Run.Paused`, `troupe resume`), #648 (`wait-until`) and #651 (`questions`). The rules it follows were decided
by the owner on 2026-12-05: [#640 Q2](https://github.com/troupe-run/troupe/issues/640#issuecomment-7431713992) (the
agent's own conversation carries on), [Q4](https://github.com/troupe-run/troupe/issues/640#issuecomment-7431772013)
(the tools list) and [Q5](https://github.com/troupe-run/troupe/issues/640#issuecomment-7431824218) rule 5 (an agent's
`wait-until` gives a full timestamp with an offset). #654 (mid-step `ask`), #655 (Claude Code's session) and #657
(`wait-for`) are built on it.

## Why

A flow can pause between steps, but an agent can't pause itself. A tester waiting on a build can only spin or give
up, and an agent that needs a decision (#654) has no way to stop and wait for it. #640 Q2 decided the pause carries the
agent's own conversation on, so it doesn't lose its reasoning or pay to re-plan. That needs the runner contract to say
which runners can carry a conversation on, and how a run is started again from one.

## What Changes

- **An actor lists the pausing tools it's offered mid-step**: `tools: [wait, wait-until]` on an actor, or on a flow's
  actor step, whose list replaces the actor's. With no list, it's offered none. A tool name troupe doesn't have is
  refused when the actor or flow is set, and so is one that can't be called mid-step yet (`ask`, `wait-for`), naming
  the tools that can.
- **Only a runner that can resume is offered them.** Listing a tool for an actor whose runner can't resume (in this
  slice, Claude Code) fails `perform` and `perform --rehearse` before anything starts, naming the runner and the tool.
- **The runner contract** (protocol version 0, changed in place) gains:
  - a `resume` capability in the handshake, which troupe offers and a runner that can carry a conversation on
    accepts;
  - in run start, `pausing`: the pausing tools offered, each with its name, description and mid-step inputs, and the
    path of a file the runner writes its conversation to when it pauses;
  - a result whose `status` is `paused`, naming the pausing call (its call id, tool and input);
  - in run start, `resume`: the path of the conversation to carry on from, the pausing call's result, and the `seq`
    the run's events carry on from.
- **A mid-step pause** records `Run.Paused` on the actor's own run, with its cue (a time, as a `wait` step's), the
  call, the conversation (stored as an artifact) and what the paused part of the run used (its transcript, standard
  error, result and time). `perform` exits 4 and says to run `troupe resume`. The run has no end and reaches no gate
  until it carries on.
- **`troupe resume`** works as #647 decided: refused before the cue is due, naming it and `--now`; `--now --reason`
  cuts it short. It starts the runner again for the **same run**, in the same workspace and scratch directory, with
  the conversation and the tool's result (`due`, `resumed`, `early`, as a step's output). The run's events, transcript
  and usage carry on, and the run then ends, reaches its gate and the flow goes on as it would have.
- **The conversation is kept as an artifact**, referenced from `Run.Paused` as a transcript is, and resume stays
  home-only, as #647 decided (owner, 2026-12-07, [on #653](https://github.com/troupe-run/troupe/issues/653#issuecomment-7482711715)).
  Carrying a performance on from another machine is #707.
- **Time paused doesn't count against the run's timeout**: the part after a resume has what the earlier parts left.
- **Mid-step inputs** come from each tool's declaration, which gains a mid-step form. `wait` takes `for` (a
  duration). `wait-until` takes `until`, a full timestamp with an offset: a time of day or a timestamp without an
  offset is an error result naming the form. A `datetime` type can now require an offset (`offset: required`). A malformed call is an error
  result, and the run goes on.
- **The SDK** offers the pausing tools beside the file tools, checks each call, and gives a runner what it needs to
  pause and to carry on. troupe's own runners that hold their conversation (Ollama, OpenAI, Anthropic, mistral.rs)
  use it, and so does the scripted runner, for tests. The conformance checks cover resuming.
- **Status, logs and discard**: a paused actor run shows as `step 1/2 tester called wait: waiting until 14:47`; its log
  shows the call, the pause and the resume; discarding it removes its worktree and scratch directory.
- **Docs**: the actor schema (cast-an-actor), build-a-flow, the runner contract reference and the runner guide, the
  CLI and events references.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `pauses`: an actor's run pauses mid-step on a pausing tool's call and is carried on by `troupe resume` as the same
  run; its timeout, status line, log and discard.
- `client-protocol`: the `logs` result's entries gain an actor's run's pause and resume, as kinds of their own.
- `runner-protocol`: the `resume` capability, run start's `pausing` and `resume`, and the `paused` result.
- `runner-tools`: the pausing tools offered beside the file tools, how a call is checked, and what a pausing call
  does to the turn it's in.
- `plugin-sdk`: the SDK's types for the new contract fields, and its help for pausing and carrying on.
- `actors`: an actor's `tools` list.
- `flows`: an actor step's `tools` list.
- `tools`: which tools can be called mid-step, and their mid-step inputs, declared in the tool contract.
- `value-types`: a `datetime` declaration can require an offset.
- `ollama-runner`, `openai-runner`, `anthropic-runner`, `mistralrs-runner`: each can resume.
- `scripted-runner`: a script can pause on a tool's call and say what it does once carried on.
- `claude-code-runner`: it doesn't accept `resume` until its own slice (#655).

## Impact

- `protocol/`: `runner/initialize`, `runner/run-start`, `runner/run-event` (the result), `events/run-paused` and
  `events/run-resumed` (an actor run's pause), `config/actor` and `config/flow` (`tools`), `client/run`,
  `client/status-result` and `client/perform-update` (a mid-step pause).
- `packages/troupe-plugin-sdk`: `runner.py` (types), `tools.py` (pausing tools), a small module for writing and reading
  a conversation file.
- `packages/troupe`: `core/runners/host.py` (offering `resume`, the paused result, a resumed run's start, the
  remaining timeout), `core/interim.py` (whether a runner can resume), `core/tools/` (mid-step declarations),
  `core/config/` (`tools` checks), `core/runs/` (perform recording a mid-step pause, the flow decider, resume carrying
  an actor's run on, discard), the CLI's status and logs.
- `plugins/runner-ollama`, `runner-openai`, `runner-anthropic`, `runner-mistralrs`, `runner-scripted`: pausing and
  carrying on; `runner-claude-code` is unchanged but for saying it can't resume.
- No spec is added or removed, and no Purpose changes, so troupe-run/infrastructure's `oob/troupe-spec-purposes.json`
  is untouched.
- Out of scope: Claude Code's session (#655), mid-step `ask` (#654) and `wait-for` (#657), each its own slice.
