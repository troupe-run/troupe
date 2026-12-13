# Tasks

## 1. Pin what must stay the same, on main's code

- [ ] 1.1 A differential test for actor rehearsals (design D4): rehearse, in-process, an actor, a worktree actor, a
  theatre actor and an actor-only flow of two steps on a fixed theatre, and render each through the CLI's renderer.
  Freeze each result's data and lines as golden values captured from main's code (this branch before any change).
  Verify: the test passes on the unchanged code.
- [ ] 1.2 Parity tests for refusals (spec: tools, "A refusal a rehearsal catches keeps perform's code"): for a
  step-output reference to an undeclared output, a malformed tool input, an unknown wait-for source, a missing flow
  input and an input out of a tool input's bounds, `perform` and `perform --rehearse` are refused with the same code,
  and the store is unchanged. Verify: they pass on the unchanged code (they pin existing behaviour).

## 2. Resolve what a tool step's start would

- [ ] 2.1 Add `id`, `to`, `timeout` and `source` to the rehearsal's protocol schema (both copies) and to
  `messages.Rehearsal`, tool-only as `references` is, with `to` required for an ask and `source` for a wait-for (D5).
  Verify: message and schema tests accept each valid shape and refuse each on an actor step, a missing `to` or
  `source`, and a `to` or `source` on the wrong tool.
- [ ] 2.2 In `runs/rehearsals.py`, resolve an ask's role and limit through `resolve_role` and `Layers.resolve`, and a
  wait-for's limit, source, endpoint, credential reference and repository through the start path's functions. Show
  the notice the step would fail or pause with (D1-D3). Never call the source or `gh`. Verify: unit tests for an ask
  with each role source and with and without a limit. Unit tests for a wait-for with `repo`, with the origin remote,
  with no remote (`wait-for.no-such-pr`, would fail), with a malformed endpoint variable and a malformed credential
  (`wait-for.not-checked`, would pause), with a login tool and no variable (gh not run), and with a limit. A step id is
  shown.
- [ ] 2.3 The CLI shows the new lines under each tool step, and an ask's answer as its type (D6). Verify: CLI unit
  tests for each line, and 1.1's goldens still pass.

## 3. A flow with every cue, end to end

- [ ] 3.1 An in-process test: rehearse a flow of an actor step, `wait` from a flow input, `wait-until`, `ask`,
  `wait-for` and a `wait` from a step reference. Check every step's data, that the store's history is unchanged, that
  no question is open, and that a pinned source checker is never made or called (D7). Verify: it passes, and fails if
  the rehearsal is pointed at the real start path.
- [ ] 3.2 An end-to-end test through troupe's command line, against the GitHub GraphQL stand-in: the same flow's
  `perform --rehearse` prints every step with what it would do, exits 3, and leaves the stand-in with no request and
  `.troupe/events/` byte-identical. Verify: it passes on this machine. CI runs it on Linux, macOS and Windows.

## 4. Specs and docs

- [ ] 4.1 Update `docs/prompt-book/cli.md` (perform `--rehearse`) and `docs/stagecraft/build-a-flow.md` (rehearsing a
  flow with tool steps) to show the new lines. Verify: the docs reference test passes, and the example matches 3.2's
  output.
- [ ] 4.2 The spec deltas (tools, questions, wait-for) match what the tests check. Verify:
  `openspec validate rehearse-every-cue --strict` passes.

## 5. Checking it

- [ ] 5.1 Local mutation, with the slot, on `core/runs/rehearsals.py` (unit tests only). Every surviving mutant on a
  changed line is killed by a test, or answered. Verify: the run's report for the changed lines.
- [ ] 5.2 With the slot, `uv run scripts/check.py` passes (the commit's hook runs it).

## Workflow follow-up

- Tell the coordinator the new `--rehearse` output once pushed (#672 may show it).
- Archive on the branch before merging. The PR says "Closes #673".
