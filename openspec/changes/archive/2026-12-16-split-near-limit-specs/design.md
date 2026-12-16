# Design

## Context

See proposal.md for why. The size gate (`quality-gates.toml`, `[size]`) refuses a file over `block_above` (49,152
bytes) that is new or has grown, unless `[size.allow]` gives it a ceiling; the owner's direction is never to add one
for these. `openspec/changes/archive/2026-12-06-split-config-spec` split the config spec the same way, and this change
follows its pattern: a move is a REMOVED requirement in the old spec and an ADDED one, with the same name and text, in
the new spec.

## Goals / Non-Goals

**Goals:**
- Leave every spec this change touches under `warn_above` (32,768), so each has room for several changes.
- Give each moved requirement a home that owns that part as it grows.
- Keep every requirement's text, so the move can be checked mechanically.

**Non-Goals:**
- No behaviour change, and no rewording, tightening or splitting of a requirement, beyond the three citations in D4.
- No change to `runner-protocol` (#475) or `openai-runner` (#477). D6 says whether they fit this approach.
- No new capability label, and no change to a label's description (D5).

## Decisions

### D1. Where each spec is cut

Sizes are from a trial archive on a copy of `openspec/`, counting requirements and scenarios.

| Spec | Before | After | Bytes after |
|---|---|---|---|
| `cli` | 40 req, 140 sc, 49,150 B | 15 req, 46 sc | 15,970 |
| `cli-errors` (new) | | 7 req, 23 sc | 7,654 |
| `init` (new) | | 9 req, 39 sc | 14,301 |
| `status-and-logs` (new) | | 9 req, 32 sc | 12,150 |
| `quality-check` | 42 req, 138 sc, 49,147 B | 19 req, 60 sc | 21,676 |
| `check-scopes` (new) | | 12 req, 36 sc | 14,186 |
| `ci-legs` (new) | | 11 req, 42 sc | 14,002 |
| `claude-code-runner` | 59 req, 124 sc, 48,080 B | 23 req, 44 sc | 17,715 |
| `claude-code-events` (new) | | 17 req, 42 sc | 15,948 |
| `claude-code-effects` (new) | | 8 req, 16 sc | 6,812 |
| `claude-code-pausing` (new) | | 11 req, 22 sc | 8,644 |
| `questions` | 51 req, 113 sc, 47,939 B | 27 req, 62 sc | 25,872 |
| `question-limits` (new) | | 13 req, 30 sc | 13,264 |
| `agent-questions` (new) | | 11 req, 21 sc | 9,558 |
| `anthropic-runner` | 54 req, 109 sc, 45,739 B | 38 req, 75 sc | 31,685 |
| `anthropic-runner-service` (new) | | 8 req, 18 sc | 7,754 |
| `anthropic-runner-failures` (new) | | 8 req, 16 sc | 7,022 |

246 requirements and 624 scenarios before; the same 246 and 624 after.

- **cli.** The usage-error and exit-code requirements change with the parser, `init` changes with each runner's
  audition, and status and logs change with what a run records. `cli` keeps invocation, global flags and option values,
  finding the theatre, start-up loading, and perform, rehearsal, diff, accept, discard, config and sync. Putting the
  audition requirements in the existing `auditions` spec was rejected: they say what `init` does and prints, while
  `auditions` says what config change an audition records.
- **quality-check.** The declaration and its scopes change together, and CI's legs change with the workflows, not with
  `check.py`. `quality-check` keeps the gates, parallel and sharded test runs, stuck and slow tests, and the unit and
  integration layout. That layout (5 requirements, about 5.6 KB) could be its own spec, but `quality-check` is
  comfortably small without moving it.
- **claude-code-runner.** The stream-json mapping, the effects translation and pausing each change on their own. The
  runner keeps how it starts Claude Code, its options and budget, stopping, its schemas, fixtures and tests, and when
  it compacts, since that is a launch option, not a mapping. "Claude Code's compaction is a context event" is a
  mapping, so it moves to `claude-code-events`.
- **questions.** Time limits and agents' questions were each added by their own change and grow on their own.
  `questions` keeps the shape, the ask step, routing, `troupe question` and `troupe answer`, the asking phase, and how
  status, logs and lineage show a question. "A rehearsed ask shows its role and time limit" stays: it's about the ask
  step's rehearsal.
- **anthropic-runner.** Reaching the service with its credential, and failing requests, are the two cohesive groups
  that are least tied to the tool loop. Moving them leaves 31,685 bytes, under `warn_above`. Moving token accounting
  too (7 requirements, about 6.9 KB) was considered and left: it isn't needed to get under the warning, and accounting
  sits with the reply handling that stays.

### D2. A move is REMOVED in the old spec and ADDED in the new one, with the same name

As in split-config-spec (its D2): OpenSpec checks a name's REMOVED and ADDED only within one spec's delta, so
`openspec validate split-near-limit-specs --strict` passes, and the trial archive reports `+ 124, ~ 3, - 124`. Names
don't change, so citations stay greppable. Each REMOVED entry gives the issue as its Reason and the new spec's path as
its Migration.

### D3. The deltas are generated from the specs, and the move is checked mechanically

A script, not committed because it runs once, cuts each requirement block, from its `### Requirement:` line to the
next one, out of the main spec and writes the deltas. A second check compares the requirement blocks of the five specs
before with those of the seventeen after: the same names, and the same bytes for every block except the one in D4.

### D4. Citations follow the requirement

Three requirements that stay put point at one that moves, so each gets a MODIFIED delta that changes only that
pointer:
- `pauses`, "Nothing carries a paused performance on by itself": `(spec: questions)` becomes
  `(spec: question-limits)`.
- `pauses`, "Resume is decided by the flow's decider": "as the questions spec says" becomes "as the question-limits
  spec says".
- `questions`, "The flow decider has an asking phase": "decided by the question's limit, as above" becomes "decided by
  the question's limit (spec: question-limits)". The limit's requirements were never above it, and after the move
  they're in another spec.

Code, tests, scripts and workflows cite requirements as `(spec: <spec>, "<name>")`. Each citation of a moved
requirement names its new spec, rewrapped to the line limit. A bare `(spec: <spec>)` stays unless the code it's on is
wholly about a moved part.

### D5. Purposes and labels

The archive doesn't change a Purpose, so three are edited in the main specs in the archive commit, as split-config-spec
did (its D5):
- `cli`: "The command-line surface of troupe: a thin client over the core's commands and queries, covering how it is
  invoked, how global flags and option values are parsed, how it finds the theatre and loads only what a command
  needs, and its perform, rehearsal, diff, accept, discard, config and sync commands."
- `quality-check`: "What troupe's `scripts/check.py` runs and how: its gates, its tests run in parallel or as one
  shard, how a stuck or slow test shows itself, and how troupe's tests are laid out as unit and integration."
- `claude-code-runner`: "Runs an actor through Claude Code. The runner speaks troupe's runner contract: how it starts
  Claude Code and what it passes it, its options and budget, how a run stops, and its schemas, fixtures and tests, so
  `troupe perform` can use the engine troupe was designed around."

`questions` and `anthropic-runner` keep theirs: neither claims what moved. Each new spec names labels that already
exist, and their descriptions already cover it: `cap:cli`, `cap:theatre` (init), `cap:runs` (status and logs),
`cap:development`, `cap:actor-runners`, `cap:effects`, `cap:performance` (pausing), `cap:cues` and `cap:escalation`.

### D6. runner-protocol and openai-runner fit the same approach

Both are long lists of separable groups, as the five here are, so the same cut works and lets #475 and #477 remove
their `[size.allow]` ceilings. They aren't taken here: each is over the limit already, so neither blocks a change any
more than it did, and doing them separately keeps this pull request reviewable.

## Risks / Trade-offs

- **A change in flight modifies a moved requirement.** Its delta then names a requirement the old spec no longer has,
  and its validation fails. → The fix is to move that delta to the new spec, with the same text; the coordinator is
  told which requirements moved.
- **A citation is missed.** → A task greps every moved name outside `openspec/` and checks each hit names the new
  spec.
- **The drift job in infrastructure is red** between this merge and the infrastructure pull request's. → Accepted by
  the project's rules (`openspec/config.yaml`).
