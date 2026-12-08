# Design

## Context

See proposal.md, "Why". Both fixes are in tests only.

## Goals / Non-Goals

**Goals:**

- The capacity-legs merge-group test passes on `main`'s delivered `runner_capacity.py` and fails on any other line,
  the pre-#539 one included.
- The Ctrl-C perform test passes whether it runs alone, in its file, or after any other test, and still fails if
  perform's Ctrl-C notices change.

**Non-goals:** changing `runner_capacity.py` (delivered), changing how `table._run_set` imports `config` (the lazy
import is deliberate), or changing what either test checks beyond the above.

## Decisions

### D1. Assert the delivered line exactly

The test compares the printed line with the one full string #539 delivers:
`...the merge queue drops this entry, and auto-merge re-queues #608; if it says it didn't, re-queue with gh pr merge 608 -R troupe-run/troupe --auto --rebase`.
As in capacity-requeue-wording D1, a full string rather than a prefix and suffix, so a message naming the wrong pull
request fails.

New name: `test_a_merge_groups_lost_leg_gives_the_re_queue_command_and_its_pr_is_told`. Nothing in the name claims
more than the body checks: the line holds the re-queue command, and the re-run writes one `pr comment` on #608.

### D2. Configure before patching `_call`

`configure(...)` runs before `monkeypatch.setattr(commands, "_call", call)`. Then `troupe.cli.config` is imported (if
it wasn't already) while `_call` is the real one, and `config set` goes to the core as it does in every other test.
`perform` reads `_call` from `commands`' globals at call time, so it still gets the stand-in.

Alternatives considered:

- Patching `troupe.cli.config._call` too, or importing `config` at the top of the test file. Both work, but both
  depend on knowing which modules bind `_call` by name; moving the patch after the setup it shouldn't reach is the
  simplest rule and needs no knowledge of the import graph.
- Making the stand-in pass anything but `perform` through to the real `_call`. More code to keep a test honest that
  only needs the patch to start later.

A comment above the patch says it comes after `configure` so it can't leak into `config set`.

## Risks / Trade-offs

- Another test could make the same mistake (patch `commands._call`, then run a lazily imported command). Today this
  is the only test that patches `commands._call` (`grep -rn 'setattr(commands, "_call"' packages/troupe/tests`).
