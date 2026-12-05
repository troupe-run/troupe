# Design: merge-fork-winner

## Context

A run is written by one `perform` in one clone, but its gate is answered later, by a person, on whatever branch they
are on. `.troupe/local` isn't branch-scoped, so the same clone can approve a waiting run on branch A, switch, and
reject it on branch B. Merging the branches leaves the run's stream with two heads.

What `main` does with that today (reproduced at 9f4f1e84, a one-step gated flow):

- The performance's chain forked too, so `store.splits()` names it, and its summary reads `split` with both ends
  (`completed` on one branch, `rejected` on the other) and the `performance.split` notice (#553).
- approve, reject, accept and discard naming the run or the performance are refused with `performance.split`.
- The run is folded by `fold_runs` from every record in merge order. `RunView.apply` overwrites `settled` on each
  settling event, so the run's `changes.state` is whichever settle was folded last (`rejected` here), with that
  event's `settledAt`. Its `gate` lists both answers. `troupe diff <run>` is allowed and reports `rejected`. The
  approved work is in the person's files.

## Goals / Non-Goals

**Goals:** a forked run never reads as one settled outcome; status says it forked, with every end and where each came
from, and gives a notice; commands are refused or allowed honestly; the store's "record a settling event" fix never
reaches a person.

**Non-Goals:** settling a forked run (troupe has no command that picks an end, and this change adds none); changing
how a split performance reads or what its discard settles; record formats.

## Decisions

### D1. A forked run's changes read `forked`, with its ends

`changes.state` gains `forked`. A forked run's `changes` carries `ends`, two or more `runEnd`s:
`{state, at, branch?, file}`, where `state` is the changes state that branch alone reads (`approved`, `rejected`,
`accepted`, `discarded`, or an open state such as `waiting`), `at` the lineage time of that branch's latest event on
the run, `branch` the branch its lineage names (absent when detached or the adapter has none), and `file` the event
file, relative to the theatre. This mirrors `performanceEnd`. A forked run's `changes` has no `settledAt`, `files` or
`worktree`, and keeps the captured counts and diff, which are the same on every branch: the run ended once, before
its gate.

A fork whose ends agree still reads `forked`: picking one end's time or kept files would pick a winner, and the store
reports it forked. It's rare: the same decision on both branches is one event, so it never forks the stream; only
different histories that end in the same state do.

*Alternative:* keep the merged state and add a `forked: true` flag. Rejected: every reader that doesn't know the flag
would still read one outcome, which is the bug.

### D2. Ends are read from the run's own heads

For each head of the run's stream (a record in `store.history` that no other record of the stream names as a parent),
the records it descends from (following `parents` within the stream) are folded alone; that fold's changes state is the
end's state, and the head record gives `at`, `branch` and `file` (`queries.run_ends`). The run's own stream is what
forked, so its heads are the authority. The performance's chain lines (`chain_lines`) are not used: they are cut at the
performance's first join, and a run's fork is the run's.

The projection itself stays a pure fold. `queries.read_runs` and logs' single-run read attach the ends for every stream
`store.forks()` names (`queries.with_forks`), so status, logs and diff, and the flow decider's reads, all see one shape.

### D3. Status gives `run.forked`

Status gives one `run.forked` notice per forked run it lists, with details `{run, performance, ends}`. Its problem
says what each end is ("approved on main; rejected on other") and that troupe picks none of them; its fix is the same
as the performance's `performance.split` notice (`split_fix`), since everything that can still be done is done
through the performance. The performance's notice stays as it is.

### D4. Commands: refused through the performance, no new refusal

Every event on a run joins its performance's chain, so a fork of a run's stream is a fork of the chain, and the
performance is split (spec: event-store, "Each performance's events form one chain"). Every settling command naming
the run or its performance is already refused with `performance.split`, before any effect. This change pins that with
tests rather than adding a second refusal, and rewords `_forked_refusal`'s fix, which said troupe can't record "until
it reads forked runs (troupe#572)": it now says troupe records nothing on a run whose history forked, and that the
files hold whatever the merge kept.

diff stays allowed: it shows the captured work, which is the same on every branch, and now reports `forked`.

### D5. Loading a forked run stream refuses in troupe's words

`store.load` of a forked stream raises `events.stream-forked` with the store's fix ("Settle the fork: record a
settling event..."), which is no command a person has. Run streams are loaded in `handling.plan_for`, `handling.record`
and the perform's end (`recording._Recorder._end`). A helper beside `load_performance`, `load_run`, catches that
error and raises the same code with a problem that names the run and says its own history forked across merged
branches, and a fix that says nothing else is affected and troupe records nothing more on it. Those three sites load
through it. Today the decider refuses first, so this is defence in depth, tested at the store layer.

`plan_for` and `record` also load performance streams, so they go through `load_stream`, which says which kind of
stream forked. A performance's stream forks when branches ended it differently, so its wording says the performance
is split, never `load_performance`'s "its start, not its ends, differs", which `read_performance` uses only for a
fork its ends don't explain (review of #666).

### D6. The gate's history is kept

`gate` lists every answer recorded, from both branches, each with its time. It's history, and with `changes`
reading `forked` it no longer reads as a sequence that ended in the last answer.

## Risks / Trade-offs

- **A new changes state reaches the flow decider.** `split_left` treats a run as settled for good from each line's
  own fold, not the merged state, so a forked run's `forked` doesn't change what a split discard settles; a forked
  run it would include still meets `_discard_split`'s existing refusal. The split tests in
  `test_flows_home*.py` and `test_flows_matrix*.py` cover these shapes and must pass unchanged.
- **Reading ends costs a walk per forked stream.** Only forked streams are walked, and forks are rare.
