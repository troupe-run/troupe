# Runs

`troupe perform` runs one actor and records the run in the theatre's event store. `troupe status` and `troupe logs`
read runs back. This page describes runs as built by the `perform-status-logs` change (#36), with the actor taken
from config since `config-model` (#60, [contributing/config.md](config.md)); the decisions behind it are #3 (what a
local stage does about declared effects) and #14 (no run server yet: commands and queries are messages in
`protocol/`).

## A run

`troupe perform <actor>` runs one actor through its runner, on its stage, and records the run in the theatre's
event store ([contributing/event-store.md](event-store.md)). The runner contract is in [contributing/runners.md](runners.md).

1. **Everything that can refuse goes first:** who you are (the identity chain), the policy, the stage's admission,
   config (a conflict, or an actor config doesn't have: `config.unknown-actor`), the runner's name and whether it's
   installed, every rule the actor breaks (`config.invalid`, its options included), its `onContextFull` against
   policy, and its runtime: the runtime must fit the runner (`runtime.unfit`), and resolve a model and, when it has
   one, a credential ([config.md](config.md#runtimes)). A refused `perform` runs nothing and writes nothing. With
   `rehearse`, perform stops here and returns what would run, the resolved runtime included.
2. **The actor comes from config:** its runner, the runner's options, its effect check (`expect`, each file once;
   `[]` is none) and its character, which `run/start` carries apart from the direction. Config is synced
   first, as every command that uses config does: hand edits recorded, then the files written.
3. **The performance's id and the run id** are new UUIDs. `perform` shows the performance's first, then the run's,
   so you can follow the run from another terminal. An actor's perform is a performance of one step; a flow's has one
   step per flow step, each a run ([Performances](#performances)).
4. **The run's lease** is taken: a lock on `.troupe/local/runs/<run id>/`, held while `perform` runs. Once it
   holds the lock, `perform` writes its process id there as `perform.pid`, with the platform seam's namespace
   token on the next line, so a lock that's still held after the process has ended can be told apart (see the
   states below).
5. **The direction** is stored as an artifact and referenced by hash, since it can be large or hold what shouldn't
   be in git. The options aren't stored again: the run's start records the config version, which holds them.
6. **Each run event is recorded as it arrives,** and each notice troupe raises for the run, then the run's end, with
   the outcome the run host derived.

### Run events

A run is its own stream, keyed by its run id. A tool's run (a flow's `wait` step, say) starts naming its tool and inputs instead of an actor, runner, stage and workspace, has no runner events, and ends with its tool's output; or `failed` with a notice and no output when the tool can't do what its step asks (an `ask` whose recommendation no longer fits), or when `troupe resume` finds an `ask`'s question past its deadline and its limit fails the step (a `question.timed-out` notice, and no answer); or `could-not-start` with an error and no output when a [reference](../docs/stagecraft/build-a-flow.md#inputs-and-references) resolved to a value its tool input refuses. Its events, in order:

| Event | When | Actor and via |
|---|---|---|
| `Run.Started` | Before the run's workspace is made and its runner starts, once every check that can refuse it has passed, and after its direction is stored, in the same batch as its performance's start. It holds its step's id, its `seq` (its place in the order its performance's runs started, from 1), and after the first, `came_from`: the run before it and the exit that routed here; the actor's name, the runner asked for, the stage's admission, the effect check, the direction's reference, the config version (the config stream's heads, sorted), the workspace: the worktree's path, base commit and whether the theatre was dirty, or `theatre`, the run's `onContextFull` with where it came from (`actor`, `policy` or `default`), and, for a worktree run, its approvers with where they came from (`actor` or `default`). For an actor's run it also holds `passthrough`: the variables it passes through, by name, where the list came from, and which were unset, already the runner's or unmasked, never a value (env-passthrough design D9) | You, through `cli` |
| `Run.WorktreeMade` | For a worktree run, once its worktree is made and filled, before the runner starts. It holds the clone mechanisms | You, through `cli` |
| `Run.Reported` | Once per run event, in `seq` order. It holds the event's `seq` and the event as received. The first is `init`, and a run's reported runner is read from it | The agent (`source: troupe`), through `runner` |
| `Run.Noticed` | Once per notice troupe raises for the run, in the order it was raised among the run's events, before the end. It holds the notice, its credential masked. One raised before the start (planning the worktree) is recorded straight after it. It has no `seq` | You, through `cli` |
| `Run.Ended` | Once, when the run host returns. It holds the outcome, its error, the result, the exit code, the transcript's and standard error's references, the transcript's format (`native`, or `kinds` when its records carry a kind), the limits and, whenever the runner started, what the audit of its changes found; if recording failed part-way, where and why; and for a worktree run, the changes captured: the diff's reference and counts, or why capturing failed, and what changed in the repository's shared state | The agent, through `runner` |
| `Run.GatePassed` | At a succeeded worktree run's gate, when troupe can't keep its changes because they don't apply cleanly to the working tree. It holds the approver that passed (`troupe`), the one the gate goes to, the reason (`conflict`) and the files. At most one, before any cue | troupe (`system`, `core@<host>`), through `cli` |
| `Run.Exited` | Once, in the same batch as `Run.Ended`, unless the run was cancelled. It holds the exit its step took: `done` (it succeeded), `timeout` (its time limit ran out, or its question's or wait-for's deadline failed the step) or `failed`, with the error's code or the outcome as the reason | Whoever records the end, in its batch |
| `Run.CueRaised` | At a succeeded worktree run's gate, when it reaches a role other than `troupe`, such as `director`. It holds the role and a brief: the actor, the outcome, the diff's reference and counts, and the pass that brought it, if any. When the role is first in the list, it's recorded in the same batch as `Run.Ended` | troupe (`system`), through `cli` |
| `Run.ChangesAccepted` | When a worktree run's changes are kept, after the diff applied: by a person's accept (no approvals), by troupe at the gate, or by a person's approve. It holds the diff's reference and the files it changed. At a gate, its lineage carries one approval, in role `troupe` or the role whose cue was answered, saying whether its actor held the role (`holder`) | You, or troupe at the gate, through `cli`, with no `stage` |
| `Run.ChangesDiscarded` | When a person discards a worktree run's changes, after its worktree was removed. Refused while a cue is open | You, through `cli`, with no `stage` |
| `Run.ChangesRejected` | When a person rejects a run's open cue, after its worktree was removed. It holds the role the cue was for, and whether the person rejecting held it (`holder`) | You, through `cli`, with no `stage` |
| `Run.ChangesApproved` | When a flow's step before its last is let through its gate, so its work goes on to the next step: by troupe, in the end's batch, or by a person's approve. It holds the role, and its lineage carries the approval, with its `holder`. Marked `atEnd`, it's the flow's last actor step, with tool steps after it, approved to be kept when the flow ends: then its landing (a pass and cue, an acceptance or a rejection) or a whole discard still follows | troupe, or you, through `cli`, with no `stage` |
| `Run.Paused` | When a tool's run pauses on its cue, such as `wait`'s due instant, with the recording machine's offset. At most one, before the end. `perform` stops here | troupe (`system`), through `cli` |
| `Run.Resumed` | When a person carries a paused run on with `troupe resume`, in the same batch as the run's end. It holds whether it was cut short (`--now`, never for a `wait-for`, which is resumed only after a `Run.Observed` that says it happened), and its lineage carries the reason | You, through `cli` |
| `Run.Answered` | When a person answers the question an `ask` step's run paused on, with `troupe answer`, or troupe takes its recommendation when `troupe resume` finds the question past its deadline, in the same batch as the run's end. It holds the typed answer, the role it was answered in, whether whoever answered held it (`holder`, absent on troupe's own answer) and whether it was the recommendation, and its lineage carries the reason (troupe's: `no answer by …; took the recommendation`) | You, or troupe (`system`) on resume, through `cli` |
| `Run.Observed` | Each time a `wait-for`'s source answers: as its step starts or an agent calls it (before the pause, or before the end when it has already happened), and on each `troupe resume`, even one then refused because it hasn't happened yet. It holds the source, the pull request as the source resolved it, the transition, `reached` or `not-yet`, the pull request's state and when the source looked, and, once reached, when it happened and who did it. A check that fails records nothing. Status and logs read it, so neither asks the source | The source (`system`, `github@<host>`), through `cli`, in your command |

All of a run's events share one change id, and every one names the run's performance in its lineage. `seq` is the
runner's numbering, kept in the payload; it isn't the stream's version, which counts `Run.Started` too. Recording a
`seq` that isn't the next one is refused (`run.out-of-sequence`).

### Performances

Every perform records a performance (`troupe.core.runs.performance`), its own stream keyed by its id. Each step is a
run: an actor's performance has one, and a [flow](../docs/the-company/flows.md)'s has one per step, run in order.

| Event | When | Actor and via |
|---|---|---|
| `Performance.Started` | In the same batch as its first run's start, so neither is recorded without the other. It holds what was performed (`{kind: actor or flow, name}`), its inputs as typed values (`{}` when it has none), its steps (each step's actor, and its approvers with where they came from for a worktree run), the direction's reference and the config version | You, through `cli` |
| `Performance.Ended` | Once nothing more will happen in it, in the same batch as what settled it: the run's end (`completed`, `failed` or `cancelled`; `failed` too for a run that succeeded but whose changes couldn't be captured) when no gate follows, troupe's acceptance at the gate (`completed`), or a person's approve (`completed`) or reject (`rejected`). A person's accept (`completed`) or discard (`rejected`) ends a performance its perform left open. A performance whose work waits at a gate has none. A second end is refused (`performance.out-of-sequence`) | Whoever recorded the event it's batched with (you for the run's end), with no approval |

Every event in a performance's or a run's stream names the performance in its lineage, and no other event does: the
event store refuses either mistake (`events.lineage-invalid`), and each event's schema says the same. A troupe before
performances wrote record format 1, which the event store refuses (see
[contributing/releasing.md](releasing.md#records-an-older-troupe-wrote)).

**A run's notices** are every notice `perform` raises for it from when it mints the run id until the end is recorded:
the run host's (`run.silent`, `run.retrying`, `run.estimate-dropped`, `run.scratch-not-removed`, `run.scratch-lost`) and the workspace
operations' (`workspace.*`). They're still sent live as they're raised; recording one doesn't delay it. Not a run's:
the config notices `perform` raises before it mints the id, the event store's, those `status` and `logs` work out when
they read a run (`run.interrupted`, `run.unfinished-elsewhere`), and those `accept` and `discard` raise, which their
results carry. One writer records a run's events and notices, one at a time, in the order they reach it, so the stream's
order is the order troupe raised them.

**A run notice says what bounds it.** A run's notices aren't capped, because each one already is: `run.silent` once
per silence (it resets on the next event), `run.retrying` once per `retry` event, `workspace.waiting` once per
workspace operation, and the rest once per run. A new run notice that can repeat states its bound where its code is
listed, or it doesn't ship.

**If an event or a notice can't be recorded,** the run is cancelled and nothing later is recorded, because a gap would
break the `seq` rule and the history would read as whole. Notices are still sent live. The run's end is still recorded
if it can be, saying what wasn't recorded first, the run event's `seq` (`failedAt`) or the notice's code (`notice`),
and why, and `perform` fails with `run.recording-failed`. The transcript is always kept.

### Ctrl-C

The first Ctrl-C cancels the run: troupe sends the runner `run/cancel`, gives it `RUNNER_CANCEL_GRACE_SECONDS`, then
stops it and everything it started. The run's end is recorded as `cancelled`, and `perform` exits 130. A second Ctrl-C
only repeats the notice (`run.cancelling`): stopping troupe then is what would leave the run unrecorded.

### States

A run's state isn't recorded. It's worked out each time it's read:

| State | When |
|---|---|
| `ended` | The run's end is recorded |
| `waiting` | No end, and a pause is recorded: a tool's run waits for its cue, whatever its lease says |
| `running` | No end yet, and its lease in this clone is held, by a `perform` that hasn't ended, or by one whose `perform.pid` can't be read |
| `interrupted` | No end, and its lease in this clone is free, or still held by a `perform` whose `perform.pid` says it has ended: the `perform` that ran it stopped without recording an end (it was killed, or its end couldn't be written) |
| `unfinished-elsewhere` | No end, and no lease in this clone: it was started in another clone, which this one can't see |

The OS releases a dead process's lock on its own, but Windows doesn't promise how soon, so the lock alone could say
`running` for a moment after `perform` has gone. When the lock is held, `lease_state` reads `perform.pid` and asks
the platform seam whether that process has ended. Only a pid proven ended, with a namespace token equal to the
reader's own, reads as `interrupted`. A pid only names a process within its pid namespace: a theatre shared with a
container holds its lock across the mount, but a pid from inside says nothing outside. So a missing or malformed
file, a missing or different token, a pid still running, or a process the OS can't answer for keeps `running`,
because a wrong `interrupted` would let `discard` remove a live run's worktree. That reading is all the pid is for: a
command that takes a lease (accept, discard, or approve carrying a flow on, on a performance's) proceeds only by holding
its lock, and is refused with `performance.lock-held` while a holder that has ended still has it (owner, 2026-11-29).

Nothing is ever recorded on behalf of an interrupted run: how it ended would be a guess. Its events and transcript
show how far it got. Lease directories stay in `.troupe/local/runs/` (they're local and small); removing one while a
`perform` is starting would race with it.

## Reading runs

`troupe status` lists the most recent performances, newest first (`STATUS_RUNS_LIMIT` of them, or `--limit`), each
line starting with the performance's id and its run's first 8 characters. `troupe status <run>` shows one run: its
performance and step, its actor, who started it, its runner, its stage, its state, its outcome and error, how many
events it has, the notices it recorded, its times, and its transcript's and standard error's references, with the
transcript's format. The list adds a count to a run's line when it recorded notices.

`troupe logs <run>` shows a run's log in order: its events and its recorded notices, each with the time troupe recorded
it. A recorded notice is part of the run's history, so it's on standard output among the events, marked `notice`; the
notices `logs` works out itself, such as `run.interrupted`, are on standard error. `--follow` then waits for more,
showing each event and notice as it's recorded, and stops when the run's end is recorded, when it stops running, or at
Ctrl-C, saying why.

- **Woken by the write.** Following subscribes to the event store, which wakes it when anything is recorded, by
  this process or another, so each event appears as soon as `perform` writes it. It never looks on a timer
  ([contributing/event-store.md](event-store.md#subscriptions)).
- **Polling is announced.** If the store can only poll (its directory can't be watched, or its watch was found to
  miss a write), the notice `events.subscription-polling` is shown as following starts, and events arrive up to
  `SUBSCRIBE_POLL_SECONDS` late.
- **A `perform` that dies is still noticed.** It writes nothing, so nothing wakes following. Every
  `LOGS_LEASE_CHECK_SECONDS` following checks the run's lease, one try of a lock, and stops with `run.interrupted`
  once the run reads as interrupted: nobody holds the lease, or it's still held but its `perform.pid` names a
  process that has ended in the reader's pid namespace (see the states above).

A run or a performance is named by its full id, or a prefix of at least 8 hex digits that matches exactly one run or
performance. `status <performance>` shows every step's run, and `logs <performance>` every step's log in step order,
following from step to step with `--follow`; a one-step performance shows as its run does. Both commands work from
another terminal while a run is going: they read the event store, which `perform` writes as it goes.

## Stages

A **stage** is where an actor runs. Whether troupe can enforce what the actor may touch (its declared effects)
depends on the stage. Stages are found by name (the `troupe.stages` entry point group); troupe never imports one.

Before a runner starts, the stage **admits** the actor or refuses it. A refused actor isn't run, and nothing is
recorded: no event, no artifact.

### The local stage

The local stage (`troupe-stage-local`, registered as `local`) runs the actor as a process on your machine, in the
run's workspace (below). It's the only stage so far, and the default.

**It enforces nothing.** A process on your machine can write any file and reach any host you can. So the local stage
treats every actor's effects as unenforceable, including an actor that declares none: "no effects" is a claim it
can't check either. It refuses every actor with `stage.effects-unenforced` unless the policy setting
`allow_unenforced_local_stage` is true (decision [#3](https://github.com/troupe-run/troupe/issues/3), option C).

When policy allows it, every event the run records says so in its lineage:

```json
"stage": {"name": "local", "effects": "unenforced",
          "allowedBy": {"setting": "allow_unenforced_local_stage", "source": "env"}}
```

A run's effect check (the actor's `expect`) isn't enforcement. It checks after the run that the actor produced what it was
for, and a passing check doesn't make the run's effects count as enforced. A stage that can enforce effects, such
as a Docker stage, comes later.

### Workspaces

An actor's `workspace` says where its runs work: `worktree` (the default) or `theatre`. `troupe.core.workspaces` makes
a worktree run's workspace through the VCS port alone, so it doesn't depend on the stage (worktree-stage design D8):

1. Refuse before anything is written: `vcs.worktrees-unsupported` (the plain filesystem adapter) or
   `workspace.no-head` (no commit yet).
2. After the run's lease and its direction's artifact, list what differs from HEAD (`workspace.uncommitted-unseen`
   when anything outside `.troupe/` does), and record `Run.Started`, naming the worktree before any of it exists, so a
   perform killed from here on leaves a run that `status` shows and `discard` clears (account-for-every-worktree
   design D2). Then `git worktree add --detach --no-checkout` at `.troupe/local/worktrees/<run id>`, clone each file
   that matches HEAD from the theatre (`troupe.platform.clones`), check out the rest, check out again from git any file that differs from HEAD, and
   write the result as the baseline tree the run's diff is taken from, and record `Run.WorktreeMade`. A failure from
   here until the runner starts ends the run `could-not-start`, keeping a worktree that was made.
3. Snapshot the repository's shared state (refs, config, hooks), run the actor in the worktree (at the theatre's
   prefix when the theatre is a subdirectory), snapshot again, and capture the diff from the baseline (`.troupe/` left out) into the
   artifact store. Both go in the run's end; a failure to capture is recorded there, never raised.
4. `accept` applies the diff with `git apply --check` then `git apply`, records `Run.ChangesAccepted`, and removes the
   worktree. `discard` removes it and records `Run.ChangesDiscarded`. Both hold `.troupe/local/runs/<id>/settle`.

A worktree is a workspace, not a boundary: it doesn't change the stage's admission or the `stage` lineage.

## Policy

Policy settings decide what troupe may do, whoever asks. troupe reads them through one place (`troupe.core.policy`),
and never from a command's request, so no client can loosen them.

| Setting | Default | What it allows |
|---|---|---|
| `allow_unenforced_local_stage` | `false` | Running an actor on a stage that can't enforce its declared effects, such as the local stage |
| `allow_mark_merges_resolved` | `true` | Marking a rewritten conflicted config file resolved in git's index, when the setting `mark_merges_resolved` is on ([config.md](config.md#settings)) |
| `compaction` | `actors` | Which actors' runs may compact when their engine's context fills: `actors`, each actor's `onContextFull` decides; `all`, every actor that doesn't say `fail`; `none`, no actor, and one that asks is refused with `policy.compaction-forbidden` |
| `runner_env_allowed` | any name | The variables a run's pass-through list may name: names or `*`-ended prefixes, comma-separated, ignoring case; any other is refused with `policy.runner-env-forbidden` (env-passthrough design D7) |
| `runner_env_forbidden` | none | The variables no pass-through list may name, in the same form; it wins over `runner_env_allowed` |
| `allow_unmasked_runner_env` | `true` | Listing a variable in an actor's or the theatre's `env` with `mask: false`, so its value passes unmasked; false refuses such a list with `policy.runner-env-unmasked` (owner decision on #754) |

Policy also caps a run's limits (run-limits design D7), read by `policy.read_run_ceilings` rather than
`read_policy`, since only perform needs them. Unset, each sets no ceiling; a value set beyond one is refused with
`policy.limit-exceeded`, never clamped, and a default beyond one takes it, recorded with source `policy`.

| Ceiling | What it caps |
|---|---|
| `max_run_timeout`, `max_start_timeout`, `max_silence_announce`, `max_cancel_grace` | That duration limit, in its `runs` field's form (the cancel grace's at least 10s) |
| `max_transcript`, `max_stderr` | That size limit, such as `2GiB` |
| `require_fail_fast_on_auth_retry` | When true, no layer may turn `runs.failFastOnAuthRetry` off |

**Setting it, for now.** Until policy has files of its own (#71), the only way to set a policy is an environment
variable: `TROUPE_POLICY_` and the setting's name in capitals. This is interim, and policy files replace it.

```console
export TROUPE_POLICY_ALLOW_UNENFORCED_LOCAL_STAGE=true
```

- A flag's value must be exactly `true` or `false`, and `compaction`'s exactly `actors`, `all` or `none`. Anything else
  (`yes`, `TRUE`, `1`) fails the command with `policy.invalid-value`; it never falls back to the default.
- Unset or empty means the default.
- Lineage records where the value came from (`env` or `default`) for every run it allowed.
- A run's start records its `onContextFull` and where it came from: `actor`, `policy` (when `compaction` is `all` or
  `none` and the actor doesn't set it) or `default`.

## Notices and errors

These are the codes runs add. The others a run can meet are listed with their own part: the run host's outcomes,
errors and notices (`run.silent`, `run.retrying`, `run.estimate-dropped`) in
[runners.md](runners.md#how-troupe-runs-a-runner), the audition's warm-up notices (`runner.warming-up`,
`runner.warmed-up`, `runner.warm-up-failed`, `runner.warm-up-cut-off`) in
[runners.md](runners.md#the-runtime-and-its-credential), and the runtime's refusals (`runtime.unfit`,
`runtime.no-model`, `runtime.credential-*`, `runtime.insecure-endpoint`) in
[config.md](config.md#notices-and-errors).

| Code | When |
|---|---|
| `theatre.not-found` | No directory from here upwards holds `.troupe/` |
| `theatre.exists` | `troupe init` was run where a theatre already is, here or above, or where a `.troupe` that isn't a directory is in the way |
| `runner.unknown` | The actor's runner isn't one troupe knows: it was uninstalled after it was configured |
| `runner.not-installed` | troupe knows the actor's runner but its package isn't installed here; it names the `troupe-run[<runner>]` extra that installs it, or, for a runner in the base install, says to reinstall troupe or run `uv sync` in a checkout |
| `stage.unknown` | No stage of that name is installed |
| `stage.effects-unenforced` | The stage can't enforce the actor's effects, and policy doesn't allow running it anyway |
| `policy.invalid-value` | A policy variable is set to a value its setting doesn't accept: other than `true` or `false` for a flag, other than `actors`, `all` or `none` for `compaction`, or, for `runner_env_allowed` and `runner_env_forbidden`, an item that isn't a name, a `*`-ended prefix or `*` alone (shown by its place, never its text) |
| `policy.compaction-forbidden` | The actor's `onContextFull` is `compact`, and the `compaction` policy is `none` |
| `policy.runner-env-forbidden` | A run's pass-through list names a variable that `runner_env_forbidden` matches, or `runner_env_allowed` doesn't |
| `policy.runner-env-unmasked` | A run's pass-through list names a variable with `mask: false`, and `allow_unmasked_runner_env` is false |
| `runner-env.reserved` | A run's pass-through list names one of troupe's own `TROUPE_*` variables |
| `runner-env.duplicate` | A run's pass-through list names one variable twice, ignoring case |
| `runner-env.credential` | A run's pass-through list names the variable its runtime's credential is read from |
| `runner-env.too-short` | A variable a run's pass-through list names is set to a value too short to mask |
| `policy.limit-exceeded` | A run limit a person set (`--timeout`, a step's, the actor's or the theatre's `runs`, or a `TROUPE_SETTING_RUN_*` variable) is beyond policy's ceiling, or turns fail-fast off where policy requires it; nothing is recorded |
| `run.out-of-sequence` | A run event isn't the next one its run expects, or a run event or notice arrived after the run ended: a fault, never retried |
| `run.recording-failed` | A run event, a notice raised for the run, or the run's end, couldn't be recorded, so the run was stopped |
| `run.not-found` | No run or performance here has an id starting with what was given |
| `run.ambiguous-id` | More than one run or performance has an id starting with what was given; it lists them |
| `performance.running` | `accept`, `discard` or `diff` named a performance (or `approve` or `reject` a flow) that a perform, or an approve carrying it on, is still driving, in a step or between two, or that another accept or discard is settling |
| `performance.lock-held` | `accept`, `discard` or approve's carrying a flow on found the performance's lease still locked by a process that has ended: the OS hasn't released the lock yet, so try again |
| `performance.elsewhere` | A command named a performance that another clone or worktree ran (only its home, where its step 1 ran, answers or settles it; nothing ends it from anywhere else, troupe#571), or, in its home, a flow holding progress recorded elsewhere (only `discard` and `diff` are let through) |
| `performance.recorded-before` | `approve`, `reject`, `resume`, `answer`, `accept` or `diff` named an open performance troupe recorded before 0.8.0, which this troupe can't carry on: only `troupe discard` ends it |
| `performance.not-due` | `resume` named a performance whose pause isn't due yet, with no `--now` (its details name the instant) |
| `performance.not-paused` | `resume` named a performance that isn't paused (its fix names what its state allows) |
| `performance.waiting` | `accept` named a performance paused on a tool step's cue: resume or answer it, or discard it (its details name the instant only for a pause on a time) |
| `performance.still-waiting` | `resume` named a performance whose `wait-for` its source says hasn't happened yet: the check is recorded first (`Run.Observed`), and its details name the pull request, its repository, the transition, its status and when the source looked |
| `performance.cannot-cut-short` | `resume --now` named a performance paused on a `wait-for`: only troupe seeing the transition carries it on, so nothing is asked or recorded |
| `performance.asking` | `resume` named a performance that asks a question with no limit, or before its deadline (`--now` included): its fix names `troupe question` and `troupe answer`, and its details the deadline when there is one |
| `performance.not-asking` | `answer` or `question` named a performance with no open question, including one already answered (its fix names what its state allows) |
| `performance.input-refused` | `perform` was given an input its flow doesn't declare, given one twice, missed one, gave one a value its type refuses or one outside a tool's bounds where a step names it, or gave an actor inputs; nothing is recorded, and the value is never repeated |
| `performance.timeout-refused` | `perform --timeout` was given something that isn't a duration longer than zero; nothing is recorded, and the value is never repeated (run-limits design D4) |
| `run.limit-invalid` | An actor step's `runs` holds a malformed limit that config's checks never saw (a merge, say), found as `perform` or `--rehearse` resolves the step's limits; it names the config path and the form, and nothing is recorded (run-limits design D3) |
| `run.reference-refused` | A tool step's reference resolved, when the step started, to an earlier step's output outside the tool input's bounds, or to an actor's optional output its run didn't set: the run ends `could-not-start` with it, and the flow stops |
| `performance.runner-lacks-step-tools` | `perform` (or `--rehearse`) reached a step whose actor declares outputs, on a runner that doesn't offer the step tools; it names the actor and the runner, and nothing is recorded |
| `run.step-tools-unsupported` | An actor that declares outputs ran on a runner that didn't take the `step-tools` capability at the handshake: the run ends `could-not-start`, naming the runner |
| `run.output-missing` | An actor's run ended ok without setting a required output: the run fails, naming the actor, the output and its type |
| `run.output-refused` | An actor's run ended ok with an output its actor doesn't declare, or a value its declaration refuses: the run fails, naming the actor and the output, never the value |
| `performance.settled-whole` | `accept` or `discard` named a run of a performance of more than one step: a flow's work is settled whole, by naming the performance |
| `performance.split` | `approve`, `reject` or `accept` named a split performance (branches that each carried it on were merged): troupe picks none of what they left, and only `diff` and a `discard` of everything they left are let through |
| `performance.out-of-sequence` | A performance's end was recorded after it had already ended: a fault, never retried |
| `run.not-ended` | A run's changes can't be shown or accepted, or a running run discarded, before its end is recorded |
| `run.cannot-carry-on` | Resume can't carry an actor's run on after a mid-step pause: its conversation, worktree or a recorded tree is gone, or it started before runs recorded their limits. It names what's missing; the fix is to discard the performance |
| `run.no-changes` | A worktree run changed nothing, so there's nothing to accept; discard removes its worktree |
| `run.changes-uncaptured` | A worktree run's changes weren't captured (it was interrupted, or capturing failed), so they can't be accepted; it names the worktree |
| `run.changes-conflict` | A run's diff doesn't apply cleanly to the theatre's working tree, so nothing was changed; it names the files, the diff and the worktree |
| `run.not-a-worktree` | A run that worked in the theatre has no changes to show, accept or discard |
| `run.changes-settled` | A run's changes were already accepted, discarded or rejected, which is final, or approved: a flow's step let through, whose work is settled with its flow's through the performance (`accept` or `discard`), or followed with `logs --follow` while the flow carries on |
| `run.waiting-at-gate` | A run's changes wait at its gate for a role's answer, so accept and discard are refused; it names the role and the `troupe approve` or `troupe reject` command |
| `gate.no-cue` | `troupe approve` or `troupe reject` was given a run with no open cue; it names the state its changes are in, and for pending ones `troupe accept` and `troupe discard` |
| `gate.not-a-holder` | An agent identity tried to answer a cue for a role: for now, only a person can answer for one, with or without `--override` |
| `gate.not-held` | A person tried to approve or reject a cue for a role they don't hold without `--override`; details name the role and its holders |
| `question.invalid-answer` | `troupe answer` gave a value the question's answer type doesn't take, or took a recommendation it no longer takes; its details name the field and what's valid, never the value |
| `question.not-a-holder` | An agent identity tried to answer a question for a role: for now, only a person can answer for one, with or without `--override` |
| `question.not-held` | A person tried to answer a question for a role they don't hold without `--override`; details name the role and its holders |
| `question.no-recommendation` | `troupe answer --recommended` named a question that has no recommendation |
| `question.no-longer-fits` | (notice) An ask step's recommendation fitted when the flow was set but not when it was asked (a `today` bound moved past it), so the step failed; its details name the field and what's valid, never the value |
| `question.timed-out` | (notice) A question's deadline passed unanswered and its limit fails the step, or takes a recommendation that no longer fits, so `troupe resume` failed it; its details name the deadline |
| `wait-for.no-such-pr` | (notice) A `wait-for`'s source says the pull request or its repository isn't there, or the theatre has no `origin` and no `repo` was given, so the step failed; its details name the source, the pull request, the repository when given and the error codes, never the credential |
| `wait-for.not-checked` | (notice) A `wait-for`'s source couldn't be asked or couldn't answer as the step started or the agent called it, so it waits unchecked, and the next `troupe resume` asks again; same details |
| `wait-for.timed-out` | (notice) A `wait-for`'s deadline passed before troupe saw its transition, so `troupe resume` failed the step; its details name the deadline |
| `workspace.no-head` | A worktree run needs a commit to start from, and the theatre has none yet |
| `workspace.diff-too-large` | A run's changes make a diff larger than `GIT_DIFF_MAX_BYTES`, so they weren't captured |
| `workspace.waiting` | (notice) Making, filling, capturing or removing a run's worktree has taken longer than `WORKSPACE_ANNOUNCE_AFTER_SECONDS`; at most once per operation |
| `workspace.not-removed` | A run's worktree directory couldn't be deleted (the git adapter's `remove_worktree`), naming the directory and the OS's reason; core turns it into the notice below when it carries on |
| `workspace.not-removed` | (notice) A run's changes are settled (accepted, or discarded with a flow settled whole), or its work went on to its flow's next step, but its worktree couldn't be removed; it names the path, to delete before `git worktree prune`. The settle that ends a flow tries every worktree the flow made again |
| `workspace.uncommitted-unseen` | (notice) The theatre has changes that differ from HEAD; the worktree run starts from HEAD and won't see them |
| `workspace.shared-git-changed` | (notice) Refs, config or hooks that every worktree shares changed during the run; it names hooks first, and discarding won't undo any of them |
| `run.cancelling` | (notice) Ctrl-C was pressed: the run is stopping within its grace period |
| `run.interrupted` | (notice) A run has no recorded end, and the `troupe perform` that ran it has stopped |
| `run.unfinished-elsewhere` | (notice) A run started in another clone has no recorded end here |
| `performance.older-record` | (notice) A performance was recorded by troupe before 0.8.0: status and logs show it as recorded, and only `troupe discard` ends it while it's open |
| `performance.split` | (notice) A performance's history isn't one line: branches that each carried it on were merged, and troupe picks none of what they left |
| `run.forked` | (notice) A run's own history forked: branches that each settled it differently were merged. Its changes read `forked`, with every end (each branch's state, time, branch and event file), and troupe picks none of them |
| `run.scratch-not-removed` | (notice) A run's scratch directory couldn't be removed when it ended; it names the directory |
| `run.scratch-lost` | (notice) A run carried on after a mid-step pause found its scratch directory gone, and made it again, empty; it names the directory |
| `run.passthrough-unset` | (notice) Names a run's pass-through list gives aren't set, or are empty, where it started or was carried on, so its runner doesn't get them; it names them and what listed them |
| `run.scratch-in-theatre` | `RUN_SCRATCH_ROOT` names a directory inside the theatre, so a run's scratch directory would be among the theatre's files; nothing is recorded |
| `client.invalid-request` | A command's or query's request doesn't match its schema; it names the field. Exits 2 |
| `client.unknown-method` | A surface called a command or query troupe doesn't offer. Exits 2 |

## Defaults

Every limit and default runs use has its default in `troupe.core.defaults`.

| Setting | Default | What it is |
|---|---|---|
| `LOGS_LEASE_CHECK_SECONDS` | 1 | How often `troupe logs --follow` checks that the run it follows is still running |
| `STATUS_RUNS_LIMIT` | 20 | How many runs `troupe status` lists when it isn't given `--limit` |
| `ALLOW_UNENFORCED_LOCAL_STAGE` | false | The policy setting `allow_unenforced_local_stage`, when nothing sets it |
| `ALLOW_MARK_MERGES_RESOLVED` | true | The policy setting `allow_mark_merges_resolved`, when nothing sets it |
| `COMPACTION` | `actors` | The policy setting `compaction`, when nothing sets it |
| `ALLOW_UNMASKED_RUNNER_ENV` | true | The policy setting `allow_unmasked_runner_env`, when nothing sets it |
| `WORKSPACE_ANNOUNCE_AFTER_SECONDS` | 2 | How long a worktree operation runs before `workspace.waiting` says so |
| `UNCOMMITTED_NOTICE_PATHS` | 20 | How many of the paths that differ from HEAD `workspace.uncommitted-unseen` names |
| `WORKSPACE` | `worktree` | Where a run works when its actor doesn't set `workspace` |
| `WORKTREES_DIR` | `worktrees` | The directory under `.troupe/local/` that holds each run's worktree, by run id |
