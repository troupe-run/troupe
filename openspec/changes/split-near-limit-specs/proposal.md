# Proposal

## Why

The size gate refuses a change that grows a file past 49,152 bytes, and the owner's rule is to split a file rather than
give it a `[size.allow]` ceiling (2026-12-13, on #758). Five main specs are at or near that limit on `main`
(c3903ad7): `cli` 49,150 bytes (#595), `quality-check` 49,147 (#743), `claude-code-runner` 48,080, `questions` 47,939
and `anthropic-runner` 45,739 (#772). The next change that adds a requirement to any of them is blocked mid-review and
has to split the spec first, as troupe#759 had to.

## What Changes

- Move 124 requirements, word for word with every scenario, out of the five specs into twelve new ones, each owning a
  part that changes on its own:
  - `cli` → `cli-errors` (7), `init` (9), `status-and-logs` (9); `cli` keeps 15.
  - `quality-check` → `check-scopes` (12), `ci-legs` (11); `quality-check` keeps 19.
  - `claude-code-runner` → `claude-code-events` (17), `claude-code-effects` (8), `claude-code-pausing` (11); it keeps
    23.
  - `questions` → `question-limits` (13), `agent-questions` (11); `questions` keeps 27.
  - `anthropic-runner` → `anthropic-runner-service` (8), `anthropic-runner-failures` (8); it keeps 38.
- Every spec afterwards is under `warn_above` (32,768 bytes); the largest is `anthropic-runner` at 31,685.
- Three requirements change only a citation, to name the spec the requirement they point at now lives in: two in
  `pauses` and one in `questions`.
- The Purposes of `cli`, `quality-check` and `claude-code-runner` stop claiming what moved out of them.
- Citations in code, tests, scripts and workflows (`spec: cli, "<requirement>"`) are pointed at each requirement's
  new spec.
- No behaviour changes, and no `[size.allow]` entry is added.

Out of scope: `runner-protocol` (#475) and `openai-runner` (#477), which are already over the limit with their own
ceilings and issues; and the size gate's optional 10% warning, which is in troupe-run/infrastructure's
`quality_gates.py`.

## Capabilities

### New Capabilities
- `cli-errors`: how the command line renders errors and usage problems, and its exit codes.
- `init`: `troupe init`, with and without an audition.
- `status-and-logs`: `troupe status` and `troupe logs`, their audit, notices, tokens and cost.
- `check-scopes`: the declaration of which paths need which part of the check, and the scoped check.
- `ci-legs`: which CI legs each pull request, push, merge group and `main` run, and the required check.
- `claude-code-events`: how Claude Code's stream-json maps onto run events.
- `claude-code-effects`: how the Claude Code runner applies an actor's effects.
- `claude-code-pausing`: how the Claude Code runner pauses a run and carries it on.
- `question-limits`: a question's time limit and what happens after its deadline.
- `agent-questions`: questions an agent asks mid-step.
- `anthropic-runner-service`: how the Anthropic runner reaches its service and keeps its credential.
- `anthropic-runner-failures`: how the Anthropic runner retries or ends a run on a failed request.

### Modified Capabilities
- `cli`, `quality-check`, `claude-code-runner`, `anthropic-runner`: requirements removed, each moved word for word.
- `questions`: requirements removed, each moved word for word; "The flow decider has an asking phase" cites
  `question-limits` for the limit, where it said "as above".
- `pauses`: "Nothing carries a paused performance on by itself" and "Resume is decided by the flow's decider" cite
  `question-limits` in place of `questions`. Behaviour is unchanged.

## Impact

- Specs only, plus comments and docstrings that cite a moved requirement. No code behaviour or test changes.
- troupe-run/infrastructure: `oob/troupe-spec-purposes.json` gets the twelve new Purposes and the three changed ones,
  in a pull request that merges after this one (the drift job is red in between, which is accepted).
- A change in flight that modifies a moved requirement rebases its delta onto the new spec.
