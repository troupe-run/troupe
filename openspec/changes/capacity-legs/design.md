# Design

## Context

infrastructure's `guard tests` aggregate already runs `runner_capacity.py legs` (rerun-never-started-jobs design D6),
and infrastructure's `test_ci_workflow.py` pins that step. troupe's `check` (`ci.yml`) judges the legs with
`check_result.py` and has the workflow's default `contents: read` only. The delivered script's contract: `legs`
reads its run's attempt's jobs and the annotations of the runnerless cancelled ones, prints
`::error::<job>: no runner (GitHub capacity), not a test failure; <next step>` for each whose annotation says GitHub
couldn't acquire a runner, prints a `::warning::` when it can't read, and always exits 0.

## Goals / Non-Goals

**Goals:** troupe's `check` carries the annotation the delivered re-run reads, so a run whose only failures are
never-started legs is re-run (up to attempt 3), and a merge-queue drop gets its pull request comment.

**Non-Goals:** changing the delivered script or workflow (their source is infrastructure); changing `check`'s
decision or the legs' 30-minute limit (#587).

## Decisions

**D1. Mirror infrastructure's step exactly.** Same step name ("Which legs never got a runner"), `id: capacity`, the
same condition shape (`needs.check-legs.result != 'success' && needs.check-legs.result != 'skipped'`), the command
the issue gives, and `GH_TOKEN`, `EVENT` and `HEAD_BRANCH` passed through `env`, never written into the command.
`HEAD_BRANCH` is `github.head_ref || github.ref_name`: `head_ref` on a pull request, the queue branch
(`gh-readonly-queue/main/pr-<n>-<sha>`) on a merge group, from which the script names the pull request. One shape in
both repositories keeps the delivered script's one contract readable in both. Alternative: always run it — rejected,
it would read the API on every passing run for nothing.

**D2. Read permissions on `check` alone.** `actions: read` (the run's jobs) and `checks: read` (their annotations),
plus `contents: read` for the checkout, since a job's `permissions` replaces the workflow's. No other job gains any.

**D3. The test runs the command `ci.yml` writes, against GitHub's own payloads.** A capacity drop can't be caused on
demand, so the closest faithful test is: copy infrastructure's recorded fixtures for troupe#608's queue run (a macOS
leg not acquired by a runner, `check` failed with only its exit code), take the step's `run` and `env` from
`ci.yml`, substitute the values GitHub would, and run the delivered script's `main` on them with a fake `gh` serving
the recordings. It checks the exact line, then annotates `check` with it and runs the delivered `rerun` judgement,
which must re-run a pull-request run and comment on a merge-queue one, while the recorded annotation alone (today's
behaviour) re-runs nothing. Fixtures are copied rather than read across repositories so troupe's tests stay
self-contained; the README says where they came from.

**D4. Structure tests name each departure.** As infrastructure's do: the step must exist before "The legs' result",
with the condition, command pieces, `env` and permissions above, and a broken copy of each is named.

## Risks / Trade-offs

- [The delivered script changes its contract] → the test runs the delivered copy, so a re-delivery that changes the
  line or arguments fails troupe's check on the delivery PR, where it's seen.
- [The API read fails in CI] → the script warns and exits 0; `check` decides as before, and the run isn't re-run
  (the safe default).
- [Live evidence needs a real capacity drop] → after merge, the next troupe run with a never-started leg is the
  live check; the issue's done-when is confirmed then, and until then by D3's test.
