# person-steps Specification

## Purpose

Capability: `cap:flows`, `cap:roles`, `cap:cues`

A person doing a flow's step for a role they hold: troupe prepares the step's branch and worktree holding the work so
far, tells the role's holders where to go and what to do, and takes the person's work and chosen exit with `troupe
done`, checking it as it checks an agent's, with the step's deadline, its clean-up and its rehearsal.

## Requirements

### Requirement: troupe prepares a person step's branch and worktree
When a flow reaches a person step, troupe SHALL make the branch `troupe/<performance>/<step>-<visit>`, the visit
counted from 1 on every visit, at `HEAD` with the performance's work so far on it as one commit, or at `HEAD` when
nothing has changed yet, and a worktree on that branch. The step's start SHALL record the role, the branch and the
commit it starts from. The worktree SHALL hold the earlier steps' history, uncommitted, as an agent's step's does.

#### Scenario: A person step after an agent's
- **WHEN** the flow `publish` runs `write`, whose agent changes `post.md`, and its exit routes to `review`, whose
  performer is the role `editor`, held by sam
- **THEN** troupe makes the branch `troupe/<performance>/review-1`, whose one commit after `HEAD` holds `write`'s
  change to `post.md`, and a worktree on it holding `.troupe/performance/` with `write`'s brief

#### Scenario: A person step first
- **WHEN** a flow's first step is a person step
- **THEN** its branch is at `HEAD`, and its start records `HEAD` as the commit it starts from

#### Scenario: A second visit
- **WHEN** `review` exits `amend` to `write`, and `write` routes back to `review`
- **THEN** the second visit's branch is `troupe/<performance>/review-2`, built on the work so far after `write`'s second
  run

#### Scenario: The work so far is the person's commit
- **WHEN** ada runs `troupe perform publish`, her git identity is `Ada <ada@example.com>`, and the flow reaches
  `review` after `write` changed `post.md`
- **THEN** the branch's commit holding `write`'s change is by `Ada <ada@example.com>`, signed if her configuration
  signs, and its message says it's troupe's commit of the work so far before step `review`

#### Scenario: A hook refuses the commit
- **WHEN** the repository's `pre-commit` hook fails when troupe commits the work so far
- **THEN** the step's run ends `could-not-start`, naming the hook and its output, and no branch or worktree is left

#### Scenario: The work so far changes a hook
- **WHEN** the work so far changes `.husky/pre-commit`, a file under the repository's `core.hooksPath`, or hook config
  such as `.pre-commit-config.yaml`
- **THEN** troupe pauses for nothing: it commits the work so far as the person, and their hooks run on it as changed

#### Scenario: Signing can't prompt
- **WHEN** the person's signing key needs a passphrase that no agent holds
- **THEN** the step's run ends `could-not-start`, saying troupe has no terminal to prompt for a passphrase and that the
  person's signing agent must hold the key

#### Scenario: Preparing fails
- **WHEN** making the step's branch or worktree fails
- **THEN** the step's run ends `could-not-start`, whatever part of the branch and worktree was made is removed, and
  perform fails with the error

### Requirement: A person step waits for the person, and perform stops
Once a person step's branch and worktree are made, its run SHALL wait for `troupe done` with no runner, stage or
effect check, and `troupe perform`, and any command that carried the performance on to the step, SHALL stop with exit
4, printing who the step waits for, where to work, and the `troupe done` command with the step's exits.

#### Scenario: Perform stops at a person step
- **WHEN** `troupe perform publish` runs `write` and reaches `review`, whose role `editor` sam holds
- **THEN** it exits 4, printing that step `review` waits for someone who holds `editor` (held by sam), the branch and
  worktree to work in, and `troupe done <performance> --exit approve|amend --message "…"` with `[--commit <commit or
  branch>]`

#### Scenario: A step with the one exit done
- **WHEN** the person step's `next` is a single step
- **THEN** the printed command has no `--exit`

### Requirement: troupe done finishes a person step with an exit and a message
`troupe done <performance> [--commit <sha or branch>] [--exit <exit>] --message "…"` SHALL finish the person step the
performance waits at, recording the person's changes and chosen exit, with the message as the exit's reason and the
step's brief, and SHALL then carry the performance on by that exit's route, as an answer does. `--message` SHALL be
required and not blank.

#### Scenario: Approving
- **WHEN** sam commits in the step's worktree and runs `troupe done <performance> --commit troupe/<performance>/review-1
  --exit approve --message "Reads well"`
- **THEN** the step's run ends `succeeded` with exit `approve`, reason "Reads well", its diff from the step's start to
  that commit, and the performance goes on to the landing check

#### Scenario: Sending work back
- **WHEN** sam runs `troupe done <performance> --exit amend --message "The intro is too long"` with nothing changed
- **THEN** the step's run ends with no diff and exit `amend`, and `write` runs again, told "The intro is too long" as
  the step before's brief

#### Scenario: No message
- **WHEN** sam runs `troupe done <performance> --exit approve` without `--message`, or with a blank one
- **THEN** it's refused as a usage error, exit 2, and nothing is recorded

### Requirement: The first holder's done does the step
A person step SHALL be done by the first `troupe done` recorded for it, with nothing claimed before. A later `troupe
done` for the same step SHALL be refused with `step.already-done`, naming who did it, when, and the exit they took, and
recording nothing.

#### Scenario: Two holders
- **WHEN** sam and ada hold `editor`, sam's `troupe done <performance> --exit approve --message "ok"` is recorded, and
  ada then runs `troupe done <performance> --exit amend --message "no"`
- **THEN** ada's is refused with `step.already-done`, naming sam, the time and exit `approve`, its fix naming
  `troupe status <performance>`

### Requirement: Doing a step for a role you don't hold needs --override
A person whose identity doesn't hold the step's role, decided with config as it stood when they were found, SHALL be
refused with `step.not-held`, naming the role and its holders, its fix naming `--override`. With `--override` the
step SHALL be recorded as theirs with `holder: false`. A holder's SHALL record `holder: true`. With no people
configured, everyone SHALL hold every role.

#### Scenario: Not a holder
- **WHEN** sam holds `editor`, and bob runs `troupe done <performance> --exit approve --message "ok"`
- **THEN** it is refused with `step.not-held`, naming `editor` and sam, and the step still waits

#### Scenario: Overriding
- **WHEN** bob runs the same with `--override`
- **THEN** the step is recorded as bob's, as `editor`, with `holder: false`

#### Scenario: No people configured
- **WHEN** config declares no people, and a person runs `troupe done` for a step whose performer is `editor`
- **THEN** it's recorded as theirs with `holder: true`

### Requirement: An agent can't do a person step
`troupe done` from an identity whose kind is `agent` SHALL be refused with `step.not-a-person`, with or without
`--override`, recording nothing.

#### Scenario: An agent finishing
- **WHEN** `TROUPE_ACTOR` is `agent:bot` and `troupe done <performance> --exit approve --message "ok" --override` is
  run
- **THEN** it is refused with `step.not-a-person`, and the step still waits

### Requirement: A commit must descend from the step's start
`--commit` SHALL name a commit the repository has, by sha or branch, that descends from the commit the step's start
recorded. A name that isn't a commit SHALL be refused with `step.no-commit`, and one that doesn't descend with
`step.not-descended`, naming it and the step's branch. The step's diff SHALL be from the step's start to that commit.

#### Scenario: A commit from elsewhere
- **WHEN** sam runs `troupe done <performance> --commit main --exit approve --message "ok"`, and `main` doesn't
  descend from the step's start
- **THEN** it is refused with `step.not-descended`, naming `main` and `troupe/<performance>/review-1`

#### Scenario: A branch of the person's own
- **WHEN** sam branches `sam/review` off the step's branch, commits there, and names `--commit sam/review`
- **THEN** it's recorded, with the diff from the step's start to `sam/review`'s commit

#### Scenario: A name that isn't a commit
- **WHEN** sam names `--commit nope`
- **THEN** it is refused with `step.no-commit`, naming `nope`

### Requirement: Without --commit, the step changed nothing, and troupe checks it
`troupe done` without `--commit` SHALL record the step as changing nothing, only when its branch is still at the
step's start and its worktree has no uncommitted changes. A branch with commits since SHALL be refused with
`step.branch-moved`, naming how many, its fix naming `--commit` with the branch. Uncommitted changes SHALL be refused
with `step.uncommitted`, naming the files.

#### Scenario: A review that changes nothing
- **WHEN** sam runs `troupe done <performance> --exit approve --message "ok"`, and nothing is committed or changed
- **THEN** the step's run ends with its changes `none`

#### Scenario: Commits not named
- **WHEN** sam committed twice on the step's branch and runs `troupe done` without `--commit`
- **THEN** it is refused with `step.branch-moved`, saying the branch has 2 commits since the step started, its fix
  `troupe done <performance> --commit troupe/<performance>/review-1 …`

#### Scenario: Changes not committed
- **WHEN** sam edited `post.md` in the step's worktree without committing, and runs `troupe done` without `--commit`
- **THEN** it is refused with `step.uncommitted`, naming `post.md`, its fix saying to commit them and name the commit,
  and the step still waits

### Requirement: Uncommitted changes are left out of a named commit, with a notice
With `--commit`, changes in the step's worktree that aren't committed SHALL be left out of the step's diff, and
`troupe done` SHALL send the notice `step.uncommitted-left-out`, naming the files.

#### Scenario: A file left uncommitted
- **WHEN** sam commits `post.md`, leaves `notes.md` changed but uncommitted, and names the commit
- **THEN** the step's diff holds only `post.md`, and the notice names `notes.md`

### Requirement: The exit is one of the step's
`--exit` SHALL name one of the step's exits other than `failed` and `timeout`. It MAY be left out only when the step's
one exit is `done`. Leaving it out at a step of several SHALL be refused with `step.exit-needed`, and an exit the step
doesn't have with `step.no-such-exit`, each naming the step's exits.

#### Scenario: Leaving out the exit
- **WHEN** the step's exits are `approve` and `amend`, and sam runs `troupe done <performance> --message "ok"`
- **THEN** it is refused with `step.exit-needed`, naming `approve` and `amend`

#### Scenario: An exit the step doesn't have
- **WHEN** sam runs `troupe done <performance> --exit reject --message "no"`
- **THEN** it is refused with `step.no-such-exit`, naming `approve` and `amend`

#### Scenario: The one exit done
- **WHEN** the step's `next` is a single step, and sam runs `troupe done <performance> --message "done"`
- **THEN** the step exits `done`

### Requirement: An exit to a step at its visit limit
A person's `troupe done` whose exit routes to a step that has had its visit limit's runs SHALL be refused with
`step.visit-limit`, recording nothing, naming the limit and the exits still open, its fix naming another exit and
this one with `--override`. With `--override`, the run SHALL exit `failed`, reason `visit-limit`, as the person's, and
the performance SHALL take the step's `failed` route, or fail.

#### Scenario: Sending work back once too often
- **WHEN** `write` has `visits: 1` and has run, and sam runs `troupe done <performance> --exit amend --message "Still
  too long"` at `review`
- **THEN** it is refused with `step.visit-limit`, saying `write` has already run 1 time, its visit limit, set by its
  `visits`, and that the exit still open is `approve`; the fix names `troupe done <performance> --exit approve` and
  the same command with `--override`; nothing is recorded

#### Scenario: Taking it anyway
- **WHEN** sam runs the same command with `--override`, and `review` routes no `failed`
- **THEN** `review`'s run exits `failed`, reason `visit-limit`, chosen `amend`, as sam's, as `editor`, holding it; the
  performance fails with its work held, and `write` doesn't run again

#### Scenario: Rehearsing the override
- **WHEN** sam adds `--rehearse` to it
- **THEN** it says the exit chosen goes to `write`, past its visit limit, so `review` would exit `failed` and the
  performance fail; nothing is recorded

### Requirement: troupe's timeout exit to a step at its visit limit fails the step
troupe's own `timeout` exit, which no person chose, to a step that has had its visit limit's runs SHALL exit
`failed`, reason `visit-limit`, as troupe's, and the performance SHALL take the step's `failed` route, or fail.

#### Scenario: troupe's timeout at the limit
- **WHEN** `review`'s deadline has passed, its `timeout` exit routes to `write`, which has had its visit limit's runs,
  and a person resumes
- **THEN** `review`'s run exits `failed`, reason `visit-limit`, chosen `timeout`, by troupe

### Requirement: troupe done needs a performance waiting at a person step
`troupe done` SHALL be refused with `step.not-waiting` when the performance it names doesn't wait at a person step,
saying what it waits for or that it has ended, its fix naming `troupe status <performance>`. It SHALL be decided only
in the performance's home.

#### Scenario: A performance waiting on a question
- **WHEN** a performance waits at an ask step, and a person runs `troupe done <performance> --message "ok"`
- **THEN** it is refused with `step.not-waiting`, saying it waits for an answer and naming `troupe answer`

### Requirement: Other commands at a person step name troupe done
At a performance waiting at a person step, `troupe accept`, `troupe answer`, `troupe diff` of the person's run and
`troupe discard` of one of its runs SHALL be refused, saying it waits for a person who holds the role, with any
deadline. Their fix SHALL name `troupe done` and `troupe discard <performance>`, and `troupe resume` only when the
step has a deadline.

#### Scenario: Accepting at a step with no deadline
- **WHEN** `publish` waits at `review`, a person step for `editor` with no `timeout`, and a person runs
  `troupe accept <performance>`
- **THEN** it is refused with `performance.waiting`, saying the performance waits for a person who holds `editor` to
  do step `review`, its fix naming `troupe done <performance> --exit approve|reject` and not `troupe resume`

#### Scenario: Accepting at a step with a deadline
- **WHEN** `review` has `timeout: 2h`, and a person runs `troupe accept <performance>` while it waits
- **THEN** it is refused with `performance.waiting`, saying its deadline, with the deadline as `until`, its fix
  naming `troupe resume <performance>` once the deadline has passed

#### Scenario: Diffing the person's run
- **WHEN** a person runs `troupe diff` of `review`'s run while it waits
- **THEN** it is refused with `run.not-ended`, saying its changes are captured only when `troupe done` ends it

### Requirement: A person step's timeout is its deadline
A person step's `timeout` SHALL set its deadline, from when it began waiting. `troupe resume` before it SHALL be
refused, naming the role, the step and the deadline. After it, `resume` SHALL record the `timeout` exit as troupe's
and follow its route. A `troupe done` after the deadline, before anyone resumes, SHALL be recorded as the person's. A
step with no `timeout` SHALL have no deadline.

#### Scenario: Resuming early
- **WHEN** `review` has `timeout: 1d` and began waiting at 10:00, and a person runs `troupe resume <performance>` at
  15:00
- **THEN** it is refused, saying `review` waits for someone who holds `editor` until 10:00 the next day, and naming
  `troupe done`

#### Scenario: Resuming after the deadline
- **WHEN** the deadline has passed, `review`'s `timeout` exit routes to `write`, and a person runs `troupe resume`
- **THEN** `review`'s run exits `timeout`, by troupe, and `write` runs

#### Scenario: Unrouted timeout
- **WHEN** the deadline has passed, `review` routes no `timeout`, and a person resumes
- **THEN** the performance ends `timed-out` with its work held, settled by `troupe accept` or `troupe discard`

#### Scenario: A late done
- **WHEN** the deadline has passed and nobody has resumed, and sam runs `troupe done <performance> --exit approve
  --message "late"`
- **THEN** it is recorded as sam's, and the performance carries on by `approve`

#### Scenario: No timeout
- **WHEN** `review` has no `timeout`, and a person runs `troupe resume <performance>`
- **THEN** it is refused, saying the step waits until it's done with `troupe done` or thrown away with `troupe discard`

#### Scenario: Perform's timeout
- **WHEN** a flow with a person step is performed with `troupe perform --timeout 5m`
- **THEN** the person step has no deadline from it

### Requirement: A person step's branch is cleaned up when its changes settle
A person step's worktree and branch SHALL stay while the performance carries on, and SHALL be removed when its changes
are settled. troupe SHALL keep a branch checked out elsewhere, or whose tip isn't the commit `done` took, sending the
notice `step.branch-kept` with the commands to delete it. `troupe discard` SHALL say which of these branches it
deleted, and its note on git state SHALL name only what's still there.

#### Scenario: The work lands
- **WHEN** `review` is done with `--commit`, exits `approve` to `land`, and the landing is clean
- **THEN** its worktree is removed and its branch deleted

#### Scenario: Discarded
- **WHEN** a person runs `troupe discard <performance>` while `review` waits
- **THEN** its worktree is removed and its branch deleted, and the performance ends `rejected`
- **AND** it prints `deleted branch troupe/<performance>/review-1`, its JSON result lists the branch as deleted, and
  its note says no git state but that branch was removed

#### Scenario: Rehearsing a discard
- **WHEN** a person runs `troupe discard <performance> --rehearse` while `review` waits, then `troupe discard
  <performance>`
- **THEN** the rehearsal prints `would delete branch troupe/<performance>/review-1` and deletes nothing, and the
  discard then deletes it
- **AND** when the branch has moved on or is checked out elsewhere, the rehearsal prints `would keep branch
  troupe/<performance>/review-1` with the reason the discard's `step.branch-kept` notice then gives

#### Scenario: Discarded after a loop
- **WHEN** `review` was done with `amend`, `write` ran again, and a person runs `troupe discard <performance>` while
  `review`'s second visit waits
- **THEN** both `review-1` and `review-2` are deleted, and the result lists both

#### Scenario: Discarding an agent's run
- **WHEN** a person discards a run of an agent's step, with no person's step in its performance
- **THEN** it prints no `deleted branch` line, and its note says branches the run made are still there

#### Scenario: The branch is checked out
- **WHEN** sam has `troupe/<performance>/review-1` checked out in their own checkout when the work lands
- **THEN** the worktree is removed, the branch is kept, and the notice `step.branch-kept` names it, saying to `git
  switch` away and run `git branch -D troupe/<performance>/review-1`

#### Scenario: Commits after done
- **WHEN** sam commits on the step's branch after `troupe done` took an earlier commit, and the work then lands
- **THEN** the branch is kept, with the notice `step.branch-kept`

### Requirement: troupe done can be rehearsed
`troupe done … --rehearse` SHALL make every check `done` makes and record nothing, touching no branch, worktree or
file. It SHALL show who it would record, the role and `holder`, the diff's counts, the exit and its route, and when
the route is the landing, whether it would apply cleanly. A refusal SHALL be reported as `done` would report it.

#### Scenario: Rehearsing an approval
- **WHEN** sam runs `troupe done <performance> --commit troupe/<performance>/review-1 --exit approve --message "ok"
  --rehearse`, the commit adding one file and modifying another
- **THEN** it shows the step as done by sam, as `editor`, holding it, 2 files (1 added, 1 modified), `approve → land`,
  and that the landing would apply cleanly, and nothing is recorded

#### Scenario: Rehearsing a refusal
- **WHEN** bob, who doesn't hold `editor`, rehearses `troupe done`
- **THEN** it reports `step.not-held`, and nothing is recorded

### Requirement: A person step's messages say what to do next
Every message about a person step, its status lines, refusals and notices, SHALL say what happened, what to do next and
the full command to run, and SHALL say what a performance id, a step's branch, an exit or a holder is where it names
one.

#### Scenario: A refusal names the command
- **WHEN** `troupe done` is refused for any reason
- **THEN** its fix names a full command the reader can run, with the performance's id in it
