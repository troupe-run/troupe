# Tasks

## 1. The deltas

- [x] 1.1 Write the `actors`, `auditions` and `config-commands` deltas and config's REMOVED delta by cutting each
  requirement block verbatim out of `openspec/specs/config/spec.md` (design D3). Verify:
  `openspec validate split-config-spec --strict` passes.
- [x] 1.2 Write the `tools` MODIFIED delta, which changes only the citation of "A refused config value is repeated
  nowhere" to `config-commands` (design D4). Verify: a diff against the main spec's requirement shows that one line
  and its rewrap only.
- [x] 1.3 Trial the archive on a copy of `openspec/` (design D2). Verify: it reports `+ 26, - 26`, config is about
  15 KB, and the sorted requirement blocks of the four specs equal the sorted blocks of the config spec before it.

## 2. Citations

- [x] 2.1 Repoint every code, test and script citation of a moved requirement, `(spec: config, "<name>")` or a
  `# Requirement: <name> (spec: config...)` comment, to its new spec, rewrapping to the line limit (design D4).
  Verify: `git grep` for each of the 26 moved names, outside `openspec/`, finds no `config` citation of it.
- [x] 2.2 Repoint the bare `(spec: config)` citations on code wholly about a moved part (`core/audition.py`,
  `core/config_paths.py`, the audition and path tests) and leave those about the core (design D4). Verify: each
  remaining `spec: config[;,)]` hit, from `git grep`, is on code about the stream, merge, change entry, kinds, types
  or validation.
- [x] 2.3 Run the full check through the slot. Verify: `uv run scripts/check.py` passes. Comments only change, so no
  test changes.

## 3. Archive

- [ ] 3.1 Archive the change on the branch (`/openspec-archive-change`), and edit config's Purpose in the same commit
  (design D5). Verify: the specs are the trial's, config's Purpose no longer names the actor,
  `openspec validate --specs --strict` passes, and config and the three new specs are each under 32,768 bytes.

## Workflow follow-up

- infrastructure pull request: add `actors`, `auditions` and `config-commands` to `oob/troupe-spec-purposes.json`,
  update `config`'s entry (design D6), and quote `uv run scripts/oob.py`. It merges after the troupe pull request.
- Tell the coordinator once this merges, so #687 rebases its config delta.
- The `cli` spec is at 49,150 bytes, 2 under the gate; #595 splits it, so nothing here.
