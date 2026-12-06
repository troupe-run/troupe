# Design

## Context

The config spec holds 43 requirements in 49,142 bytes. The size gate (`quality-gates.toml`, `[size]`) refuses a file
over 49,152 bytes that is new or has grown, and the spec has no `[size.allow]` ceiling. The questions change (#687)
adds about 2.4 KB to it. Its delta modifies "Config's kinds are actors and runtimes" and adds two theatre
requirements. The coordinator set the order: this change merges first, and #687 rebases its config delta onto it.

## Goals / Non-Goals

**Goals:**
- Leave the config spec well under `warn_above` (32,768), with room for #687 and later kinds.
- Give each moved requirement a home that owns that part of config as it grows.
- Leave every requirement's text unchanged, so the move can be checked mechanically.

**Non-Goals:**
- No behaviour change, and no rewording, tightening or splitting of a requirement.
- No change to #687's delta. Nothing it touches moves.
- No new capability label. `cap:actors`, `cap:config` and `cap:cli` already exist.

## Decisions

### D1. Three new specs, cut along what changes together

| Spec | Requirements | Bytes (approx.) | Labels |
|---|---|---|---|
| `config` (stays) | 17: one stream, a command's one change, the change entry, groups, validation, the merge and its conflicts, settling a fork, generated types, kinds, worked out only from events | 15,250 | `cap:config` |
| `actors` | 7: an actor's fields, uninstalled runners (two), context-full, approvers (three) | 9,100 | `cap:actors`, `cap:config` |
| `auditions` | 12: one change, identity, each runner's lead (six), approvers, the review flow, reviewers (two) | 11,650 | `cap:actors`, `cap:config` |
| `config-commands` | 7: the commands, typed values, bracketed paths (four), a refused value repeated nowhere | 14,150 | `cap:config`, `cap:cli` |

The issue's suggested seam was per-kind requirements against the event-sourced core. Moving only the actor's
requirements would leave config at about 40 KB, and about 42.5 KB with #687: under the gate, but over `warn_above`,
with little room for later kinds. Auditions change with each new runner (each runner adds a lead requirement), not
with config, and the command-line reading of paths and values changes with the CLI, not with the event model. So each
gets its own spec, and config keeps the core every kind shares.

The alternatives, which were rejected:
- **One `config-actors` spec holding actors and auditions.** It would be 20.7 KB and grow with every runner, and an
  audition describes what `init` writes, not what an actor is.
- **Moving "Config's types are generated from its schemas" or "Values are checked before a change is recorded".**
  Both are part of the core every kind uses.
- **Putting auditions in the `cli` spec.** It's 49,150 bytes already, 2 under the gate, and the audition
  requirements are about the config change init records, not about the command line.

"Config's kinds are actors and runtimes" stays in config: it's the rule across the kinds, and it's the requirement
#687 modifies.

### D2. A move is REMOVED in config and ADDED in the new spec, with the same name

The requirement names don't change, so citations stay greppable and the history of each requirement can be followed
by name. The issue was concerned that a name can't be both REMOVED and ADDED in one change. OpenSpec checks that only
within one spec's delta, not across specs: `openspec validate split-config-spec --strict` passes, and a trial archive
on a copy of `openspec/` created the three specs and removed the 26 requirements from config (`+ 26, - 26`). After
that trial, every one of the 43 requirement blocks appeared exactly once across the four specs, byte for byte.

Each REMOVED entry gives as its Reason the move and #678, and as its Migration the new spec's path.

### D3. The deltas are generated from the spec, not typed

A script cuts each requirement block, from its `### Requirement:` line to the next one, out of
`openspec/specs/config/spec.md` and writes the deltas. It isn't committed, because the change runs once. The check
that the move lost nothing is part of the tasks: after the archive, the sorted requirement blocks of the four specs
equal the sorted blocks of the config spec before it.

### D4. Citations follow the requirement

Code, tests and specs cite requirements as `(spec: config, "<name>")`. Each citation of a moved requirement names
its new spec. A citation of config that names no requirement stays as it is when the code it's on is about the core
(the stream, the merge, the change entry or kinds). It's repointed when the code is wholly about a moved part, such
as `core/audition.py` and `core/config_paths.py`. The tools spec cites "A refused config value is repeated nowhere"
in a requirement's text, so it gets a MODIFIED delta that changes only that citation.

### D5. Config's Purpose

The config spec's Purpose drops "and defines the actor, the first kind of config", since the actor now has its own
spec. It becomes: "Holds a theatre's config as events with lineage, works out the config every command uses from
them, including across merged branches, and checks each change against config's kinds." The archive doesn't change a
Purpose, so this is edited in the main spec directly, in the archive commit.

### D6. infrastructure's Purpose record

`oob/troupe-spec-purposes.json` gets `actors`, `auditions` and `config-commands`, and config's new Purpose, in an
infrastructure pull request that merges after this one. `cap:config`'s description already covers "every kind", and
`cap:actors` says "how each is defined in config", which the actors and auditions Purposes fit, so no label
description changes.

## Risks / Trade-offs

- **#687 must rebase its config delta.** Its delta names only requirements that stay in config, so the rebase moves no
  text. Its tools delta modifies other requirements than the one this change modifies.
- **A citation could be missed.** A requirement name is long and distinctive, so the task greps for every moved
  name, and for `spec: config` in general, and checks each hit.
- **The drift job in infrastructure is red** between this merge and the infrastructure pull request's. That's
  accepted by the project's rules.
