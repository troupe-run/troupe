# troupe

troupe runs your development process with a team of agents, asking only when it needs you. This repository is the
app: see [README.md](README.md) for the layout and [openspec/config.yaml](openspec/config.yaml) for the constraints
every change respects.

## How work happens here

Every change, however small, follows one path. The full guide is the org's
[CONTRIBUTING.md](https://github.com/troupe-run/.github/blob/main/CONTRIBUTING.md).

1. **An issue** (Feature, Bug or Decision) says what and why.
2. **An OpenSpec change** says how: `/openspec-propose <name>`, on a branch named exactly `<name>`. Its proposal
   cites the issue. Design decisions are surfaced in the proposal or design before code depends on them.
3. **`/openspec-apply-change`** builds it. A task is ticked only when its verification has run and passed.
4. **A draft pull request** closes the issue (`Closes #n`): `gh pr create --draft`. Claude reviews it; CI's legs
   wait until it's marked ready. Put close, fix or resolve (or their other forms) before `#n` only for an issue the
   pull request resolves: GitHub closes it on merge even in "shouldn't close #104". Write "#104 stays open" instead.
5. **Claude's review is acted on**, after the review of the last push: fix or answer each finding, resolve only nits,
   and raise decisions and disputed must-fixes with the owner. A must-fix fixed by a push gets no "fixed" reply;
   reply only when it needs a discussion, and then before pushing. The review resolves its own must-fixes once they're
   addressed, judging a reply to one when it's posted, and its nits once a push has fixed them, so a nit fixed by a
   push needs no reply or resolve; if that run fails, re-run it (`gh run rerun <id>`). Once the review of the last
   push has completed (the required `claude review completed` check passed; if it failed, re-run the run it names) and
   leaves no must-fix or decision open, **mark it ready** (`gh pr ready <n>`): CI runs on Linux, macOS and Windows,
   and every job must pass ([contributing/quality-gates.md](contributing/quality-gates.md) says what the merge gates
   expect). Marking ready starts no review. A merge needs every
   conversation resolved ([development-workflow.md, "Claude's review"](https://github.com/troupe-run/infrastructure/blob/main/docs/development-workflow.md#claudes-review)).
   A review fix whose type shows in the release notes (`feat`, `fix`, `perf`, `revert`) is folded into the commit
   that introduced the code, so a bug no user had gets no release-note line. A `test`, `docs`, `refactor` or `chore`
   fix goes on top as its own commit. To push your own rewritten pull request branch, fetch, then run exactly
   `git push --force-with-lease=<branch>:<full sha> origin <branch>`, with the SHA pasted from
   `git rev-parse origin/<branch>`, never typed, and nothing chained to the command. The guard allows it for the
   branch you have checked out, when it isn't the default or a protected branch, has an open pull request from this
   repository, and its tip on GitHub is that SHA (development-workflow.md, `force-push`); any other force-push is the
   owner's.
6. **`/openspec-archive-change`** runs on the branch before merging, so the PR lands code, tests and specs together.
   The pull request merges by rebase, through the merge queue, which lands the pull request once `check`,
   `guard (workflow rules)` and `DCO` pass on the commit it tested; `claude review completed`, also required, has to
   have passed on the pull request's head before it's queued. A pull request that passes the safe-PR rule is queued
   by the `troupe-run-merge` App ([development-workflow.md, "Auto-merge"](https://github.com/troupe-run/infrastructure/blob/main/docs/development-workflow.md#auto-merge));
   the owner queues any other. Once every check passes and every conversation is resolved, tell the owner it's ready
   and whether auto-merge will take it. Agents never merge or queue: the guard refuses `gh pr merge` from an agent
   (`owner-only`), with or without `--admin`, and only the owner removes the `hold` label.
7. **After the merge**, comment on the issue with the PR and the archived change. Check that the issue closed and its
   card on the roadmap board says Done, and that every other issue the PR mentions is still as it should be.

Commits are Conventional Commits (`feat(cli): ...`) with a subject of 72 characters or fewer, signed, and signed off
with `git commit -s`: the merge queue rebuilds commits unsigned, so DCO needs the `Signed-off-by` trailer on every
commit. Let `-s` add it; never type one by hand. `uv run scripts/check.py` passes before each commit. A commit's check
can take several minutes, so an agent runs it with `run_in_background`.

## Several worktrees at once

When an orchestrator session runs this worktree, it's how you reach the owner. Messages between you follow the
coordination contract in troupe-run/claude-plugins,
[plugins/troupe-coordination/contract/](https://github.com/troupe-run/claude-plugins/tree/main/plugins/troupe-coordination/contract):
its `events.json` is the one place the events are spelled, and its README says what each line looks like. A decision
for the owner is `#<n> question: ...`; something only the owner can do (a command the guard refuses, a merge, a close
and reopen, a resolve) is `#<n> blocked: ...`, with the exact command and a link; a pull request ready to land is
`#<n> ready to queue: ...`.

The orchestrator also hands out the one slot for a full check, a guard commit included, across every worktree on the
machine: send `#<n> slot: request`, wait for `#<n> slot: go`, keep the slot until the commit lands, then send
`#<n> slot: done`. Don't start on a quiet-looking machine without the go. If it sends `#<n> slot: withdrawn`, stop the
run (or don't start it) and reply `#<n> slot: done`; if you still need the slot, send a new `slot: request`.

Traps that cost a retry, and recipes that worked, are in
[contributing/working-on-a-pr.md](contributing/working-on-a-pr.md) (issues, commits, CI, review, the merge queue,
rebasing, OpenSpec) and [contributing/testing.md](contributing/testing.md) (Windows CI, timeouts, hypothesis, test
reach).

## Guardrails

Git hooks and Claude Code hooks enforce the path above. They're maintained in `troupe-run/infrastructure`, and
[development-workflow.md](https://github.com/troupe-run/infrastructure/blob/main/docs/development-workflow.md) lists every rule. When one refuses
an action:

- **Follow its fix.** Don't look for another route to the same action. The hooks aren't a security boundary, so
  getting round one is possible, and it's exactly the shortcut they exist to stop. Clearing `.hypothesis/` to get
  past a replayed failure is such a route.
- **If the rule seems wrong for the situation, stop and ask the owner.** Only a person, in their own terminal, can
  grant an override, and every use is logged.
