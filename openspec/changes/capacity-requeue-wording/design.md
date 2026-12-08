# Design

## Context

See proposal.md, "Why". The test is
`test_a_merge_groups_lost_leg_gives_the_re_queue_command_and_its_pull_request_is_told` in
`scripts/tests/unit/test_capacity_legs.py`. It compares the whole printed `::error::` line with one string.

## Goals / Non-Goals

**Goals:** the test passes against both `runner_capacity.py` on troupe's `main` and the one #539 delivers, and still
fails on any other wording.

**Non-goals:** changing `runner_capacity.py` (delivered from infrastructure); changing the pull-request comment check.

## Decisions

### D1. Accept exactly the two known lines, not a prefix and a suffix

The test asserts that the printed line is one of two full strings: today's
`...the merge queue drops this entry: re-queue with gh pr merge 608 -R troupe-run/troupe --auto --rebase` and #539's
`...the merge queue drops this entry, and auto-merge re-queues #608; if it says it didn't, re-queue with gh pr merge 608 -R troupe-run/troupe --auto --rebase`.

The alternative, asserting the "the merge queue drops this entry" start and the "re-queue with gh pr merge ..." end,
would also pass both, but it would accept anything in between, including a message that wrongly said auto-merge
re-queues a different pull request. Two exact strings keep the test as strict as it is today, with one deliberate
widening.

### D2. Name it for what it checks

New name:
`test_a_merge_groups_lost_leg_gives_the_re_queue_command_in_either_wording_and_its_pull_request_is_told`. A comment
says why there are two wordings and that the old one goes once #539's delivery reaches `main`.

## Risks / Trade-offs

- Until the follow-up drops the old wording, the test accepts a line that will no longer be delivered. That's the
  point of the transition, and the comment names when it ends.
