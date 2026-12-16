# Tasks

## 1. The deltas

- [x] 1.1 Write the twelve new specs' ADDED deltas and the five REMOVED deltas by cutting each requirement block
  verbatim out of the main specs (design D3). Verify: `openspec validate split-near-limit-specs --strict` passes.
- [x] 1.2 Write the MODIFIED deltas for `pauses` (two) and `questions` (one), each changing only its citation (design
  D4). Verify: a word diff of each against its main spec's requirement shows that citation only.
- [x] 1.3 Trial the archive on a copy of `openspec/` (design D2, D3). Verify: it reports `+ 124, ~ 3, - 124`; the
  sorted requirement names of the five specs before equal those of the seventeen after; every block but "The flow
  decider has an asking phase" is byte for byte the same; 624 scenarios before and after; and each spec is under
  32,768 bytes.

## 2. Citations

- [x] 2.1 Repoint every citation of a moved requirement outside `openspec/` (`(spec: <old>, "<name>")`, and comments
  naming it) to its new spec, rewrapping to the line limit (design D4). Verify: for each of the 124 moved names,
  `git grep` outside `openspec/` finds no citation of it under its old spec.
- [x] 2.2 Repoint a bare `(spec: <old>)` only where the code is wholly about a moved part (design D4). Verify: each
  remaining bare hit, from `git grep`, is on code about a part that stayed.
- [x] 2.3 Run the full check through the slot. Verify: `uv run scripts/check.py` passes.

## 3. Archive

- [x] 3.1 Archive the change on the branch, and edit the Purposes of `cli`, `quality-check` and `claude-code-runner`
  in the same commit (design D5). Verify: the specs equal the trial's apart from those Purposes,
  `openspec validate --specs --strict` passes, and no spec in `openspec/specs/` that this change touched is over
  32,768 bytes.

## Workflow follow-up

- infrastructure pull request: add the twelve new specs to `oob/troupe-spec-purposes.json` and update the entries of
  `cli`, `quality-check` and `claude-code-runner` (design D5), quoting `uv run scripts/oob.py`. It merges after this
  one. The coordinator launches it.
- Tell the coordinator which requirements moved, so a change in flight that modifies one moves its delta.
- #475 and #477 can split the same way (design D6).
