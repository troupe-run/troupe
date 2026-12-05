# Commands

How troupe decides whether a command may happen, and what it says when it may not. The decision is troupe#562 (owner,
2026-11-29): every command is decided by a pure decider over its consistency boundary's recorded events, and what only
this clone can see can refuse a command but never allow one. The spec is
[openspec/specs/commands/spec.md](../openspec/specs/commands/spec.md). Performances were built this way first, in #553;
converting every other command is troupe#563.

## Why

Before #553, a performance's commands were checked against read models (run and performance views, the status
summary) by about six functions, each working out part of where the performance was from different inputs. Every
review pass from 3 to 11 found a state they disagreed on: 25 wrong state × command cells by pass 11, with messages
naming a command that would itself be refused, and flows read as stopped while they ran in another clone.

## The shape

The primitive is `troupe.core.events.decider`. It knows nothing of runs or performances.

- **The boundary** is the streams a command's decision depends on, read with their lineage: for a performance, the
  performance and each of its runs.
- **The fold** turns those events into a small state. It reads nothing else but `local`, a frozen record of the few
  facts only this clone can see, which the handler reads and passes in.
- **`decide(state, command)`** is pure. It gives `Allowed(emits, effects, then, result)` or a `Refusal(code, problem,
  fix, details)`:
  - an `Emit` names the aggregate method that records the event and its arguments, the lineage role it's recorded with
    (`command`, `troupe` or `agent`), and an approval it carries;
  - an `Effect` is something outside the store, run in a phase: `before` the record (a failure refuses the command,
    recording nothing), `at-record` (under the lock, just before it), or `after` (a failure becomes a notice). An
    emit's argument can be an `EffectResult`, the value an effect returned;
  - `then` (`Continue`) is what the command goes on to do after its record, holding its claim: approve carrying a flow
    on.
- **A check** is `(state, local, held) -> Refusal | None`: it can refuse, never allow.
- **`Handler`** runs every command the same way: read and fold, run the checks, decide, run the checks that need the
  decision, take the claim and the lock, read, check and decide again inside them (a check made while holding the
  claim leaves out the caller's own hold), run the effects in their phases around one batch recorded through the
  aggregates, let the lock go, then run `then` under the claim. The aggregates' own guards stay the last line.
- **The batch is checked before any effect.** `run_effects`' required `ready` checks the batch's plan (each stream's
  next version and the chain its events join) by the store's own rules for insert (`handling.recordable`,
  `EventStore.check_record`), so a record the store would refuse refuses before a diff is applied or a worktree
  removed. The record hands the store the plan it checked (`checked_record`), and insert refuses, as a caller's bug,
  a batch that plan doesn't cover. A rehearsal runs the same check, with the same command, and status's hints ask
  it too (`store_allows`), so neither says a command would go through when it wouldn't.

## Writing a decider

- Name the boundary, and keep `local` to the least this clone must tell the fold.
- Write `decide` as a table of state × command. Every refusal uses a catalogued error code, and its details match the
  code's schema (`protocol_guard` checks them).
- A new error or notice code lands in the same commit as the code and tests that raise it. `protocol_guard` fails a
  full test run when no test raises a catalogued code ("no test raised these codes"), with every test passing, so the
  commit check refuses a schema-only commit that adds codes (#278).
- A refusal's fix names only commands the same state allows. If there's nothing to keep, it names only discard.
- Effects are data, with a phase. Nothing in `decide` touches a file, a lock or the clock.
- A check that only this clone can make goes in the handler, never in `decide`.

## Testing one

- **Table tests on `decide` alone**, with states built from recorded fields, needing no theatre and no git
  (`tests/unit/test_flow_decider_unit.py`).
- **The follow-the-suggestion matrix** (`tests/integration/test_flows_matrix.py`): build each state once, ask every
  command of it, follow every command each refusal's fix names, and fail when one is refused in a way the first message
  didn't predict.
- **A test that fails on the old code** for every cell whose behaviour changes.

## The flow engine

`troupe.core.runs.flow` is the performance decider, and the flow engine. A flow's state is written over the places
it's at (one, for a sequence) and each place's phase: in a step, waiting at a gate, gone on, stopped, pending after
the last step, or settled. troupe's own turns go through the same decider: what a step's end records with it
(`decide_step_end`), keep or pass at the last gate (`decide_troupes_turn`, `decide_troupes_pass`), and the next move
(`decide_advance`). A later kind of flow (fork/join #145, loops #146, swarms #147) adds places, phases and rows to it,
not checks beside it.

## Commands not converted yet

troupe#563 audits every other command troupe handles against this convention and files a follow-up for each that
doesn't conform. A new command uses the primitive from the start.
