# Design

## Context

- The survivors are those of mutation run 48967640464's `pr-report` artifact in the eight modules the proposal
  names: host 47, scratch 44, perform 26, plan 12, carry_on 7, outcome 6, recording 3, reentry 3. The source of those
  modules on `main` is unchanged since that run's head (66884111), so its line numbers hold.
- Mutation testing runs the unit tests only (contributing/quality-gates.md). A line only an integration test reaches
  reads as a survivor even when it's covered.
- `tests/resumetesting.py` (#694) gives a theatre with the files version control, where flows are performed and
  resumed in this process with a clock the test sets. Tool steps run in process; an actor's step needs a runner
  process, so it's never driven there.
- `tests/run_host_shared._run` runs the real host. With a runner command that doesn't exist it never starts a
  process, which `tests/unit/test_run_host_unit.py` already uses.

## Goals / Non-Goals

**Goals:**
- Every one of the 148 survivors has a unit test that fails for it, or a `# pragma: no mutate` whose reason names the
  integration test that fails for it (checked), or says why it's equivalent.
- Each test checks what's recorded, returned or sent, and is named for exactly what its body checks.

**Non-Goals:**
- Changing behaviour. A survivor that exposes a defect is raised with the owner, through the coordinator, before
  anything is fixed.
- The pure modules and their tests (`test_run_limit_settings`, `test_run_limit_layers`, `test_config_run_limits`,
  `test_policy`, `test_settings`): the other half of #760.

## Decisions

### D1. scratch, outcome and reentry are driven directly

- `refuse_scratch_in_theatre`: a root inside the theatre is refused with every field the error carries (code,
  problem naming both paths, fix, `scratchRoot`); a theatre inside the root is the resolved root.
- `make_scratch` given a root makes its directory there, not in the platform's.
- `remove_scratch`: an `OSError` other than not-found (from a replaced `shutil.rmtree`, so it holds on every OS) is a
  notice with its code, problem (the error's `strerror`, or its type's name when it has none), fix, path and details.
- `is_scratch`: an absolute path through `..` back into the root, and a relative name read from inside the root, are
  not scratch, though each would pass the other half of the check alone.
- `remove_recorded_scratch`: the notice for a path troupe didn't make names it as its path, and its problem ends as
  written.
- `derive_outcome`: the transcript-limit and run-timeout errors' fixes, whole.
- `cannot_carry_on` for a run with no recorded limits: its fix names the performance by its first 8 characters.

Alternative: pragma the message literals as "text". Rejected: a message is what a person reads, and the tests are
cheap.

### D2. prepare, _ready and perform through the files theatre

- `prepare` returns the store's identity, the stage, the resolved scratch root and the flag it was given.
- `_ready` of a planned actor step resolves its limits with the prepared flag and the backends' limits (perform's
  `--timeout` is the run timeout, from the flag; the rest as the backends gave them), and returns its argv, context
  policy, runtime and zone. Given a start, it carries the recorded limits on, as the actor's.
- `perform` with `--timeout` records the timeout in `Performance.Started`, with its inputs, and readies its steps
  with that flag: its driver is replaced by one that keeps the steps it's handed and stops the perform.

Alternative: assert on `Run.Started` from a real actor run. Rejected for the unit tests: that needs a runner
process. `tests/integration/test_perform_run_limits.py` covers it end to end.

### D3. plan's config layers

A flow's step planned by `plan_steps` resolves each limit from the nearest layer that sets it: the step's own `runs`,
then the actor's, then the theatre's, each named by the path that set it. `_from_config` called without `performed`
names actors only when it refuses an unknown name.

### D4. remaining and the recorder

- `remaining` after a wait, for a performance started with `--timeout`, readies the next actor step with that
  timeout as the flag's; without one, as the default.
- A `_Recorder` given limits holds them, and records them in `Run.Started`; the first step's recorder records the
  performance's timeout in `Performance.Started`.

### D5. host's limits without a process

`not_started` and a run whose runner command doesn't exist report the limits they were given, not the defaults.

### D6. What only a runner process reaches is a pragma, checked

The rest of host's survivors (`_supervised` from the process's start on: the line limit, the stderr sink, the start
timeout and its error, the stderr drain's grace; and the store, effect and callbacks `_run_actor` hands `_Run`) run
only once a runner process is started. Each line gets `# pragma: no mutate` with a reason naming an integration test
in `tests/integration/test_run_host.py` (or a sibling) that fails when that line is mutated. Each mutant is applied
by hand, that test run, and the source restored; a mutant that test doesn't catch gets another test named, or a
new integration test.

Two survivors had no failing test, so two integration tests are added: the start-timeout error's whole problem,
fix and `limitSeconds`; and the stderr drain's grace, through a new fake runner mode, `stderr-held-open`, whose
child keeps the runner's standard error open after it exits (what it writes within the grace is kept, and the run
ends at the grace).

Alternative: a fake child process behind `processes.start`. Rejected: it would stand in for the platform seam the
host exists to drive, and test the fake's reading of the protocol rather than the host's.

### D7. Equivalent mutants

A mutant whose change no input can observe gets a pragma saying why, on its line. Each is named in tasks.md's
results with its reasoning.

### D8. Checking it

- Each survivor is applied by hand (its diff from the report), its killing test run, the source restored: a script
  in the scratchpad, one test file at a time, never the whole suite per mutant.
- No local mutation run of `host.py` or `scratch.py` (owner's rule: they manage processes and signals). For
  perform, plan, carry_on, reentry, recording and outcome, a local mutmut run with the unit tests only, one module at
  a time, holding the full-check slot, confirms none of the listed survivors survives.

## Risks / Trade-offs

- [A pragma hides a later regression on that line from the mutation run] → each names the integration test that
  catches it, checked by hand.
- [A replaced `_drive` or `rmtree` tests the seam, not the whole] → only where the real thing needs a process or
  can't fail portably; the integration tests still cover the whole.
