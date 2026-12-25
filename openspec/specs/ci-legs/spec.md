# ci-legs Specification

## Purpose

Capability: `cap:development`

How troupe's CI runs the check: which legs a pull request, a push, a merge group and `main` run, worked out from the
paths that changed, the one required check that reports for every leg, the coverage and lock-file leg, and the weekly
report of advisories.

## Requirements

### Requirement: A pull request's CI runs only what its changed paths need
CI SHALL work out the changed paths of a pull request that's ready for review, since the last push whose `check`
passed, or from its base when no earlier push passed, and ask the declaration in `scripts/check-paths.toml` what they
need, through the same decision the commit guard makes. Every leg of the test matrix SHALL then skip the check, run the
scoped check, or run the full check, as that answer says.

#### Scenario: A pull request that changes only OpenSpec artifacts
- **WHEN** a pull request's changes are all under `openspec/`, such as a change's archive and its task ticks
- **THEN** every leg runs `scripts/check.py --scope openspec`, which runs no test

#### Scenario: A pull request that changes only documentation
- **WHEN** a pull request's changes are all under `docs/`, possibly with files under `openspec/`
- **THEN** every leg runs `scripts/check.py --scope docs`, with `--scope openspec` when it changes those too

#### Scenario: A pull request that changes two packages
- **WHEN** a pull request changes files under `packages/troupe-vcs-git/` and `packages/troupe-store-text/` only
- **THEN** every leg runs `scripts/check.py --scope store_text --scope vcs_git`

#### Scenario: A pull request that changes anything else
- **WHEN** a pull request changes a path in no group, such as core code, CI configuration, `scripts/check-paths.toml`
  or the root `README.md`
- **THEN** every leg runs the full check

### Requirement: A push is checked against the last push that passed
When a push adds to an open pull request and the latest `check` on the previous head, reported by GitHub Actions,
passed, CI SHALL work out the changed paths by comparing the previous head's tree with the new head's. Otherwise it
SHALL use every path the pull request changes from its base.

#### Scenario: An archive push after a green code push
- **WHEN** a pull request's code changes passed `check`, and the next push only moves files under `openspec/`
- **THEN** every leg runs `scripts/check.py --scope openspec`, which runs no test

#### Scenario: A push after a run that didn't pass
- **WHEN** the previous head's `check` failed, was cancelled, hasn't finished or never ran, and the next push changes
  only files under `openspec/`
- **THEN** CI uses every path the pull request changes, and runs the check those paths need

#### Scenario: A docs-only push after a green code push
- **WHEN** a pull request's code changes passed `check`, and the next push changes only files under `docs/`
- **THEN** every leg runs `scripts/check.py --scope docs`

#### Scenario: A force push
- **WHEN** a pull request whose head passed `check` is force-pushed with a rewritten history, and the new head's tree
  differs from the old one only under `openspec/`
- **THEN** every leg runs `scripts/check.py --scope openspec`

#### Scenario: The previous head is gone
- **WHEN** the previous head can't be found in the repository
- **THEN** CI uses every path the pull request changes

#### Scenario: A check of the same name from another app
- **WHEN** the previous head has a passing check named `check` reported by an app other than GitHub Actions, and none
  from GitHub Actions
- **THEN** CI uses every path the pull request changes

#### Scenario: The previous head was only checked as a draft
- **WHEN** a draft is marked ready, and a push that changes only files under `openspec/` arrives before the ready
  run's `check` on the previous head has reported
- **THEN** CI uses every path the pull request changes, and runs the check those paths need

#### Scenario: The previous head passed once it was ready
- **WHEN** a draft was marked ready and the ready run's `check` passed on its head, and the next push changes only
  files under `openspec/`
- **THEN** every leg runs `scripts/check.py --scope openspec`

### Requirement: CI runs the full check when the changed paths are unknown
When CI can't work out a pull request's changed paths, or can't get an answer from the declaration, every leg SHALL
run the full check. A skip SHALL happen only when the changed paths are known and every one is skipped.

#### Scenario: The changed paths can't be worked out
- **WHEN** the step that lists a pull request's changed paths fails, or lists none
- **THEN** every leg runs the full check

#### Scenario: A malformed input to the decision
- **WHEN** a sha CI is given isn't a 40-character hexadecimal sha, or the event's action isn't one CI runs on
- **THEN** the step that decides fails, naming the input and what's valid, and every leg runs the full check

#### Scenario: A malformed declaration
- **WHEN** a pull request makes `scripts/check-paths.toml` malformed
- **THEN** every leg runs the full check, which fails, naming the file and what is wrong with it

### Requirement: A push to main skips a commit the merge queue passed
On a push to `main`, CI SHALL skip every leg when its own merge-queue run on that exact commit succeeded, and `check`
SHALL pass. Any other push to `main` SHALL run the full check on every leg. Finding out SHALL never fail CI's run:
when it can't be found out, every leg runs the full check.

#### Scenario: A merge through the queue
- **WHEN** the merge queue passes a merge group and its commit lands on `main`
- **THEN** CI's run on `main` runs no leg, `check` passes, and the run succeeds

#### Scenario: A commit that didn't come through the queue
- **WHEN** a commit reaches `main` with no merge-queue run of CI on it, such as a guard delivery
- **THEN** every leg runs the full check on `main`

#### Scenario: A merge-queue run on the commit that didn't pass
- **WHEN** CI's only merge-queue runs on the commit pushed to `main` failed or were cancelled
- **THEN** every leg runs the full check on `main`

#### Scenario: The merge-queue run is still finishing
- **WHEN** CI's merge-queue run on the commit hasn't completed when the push's run asks
- **THEN** CI waits for it for a bounded time, skips the legs if it succeeds in that time, and otherwise runs the full
  check

#### Scenario: The merge-queue runs can't be read
- **WHEN** reading CI's merge-queue runs fails, or answers in a shape CI doesn't recognise
- **THEN** CI warns, naming why, and every leg runs the full check
- **AND** the read itself doesn't fail the run

### Requirement: A draft pull request runs no legs until it's marked ready
On a draft pull request, CI SHALL run no leg, and `check` SHALL be skipped rather than pass. Marking the pull request
ready for review SHALL run what every path the pull request changes from its base needs.

#### Scenario: A push to a draft
- **WHEN** a draft pull request is opened, or a push adds to one, whatever it changes
- **THEN** no leg installs the project or runs `scripts/check.py`
- **AND** `check` is skipped, saying it runs when the pull request is marked ready

#### Scenario: A draft marked ready
- **WHEN** a draft whose changes include core code is marked ready for review
- **THEN** every leg runs the full check, judged on every path the pull request changes from its base

#### Scenario: A draft marked ready whose changes are all OpenSpec artifacts
- **WHEN** a draft whose changes are all under `openspec/` is marked ready for review
- **THEN** every leg runs `scripts/check.py --scope openspec`, and `check` passes when they do

### Requirement: Every merge group runs the full check
CI SHALL run on every merge group the merge queue creates for `main`, and SHALL run the full check there on every
leg, whatever its pull requests changed. No trigger filter or changed-path answer SHALL skip or narrow the check on a
merge group, since the queue lands only a commit whose required checks reported on it.

#### Scenario: A merge group of pull requests that change only OpenSpec artifacts
- **WHEN** the merge queue builds a merge group from pull requests whose changes are all under `openspec/`
- **THEN** every leg runs the full check on the merge group's commit
- **AND** `check` reports on that commit

#### Scenario: A merge group of pull requests that change code
- **WHEN** the merge queue builds a merge group from a pull request that changes core code
- **THEN** every leg runs the full check on the merge group's commit, and `check` passes only when every leg passed

#### Scenario: The workflow gains a path filter
- **WHEN** a change adds a path filter to any of CI's triggers, or lets the job that works out changed paths run on a
  merge group
- **THEN** the full check fails, naming the workflow and what would skip the check on the queue

### Requirement: One required check reports for every leg
CI SHALL report one check named `check` on every pull request that's ready for review, every merge group and every
push to `main`. It SHALL pass when every leg passed, or when every leg was skipped because the changed paths needed no
check or the merge queue had passed the commit. It SHALL fail when any leg failed, was cancelled or was abandoned, and
when the legs were skipped for any other reason. A legs result GitHub isn't known to report SHALL fail `check`, naming
it and the known results.

#### Scenario: Every leg passes
- **WHEN** every leg runs and passes
- **THEN** `check` passes

#### Scenario: One leg fails
- **WHEN** every leg runs and one fails
- **THEN** `check` fails

#### Scenario: The legs are skipped because nothing needs checking
- **WHEN** the changed paths are all skipped, and so every leg is skipped
- **THEN** `check` passes

#### Scenario: The legs are skipped without that answer
- **WHEN** every leg is skipped, but the answer wasn't that nothing needs checking
- **THEN** `check` fails, saying the legs were skipped without a reason to skip them

#### Scenario: A merge group's legs pass
- **WHEN** every leg runs the full check on a merge group's commit and passes
- **THEN** `check` passes on that commit

#### Scenario: A push to main the merge queue passed
- **WHEN** every leg is skipped on a push to `main` because the merge queue passed that commit
- **THEN** `check` passes

#### Scenario: A leg never got a runner
- **WHEN** GitHub gives the legs' result as `abandoned` or `cancelled`
- **THEN** `check` fails, saying the legs named above as having no runner aren't test failures, and not that the
  result is unknown

#### Scenario: A legs result GitHub isn't known to report
- **WHEN** the legs' result is `timed_out`, or any value outside success, failure, cancelled, skipped and abandoned
- **THEN** `check` fails, naming the value and the known results

#### Scenario: An empty legs result
- **WHEN** the legs' result is empty
- **THEN** `check` fails, saying it was given none

### Requirement: One CI leg measures coverage and audits the lock file
CI's Linux leg with Python 3.15 SHALL run the coverage gate on a full check and the dependency-audit gate, by setting
`QUALITY_GATES_LEG=true`. No other leg, and no local run, SHALL measure coverage: the check SHALL fail, naming the
variable, when it's set outside GitHub Actions or to anything but `true`. A scoped check on the leg SHALL say coverage
wasn't measured.

#### Scenario: The coverage leg
- **WHEN** a ready pull request changing a package's source runs CI
- **THEN** the Linux 3.15 leg prints every package's coverage against its baseline, and fails if one is below it by
  more than the tolerance

#### Scenario: Coverage asked for locally
- **WHEN** someone runs `QUALITY_GATES_LEG=true uv run scripts/check.py` on their machine
- **THEN** the check stops before any gate, saying coverage runs on CI's coverage leg only and to unset the variable

### Requirement: Advisories no gate blocks on are reported weekly
troupe SHALL audit `uv.lock` on `main` every week and keep one "Dependency advisories" issue up to date, opened, updated
and closed as troupe-run/infrastructure's quality-gates spec says, and SHALL put a newly opened one on the troupe
roadmap board.

#### Scenario: A moderate advisory appears
- **WHEN** the weekly audit finds a moderate advisory and no report issue is open
- **THEN** it opens one listing the advisory, and the board job adds it to the board

### Requirement: `check` names a leg that never got a runner
When any leg didn't pass, `check` SHALL name each leg GitHub couldn't get a runner for as "no runner (GitHub
capacity), not a test failure", with what happens next, before it decides, using the script delivered from
troupe-run/infrastructure. Naming SHALL NOT change whether `check` passes. A leg that ran and failed SHALL NOT be named.

#### Scenario: A leg never gets a runner on a pull request
- **WHEN** a pull request's macOS leg is cancelled because GitHub couldn't get it a runner, and every other leg passes
- **THEN** `check` fails with an error naming that leg as runner capacity, not a test failure, and saying the run is
  re-run automatically, and the delivered re-run workflow re-runs the run

#### Scenario: A leg never gets a runner in the merge queue
- **WHEN** a merge group's leg never gets a runner
- **THEN** `check` fails with an error naming that leg as runner capacity and giving the command to re-queue the pull
  request

#### Scenario: A leg fails its tests
- **WHEN** a leg runs and fails
- **THEN** `check` fails, and names no leg as runner capacity

#### Scenario: Every leg passes
- **WHEN** every leg passes, or every leg is skipped
- **THEN** `check` doesn't look for never-started legs

### Requirement: CI runs each Windows Python's tests as two shards
CI SHALL run each Windows leg as two jobs per supported Python, one for each shard of 2, named for the OS, the Python
and the shard. Each shard job SHALL run every gate the leg ran before, on the same base. Linux and macOS legs SHALL
stay one job per Python. With one supported Python, that's four check jobs. The required `check` SHALL judge the
shard jobs as legs.

#### Scenario: A full check on a pull request
- **WHEN** a pull request that's ready for review needs the full check
- **THEN** CI runs `check (windows-latest, Python 3.15, shard 1/2)` and `… shard 2/2`, beside one Linux and one
  macOS leg for 3.15

#### Scenario: One shard fails
- **WHEN** every leg passes but one Windows shard fails a test
- **THEN** `check` fails

#### Scenario: A scoped run
- **WHEN** a pull request changes only the docs, so the legs run `--scope docs`
- **THEN** each Windows shard job runs its shard of the `docs` tests

### Requirement: Each OS's legs have a limit with stated headroom
Each check leg SHALL be cancelled at its OS's limit, written once in CI's workflow. Each limit SHALL be at least 1.5
times the slowest passing leg of that OS in the two weeks before it was set, rounded up to a multiple of 5 minutes. The
workflow SHALL state that rule beside the limits, with each OS's measured range and the date it was measured. Every OS
the legs run on SHALL have a limit.

#### Scenario: The limits set on 2026-12-25
- **WHEN** the slowest passing legs of the two weeks before 2026-12-25 took 17.3 minutes on Linux, 29.6 on macOS and
  26.9 on a Windows shard
- **THEN** the Linux leg's limit is 30 minutes, and the macOS leg's and each Windows shard's is 45

#### Scenario: A leg on an OS with no limit
- **WHEN** the legs' matrix runs an OS that the limits don't name
- **THEN** the full check fails, naming the OS and saying to give it a limit by the rule

#### Scenario: A leg slower than usual but within its limit
- **WHEN** a macOS leg takes 37 minutes on a slow runner and passes its tests
- **THEN** the leg passes

### Requirement: `check` reports each leg's time against its limit
When the legs ran, `check` SHALL list each leg that got a runner in its step summary, with the leg's time, its limit
and the share of the limit it used. Each leg that used more than 2/3 of its limit SHALL also get a warning annotation,
naming the leg, its time and its limit, and saying to raise the limit or shard the leg by the rule. The report SHALL
NOT change whether `check` passes, including when it can't read the legs.

#### Scenario: Every leg well within its limit
- **WHEN** the Linux leg takes 13 minutes, the macOS leg 28 and the Windows shards 22 and 20
- **THEN** `check`'s summary lists the four legs with their times and limits, and no warning is added

#### Scenario: A leg over 2/3 of its limit
- **WHEN** the macOS leg takes 31.2 minutes against its limit of 45, and every leg passes
- **THEN** `check` passes, with a warning that `check (macos-latest, Python 3.15)` took 31.2 of 45 minutes (69%), and
  that the rule says to raise its limit or shard it

#### Scenario: A leg cancelled at its limit
- **WHEN** a leg runs until its limit and is cancelled
- **THEN** `check` fails as it does for any cancelled leg, and its summary and a warning show that the leg used all
  of its limit

#### Scenario: A leg that never got a runner
- **WHEN** a leg is cancelled without ever getting a runner
- **THEN** the report leaves it out of the times, and `check` names it as runner capacity, as before

#### Scenario: The legs' times can't be read
- **WHEN** the report can't read the run's jobs from GitHub
- **THEN** it adds a warning saying the leg times weren't read and why, and `check` decides as it would without the
  report
