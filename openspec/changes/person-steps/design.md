# Design: person-steps

## Context

See proposal.md for why. After S3 (`step-exits`), S5 (`remove-gates`), and S8 (`agent-roles`, PR #910) and S4
(`step-loops`, PR #931) as they stand:

- **Who does a step.** `agent_roles.holder_problems` (S8 D4) allows a step's `performer` to be a role only when exactly
  one agent and no person holds it; its "0 agents" row refuses the rest, "until people can take steps". The plan
  resolves such a role to its agent (S8 D7) and `Performance.Started` records `role` and `actor` together (S8 D1).
  `Routes.role(step)` carries the role into `Run.Exited`, which records `role` and `holder: true` (S8 D2, D8).
- **Runs that wait.** A tool step's run (`tool_runs.run_tool_step`) starts with no runner, stage or worktree, and an
  ask pauses on a cue (`Run.Paused`, `cue`). `troupe answer` and `troupe resume` carry a paused performance on through
  one path, `resume.carry_on_paused`: the home and driven checks, the flow decider's command decided, decided again
  under the performance's claim, one batch recorded as the person giving it, then `_drive` runs the rest. An answer is
  decided knowing who gives it and config as it stood when they were found (`Answerer`, role-holders D2), and a
  non-holder needs `--override` (`question.not-held`); an agent is refused (`question.not-a-holder`).
- **Deadlines.** An ask step's deadline is recorded with its question; troupe doesn't watch the clock. `troupe resume`
  before it is refused, and after it takes the `timeout` exit as troupe's (`flow_asking`, step-exits D9). An answer
  after the deadline still wins until someone resumes.
- **Worktrees.** A worktree run's worktree is made detached at `HEAD` (`vcs.add_worktree`), filled, and for a later
  step the performance's diff so far is applied uncommitted (`build_on`), giving the tree its diff is taken from. The
  work so far is never a commit. The worktree stays until its changes are settled (run-workspaces), and the settle
  paths remove it (`remove_worktree`). The git adapter's worktrees create no branch and move no ref (vcs spec).
- **Visits.** S4 counts a step's visit (`visits.visit_of`, `StepPosition.visit`, from 1); nothing records it.
- **The audit.** An actor's run records `effect_check` in `Run.Started`, and its end an audit that status and logs show
  (`render_audit`).

## Goals / Non-Goals

**Goals:**
- A role held by people as a step's performer, checked both ways in S8's one function.
- The step's branch and worktree holding the work so far as a commit, and a run that waits for the person.
- `troupe done` with every check the decisions name, carried on through `carry_on_paused`, and rehearsed.
- The step's deadline as an ask's; clean-up with the settle paths; lineage naming the person, role and `holder`.
- Status, perform and logs saying, to someone new to troupe, what's waiting, where to work and the command to finish.

**Non-Goals:**
- Claiming a step before doing it (#932).
- Agents holding roles (S8, #902); agents answering (#903).
- Dropping the built-in `director` (S6, #900).
- Several steps at once (fork and join, #145).

## Decisions

D1 to D7 are the owner's answers to this change's Q1 to Q7 (2026-12-24, through the orchestrator, each option A). The
owner also asked (2026-12-24) that every new message be written for someone who has just installed troupe: what
happened, what to do next and the full command, with no design-only name left unexplained (wording pass #933). D8 on
are this design's.

### D1. No claim: the first holder's `done` does the step (owner, Q1: A)

Nothing claims a person step. Every holder sees it in `troupe status`, and the first `troupe done` recorded does it.
`done` decides again under the performance's claim (`carry_on_paused`), so two at once can't both be recorded. A later
one is refused with `step.already-done`:

```text
troupe: Step review of performance 01JD6… was already done by sam at 10:42 (exit approve), so there's nothing left to finish.
  fix: See where the performance is now: troupe status 01JD6
```

Claiming is a later decision, troupe#932 ("Claiming a person step before doing it").

### D2. Who may run `done`: as answering (owner, Q2: A)

`done` is decided knowing who runs it and config as it stood when they were found, as an answer is:

| Who | Outcome |
|---|---|
| holds the role (people spec), or no people are configured | recorded, `holder: true` |
| a person who doesn't hold it, without `--override` | `step.not-held`, naming the role and its holders; fix `--override` |
| the same, with `--override` | recorded, `holder: false` |
| an identity of kind `agent`, with or without `--override` | `step.not-a-person` |

```text
troupe: Step review of performance 01JD6… is for the role editor, held by ada and sam, and you (bob@example.com) don't hold editor.
  fix: Ask ada or sam to finish it, or finish it yourself anyway, recorded as not holding the role: troupe done 01JD6 --exit approve --message "…" --override
```

**Config, both ways (owner, Q2 A1).** S8's `holder_problems` is the one check, for people and agents. Its table
becomes:

| Agents | People | Problem |
|---|---|---|
| 1 | 0 | none: an agent step (S8) |
| 0 | 1 or more | none: a person step |
| 0 | 0, people configured | `nobody holds editor` |
| 0 | 0, no people configured | none: a person step, which anyone does |
| 1 or more | 1 or more | S8's: held by agents and people |
| 2 or more | 0 | S8's: several agents |

The "nobody holds" problem is on the first step's `performer`, relating the other steps, the role, every actor's
`roles` and every person's `roles`. `config set` refuses any problem in the config it would make, so removing the
role from its last holder is refused, naming the steps; a merge that leaves it is a conflict:

```text
troupe: Step review of flow publish names the role editor as who does it, but nobody holds editor.
  fix: Give editor to a person first (troupe config set --json people.sam.roles='["editor"]'), or name an actor for the step: troupe config set flows.publish.steps.review.performer=<actor>
```

S8 already refuses taking a role from a step's only agent the same way (its test
`test_taking_the_role_from_its_one_agent_is_refused_naming_the_step`); this change only widens the "0 agents" row.

### D3. No `--commit` means nothing changed, checked (owner, Q3: A)

| `done` | The step's branch and worktree | Outcome |
|---|---|---|
| no `--commit` | branch at its base, worktree clean | recorded, changes `none` |
| no `--commit` | branch has commits since its base | `step.branch-moved`, the count, fix `--commit <branch>` |
| no `--commit` | uncommitted changes in the worktree | `step.uncommitted`, naming the files |
| `--commit X` | X descends from the base | recorded, diff base..X |
| `--commit X` | uncommitted changes in the worktree | recorded without them, notice `step.uncommitted-left-out` |
| `--commit X` | X doesn't descend from the base | `step.not-descended`, naming X and the branch |
| `--commit X` | X isn't a commit the repository has | `step.no-commit`, naming X |

"Descends from the step's branch" is read as "descends from the base commit the step's start recorded" (D9), so
commits the person adds to the branch, or to a branch of their own off it, count. `.troupe/` is left out of the diff,
as for any run. When the worktree is gone (deleted by hand), the uncommitted check reads nothing and says so in the
notice.

### D4. The deadline is an ask's (owner, Q4: A)

The step's `timeout` gives the run's deadline, recorded in its cue (D10): the pause's time plus the timeout. troupe
doesn't watch the clock.

- `troupe resume` before the deadline is refused, naming the role, step and deadline, and how to finish it.
- After it, `resume` records `Run.Exited timeout`, troupe's, with the role and `holder: true` (S8 D2), then follows the
  route; unrouted, the performance ends `timed-out` with its work held (step-exits D7).
- A `done` after the deadline, before anyone resumes, is the person's.
- No `timeout`: no deadline. `resume` is refused, saying the step waits for `troupe done` or `troupe discard`.
- `troupe perform --timeout` and the actor's and theatre's run timeouts don't apply: they limit an agent's process.

Status: `waits until 10:00 tomorrow`, and once passed `overdue since 10:00: troupe resume 01JD6 takes its timeout exit
(to write)`.

### D5. Clean-up with the settle paths (owner, Q5: A)

A person step's worktree and branch stay while the performance carries on. Every path that removes a run's worktree
when its changes settle (the landing, a `discard` end, `troupe discard`, and later work built on it settling) removes a
person step's worktree, then deletes its branch through the port's safe delete (D11). It keeps the branch, and sends
`step.branch-kept`, when:

- it's checked out in another worktree or checkout: fix `git switch` away there, then `git branch -D <branch>`;
- its tip isn't the commit `done` took (or the base, for a step done with no commit): fix the same, after looking at
  what's on it.

A branch already gone is nothing to do.

### D6. Rehearsing `done` (owner, Q6: A)

`troupe done … --rehearse` goes through `carry_on_paused`'s rehearsal: every check (D1 to D3), nothing recorded, no
branch or worktree touched. It shows:

```text
troupe: rehearsal: troupe done 01JD6 would record step review as done by sam, as editor (holds it).
  changes: 2 files (1 added, 1 modified), from troupe/01JD6…/review-1's start to 4e1f2a7
  exit: approve → land: the landing would apply cleanly to your files
```

For a route to a step, the rest is perform's rehearsal of the steps after it, as an answer's is.

### D7. What the person is told (owner, Q7: A)

`troupe status`, for sam:

```text
→ 01JD6…  publish  step review waits for you to do it, as editor (held by you, ada)
    work on the branch troupe/01JD6…/review-1, in .troupe/local/worktrees/<run id>, or in your checkout: git switch troupe/01JD6…/review-1
    finish:  troupe done 01JD6 --exit approve|amend --message "what you did" [--commit <commit or branch>]
```

A step whose one exit is `done` shows no `--exit`. `troupe status <performance>` adds the step's direction and the
earlier steps' briefs, and says they're in the worktree's `.troupe/performance/`. `troupe perform`, `troupe answer`,
`troupe resume` and a `troupe done` that stop at a person step print the same lines, and exit 4.

Person steps are listed with the questions and cues: the reader's first, marked `→ `, as status already does.

### D8. A person step is planned as a third kind of step

`plan.py` gains `_PersonStepPlan(step, role, direction, exits, timeout, position)`, beside `_StepPlan` and
`_ToolStepPlan`. `plan_steps` gives it for a step whose `performer` is a role `holder_problems` reads as people's
(`agent_roles.performed_by(config, role) -> "agent" | "people"`, beside S8's `agent_for`). Its `recorded()` is
`{performer, role, exits}`, with no `actor`: S8's `dependentRequired` becomes `actor` requires `role`, and `role`
alone means people (performance-started schema). An S8 record has no role without an actor, so nothing old reads
differently.

The rehearsal shows `performer: editor (done by a person who holds it: ada, sam)` and the step's exits.

### D9. The step's run: start, branch, worktree, pause

`runs/person_steps.run_person_step`, called from `_drive` as `run_tool_step` is:

1. Mint the run id, take its lease, and record `Run.Started` (lineage: whoever ran the command, as a tool run's), a
   new third shape, "A person's step": `person: {role}`, `direction` (stored), `workspace` (kind `worktree`, path,
   `branch`, `builtOn`), `step`, `seq`, `came_from`. No `actor`, `runner_requested`, `stage`, `effect_check`,
   `limits` or `tool`.
2. Make the branch and worktree through the port (D11): `HEAD`, then the work so far applied and committed as
   troupe's commit (D12), on `troupe/<performance>/<step>-<visit>`. With no work so far, the branch is at `HEAD`.
   Record `Run.WorktreeMade` with `base`, the commit the branch starts at.
3. Write the history files (`.troupe/performance/`) into the worktree, uncommitted, as for an agent's step.
4. Record `Run.Paused`, troupe's, with the new cue kind `step` (D10).

A failure before the pause ends the run `could-not-start`, removing what was made (worktree and branch) as a failed
worktree run does. `perform` then stops with exit 4 and D7's lines.

The visit comes from `StepPosition.visit` (S4); until #931 merges, `person_steps.visit_of(position)` gives 1.

### D10. The cue and the decider

`run-paused`'s `cue` gains `stepCue`: `{kind: "step", role, until?}`. The fold's phase reads it as waiting for a
person (`flow_paused`). The decider gains `flow.Done(ref, who, config, commit, exit, message, override)`:

- refused unless the performance waits at a person step (`step.not-waiting`, naming what it waits for);
- D1's `step.already-done` after it's done; D2's holder rules; the exit checked against the step's recorded exits
  (`step.exit-needed` when several and none given, `step.no-such-exit` naming them);
- allowed, its batch is `Run.Ended` (outcome `succeeded`, the changes from D3), and `Run.Exited` (exit, reason the
  message, role, `holder`) with the person's lineage; then the route, as an answer's.

`troupe done` is `carry_on_paused(Paused(run, "done", …, identify=True))`. The commit checks and the capture (D11)
run before the decision, outside the claim, as resume's `captured` does for a failed limit, and their result is the
command's `changes`; the decision taken again under the claim re-reads the branch's tip.

`Resume` on a person step: D4's rows, in `flow_paused` beside the ask's deadline row.

### D11. The VCS port

New operations, refused by an adapter that can't make worktrees with `vcs.worktrees-unsupported`:

- `add_branch_worktree(path, branch, at) -> None`: a worktree on a new branch at `at`; refused, changing nothing, when
  the branch exists (git's own refusal, `vcs.failed`; the step checks `branch_tip` first, D14);
- `uncommitted_in(path) -> tuple[str, ...]`: what differs from the worktree's own HEAD (D3);
- `commit_worktree(path, message, author) -> str`: commit everything in the worktree on its branch. `Author(name,
  email, hooks)` says who it's by and whether the repository's hooks run: with no hooks the git adapter uses plumbing
  (`write-tree`, `commit-tree --no-gpg-sign`, `update-ref`), so no hook runs and the person's signing setting doesn't
  apply; with hooks, `git commit`. Who the author is is D12's;
- `resolve_commit(name) -> str | None`: a sha or branch to its commit, after `--end-of-options`;
- `descends(commit, base) -> bool`, `commits_since(base, tip) -> int`;
- `capture_commits(base, commit, leave_out, out) -> Captured`: the diff between two commits, with the capture's options
  and size limit (the git adapter shares `diff_between` with `capture`);
- `branch_tip(branch) -> str | None`;
- `delete_branch(branch, expected) -> BranchKept | None`: deletes it (`git update-ref -d <ref> <expected>`) only when
  its tip is `expected` and `git worktree list` shows it checked out nowhere, the main checkout included; otherwise
  `BranchKept(tip, checked_out)`. A branch that doesn't exist is nothing to delete.

The git adapter's are in `troupe_vcs_git/branches.py`. The vcs spec's "leave its refs alone" holds for every worktree
but a person step's, which makes exactly its branch.

### D12. troupe's commit of the work so far — open (Q8)

The commit's author and committer, and its message. See Open Questions.

### D13. Shared-state reports and the step's branch — open (Q9)

Whether another performance's agent run, running while this branch is made or deleted, reports it as a shared change.
See Open Questions.

### D14. The branch's performance id, and a branch that already exists — open (Q10)

See Open Questions.

### D15. Lineage and the audit

- `Run.Exited` at a person step: the person's lineage (actor the identity, mapped to the person), `role`, `holder` (D2).
  troupe's `timeout` there: troupe's lineage, `role`, `holder: true` (S8 D2).
- The landing's approvals entry (`path_approvals.landing_approvals`) takes the actor, role and `holder` from that
  `Run.Exited`, as S8's does: `review#1 approve (sam, editor, holder)`.
- No `effect_check` and no audit: the run summary's `audit` is absent, and status and logs say
  `done by sam, as editor: a person's work isn't checked against declared effects`.

### D16. Status, logs and the client protocol

- The status result's waiting items gain kind `step`: performance, flow, step, visit, role, holders, branch, worktree
  path, exits, `until`, and whether it's overdue.
- A run summary of a person step: kind `person`, role, branch, base, and once done the person, exit and commit.
- Logs show the start (`step review (editor): waiting for a person who holds editor, on troupe/01JD6…/review-1`), the
  `done` (`done by sam, as editor (holds it): exit approve ("Reads well"), commit 4e1f2a7`), and D15's line.
- The client protocol gains `done` (request: run, commit?, exit?, message, override, rehearse; result: run, rehearsed,
  carried_on, as answer's).

### D17. Errors and notices

New codes, each with a problem and a fix that names the full command: `step.not-waiting`, `step.already-done`,
`step.not-held`, `step.not-a-person`, `step.exit-needed`, `step.no-such-exit`, `step.no-commit`, `step.not-descended`,
`step.branch-moved`, `step.uncommitted`, `step.branch-exists` (D14); notices `step.uncommitted-left-out` and
`step.branch-kept`. Exit codes follow answer's: a refusal 1, usage 2, waiting 4.

### D18. Old records

No older troupe recorded a person step, a `stepCue` or a step's branch, so this change needs no test of "old". Old
performances follow the existing 0.8.0 rule.

## Risks / Trade-offs

- **[S8 changes the same check and plan]** The order is set: this change rebases onto S8 once #910 merges, and the
  role table stays one function (D2).
- **[Two holders working at once]** D1 accepts it; status names who did the step and when, and #932 may add a claim.
- **[A person's commit could touch `.troupe/`]** Left out of the diff, as for any run.
- **[The branch is in the shared repository]** It's the one ref troupe makes; D5 deletes it safely and says when it
  can't.
- **[`done` captures before the claim]** The decision under the claim re-reads the tip and refuses if it moved, as
  answering re-decides.

## Migration Plan

None: pre-1.0, and no old record holds a person step.

## Open Questions

- **Q8 (D12): troupe's commit of the work so far.** Recommended: author and committer `troupe <troupe@localhost>`,
  message `troupe: the work so far of performance <id>, before step <step> (visit <n>)`, committed with no hooks. The
  alternative is the identity of the person who ran the command that reached the step, with their hooks.
- **Q9 (D13): shared-state reports.** Recommended: an agent run's shared-state comparison leaves out the person-step
  branches troupe made or deleted while it ran, as it leaves out its own worktree's registration. Alternative: report
  them as any ref.
- **Q10 (D14): the branch's name and a clash.** Recommended: the full performance id in the branch
  (`troupe/3f2a9c1e-5b7d-…/review-1`), so it can't clash with another performance's; a branch that already exists
  ends the step's run `could-not-start` with `step.branch-exists`, naming the branch and `git branch -D` as the fix.
  Alternative: the id's first 8 characters (`troupe/3f2a9c1e/review-1`), as commands accept it.
