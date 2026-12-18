# Proposal: roles declared in config, each with a description

Issue: troupe-run/troupe#842, slice 1 of 0.7.0 ("Roles", under #61). The owner decided the rules on 2026-12-18:
[#61 questions 1 to 4](https://github.com/troupe-run/troupe/issues/61#issuecomment-7836014727) (what a role is,
where roles live, roles are advisory, `--override`),
[#148 questions 5 to 9](https://github.com/troupe-run/troupe/issues/148#issuecomment-7836015263) (asking any declared
role, gates addressing roles), and [#44](https://github.com/troupe-run/troupe/issues/44)'s closing decision and its
amendment (people by handle and emails; roles are claims, not access control).

## Why

0.7.0 routes questions and gates to roles, and records who answered in which role. Before anything can name a role,
a theatre needs a place to say which roles it has and what each is for: "engineering" means one thing in a software
lifecycle and another in a metalworking design, and the description is what people and agents read to know whom to
ask. Today the only roles are `director` and `troupe`, hard-coded. This slice makes roles a config kind, so later
slices (people, questions, approvers) have one declared set of roles to check names against.

## What Changes

- **A `roles` config kind**, one file per role at `.troupe/roles/<name>.yaml`, recorded, merged, swept, hand-edited
  and projected like every other kind, with its own schema, `protocol/schemas/config/role.schema.json`. Config's
  kinds grow from five to six.

  ```yaml
  # .troupe/roles/qa.yaml
  description: Checks behaviour before release
  ```

- **A description is required.** `troupe config set roles.qa.description="Checks behaviour before release"`
  declares `qa`. A role without a description, or with a blank one, is refused, naming the path. A role's name
  follows the rule for every entity's name (lowercase letters, digits and `-`, starting with a letter, at most 64).
- **Kind-agnostic.** A role's shape is its description and nothing else: nothing in it says whether a person or an
  agent may hold it (#839 may let agents hold roles).
- **`director` is built in** and always declared, with a built-in description. A theatre can override the
  description (`roles.director.description`), and unsetting it brings the built-in back. `director` stays the
  default for questions and approvers, as today, with no other new special case (#841 may drop it as a built-in).
- **`troupe` is reserved.** Declaring `roles.troupe` is refused, naming it as troupe's automatic approver.
- **Renames.** `troupe config mv roles.qa roles.quality` renames a role, and its history follows (spec:
  config-renames). A hand move of a role's file is detected as a rename like any other kind's. `director`'s name is
  never renamed to or from, as a built-in runtime's isn't. Nothing refers to a role yet, so a rename carries no
  references; later slices add theirs (people, `to`, `approvers`).
- **A small reading API for later slices**: the declared roles of a config, `director` included, each with its name,
  description and whether it's the built-in's, in one module (design D1). Slices 4 (#845) and 5 (#846) check `to`
  and `approvers` against it.
- **Docs**: the config reference (generated schema page, `contributing/config.md`), the theatre's layout, and the
  roles pages (`docs/stagecraft/configure-roles.md`, `docs/the-company/roles-and-actors.md`).

## Capabilities

### New Capabilities

- `roles`: what a role is, declaring one with its required description, the built-in `director`, the reserved
  `troupe`, and the set of declared roles other kinds check names against.

### Modified Capabilities

- `config`: config's kinds are six, adding `roles`.
- `config-files`: each role in config is projected to its own file, and role files are a known kind.
- `config-renames`: a role is renamed like an actor, runtime or flow; the built-in `director`'s name is never renamed
  to or from.
- `config-hand-edits`: a hand move of `director`'s file is a removal and an addition, with a notice, as a built-in
  runtime's is.

## Impact

- `protocol/schemas/config/role.schema.json` (new); `protocol/schemas/error/config.schema.json`'s
  `config.move-built-in` details name a role or a runtime. A protocol change, so the next protocol release is a minor
  bump.
- `packages/troupe`: `troupe.core.roles` (new), the kind's wiring (kinds, checks, projection, reading, write-back,
  moves, merge, `cli/values.py`, generated models).
- Out of scope: who holds a role (slice 2, people, #843); naming roles in questions (slice 4, #845) and approvers
  (slice 5, #846). Until they land, `to` and `approvers` still take only `director` (and `troupe` for approvers).
- A new spec, so troupe-run/infrastructure's `oob/troupe-spec-purposes.json` gains the `roles` Purpose in a pull
  request merged after this one.
