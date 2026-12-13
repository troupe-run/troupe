# Proposal

## Why

#673 (owner decision, 2026-12-05: in 0.6.0, "Cues"): `troupe perform <flow> --rehearse` should show what every step of
a flow using every cue would do, as it shows an actor's step, and record, ask and call nothing. Today a rehearsal lists
each tool step's tool and written inputs, but leaves out what the step resolves only as it starts. That's an ask's
role and time limit, and a wait-for's time limit, source endpoint and repository. It also shows an ask's answer type as
`None`. Nothing tests that a rehearsal of such a flow records no event, raises no question and makes no source call,
or that the refusals it catches carry a real perform's codes.

## What Changes

- A rehearsed tool step shows what it would resolve as it starts, without starting it:
  - its step `id`, when it has one;
  - an `ask`: the role it would go to, with where that came from (`step`, `theatre` or `default`), and its time limit
    through the layers (timeout and onTimeout, each with its source), or none;
  - a `wait-for`: the source, its endpoint with where that came from, the repository it would ask about (the step's
    `repo`, or the theatre's `origin` remote) and its time limit, or none. When the repository can't be named, or the
    source's settings can't be read, the rehearsal shows the notice the step would fail or pause with, with the same
    code (`wait-for.no-such-pr`, `wait-for.not-checked`). It never asks the source, and never asks `gh` for a token.
- The CLI shows those lines under each tool step, and an ask's answer as its type (`answer yes-no`), not `None`.
- perform-result's protocol schema and the client message gain the new fields, all optional except as the tool
  requires (`to` for an ask; `source` for a wait-for).
- Tests: an in-process rehearsal of a flow using `wait`, `wait-until`, `ask`, `wait-for`, a flow input and a step
  reference shows each step and records no event, raises no question and makes no source call; an end-to-end CLI test
  does the same against a GitHub stand-in that must see no request; each refusal a rehearsal catches (a bad reference,
  a malformed tool input, an unknown source, an input out of bounds, a missing input) is refused by `perform` and by
  `perform --rehearse` with the same code; and an actor-only rehearsal's data and output are unchanged from main
  (differential against output captured on main).
- Specs and docs follow: tools, questions and wait-for say what a rehearsal shows; the CLI reference and "Build a
  flow" show it.

Not in scope: an actor step's run limits in a rehearsal (they'd change actor-only output, which #673 binds to stay
the same; a follow-up issue if wanted), and checking the source's credential (it can call `gh`).

## Capabilities

### New Capabilities

(none)

### Modified Capabilities

- `tools`: "Rehearsing a flow shows its tool steps" says each tool step shows what it would resolve as it starts,
  shows its step id, and that a rehearsal records no event, raises no question and calls no source; refusals keep
  perform's codes.
- `questions`: a rehearsed ask step shows its role and time limit as they'd resolve.
- `wait-for`: a rehearsed wait-for shows its source, endpoint, repository and time limit, and the notice it would
  fail or pause with, without asking the source.

## Impact

- `packages/troupe/src/troupe/core/runs/rehearsals.py`, `core/client/messages.py`, `cli/commands.py`.
- `protocol/schemas/client/perform-result.schema.json` and its packaged copy: new optional fields on a rehearsal
  (additive; pre-1.0).
- Tests in `packages/troupe/tests/unit/` and `packages/troupe/tests/integration/`.
- Docs: `docs/prompt-book/cli.md`, `docs/stagecraft/build-a-flow.md`. #672 (a stagecraft page) runs in parallel and
  may show `--rehearse`: the coordinator is told the output format once this is pushed.
