# Proposal: a person does a step for their role, and picks its exit

Issue: troupe-run/troupe#901, slice 7 of 0.8.0 ("Flow graph"), under #882. The owner decided the shape on #839
(2026-12-21) and in 0.8.0's scoping (2026-12-22,
[#881 decisions](https://github.com/troupe-run/troupe/issues/881#issuecomment-7933134824),
[the old-records rule](https://github.com/troupe-run/troupe/issues/881#issuecomment-7933811275), and
[#882's comment on `troupe done`](https://github.com/troupe-run/troupe/issues/882#issuecomment-7933141175)). The
owner answered this change's questions Q1 to Q7 on 2026-12-24, through the orchestrator (design D1 to D7). It builds
on S3 (`step-exits`), S5 (`remove-gates`), S8 (#902, `agent-roles`, PR #910) and S4 (#899, `step-loops`, PR #931).

## Why

After S8 a step's `performer` can name a role, but only one an agent holds: a step can't be a person's work. #839
decided that a flow's nodes are tasks done by a role, held by a person or an agent, so that swapping one for the other
is a config change. This slice is the person's side: a person who holds the step's role does the work on a branch troupe
prepares, and finishes it by picking one of the step's exits, as an agent does with its finishing tool.

## What Changes

- **A step's role may be held by people.** A step whose `performer` is a role held by one or more people and no agent
  is a person step. With people configured, a role nobody holds is refused as a performer, from whichever change
  leaves it unheld: setting the step, or taking the role from its last holder. A merge that leaves it is a conflict.
  This widens S8's one-agent rule in the one check, for people and agents both.
- **troupe prepares the step.** When the flow reaches a person step, troupe makes the branch
  `troupe/<performance>/<step>-<visit>` holding the performance's work so far, as one commit of troupe's on top of
  `HEAD`, and a worktree on that branch. The step's run is recorded with no runner, stage or effect check: it names the
  role, the branch, the commit it starts from, and its deadline when the step has a `timeout`. The run then waits for
  the person, and `troupe perform` stops with exit 4.
- **troupe tells the role's holders where to go.** `troupe status` shows three lines for the step: who it waits for,
  where to work (the worktree's path, or a branch of your own from the step's), and the `troupe done` command with the step's
  exits. `troupe status <performance>` adds the step's direction and the earlier steps' briefs, which are also in the
  worktree's `.troupe/performance/` history. `troupe perform`, and a `troupe done` that leads to another person step,
  print the same lines.
- **New command `troupe done <performance> [--commit <sha or branch>] [--exit <exit>] --message "…"`.**
  - The first holder whose `done` is recorded does the step (no claim; claiming is #932's to decide). A later `done` is
    refused, naming who did it and when.
  - A person who doesn't hold the role is refused with `step.not-held`, unless they give `--override`, recorded with
    `holder: false`. An agent identity is refused with `step.not-a-person`.
  - `--commit` must descend from the commit the step started from, or it's refused, naming both. The step's diff is
    from that commit to the one named, captured and stored as any run's is.
  - With no `--commit`, the step changed nothing, and troupe checks that: a branch with commits since the step started
    is refused with `step.branch-moved`, and uncommitted changes in the step's worktree with `step.uncommitted`. With
    `--commit`, uncommitted changes are left out, with the notice `step.uncommitted-left-out`.
  - `--exit` may be left out only when the step's one exit is `done`. An exit the step doesn't have is refused,
    naming its exits.
  - `--message` is required: it's the exit's reason and the step's brief, which the next step is told.
  - `done` carries the performance on, as `troupe answer` does: the exit's route runs, up to the landing.
  - `--rehearse` makes every check and records nothing. It shows who it would record, the diff's counts, the exit and
    its route, and for the landing whether it would apply cleanly.
- **The step's `timeout`** is how long it waits for the person, as an ask step's deadline: `troupe resume` before it
  is refused, and after it takes the `timeout` exit as troupe's. A `done` after the deadline, before anyone resumes,
  still counts. A step with no `timeout` waits until done or discarded. `troupe perform --timeout` doesn't apply.
- **Cleaning up.** The step's worktree and branch stay while the performance carries on, and both go when its changes
  are settled. A branch checked out somewhere else, or holding commits past the one `done` took, is kept, with the
  notice `step.branch-kept` and the command to delete it.
- **Lineage.** `Run.Exited` names the person, the role and `holder`, and so does the landing's approvals entry. The run
  records no effect check, and status and logs say a person did the step and it wasn't audited against declared
  effects.
- **Records from before this change** need no rule of their own: no older troupe recorded a person step.
- **Docs:** a page on doing a step yourself (stagecraft), the CLI reference, flows and roles, events, the glossary's
  *step*, and the error and notice codes.

## Capabilities

### New Capabilities

- `person-steps`: a person doing a flow's step for a role they hold: its branch and worktree, the hand-over, `troupe
  done` and its refusals, its deadline, its clean-up and its rehearsal.

### Modified Capabilities

- `roles`: a step's role may be held by people (S8's one-agent rule widened), refused when nobody holds it.
- `flows`: the rehearsal of a person step, the brief the next step is told, and an agent step built on a person's
  commit; a person's step read back in `step.json` with kind `person` and who did it, and named so in a later step's
  direction (D20).
- `step-tools`: `Steps` lists a person's step with its role and who did it (D20).
- `run-workspaces`: a person step's worktree is on a branch, and removing it deletes the branch.
- `vcs`: the port makes a branch holding a commit of troupe's, says whether one commit descends from another, diffs
  two commits, and deletes a branch it made only when it's safe.
- `effects`: a person step's run has no audit.
- `lineage`: an exit chosen by a person doing a step names them, the role and `holder`.
- `status-and-logs`: status's lines for a person step, `status <performance>`'s direction and briefs, and the run's
  summary saying it wasn't audited.

## Impact

- `packages/troupe`:
  - config: `agent_roles.holder_problems` (S8's), the plan's role resolution (`plan.py`), `Performance.Started`'s step
    record naming the role's kind;
  - the drive: a person step's run, its branch, worktree and pause (`perform.py`, a new `runs/person_steps.py`);
  - the decider: a `Done` command beside `Answer` (`flow.py`, `flow_paused.py`), carried on by
    `resume.carry_on_paused`; the deadline in `resume`;
  - the aggregate and projections: the person step's start, its cue, its end with the person's diff;
  - clean-up with the settle paths (`holding`, `flow_ends`, discard);
  - queries, status, logs, rehearsal; the CLI's `done` command, its parser, rendering and exit codes;
  - `core/vcs.py`'s port.
- `packages/troupe-plugin-sdk`: `Steps` reads a person's step (D20).
- `packages/troupe-vcs-git`: the branch, ancestry, commit diff and branch deletion operations. `troupe-vcs-files`
  refuses them as it refuses worktrees.
- `protocol/schemas`: `events/run-started` (a person step's run), `run-paused` (its cue), `run-ended`, `run-exited`;
  `client/` the done request and result, status's step line; `performance/step` (kind `person`, D20); error and
  notice codes. A minor protocol bump.
- Sequencing (orchestrator, 2026-12-24): S8 (#910) changes the same role check and plan; this change rebases onto it
  once it merges, and builds only what S8 doesn't touch before then. S4 (#931) gives the visit (`StepPosition.visit`),
  read through one function that gives 1 until it merges.
