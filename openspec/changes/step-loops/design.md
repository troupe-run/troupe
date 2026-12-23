# Design: step-loops

## Context

See proposal.md for why. After S3 (archived change `step-exits`) and S5 (`remove-gates`, which merges first and this
change is rebased onto):

- **Config.** `config/flow_graph.py`'s `graph_problems` refuses every cycle (`_cycles`), and `order` is a topological
  order "as far as the cycle lets it". `exits_of` is the one reader of `next`.
- **The plan.** `runs/plan.py`'s `plan_steps` plans each step reached from `start` (or from `at`, carrying on) once, by
  id. `StepPosition.index` is the run's `seq`, set when the drive reaches it (`placed`). A tool step at `at` isn't
  planned, since its paused run carries on from its start.
- **The drive.** `perform._drive` runs a step, reads the exit its end recorded (`_exit_taken`), and takes
  `position.goes_on(exit)`, numbering each run `seq + 1`. Nothing stops it running a step twice except config's
  refusal of cycles.
- **Exits.** `runs/exits.py`'s `exit_of(outcome, choosable, chosen, deadline_failed)` decides the exit. It's called by
  the aggregate's `exit` (what's recorded), by `recording._end` (the batch's own decisions) and by `perform._carry_out`
  (troupe's turn after the end).
- **Visits.** `runs/visits.py` reads a run's `step` and `seq` from its `Run.Started`. `path_approvals.landing_approvals`
  writes `visit: 1` for every exit, and the lineage schema already takes any `visit` from 1. The history folder is
  `<seq>-<step>`, so each run already has its own.
- **References.** `config/references.py` checks a `{step}` reference with `dominates` and `reaches_by`; `resolve`
  reads the referred step's run's recorded outputs.
- **Settings.** `core/settings.py` reads each setting with its source (`default` or `env`), defaults in
  `core/defaults.py`.
- **Old records.** `runs/old_records.py` holds each 0.8.0 slice's test for "old" (S2: a numbered step; S5: approvers or
  gate events).

## Goals / Non-Goals

**Goals:** cycles allowed, with a way out; a step run again as a new visit; the visit limit, recorded and rehearsed;
`visit` wherever a step's run is named; references to the latest visit; the docs.

**Non-Goals:**
- Loops that end on a check troupe decides itself, and a loop's cost limit (#894).
- A person's branch per visit (`troupe/<performance>/<step>-<visit>`): a person taking a step is S7 (#901), which
  names its branch with the visit this change gives it.
- A `troupe perform --visits` flag (owner, Q1).

## Decisions

D1 to D5 are the owner's answers to this change's Q1 to Q5 (2026-12-23, through the orchestrator: A on each).

### D1. The visit limit is the lower of the setting and the step's `visits` (owner, Q1: A)

- **The setting.** `step_visits`, read by `settings.read_step_visits(env)` from `TROUPE_SETTING_STEP_VISITS`: decimal
  digits, a whole number from 1, no upper bound. Its default, 10, is `defaults.STEP_VISITS`. Unset or empty is the
  default; anything else is `settings.invalid-value`, naming the variable, its value and "a whole number from 1". It's
  read by every command that plans a flow (perform, rehearse, and carrying on only through the recorded limits, D7),
  so a typo always fails, even behind a step's lower `visits`.
- **The step.** `visits` on any step, actor or tool, in `config/flow.schema.json`: an integer, minimum 1. Its
  description says the lower of it and `TROUPE_SETTING_STEP_VISITS` wins.
- **Resolved.** `visit_limits.visit_limit(step, setting) -> VisitLimit(limit, source)`, in one place:

  | step `visits` | setting | limit | source |
  |---|---|---|---|
  | absent | default 10 | 10 | `default` |
  | absent | env 5 | 5 | `env` |
  | 3 | default 10 | 3 | `step` |
  | 8 | env 5 | 5 | `env` |
  | 5 | env 5 | 5 | `step` |

  A tie names `step`: the step's own value is the one written nearest the step.

**Why tighten-only, and not a runtime value.** `openspec/config.yaml`'s constraint gives a setting from several places
"the explicit runtime value first ..., then the environment, then the built-in default". Read that way a step's
`visits` would win outright, looser or tighter. The owner's #881 decision says instead that the setting "sets it, and
a step can tighten it with `visits: N`", and on 2026-12-23 chose that reading (Q1: A); the constraint was put to
the owner after that, and this stands unless they change it. The limit exists so two agents can't loop for ever, and a flow's author shouldn't be able to raise it past
what the person running it has set. So the step's `visits` is a bound within the setting, not a runtime value that
overrides it, and the constraint's "a runtime value that overrides the environment is recorded" is met trivially:
nothing overrides it, and the source recorded names the one that won.

Rejected: the step's value winning outright (Q1 B); refusing a step looser than the setting (Q1 C), which would make a
flow's config valid on one machine and refused on another.

### D2. The limit's stop is one `Run.Exited`, by troupe (owner, Q2: A)

When a run's exit routes to a step whose recorded visits already equal its limit, the run's `Run.Exited` is:

```json
{"exit": "failed", "reason": "visit-limit",
 "visitLimit": {"step": "write", "visit": 11, "limit": 10, "chose": "amend"}}
```

Its lineage actor is troupe (step-exits D4: troupe chooses `failed`), whoever chose `amend`.

- **One place decides it.** `runs/visit_limits.py`'s `stop_of(chose, route, had, limits)`, where `had` is the number
  of runs each step has had in the performance, gives the `VisitStop` when the exit's route is a step at its limit,
  and `exits.limited(exited, stop)` the exit recorded. `exits.Exited` gains `stop: VisitStop | None`.
- **Its callers.** The aggregate's `exit` takes the run's step, routes, limits and visits had, and records what
  `limited` returns. `recording._end` and `perform._carry_out` stop recomputing the exit: they read the one the batch
  recorded (`Run.exited`, and the drive's `_exit_taken`), so the three can't disagree.
- **Said.** Perform's standard error, from the run's summary: `troupe: step review chose amend, but step write has had
  its 10 visits (TROUPE_SETTING_STEP_VISITS): review exits failed (visit-limit)`. The source names `visits` on the
  step, the variable, or "the default". Status and logs show the run's exit as `failed (visit-limit: write, 10 visits;
  chose amend)`.
- **The schema.** `events/run-exited` gains the optional `visitLimit`, present exactly when the reason is
  `visit-limit` (the schema's `if`/`then`).

Rejected: recording the chosen exit, then a second `Run.Exited` that replaces it (Q2 B). The aggregate would have to
allow an exit to be replaced, and every reader to take the last.

### D3. A `failed` route past its limit ends the flow (owner, Q3: A)

After D2, the `failed` exit routes as the step routes it. When its route is a step at its limit too, `limited` gives
the same `Run.Exited` (exit `failed`, `visit-limit`, naming the first step past its limit) and the drive takes the end
for an unrouted `failed`: the performance ends `failed`, its work held, settled by `troupe accept` or `troupe
discard`. Nothing more is routed. `Routes.after_limit(step, exit)` gives the route the drive takes: the `failed`
route, or None when that's a step at its limit.

Rejected: following `failed` routes on until one isn't at its limit (Q3 B).

### D4. A loop needs a way out (owner, Q4: A)

`graph_problems` stops refusing cycles. In their place, `flow_graph.trapped(flow)` finds each strongly connected set
of steps (Tarjan's, in the order exits are written) of two or more steps, or one step routing to itself, from which no
exit but `failed` and `timeout` leaves the set (to a step outside it, or to `land`, `discard` or `stop`). Each is
refused at the edge that closes the loop, as `_cycles` names it today, with every edge in the loop in `related`:

```
flows.post.steps.review.next: steps write and review loop with no way out, write → review → write: a loop
needs an exit, other than failed and timeout, to a step outside it or to an end.
fix: Route one of their exits to a step outside the loop or to an end, such as troupe config set
     flows.post.steps.review.next.approve land
```

`order` stays a depth-first order from `start` that ignores back edges, which is what rehearsal and the plan need.
`dominates` and `reaches_by` already work on cycles. `_cycles` and `_rotated` are kept for naming the loop.

### D5. A reference reads the latest visit (owner, Q5: A)

`references.resolve` takes the latest run of the referred step that started before the reading step's run (by
`seq`): its recorded outputs. Resuming resolves from the same runs, so it gives the same value. The config check is
unchanged: a reference from inside a loop to a step later in it is refused by S3's D6 (the referred step doesn't
dominate it).

### D6. A visit is counted, not recorded

A run's visit is the number of runs of its step with a `seq` no greater than its own, counted from the performance's
runs: `visits.visit_of(view, runs)`. Nothing new goes into `Run.Started`: the visit follows from `step` and `seq`,
which every run already records, and a recorded copy could disagree with them. Its readers:

- `step.json`'s `visit` (`briefs.Earlier.visit`), and `protocol/schemas/performance/step.schema.json` requires it;
- `landing_approvals` (D8);
- the progress update `started` carries `visit`, and the CLI writes `step write (visit 2)` when it's above 1;
- status and logs (`queries`, `projections`): `step` and `visit` in each run's summary, shown as `write (visit 2)`;
- the rehearsal of a carry-on names the next step's visit.

Rejected: recording `visit` in `Run.Started`. It says nothing `seq` and `step` don't, and adds a field the aggregate
must check against them.

### D7. The plan runs a step again, and the start records the limits

- **The plan.** `plan_steps` plans each reached step once, as today; the drive places a planned step again for each
  visit (`placed(step, seq)`). A tool step's inputs are typed once, when it's planned, so a `wait-until` reached again
  waits for the same instant (already past, so it doesn't wait); that's the same rule as today's carry-on. The plan's
  rule that a tool step at `at` isn't planned is narrowed: it's not planned for the paused run, but a later visit of it
  needs its plan, so carrying on plans it, and the paused run carries on from its start as today.
- **The drive.** `_drive` keeps `had`, each step's runs so far (from the performance's runs when carrying on), and
  passes it to the end's batch (D2). Each step's earlier history includes every earlier run (`done`), so a looped-back
  step reads every visit.
- **`Performance.Started`.** Each recorded step gains `visits: {limit, source}`, required. `Routes.of_recorded` reads
  them into `Routes.limits`. A carried-on performance (approve is gone; answer, resume, accept) checks the limits its
  start recorded, not the setting now.
- **Rehearsal.** Each step shows `visits: 3 (step)`, `visits: 5 (TROUPE_SETTING_STEP_VISITS)` or `visits: 10
  (default)`. The client protocol's rehearsed step gains `visits {limit, source}`.

### D8. The landing's approvals carry each run's visit

`landing_approvals` sets `visit` from `visit_of` (D6) instead of 1. This is the one line this change makes in what S5
rewrote; the lineage schema and `_approvals_problem` already take any visit from 1. Example after one amend:
`write#1 done`, `review#1 amend`, `write#2 done`, `review#2 approve`, `troupe: clean`.

### D9. Old records: a start with no visit limits

`old_records.is_old` gains this slice's test: a performance whose `Performance.Started` records a step with no
`visits`. Per the 0.8.0 rule (#881), an ended one reads as history and an open one is refused with
`performance.recorded-before`, fix `troupe discard <id>`. No reader takes a missing `visits` as a default.

### D10. Protocol

- `config/flow` (`visits`);
- `events/performance-started` (each step's `visits`), `run-exited` (`visitLimit`);
- `performance/step` (`visit`);
- `client/` perform's progress update (`visit`), the rehearsal's step (`visits`), status's and logs' run summaries
  (`visit`, and the exit's `visitLimit`).

A minor protocol bump, with the feat commit's `BREAKING CHANGE:` footer (cycles allowed; records without visit limits
read as old).

### D11. Docs

- `docs/the-company/flows.md`: loops, visits, the limit.
- `docs/prompt-book/glossary.md`: *visit*, and *exit*'s note that an exit may lead back.
- `docs/stagecraft/loop-until-approved.md`, new, on the scripted runner (spec: user-docs).
- Generated reference (`config-schema.md`, `events.md`, settings) regenerated.

## Risks / Trade-offs

- **[The drive and the decider counted on one run per step]** Every reader that finds "the run of step X" by id
  (`carry_on`, `resume`, `queries`, references) is moved to "the latest run of step X before seq N", through
  `visits`, with a looping flow added to the hypothesis flow model (`flowmodel`), which checks that the runs recorded
  follow the routes and never pass a limit.
- **[S5 changes the same end-of-step code]** S5 merges first, and this change is rebased onto it before any code.
  D8's change to the approvals is one line in S5's function.
- **[A long loop's history grows]** Each visit adds a history folder to later worktrees. The limit bounds it (10 by
  default); a cost limit is #894.
- **[A visit counted, not recorded]** It's derived from `seq` and `step`, both recorded and checked, so it can't
  drift; a reader without the performance's runs can't name it, and every reader that names it has them.

## Migration Plan

None, pre-1.0: a flow with a cycle was refused, so existing config is unchanged; records follow D9.
