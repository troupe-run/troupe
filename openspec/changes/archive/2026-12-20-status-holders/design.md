# Design: status-holders

## Context

See proposal.md for why. Today:

- `troupe.core.people` has `declared`, `person_for` and `holders` (#843). `EventStore.identify()` resolves the
  identity chain and attaches the person a human maps to (#844).
- The status query (`troupe.core.runs.queries._status`) lists `OpenQuestion`s (`runs/questions.open_questions`) and
  `OpenCue`s (`RunView.open_cue`), newest first; the CLI prints questions, then cues, then runs.
- `troupe question` is `runs/questions.question`, rendered by `cli/questions.question_lines`.
- A perform result (`PerformResult`) is built in several places: `perform`, `resume`, `answer` and `approve` (through
  `carry_on`). The CLI's `_performed` and `_tool_waits` print the stop from its run summary: the pause's answer cue,
  or the run's (or landing's) `changes.cue` at a gate.
- No query today resolves who is reading. Holders are config as it stands now, not history, so they're read from the
  current config, never from lineage.

## Goals / Non-Goals

**Goals:** one rule for "does this identity hold this role"; holders and "yours" decided in core, so every surface
gets the same answer; the CLI only renders.

**Non-Goals:** recording the role and `holder` on an answer, and `--override` (#847); showing holders on the
performance lines of `troupe status` or in `troupe status <run>` (they say what a run waits for, and the open
question's or cue's own line, listed above them, names the holders); naming holders in perform's progress line on
standard error (the stop message on standard output is the one the issue names).

## Decisions

### D1. `people.holds(config, identity_id, role) -> bool` is the one rule

```python
def holds(config, identity_id, role):
    if not declared(config):
        return role == DIRECTOR
    handle = person_for(config, identity_id)
    return handle is not None and handle in holders(config, role)
```

It takes the identity's raw value, never its kind (people spec, "A person's shape doesn't say what kind of actor holds
a role"), so an agent's identity that a person lists holds that person's roles, and with no people every identity
holds `director`. #847 uses the same function for its holder checks; whichever pull request merges first carries it
and the other rebases onto it, with no second lookup. `DIRECTOR` comes from `troupe.core.roles`, which doesn't import
people, so there's no cycle.

Rejected: deciding "yours" from `identity.person` (#844's recorded person). It's the same lookup today, but two paths
to one answer can drift, and the person is absent with no people configured, where `director` must still be yours.

### D2. A `Reader` resolves who's reading once per query

A small module, `troupe.core.runs.holding`, gives `reader(store) -> Reader`: the config as it stands now (read through
the config stream; when it can't be read, an empty tree, so status still lists everything, and every command that uses
config reports what's wrong with it), the reader's identity (`store.identify()`; when the chain resolves nobody,
none), and `you`, the handle `person_for` maps it to. `Reader.holding(role) -> Holding(holders, yours)` calls
`people.holders` and `people.holds`, given an empty value when there's no identity: it maps to no person, so with
people configured nothing is yours, and with none `director` still is, as before people existed. Status, question and the perform results each
build one reader, so a query costs one config read and one identity resolution more than today.

Rejected: resolving in the CLI. The CLI is a thin client; the run server and later UIs must get the same answer.

### D3. Protocol fields

- `OpenQuestion` and `OpenCue` gain required `holders` (handles, in handle order, possibly empty) and `yours`.
- `StatusResult`, `QuestionResult` and `PerformResult` gain optional `you`, present only when the reader maps to a
  person. `QuestionResult` gains required `holders` and `yours`.
- `PerformResult` gains optional `waits: {role, holders, yours}`, present when the result stops for a role: its run is
  paused on an answer cue (the question's `to`), or its run's or landing's changes wait at a gate (the cue's `role`).
- `StatusRequest` gains optional `mine`; `_check` refuses it with `run` or with `limit` ("--mine lists what waits for
  you, not runs: give it alone").

`holders` and `yours` are required wherever the item exists, since troupe always knows them (pre-1.0, no optional form
kept). `you` is optional because "no person" is a real answer, not an unknown.

Rejected: holders as objects (`{handle, you}`), which repeats who the reader is on every item; `you` once per result
says it once.

### D4. Yours first is ordered in core

Status sorts each of `questions` and `cues` yours first, then newest first, so JSON readers get the same order. The
CLI prints your questions, your cues, the other questions, the other cues, then the runs. `--mine` keeps only yours,
and returns no runs or performances, so a `--mine --json` reader gets exactly what the text shows.

### D5. Rendering rules live in one CLI helper

`render.holding_said(role, holders, yours, you)`, which takes its words from `people.holders_said(role, handles,
you)`, the one helper status and #847's refusals both use (commas, `you` first when you hold it, as in the owner's
example):

- holders non-empty: `(held by you, sam)` (`you` first when `yours`, then the rest in handle order, without your own
  handle), or `(held by sam)`;
- no holders and not yours: `(nobody holds qa)`;
- no holders and yours: nothing. This happens only with no people configured, for `director` (D1), so the no-people
  case reads exactly as today.

A line is marked `→ ` when it's yours and has holders (you hold it as a listed person); when any listed line is
marked, every other question and cue line gets two spaces so they align. With no people, nothing is marked, and the
output is today's. The same helper serves status's lines, `troupe question`'s `For:` line (`; held by …`), and
perform's stop messages.

### D6. Perform results are decorated in one place

Rather than threading the reader through each place a `PerformResult` is built, one function,
`holding.with_waits(result, store)`, adds `waits` and `you`. The dispatch wrappers for `perform`, `resume`, `answer`
and `approve` (`troupe.core.runs.__init__`) apply it to the perform result they return (`answer` and `approve` carry it
as `carriedOn`). A rehearsal stops for nothing, so it gets no `waits`.

## Risks / Trade-offs

- [Status now resolves identity, a git call] → one call per query; measured against `troupe status` before and after.
- [A reader troupe can't identify sees nothing as theirs] → status still lists everything (nothing is hidden by
  default), and the commands that act refuse as they do today.
- [#847 builds `holds` too] → the signature and rule are fixed by the orchestrator for both slices; the second to
  merge rebases and deletes its copy.
