# Proposal

## Why

`troupe init --audition` defines one actor, `lead`, so a newcomer's first performance shows a single agent, and the
first-run page says running a process "comes later: it needs flows". Flows landed in #553, so the first run can now
show troupe running a process: one step unattended, then a gate for the person (#565; owner decision 2026-11-29, "A
small example flow too").

## What Changes

- `troupe init --audition` keeps `lead` and adds the actor `reviewer` and the flow `review`: `lead`, then `reviewer`.
  `lead`'s step lets troupe pass its work on (`approvers: [troupe, director]` on the step), and `reviewer`'s step waits
  for `director` (`approvers: [director]` on the step). Both actors keep `approvers: [director]` of their own, so
  performing either alone still waits for the person. It's still one recorded config change.
- Every runner the audition supports (claude-code, scripted, ollama, openai, anthropic, mistralrs) gets a `reviewer`
  the way it gets `lead`: the same runner, runtime, model, options, effects and `expect`, with a reviewer's character
  where the runner reads one. The scripted `reviewer` rewrites the file `lead` wrote, so the offline flow has work at
  both steps.
- `troupe init`'s closing text names the actors and the flow, and its perform step is
  `troupe perform review --direction "..."`, with a note on what each step does and that `troupe perform lead` runs
  `lead` alone.
- **BREAKING** (client protocol): the `init` result names `actors` (a list) and the `flow`, replacing `actor`, and its
  perform step names what it performs as `name`, replacing `actor`.
- `docs/opening-night/first-performance.md` performs the flow: `troupe perform review`, following it
  (`troupe status`, `troupe logs <performance> --follow`), its work (`troupe diff <performance>`), the gate
  (`troupe approve` or `troupe reject`) and the lineage (`troupe status <performance>`, `troupe logs <performance>`).
  Performing `lead` alone stays on the page, with dropping the wait. Each runner's section performs the flow. The
  "Define your own actor" example's actor becomes `critic`, since `reviewer` is now the audition's.
- The docs check runs each runner's section end to end against its stand-in, stopping at `reviewer`'s gate and landing
  on approve.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `config`: the audition records one change defining both actors and the flow; every runner's audition has a
  `reviewer`; the scripted `reviewer` rewrites `lead`'s file; every audition actor waits for a person; the flow's
  steps and their approvers.
- `cli`: what `troupe init --audition` defines and prints, and that its printed steps perform the flow to
  `reviewer`'s gate.
- `client-protocol`: the `init` result names the actors and the flow, and its perform step names the flow.
- `user-docs`: the first-run walkthrough performs the flow, follows it, answers its gate and reads its lineage, for
  every runner; performing one actor stays.

## Impact

- Code: `troupe.core.audition` (the reviewer and the flow), `troupe.core.init` and `troupe.cli.init` (the result and
  the printed steps), `troupe.core.client.messages` (`InitResult`, `InitFlow`, `PerformStep`) and the generated
  `init-result` schema.
- Docs: `docs/opening-night/first-performance.md`, and any page or CLI reference text quoting init's output.
- Tests: the init and CLI init suites, the client-message and config-kind tests that build auditions, and the
  first-run docs checks (`test_user_docs_pages_integration.py`).
- Not changed: how flows behave (#124 / #553), and roles beyond `director` (#148).
