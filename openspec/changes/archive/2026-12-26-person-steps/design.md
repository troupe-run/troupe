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
- **Visits.** S4 counts a step's visit (`visits.visit_of`, `StepPosition.visit`, from 1), and `Run.Started` records it.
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

D1 to D7 are the owner's answers to this change's Q1 to Q7 (2026-12-24, through the orchestrator, each option A), and
D12 to D14 the owner's answers to Q8 (B, with Q8a: A), Q9 (A) and Q10 (A, for now) the same day, and on 2026-12-25
to Q8b (reversed) and Q8c (A): no pause for hooks. The owner also asked (2026-12-24) that every new message be
written for someone who has just installed troupe: what happened, what to do next and the full command, with no
design-only name left unexplained (wording pass #933). The rest are this design's.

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

`troupe discard` says what it did with them (coordinator decision, 2026-12-26: B, after the review of 372d5cda found its
old line "any branches … the run made are still there" false for a person's step). Its result gains `branches`, every
person step's branch it reached, by the `remove` effect or the sweep after it, each `deleted` or kept, and the CLI
prints `deleted branch <branch>` for each it deleted. Its note on git state names only what's still there, so it's true
for every run:

```text
run 4ed34f3f-… discarded: removed .troupe/local/worktrees/4ed34f3f-…
deleted branch troupe/6c4bd4f8-…/review-1
troupe: discarding removes files, and the person's step branch above, which troupe made, but no other git state: any
  other branches, tags, stashes, config or hooks the run made are still there (troupe status shows what it saw change).
```

A kept branch prints no line of its own: its `step.branch-kept` notice says why, and it's still there, as the note
says. A run with no person's step reads as before.

A rehearsal (`troupe discard --rehearse`) says what the discard would do with each branch, deleting nothing
(coordinator decision, 2026-12-26: A, after the review of bc8b6adf). It decides each by the discard's own code, so the
two can't drift: the runs its effects reach, the sweep's by the sweep's own selection, with the runs the discard
settles read as settled, since only the record changes what a sweep reaches, and only for those; then the port's
`branch_kept`, the check `delete_branch` makes, not counting the step's own worktree, which the discard removes
first; and the same reason text the notice gives:

```text
discarding run 4ed34f3f-… would remove .troupe/local/worktrees/4ed34f3f-…
would delete branch troupe/6c4bd4f8-…/review-1
```

or `would keep branch troupe/6c4bd4f8-…/review-1: it's checked out in /home/sam/blog`. Its JSON result lists each as
the discard's does, with `reason` for a kept one. Only a delete that fails can't be foreseen.

### D6. Rehearsing `done` (owner, Q6: A)

`troupe done … --rehearse` goes through `carry_on_paused`'s rehearsal: every check (D1 to D3), nothing recorded, no
branch or worktree touched. It shows:

```text
troupe: rehearsal: troupe done 01JD6 would record step review as done by sam, as editor (holds it).
  changes: 2 files (1 added, 1 modified), from troupe/01JD6…/review-1's start to 4e1f2a7
  exit: approve → land: the landing would apply cleanly to your files
```

The counts are the step's own changes, from its branch's start to the commit named; with no `--commit`,
`changes: none: the step changed nothing`. Someone who doesn't hold the role reads `(doesn't hold it: an override)`.
For `land`, the flow's whole work is checked against your files as the landing checks it, changing nothing: a file
that wouldn't apply reads `the landing would conflict in post.md`. `discard` reads `the work would be thrown away`.
The client result carries this as `doing` (D16). For a route to a step, the rest is perform's rehearsal of the steps
after it, as an answer's is.

### D7. What the person is told (owner, Q7: A)

`troupe status`, for sam:

```text
→ 01JD6…  publish  step review waits for you to do it, as editor (held by you, ada)
    work in .troupe/local/worktrees/<run id>, on the branch troupe/01JD6…/review-1, or in your checkout on a branch of your own from it: git switch -c review troupe/01JD6…/review-1
    finish:  troupe done 01JD6 --exit approve|amend --message "what you did" [--commit <commit or branch>]
```

git checks a branch out in only one place, and troupe's worktree has the step's branch, so `git switch` to it in
the person's checkout fails ("already used by worktree"). The checkout gets a branch of its own from it, which D3
already counts, and `--commit <that branch>` takes it (Q14, open: built as its recommendation, A). Clean-up deletes
only troupe's branch.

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

The visit comes from `StepPosition.visit` (S4), read through `person_steps.visit_of(position)`.

### D10. The cue and the decider

`run-paused`'s `cue` gains `stepCue`: `{kind: "step", role, exits, until?}`, its exits the ones a person picks
from (`["done"]` for a step with one). The fold's phase reads it as waiting for a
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
- `commit_worktree(path, message) -> str | None`: commit everything in the worktree on its branch with a plain `git
  commit`, as the person (D12), or None, making no commit and running no hook, when nothing differs from its HEAD (so
  with no work so far the branch stays at `HEAD`, D9);
- `resolve_commit(name) -> str | None`: any revision naming a commit (a sha, branch, tag or `HEAD~1`) to its commit,
  after `--end-of-options`, and never an option, tree or blob;
- `descends(commit, base) -> bool`, `commits_since(base, tip) -> int`, on commit ids `resolve_commit` gave or events
  recorded;
- `capture_commits(base, commit, leave_out, out) -> Captured`: the diff between two commits, with the capture's options
  and size limit (the git adapter shares `diff_between` with `capture`);
- `branch_tip(branch) -> str | None`;
- `delete_branch(branch, expected) -> BranchKept | None`: deletes it (`git update-ref -d <ref> <expected>`) only when
  its tip is `expected` and `git worktree list` shows it checked out nowhere, the main checkout included; otherwise
  `BranchKept(tip, checked_out)`. A branch that doesn't exist is nothing to delete.

The git adapter's are in `troupe_vcs_git/branches.py`. The vcs spec's "leave its refs alone" holds for every worktree
but a person step's, which makes exactly its branch.

### D12. troupe's commit of the work so far is the person's (owner, Q8: B)

The commit holding the work so far on the step's branch is made as the person running the command that reached the
step (`perform`, `answer`, `resume` or `done`) would make it: a plain `git commit` with their git identity, their
signing configuration and their hooks, none overridden. troupe needs no git configuration of its own for identities
or signed commits; it acts as the person running it (owner, 2026-12-24). The message says it's troupe's:

```text
troupe: the work so far of performance 3f2a9c1e…, before step review (visit 1)
```

A hook or signing that fails refuses the commit (`vcs.failed`, with git's output), and the step's run ends
`could-not-start`, naming the hook and its output, with the branch and worktree removed. No other code in troupe
makes a commit (checked across the repository, 2026-12-24): `troupe init` only suggests a `git commit` for the person
to run.

**The environment (owner, Q8a: A).** For this one commit git gets the person's whole environment except the
repository-location variables (`GIT_DIR`, `GIT_WORK_TREE`, `GIT_INDEX_FILE`, … and `GIT_CONFIG_KEY_*`/`VALUE_*`), as a
`git commit` in their shell would, so their hooks and signing work as they do for them
(`defaults.GIT_COMMIT_ENVIRONMENT`). Every other git call keeps the adapter's narrow policy.

**No pause for hooks (owner, 2026-12-25: Q8a without its guard, Q8b reversed, Q8c: A).** troupe pauses for nothing it
would infer from the repository's configuration. The commit is made, and the person's hooks run on the work as
committed, including any hook file (under `core.hooksPath`, `.husky/` or wherever the repository points hooks) or hook
config (`.pre-commit-config.yaml`, `lefthook.yml`, `package.json`, a `Makefile` a hook calls) that an agent changed.
Guarding against that is the person's: by reviewing a repository before installing its hooks, say, or with hook rules
of their own. The person reviews the agent's work in their own step. The owner's reason: agents should work as
autonomously as they can, and a person comes in only through documented tool use, such as their step or a question,
not through gates troupe infers from a repository's config. An earlier build had a guard (`changed_hooks`) and a
review pause (`hooksCue`) for changed hook files; both were removed. The docs page says plainly whose hooks run on
what.

**No terminal.** troupe's git runs without a terminal, so a passphrase prompt (a signing key's, say) can't be answered.
The docs page says so, and when signing doesn't finish the `could-not-start` message says so and points at the
person's agent (`gpg-agent`, `ssh-agent`) as the fix.

### D13. Shared-state reports leave out troupe's own branches (owner, Q9: A)

A worktree run's comparison of the shared repository's state from before its runner to after it leaves out the
person-step branches troupe recorded making or deleting while it ran (read from the person steps' starts and
clean-ups in the event store), as it already leaves out the run's own worktree registration. A branch under
`troupe/` that troupe didn't record is still reported.

### D14. The branch names the performance by its full id, for now (owner, Q10: A)

The branch is `troupe/<performance id>/<step>-<visit>`, with the whole id
(`troupe/3f2a9c1e-5b7d-4e8f-9a0b-1c2d3e4f5a6b/review-1`), so two performances' branches can't clash. The name is made
in one function, `person_steps.branch_name(performance, step, visit)`, so the wording pass (#933) can change the id's
form in one place; this is for now, and #933 may revisit it.

A branch of that name that already exists (kept by an earlier clean-up, or made by hand) ends the step's run
`could-not-start` with `step.branch-exists`, and nothing else is made. Making the branch and worktree deletes the
branch on a later failure only once troupe has made it, so one that appears after the check is left alone:

```text
troupe: troupe makes the branch troupe/3f2a9c1e-…/review-1 for this step, and a branch of that name already exists, so troupe made nothing.
  fix: Look at what's on it (git log troupe/3f2a9c1e-…/review-1), delete it if you don't need it (git branch -D troupe/3f2a9c1e-…/review-1), then perform the flow again.
```

### D15. Lineage and the audit

- `Run.Exited` at a person step: the person's lineage (actor the identity, mapped to the person), `role`, `holder` (D2).
  troupe's `timeout` there: troupe's lineage, `role`, `holder: true` (S8 D2).
- The landing's approvals entry (`path_approvals.landing_approvals`) takes the actor, role and `holder` from that
  `Run.Exited`, as S8's does: `review#1 approve (sam, editor, holder)`.
- No `effect_check` and no audit: the run summary's `audit` is absent, and status and logs say
  `done by sam, as editor: a person's work isn't checked against declared effects`.

### D16. Status, logs and the client protocol

- The status result gains `steps`, listed only when one waits: performance, flow, step, role, holders, whether it's
  yours, branch, worktree path, exits, and `until`, its timeout route and whether it's overdue, which come together.
  The waiting cue of a person's step carries its exits.
- A run summary of a person step: `person` with its role and branch, and once done `doneBy` (the person's handle, or
  the identity's id), `holder` and `commit`.
- Logs show the start (`step review (editor): for a person who holds editor, on troupe/01JD6…/review-1`), the exit
  (`exit: approve ("Reads well") to land`), the done (`done by sam, as editor (holds it): commit 4e1f2a7`, or `no
  commit`), and D15's line.
- The client protocol gains `done` (request: run, commit?, exit?, message, override, rehearse; result: run, rehearsed,
  carried_on, as answer's, and for a rehearsal `doing`, D6's lines as data).

### D17. Errors and notices

New codes, each with a problem and a fix that names the full command: `step.not-waiting`, `step.already-done`,
`step.not-held`, `step.not-a-person`, `step.exit-needed`, `step.no-such-exit`, `step.no-commit`, `step.not-descended`,
`step.branch-moved`, `step.uncommitted`, `step.branch-exists` (D14), `step.visit-limit` (D19); notices `step.uncommitted-left-out` and
`step.branch-kept`. Exit codes follow answer's: a refusal 1, usage 2, waiting 4.

### D18. Old records

No older troupe recorded a person step, a `stepCue` or a step's branch, so this change needs no test of "old". Old
performances follow the existing 0.8.0 rule.

### D19. A person's exit to a step at its visit limit (owner, Q15: C, 2026-12-25)

S4 fails a step whose exit routes to a step that has had its visit limit's runs: the step exits `failed`, reason
`visit-limit`, and its `failed` route goes on (step-loops design D2). An agent can't be asked again, but a person
can, so `troupe done` asks first. Choosing such an exit is refused, before anything is recorded, with
`step.visit-limit`: the message names the step past its limit, the limit and what set it, and the exits still open;
the fix lists both ways on: choose one of those exits (when there is none, it says so), or take this one anyway with
`--override`.

```text
$ troupe done 3f2a9c1e --exit amend --message "Still too long"
troupe: Step review of performance 3f2a9c1e-… chose its exit amend, which goes to step write, but write has
  already run 2 times in this performance, its visit limit (set by write's visits). The exit
  still open is approve.
  fix: Choose it: troupe done 3f2a9c1e --exit approve --message "Still too long"; or take amend anyway, which
  ends review failed (reason visit-limit) and takes its failed exit: troupe done 3f2a9c1e --exit amend --message
  "Still too long" --override
```

With `--override` it goes as S4's agent steps do: `done` is taken, and the run records `failed`, reason
`visit-limit`, naming the stop, in the person's lineage with the role and `holder` (an override of the limit says
nothing about the role: whoever holds it still does). The performance then takes the step's `failed` route, or
fails. `--override` also stands for not holding the role (D2), so one flag covers both, each recorded where it
applies. `--rehearse` shows the refusal, and with `--override` the failed exit and where it goes. troupe's own
`timeout` exit, which no person chose, goes as S4's: `failed`, reason `visit-limit`, as troupe (D4).

The owner chose this over failing as S4 does (A) and refusing with no override (B): a person can choose another exit,
and taking this one should be on purpose.

### D20. A person's step read back (owner, 2026-12-27: B)

A later step reads each earlier one back from `.troupe/performance/<seq>-<step>/step.json` (step-references design
D8). A person's step reads back with kind `person`, its role as its `performer`, and `person`: who did it (`by`, their
handle, or their identity when they have none) and whether they hold the role (`holder`). A person's step that nobody
did by its deadline, whose `timeout` exit troupe took, has no `person`, since troupe's protocol carries no nulls. An
actor's or a tool's step can't have `person`. Like an actor's step, it has no inputs, and its status says what was
done with its changes.

```json
{"step": "review", "seq": 2, "visit": 1, "kind": "person", "performer": "editor",
 "person": {"by": "sam", "holder": true}, "inputs": {}, "outputs": {},
 "status": {"outcome": "succeeded", "changes": "went-on"}, "exit": "amend"}
```

The review of cf55331c found the step read back as `kind: "actor"`, with its role as the actor, so a later step
couldn't tell a person's step from an agent's. The owner chose a kind of its own (B) over keeping the shape and only
rewording the schema (A), adding `person` to an actor's step (C), or following up later (D): protocol shapes are hard
to change once released, and the run summary already shows a person's step on its own (D16).

The owner then asked for the person's kind to show wherever a step's kind does (2026-12-27). A sweep found
`step.json` the only place that carries one: the run summary, the rehearsal, status, logs, `done`, `discard` and the
lineage already show a person's step on its own. Three readers of it change with it, in the same fold:

- The agent's `Steps` tool (the plugin SDK) reads kind `person`, which it would otherwise leave out as unreadable:
  `review (#2): role editor, done by sam, succeeded, exit amend`, or `nobody did it by its deadline`. Its
  description, and the step-tools spec, say so.
- A later step's direction names who did each earlier person's step in its one line:
  `review (editor, done by sam), succeeded, 1 file: .troupe/performance/2-review/`, or
  `review (editor, nobody by its deadline), ...`.
- The glossary's flow and the theatre layout say a step may be a person's, for a role.

The config schema's `performer` and `step` text stays with #955, as the owner chose on 2026-12-26.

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

Q8a, Q8b and Q8c were decided on 2026-12-24 and 2026-12-25 (D12). Waiting for the owner, each built as its
recommendation and kept small to change:

- **Q11.** `troupe done` without `--commit` when the step's branch is gone: taken as "changed nothing" (A).
- **Q12.** `troupe resume --now` at a person step before its deadline: refused, `performance.cannot-cut-short` (A).
- **Q13.** What the timeout exit keeps: the work so far as the step started, not unfinished commits (A).
- **Q14.** Working in your own checkout: a branch of your own from the step's (A, D7).
