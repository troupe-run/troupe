# Design: split-runs-spec

## Context

See proposal.md for why. The size gate (`scripts/quality_gates.py size`, run by `check.py`) caps a spec at 49,152
bytes. An archive commit skips `check.py`, so a spec that grows past the cap at archive isn't caught until a later
commit or CI. The last new specs, `tools` and `pauses` (#647), each got their Purpose in troupe-run/infrastructure's
`oob/troupe-spec-purposes.json` through a pull request that merged after troupe's.

## Goals / Non-Goals

**Goals:**
- `runs` well under the gate, with room for the next several changes.
- Every moved requirement word for word the same, so no behaviour, test or trace changes meaning.

**Non-Goals:**
- Rewording, merging or shortening any requirement, including the masking requirement whose description is over 500
  characters. That would be a spec change, which belongs in a change of its own.
- Splitting `config` or `cli`, which are also close to the gate (49,142 and 49,150 bytes). That's other issues' work.

## Decisions

**D1. Move the runtime and credential group, not the following group.** The runtime and credential group frees
about 9.4 KB, and the following group about 2 KB. The four requirements share one subject, the runtime and
credential a run is given and what it keeps of them. No requirement left in `runs` refers to them by name. The
following group stays in `runs`, so its "Run settings are named" requirement keeps its neighbours.

**D2. Name the spec `run-runtime`.** It's named for what it owns: the runtime a run uses, together with that
runtime's credential and the runner's environment. `runtimes` already names what config holds, so `run-runtime`
names the run's side of the same thing, and new requirements about how a run uses its runtime have a home.
Alternatives: `run-credentials`, which leaves out the runtime record and the rehearsal; and folding the four into
`runtimes` (30,870 bytes). That would make `runtimes` own run recording, which isn't config's job, and its
Capability labels (`cap:config`, `cap:actor-runners`) wouldn't fit masking what a run keeps.

**D3. Capability labels `cap:runs`, `cap:actor-runners`.** The requirements belong with runs, and the
variables-only and masking rules are guarantees about runners. Both labels already exist, so no new label is
declared.

**D4. Express the move as REMOVED in `runs` and ADDED in `run-runtime`.** OpenSpec has no move operation. Each
REMOVED block says where the requirement went. Archiving applies both deltas in one commit, so no commit has a
requirement in both specs or in neither.

**D5. Update the citations, not the tests.** Comments and docstrings that cite `(spec: runs, "<one of the four>")`
are changed to cite `run-runtime`. Test names, assertions and code don't change.

## Risks / Trade-offs

- [An open pull request adds a delta to one of the four requirements under `runs`, which would then fail to apply]
  → Checked on 2026-12-06. #686 and #687, the open pull requests with spec deltas, touch neither `runs` nor
  `run-runtime`. A change opened later should target `run-runtime`.
- [The guard or the spec-purpose check refuses the new spec before infrastructure knows its Purpose] → The
  pause-and-resume precedent: troupe merges first, and the infrastructure pull request follows. If the guard refuses
  the commit, follow its fix or ask the owner.
- [Archiving rewrites the moved text] → After archiving, check that each requirement's text in `run-runtime` matches
  its text in `runs` on main, byte for byte.
