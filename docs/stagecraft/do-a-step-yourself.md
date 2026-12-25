---
title: Do a step yourself
description: A flow's step that a person does, on its own branch, finished with troupe done and the exit they pick.
status: written
prerelease: true
---

Some steps are for a person: reading a draft, trying a change by hand, deciding whether it's ready. A flow's step
whose `performer` is a [role](configure-roles.md) that only people hold is one of them. troupe stops at it, makes a
branch for the work, and tells the role's holders where to go. Whoever holds the role does the work and runs
`troupe done`, picking the step's exit. This page builds a flow with a person's step and does it twice: once
approved, so the work lands, and once rejected.

The agent in it runs on the scripted runner, which plays a script instead of running an agent. It comes with troupe,
so the page needs no account and no model. Allow the local stage first, as
[your first performance](../opening-night/first-performance.md#allow-the-local-stage-once) shows, if this shell
doesn't have it.

## Set up the theatre

Start in a new git repository:

```sh
mkdir troupe-review
cd troupe-review
git init
troupe init
```

Save two files in it. `writer` writes a draft, `post.md`:

```yaml title="writer.yaml"
runner: scripted
options:
  script:
    steps:
      - event: {type: init, runner: {name: scripted, version: 0.1.0}, tools: [Write]}
      - writeFile: {path: post.md, content: "# Our new release\n\nIt starts faster.\n"}
      - event: {type: result, status: ok, message: wrote post.md}
effects:
  write: [post.md]
expect: [post.md]
```

The flow, `publish`, runs `writer`, then has `editor` review the draft. `review` has two exits of its own, `approve`
and `reject`, and its `next` says where each goes: `land` keeps the work in your files, and `discard` throws it away.
Its `timeout` gives the person two days:

```yaml title="publish.yaml"
start: write
steps:
  write:
    performer: writer
    next: review
  review:
    performer: editor
    timeout: 2d
    next:
      approve: land
      reject: discard
      timeout: discard
```

Declare `editor`, and give it to yourself, under the email `git config user.email` prints (here, `ada@example.com`).
Then set the actor and the flow in config, and commit:

```sh
troupe config set roles.editor.description="Reads drafts before they're published"
troupe config set 'people.ada.emails=["ada@example.com"]' 'people.ada.roles=["editor"]'
troupe config set actors.writer=@writer.yaml flows.publish=@publish.yaml
git add .
git commit -m 'Add a flow with a step for a person'
```

Nobody else holds `editor`, and no agent does, so `review` is a person's step. A role held by no one, while people
are configured, is refused, naming the step ([Configure roles](configure-roles.md)).

## The flow stops for you

Perform the flow:

```sh
troupe perform publish
```

`writer` runs. Then the flow reaches `review`, and `troupe perform` stops with exit 4: waiting, not failed. It says
who the step is for, where to work and how to finish:

```text
performance 3f2a9c1e-5b7d-4e8f-9a0b-1c2d3e4f5a6b: step review: waits for a person who holds editor (held by you) to do it, by <time>
  work in .troupe/local/worktrees/7c41d2e0-8a9b-4c3d-b2e1-f0a9b8c7d6e5, on the branch troupe/3f2a9c1e-5b7d-4e8f-9a0b-1c2d3e4f5a6b/review-1, or in your checkout on a branch of your own from it: git switch -c review troupe/3f2a9c1e-5b7d-4e8f-9a0b-1c2d3e4f5a6b/review-1
  finish:  troupe done 3f2a9c1e --exit approve|reject --message "what you did" [--commit <commit or branch>]
```

`<performance>` below is the performance's id, or its first 8 characters. `troupe status` tells everyone who holds
`editor`, with the step marked `→ ` for them:

```sh
troupe status
```

```text
→ 3f2a9c1e  publish  step review waits for you to do it, as editor (held by you) (until <time>, then exits timeout to discard)
```

The step's branch, `troupe/<performance>/review-1`, starts from `writer`'s work: troupe committed it there, so the
step begins where the flow is. `review-1` is the step's first visit. troupe also checked the branch out in a
worktree of its own, under `.troupe/local/worktrees/`, with the earlier steps' briefs, diffs and logs in its
`.troupe/performance/` folder. `troupe status <performance>` adds what the step is told, as an agent's step would be:
the flow's direction, the step's own, and what the steps before it did.

## Do the work

Work in that worktree, or in your own checkout. git checks a branch out in only one place, and troupe's worktree has
the step's branch, so in your checkout make a branch of your own from it:

```sh
git switch -c review troupe/<performance>/review-1
```

Edit `post.md`, say to "It starts twice as fast.", and commit it:

```sh
git commit -am 'Say how much faster'
```

Then switch back. The work lands in the files of the branch you're on when you finish, which is where you want it:

```sh
git switch -
```

## Finish it: troupe done

`troupe done` records the step as done by you, with the exit you pick and a message saying what you did.
`--commit` names your work: a commit or branch built on the step's branch. Rehearse it first, to see what it would
do without recording anything:

```sh
troupe done <performance> --exit approve --message "Said how much faster" --commit review --rehearse
```

```text
troupe: rehearsal: troupe done 3f2a9c1e would record step review as done by ada, as editor (holds it).
  changes: 1 file (1 modified), from troupe/3f2a9c1e-5b7d-4e8f-9a0b-1c2d3e4f5a6b/review-1's start to 4e1f2a7
  exit: approve → land: the landing would apply cleanly to your files
```

It checks everything `troupe done` would, records nothing, and exits 3, as the command would change something. A
step whose exit goes on to another step shows that step's rehearsal too. Now do it:

```sh
troupe done <performance> --exit approve --message "Said how much faster" --commit review
```

`approve` goes to `land`, so the work lands in your files, unstaged, and the performance is complete:

```text
performance 3f2a9c1e-5b7d-4e8f-9a0b-1c2d3e4f5a6b: run 7c41d2e0-8a9b-4c3d-b2e1-f0a9b8c7d6e5 succeeded
troupe: run 7c41d2e0's changes landed, unstaged: post.md.
```

The logs say who did the step, as which role, whether they hold it, and the commit they named:

```sh
troupe logs <performance>
```

```text
run 7c41d2e0-8a9b-4c3d-b2e1-f0a9b8c7d6e5: succeeded
  step review (editor): for a person who holds editor, on troupe/3f2a9c1e-5b7d-4e8f-9a0b-1c2d3e4f5a6b/review-1
  exit: approve ("Said how much faster") to land
  done by ada, as editor (holds it): commit 4e1f2a7
  a person's work isn't checked against declared effects
```

An agent's run is checked against the effects its actor declares. A person declares none, so troupe doesn't present
the step's work as checked ([Lineage](../the-company/lineage.md#what-lineage-says)).

Once the work has landed, troupe removes the step's worktree and deletes its branch. Your own branch, `review`, is
yours to delete:

```sh
git branch --list 'troupe/*' review
```

```text
  review
```

### Without --commit

`troupe done` without `--commit` says the step changed nothing, and troupe checks that it didn't. It's refused,
saying what it found, when the step's branch has commits since the step started (`step.branch-moved`), or its
worktree has changes that aren't committed (`step.uncommitted`); the fix names the `--commit` to give. With
`--commit`, changes left uncommitted in the worktree aren't part of the work, and troupe says so
(`step.uncommitted-left-out`). A commit that isn't built on the step's branch is refused (`step.not-descended`).
[Error codes](../prompt-book/error-codes.md) lists them all.

### Who may finish it

Anyone who holds the role may finish the step, and the first `troupe done` recorded does it: a second is refused,
saying who did it and when. Someone who doesn't hold the role is refused, naming its holders, unless they add
`--override`: then it's recorded as done by them, not holding the role. An agent can't do a person's step, even with
`--override`. With no people configured, anyone may do it.

### An exit back to a step that has run its limit

Every step has a visit limit, the most times it may run in one performance
([Loop until approved](loop-until-approved.md) explains it). When the exit you choose goes back to a step that has
already run that many times, `troupe done` is refused (`step.visit-limit`), recording nothing. It names the limit,
what set it, and the exits still open, and its fix gives both ways on: choose one of those exits, or take this one
anyway with `--override`. Then your step exits `failed`, reason `visit-limit`, recorded as yours, and the
performance takes the step's `failed` route, or fails with its work held. `--rehearse` shows either before you
choose. When troupe takes a step's `timeout` exit back to a step at its limit, the step exits `failed` the same way,
as troupe's.

## Reject it

Commit the landed draft, and perform the flow again:

```sh
git add post.md
git commit -m 'Publish the post'
troupe perform publish
```

troupe doesn't watch the clock. `troupe resume` before the step's deadline is refused, with exit 1:

```sh
troupe resume <performance>
```

```text
troupe: Performance 5378a22f-27e5-485e-9fc7-38bed341292a waits for a person who holds editor to do step review, by <time>+00:00, its deadline, which hasn't passed. Only troupe done, or the deadline, ends the step.
  fix: The person who does it finishes it: troupe done 5378a22f --exit approve|reject --message "what you did"; once the deadline has passed, troupe resume 5378a22f takes its timeout exit.
```

Once the deadline has passed, `troupe resume` takes the step's `timeout` exit, as troupe's, and follows its route:
here, `discard`. Unrouted, the performance ends `timed-out`, with the work so far held for `troupe accept` or
`troupe discard`. A `troupe done` after the deadline, before anyone resumes it, still counts as the person's. A step
with no `timeout` has no deadline, and waits for `troupe done` or `troupe discard`.

This time, reject it. It changed nothing, so it needs no `--commit`:

```sh
troupe done <performance> --exit reject --message "Not this week"
```

`reject` goes to `discard`: the draft is thrown away, with the step's worktree and branch, and the command exits 1,
as nothing landed:

```text
5378a22f ended at step review: its exit reject discarded the work
```

## Whose commit the work so far is

The commit troupe makes on the step's branch, holding the work so far, is made as the person running the command that
reached the step (`perform`, `resume`, `answer` or `done`) would make it: a plain `git commit` with their git identity,
their signing settings and their hooks. Its message says it's troupe's, such as `troupe: the work so far of
performance 3f2a9c1e…, before step review (visit 1)`.

- **Hooks run.** A hook that fails refuses the commit, and the step's run ends `could-not-start`, with the hook's
  output.
- **There's no terminal.** troupe's git can't ask for a passphrase, so signing that needs one fails. Let your agent
  hold the key (`gpg-agent` or `ssh-agent`), then perform the flow again.
- **Your hooks run on the agent's work, as the agent left it.** troupe doesn't stop to check your hooks first.
  If an agent changed a hook file (in your hooks directory, or under `.husky/`) or a file your hooks read
  (such as `.pre-commit-config.yaml`, `lefthook.yml` or `package.json`), the changed version runs, with your whole
  environment, when troupe commits the work so far. Guarding against that is yours: review a theatre's hooks before you
  install them, or use hook rules of your own. You review the agent's work itself in your step, with
  `troupe diff <performance>`.

## What happens to the branch

The step's branch and worktree stay while the performance carries on, so a later step can build on the work. troupe
removes them when the work settles: when it lands, when `discard` or `troupe discard` throws it away, or when work
built on it settles. `troupe discard` says which it deleted: `deleted branch troupe/<performance>/review-1`. It
keeps the branch, and says so (`step.branch-kept`), when it's checked out somewhere else, or when its tip isn't the
commit `troupe done` took, so nothing you added after finishing is lost. Switch away from it there, look at what's on
it, then delete it with `git branch -D`. `troupe discard --rehearse` says which it would do, by the same check, and
deletes nothing: `would delete branch troupe/<performance>/review-1`, or `would keep branch …` and why.
