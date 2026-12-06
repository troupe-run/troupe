# Proposal

## Why

`openspec/specs/config/spec.md` is 49,142 bytes, 10 under the size gate's `block_above` of 49,152 (#678). Any change
that adds to it fails the gate, and the failure comes late: an archive commit touches only `openspec/**`, so the guard
skips `check.py`, and the gate fails at the next code commit or in CI. The questions change (#651, PR #687) already
adds about 2.4 KB to it, so the spec has to be split before that change archives.

## What Changes

- Move 26 of the config spec's 43 requirements, word for word with every scenario, into three new specs. Each one
  owns a part of config that changes on its own:
  - **actors**: what an actor holds, how a change to one is checked when its runner isn't installed, what its runs do
    when their context fills, and its approvers (7 requirements, about 9 KB).
  - **auditions**: what `troupe init --audition` defines for each runner (12 requirements, about 11.5 KB).
  - **config-commands**: how `troupe config set`, `unset`, `mv` and `get` read what a person types: values typed by
    the schema, bracketed paths, and a refused value repeated nowhere (7 requirements, about 14 KB).
- The config spec keeps the event-sourced core (one stream, the change entry, groups, validation, the merge, its
  conflicts and settling a fork), the generated types, the kinds, and working config out only from its events. That's
  17 requirements, about 15 KB. Its Purpose no longer says it defines the actor.
- No behaviour changes. No requirement's text changes, apart from the tools spec's one cross-reference, which now names
  the spec its requirement moved to.
- Citations in code, tests and other specs (`spec: config, "<requirement>"`) are pointed at the spec each requirement
  now lives in.

## Capabilities

### New Capabilities
- `actors`: the actor, config's first kind: its fields, uninstalled runners, context-full behaviour and approvers.
- `auditions`: the example actors and flow that `troupe init --audition` defines for each runner.
- `config-commands`: how the config commands read paths and values typed on the command line, and refuse them.

### Modified Capabilities
- `config`: the 26 moved requirements are removed (each moved word for word into one of the new specs), and its
  Purpose stops claiming the actor.
- `tools`: "A tool step's inputs are checked when the flow is set or swept" cites `config-commands` for "A refused
  config value is repeated nowhere", in place of `config`. Its behaviour is unchanged.

## Impact

- Specs: `openspec/specs/config` shrinks from 49,142 to about 15,250 bytes, and its share of #687's delta stays in
  it. The new specs are each well under `warn_above` (32,768).
- Code and tests: docstrings and comments that cite a moved requirement name the new spec. No code behaviour changes.
- troupe-run/infrastructure: `oob/troupe-spec-purposes.json` gets the three new Purposes and config's new one, in a
  pull request that merges after this one (the drift job is red in between, which is accepted).
- #687 (questions) rebases its config delta onto this change. Its delta modifies only "Config's kinds are actors and
  runtimes" and adds theatre requirements, all of which stay in config, so nothing it touches moves.
