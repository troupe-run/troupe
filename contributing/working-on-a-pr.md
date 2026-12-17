# Working on a pull request

The path every change follows is in [CLAUDE.md](../CLAUDE.md), and the guard's rules are in infrastructure's
[development-workflow.md](https://github.com/troupe-run/infrastructure/blob/main/docs/development-workflow.md). This page
holds what those don't: traps that have cost a retry, and recipes that worked. Writing tests is in
[testing.md](testing.md).

## Issues

- **Open design questions are Decision issues.** Read a capability's Decision issues (label `cap:<name>`) before
  changing it, and close or link them from the change. `needs:owner` means the owner still has to decide; `parked`
  means it's deferred to a named later change.
- **Split a mostly settled Decision.** When a Decision is settled except for one sub-question, close it and move the
  open part to a new Decision. A named "later addition" becomes a Feature.
- **Unbuilt work that others wait on** gets a Feature titled `Placeholder: …`, with a placeholder banner, so it can
  carry blocked-by links.
- **A closed milestone can't be set with `gh issue edit --milestone`**: gh looks up open ones only. If one is ever
  needed, `gh api -X PATCH repos/troupe-run/<repo>/issues/<n> -F milestone=<number>`.
- **`gh project item-edit` can print `GraphQL: Something went wrong` and still set the card.** Read it with
  `gh issue view <n> -R troupe-run/<repo> --json projectItems` before retrying.

## Proposing

- **Check sibling pull requests for the same entry.** Two pull requests adding the same glossary row or table entry
  at different places both rebase cleanly and both land. The docs tests refuse a duplicate glossary term, but other
  tables have no such check. When proposing, search open pull requests (`gh pr list --search "<term>"`) and read the
  sibling issues the issue names (#260, #261).
- **Docs that mirror infrastructure drift.** An infrastructure change to the workflow updates its own docs, but rarely
  opens an issue here, so CLAUDE.md and `openspec/config.yaml` fall behind. For a "say what infrastructure says"
  change, diff the whole step against development-workflow.md on `main`, not only the sentence the issue names, and
  check the ruleset's required checks (`gh api repos/troupe-run/troupe/rules/branches/main`). Before raising new
  issues, search open and closed issues in troupe, infrastructure and website.

## OpenSpec

The guard validates with the OpenSpec CLI at the version `.github/workflows/guard.yml` pins (`OPENSPEC_VERSION`).

- **Validate strictly while proposing.** Run `openspec validate <change> --strict`. The guard's `openspec-strict`
  rule refuses a requirement whose text is over 500 characters. Prefer a new requirement for new behaviour over
  growing an old one, and watch lists that gain a name with each change (#198, #415).
- **Validate the specs after archiving.** Validating a change doesn't catch a MODIFIED requirement that grows past
  500 characters; only the main spec fails, once `openspec archive` has applied the delta. So after archiving, run
  `openspec validate --specs --strict` before committing. The archive commit runs the `openspec` scope's check, so
  its size gate refuses a main spec the archive grew past its limit ([the merge gates](quality-gates.md#size)).
- **Dropping a scenario.** A MODIFIED block can't leave out, or rename, a scenario the main spec has ("omits
  scenario(s) the current spec still has"), and REMOVED plus ADDED can't share a requirement's name. Keep a scenario
  whose name still fits, with new content. For one whose name becomes false, remove the requirement (with its Reason
  and Migration) and add it again under a new name, and say why in the design (#309 D5).
- **Purpose edits.** OpenSpec ignores a delta's `## Purpose` for a spec that exists, with only a warning at archive.
  A change to an existing spec's Purpose sets `skip_specs: true` and edits `openspec/specs/<name>/spec.md` directly
  (#170 D1). Its record in infrastructure's `oob/troupe-spec-purposes.json` changes too (`openspec/config.yaml`
  says how).

## Commits and the guard

- **Keep the whole check log.** Run `uv run scripts/check.py > <scratch>/check.log 2>&1`, then grep it for
  `^FAILED|passed in|check:`. Piping it to `tail` dropped three of five failure names on #318. Name every failing test
  in your report, and raise a flaky-test issue if one recurs. A test marked `timing_sensitive` that fails once is
  re-run once, and recorded if it passes; `uv run scripts/timing_reruns.py` shows which keep doing it
  ([timing-sensitive tests](testing.md#timing-sensitive-tests)).
- **A refused commit can exit 0.** In `git commit ...; git log -1`, the last command's status wins. Read the `guard:`
  line, and check that `git log` shows the new commit. The files stay staged, so fix the cause and commit again.
- **A refused commit leaves its files staged,** so a following `git add <other>; git commit` sweeps both in under the
  second message. Check `git diff --cached --stat` first.
- **Prefer staging to stashing when `commit-checks` refuses unstaged changes.** Its fix offers both, but the stash
  stack is shared by every worktree of the clone, so a bare `git stash pop` can apply another session's work. Stage
  everything into one commit, or order the commits so none leaves a tracked file unstaged. If you must stash, use
  `git stash push -m "<label>"` and apply that entry by its SHA.
- **Decide a schema commit's type first.** `schema-commit-type` runs in the commit-msg hook, after the pre-commit
  hook's full check, so a wrong type costs a whole check.
- **A commit refused at 600 seconds under load:** wait for the 1-minute load (`sysctl -n vm.loadavg`) to drop below
  about 20, then commit again. Don't start test runs while you wait.
- **A throwaway branch needs an override.** Sharing uncommitted instrumentation on a branch with no change (say, for
  the owner's Windows machine) is refused by `commit-branch-change`. Offer a patch file first. If the owner picks a
  branch, they grant `uv run scripts/guard.py override commit-branch-change --reason "..."` in that worktree. Chain the
  push after the commit with `&&`, so a refused commit pushes nothing (#159).

## Claude's review

A passing `claude review completed` means the review read every changed source and test file, not that the code is
right. For a pull request of more than a few hundred lines of code, run your own unanchored review before asking for
the merge: subagents given the files and the spec, not your conclusions, split by slice, with any credential path on
its own. On #297, three slice reviews found a credential leak that a whole-PR subagent and every automated run had
missed. Reproduce each finding, give each fix a test that fails on the old code, and post the findings on the pull
request. Each review run re-reads the whole pull request, so expect a new nit or two per push on a big one; near the
merge, answer and resolve nits rather than pushing again.

## Waiting on GitHub

- **Wait with `gh event listen`** (`--resource <pull request URL> --event <type>`) rather than polling. The guard
  allows and grants it (infrastructure#477).
- **If you poll, poll every 60-90 seconds.** Several sessions share one account's quota; 20-second polls hit HTTP 403.
- **`gh run view` can return 403 "rate limit exceeded"** on a secondary limit while `gh api rate_limit` shows quota
  left. GraphQL has its own quota:
  `gh api graphql -f query='query{repository(owner:"troupe-run",name:"troupe"){pullRequest(number:N){commits(last:1){nodes{commit{statusCheckRollup{state contexts(first:60){nodes{... on CheckRun{name conclusion status detailsUrl}}}}}}}}}}'`.
- **`gh pr view --json` has no `mergeQueueEntry` field,** so a watcher on it errors every time. Read the queue with
  `gh api graphql -f query='query{repository(owner:"troupe-run",name:"troupe"){pullRequest(number:N){state mergeQueueEntry{state position}}}}'`.
  `OPEN` with `mergeQueueEntry: null` after it was queued means it left the queue.
- **`gh pr checks <n> --watch` can exit green before CI's jobs register.** Wait on the run
  (`gh run watch <id> --exit-status`), then check that `gh pr view --json mergeStateStatus` is `CLEAN`.
- **A watcher loop treats a failed `gh` call as unknown,** not as a state: `r=$(gh ...) || { sleep 90; continue; }`,
  and it stops only on the states you expect. Check a watch loop's first output before trusting it.

## Reading CI

- **Suite times:** `gh run view -R troupe-run/troupe --job <id> --log | grep 'tests passed in'`; each check also prints
  the 25 slowest tests. While the run is going, `--log` prints nothing; use
  `gh api --allow-escape-sequences repos/troupe-run/troupe/actions/jobs/<id>/logs`.
- **Windows logs start with a UTF-8 BOM,** so plain `grep` sees a binary file. Save the log and use `grep -a`.
- **To show a test ran on a platform,** grep the job log for `SKIPPED [`: pytest's `-ra` summary lists every skipped
  test. One that isn't there, with no skip marker of its own, ran.
- **Before quoting a saving,** time the old and new code under the same `--hypothesis-seed`. A cProfile estimate
  overstated one about three times (#84).
- **A failed Dependabot job's log names the dependency:**
  `gh run view <id> -R troupe-run/<repo> --log | grep -aE "Checking if|Updating .* from|Running command|Handled error"`.
  The "Updating X from A to B" line before "Handled error" is the culprit, and the command after it reproduces it.
  Compare earlier runs (`gh run list --workflow "Dependabot Updates"`) before blaming a recent change. Delivering a
  changed `.github/dependabot.yml` starts a run within seconds.

## When checks don't start

- **A pull request that conflicts with `main` gets no `pull_request` runs at all**: no guard, review or CI. Check
  `gh pr view <n> --json mergeable,mergeStateStatus` before waiting longer.
- **After a GitHub outage, a push can reach the branch but not the pull request:** `headRefOid` stays old,
  `mergeable` is `UNKNOWN`, no review or CI starts, and nothing retries. Compare `headRefOid` with the branch's ref
  and check githubstatus.com. The owner's close and reopen re-syncs it (#280). Don't push an empty commit: under
  rebase merges it lands on `main` for good.

## Picking up a fix on main

- **`gh run rerun` on a `pull_request` run tests the same merge commit**: the pull request merged into `main` as it
  was then. It's right for a flake, never for picking up a fix. That needs a new event: a push, or a close and
  reopen (the owner's call for someone else's pull request).
- **A reopen just after `main` moves can still build on the old `refs/pull/<n>/merge`,** since GitHub recomputes it
  later. Before asking for the reopen, check that the merge commit's parents include the fix:
  `gh api repos/troupe-run/<repo>/pulls/<n> --jq .merge_commit_sha`, then
  `gh api repos/troupe-run/<repo>/commits/<sha> --jq '[.parents[].sha]'`. After it, check that the job log's
  "Merge <head> into <base>" names the new `main` (#483, #485).

## Rebasing

- **When another pull request merges first,** wait for it to be merged, then `git rebase origin/main`. A rebase with
  no conflicts can still break: #284 made `run_actor` take a required `audit`, and #283's tests stopped
  type-checking. Run `openspec validate --all --strict` and the full check before pushing. Commit the repair by the
  same rule as a review fix (CLAUDE.md, step 5): a `fix` folds into the commit the rebase broke, a `test` or
  `refactor` goes on top. Push with the full-SHA lease.
- **During a GitHub outage, SSH says "Permission denied (publickey)".** Retry; don't change remotes.
- **When the archive commit conflicts,** redo the archive rather than hand-merging main specs:
  1. `git checkout HEAD -- openspec/specs` (the state before the archive, on the new base).
  2. Move the archived directory back to `openspec/changes/<name>`.
  3. Diff each MODIFIED block against main's current requirement. Any line of main's that isn't your edit is newer
     wording: copy it into the delta, or the archive undoes it.
  4. `openspec archive <name> --yes`, `openspec validate <capability> --type spec --strict` for each, `git add -A`,
     `git commit --no-edit`, `git rebase --continue`.

  The CLI dates the new archive directory today; later commits that touch the old one follow by rename detection, so
  check they did. Re-read the deltas against main's new specs for meaning, not only for conflicts (#338).

## Merge queue

- **Before a pull request is queued, check it against the queue.** List the queue (`repository.mergeQueue(branch:"main")`
  in GraphQL), fetch each entry (`git fetch origin pull/<n>/head:refs/remotes/pr/<n>`), and stack `main` first:
  `C1=$(git commit-tree $(git merge-tree --write-tree origin/main pr/<n>) -p origin/main -m x)`, then
  `git merge-tree --write-tree $C1 HEAD`. Never pass `--merge-base`: a pull request from an older `main` then reads as
  undoing everything since. `git diff --name-only` between the trees should list only your files. Build the stacked
  commit in a scratch `git worktree add --detach` and run the suites the pull request touches, since a clean merge
  can still break.
- **A pull request that leaves the queue unmerged** stays open and `CLEAN`. To find out why:
  1. The reason: `timelineItems(itemTypes:[REMOVED_FROM_MERGE_QUEUE_EVENT])` in GraphQL gives `reason`.
  2. The runs: `gh api "repos/troupe-run/troupe/actions/runs?event=merge_group"`, filtered on a `head_branch` that
     starts `gh-readonly-queue/main/pr-<n>-`. The pull request's own checks don't show them.
  3. The tests: `gh run view <id> --json jobs`, then `--job <id> --log | grep -a "FAILED\|E   "`.

  A drop for runner capacity alone gets a comment saying so (development-workflow.md, "A job that never got a
  runner"). Before calling a failure a flake, check that the pull request doesn't touch the failing test's area and
  that `main` passes it. Then file it on the board and ask the owner to re-queue: auto-merge never queues the same
  head twice.

## The local machine

- **Load.** Many sessions share the owner's machine. Load it only with the flake hunt, within its [limits on a shared
  machine](flake-hunt.md#on-a-shared-machine). Ask before any run that saturates the CPU. Verify a timing fix by a
  mutation check (the bound fails against a broken implementation) and CI reruns on the affected platform: local stress
  under load measures the machine (#81).
- **A stray `pyproject.toml` in `$TMPDIR`** makes every `uv run` in a sample repository under pytest's temporary
  directories resolve that project. Look there first when tests fail locally but not on CI, and check `lsof` before
  deleting it.
- **A long `TMPDIR` breaks `tofu validate`**: the plugin's socket path passes about 104 characters. Use a short one.
- **macOS has no `timeout`.** `timeout 300 cmd` exits 127 and runs nothing.
- **`uv run --python 3.X …` recreates `.venv` on that version,** and the next plain `uv run` recreates it on the
  `.python-version` one. Check `uv run python --version` after trying another Python, or use `scripts/on.py`, which
  keeps each version's environment apart.
- **Timing the suite:** the load swings within one run, so interleave each variant with a baseline (baseline, A, B,
  baseline, A, B) and record the load for each run. Timing in blocks made a no-op look like a 17% gain. Delete
  basetemps before the next run, not in the background.
