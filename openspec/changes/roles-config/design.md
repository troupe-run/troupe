# Design: roles-config

## Context

Config has five kinds (`actors`, `runtimes`, `flows`, `sources`, and the `theatre` group). Each named kind is wired
through the same places: `troupe.core.config.kinds` (the kind's key, its schema's `$id`, the file-kind registry and
the rules dispatch), projection and its field order, reading's schema pattern, write-back, moves, merge's grouping of
problems, `cli/values.py`'s typing of a typed value, and the generated models. `sources` (#656) is the nearest
precedent: a kind with a built-in entity (`github`) that config only overrides, and whose file exists only when config
sets something.

The roles that exist today are hard-coded in `troupe.core.gates` (`TROUPE`, `DIRECTOR`) and in the question, actor,
flow and theatre schemas' enums. This slice doesn't change what `to` and `approvers` accept: slices 4 (#845) and 5
(#846) do, and build on this one at the same time.

`kinds.py` is 48,805 bytes, 347 below the size gate's 49,152 block, so it can't take the new kind's wiring without
something moving out.

## Goals / Non-Goals

**Goals:**

- `roles` as a sixth kind, wired everywhere the others are, with `director` built in and `troupe` reserved.
- One small, stable reading API that slices 4 and 5 can check names against while this one is in review.

**Non-Goals:**

- Holders (slice 2, #843), `to` and `approvers` naming declared roles (#845, #846), and `troupe status` showing roles.
- `troupe config get --resolved` listing roles. It shows runtimes only, as for sources (signal-sources design D7).
  `troupe config get roles` shows what config holds; the docs give director's built-in description.

## Decisions

### D1. `troupe.core.roles` is the reading API

A new module, `troupe.core.roles`, holds everything other code needs to know about roles, and nothing else:

```python
DIRECTOR = "director"   # the built-in role
TROUPE = "troupe"       # reserved: troupe's automatic approver, never declared
BUILT_IN: Mapping[str, str]  # {DIRECTOR: <built-in description>}

@dataclass(frozen=True)
class Role:
    name: str
    description: str
    built_in: bool       # True for director, whether or not config overrides its description

def declared(config: Mapping[str, Any]) -> dict[str, Role]   # director plus config's roles, in name order
def names(config: Mapping[str, Any]) -> tuple[str, ...]      # the same names, in order, for messages
```

`config` is a config tree, as `kinds.problems` receives it: a merged config, or the one a change would make. Both
functions are pure and never raise on a malformed tree: an entry that isn't a group with a text description is left
out, since `kinds.problems` reports it. So a rule in another kind (an approver, a question's `to`) can call
`names(config)` inside its own check and name the roles there are.

`gates.TROUPE` and `gates.DIRECTOR` stay, now taken from `troupe.core.roles`, so nothing that imports them changes.

Alternatives: putting the API in `troupe.core.config.kinds` (config's internals, and the file is at its size limit);
reading roles from files (config is worked out only from events, spec: config).

### D2. The role schema holds only a description

`protocol/schemas/config/role.schema.json`: `$schema` (written by troupe) and `description`, a string of at least one
character, required, with no other field (`additionalProperties: false`). Nothing says who may hold the role, which
keeps it kind-agnostic (#839): agents holding roles later is a field on actors, not a reshape of roles (#61 question
2). No upper limit on the description's length, as an output's description has none; slice 4, which passes
descriptions to agents, can bound it if prompts need that.

A blank description (only white space) passes `minLength` but isn't one, so the role's own check refuses it (D3).

### D3. The role's checks live in `role_checks.py`; `source_problems` moves out of `kinds.py`

`troupe.core.config.role_checks.role_problems(name, role, typed)` checks one role, in this order:

1. `troupe` is refused, naming `roles.troupe` (or `roles`, when the name came from inside a value, so a refused
   value is repeated nowhere: spec config-commands).
2. A name that isn't an entity name is refused, as `runtime_problems` does.
3. A role that isn't a group is refused.
4. A missing or blank `description` is refused at `roles.<name>.description`: "a role needs a description of what
   it's for in this theatre".
5. The schema's problems, for anything else (an unknown field, a non-text description).

`kinds.problems` calls it for each role, importing it lazily as it does `kind_checks`. To make room for the new
kind's wiring under the size gate, `source_problems` moves from `kinds.py` to `kind_checks.py`, unchanged.

### D4. `director`'s built-in description

`BUILT_IN[DIRECTOR]` is "Answers the questions and approves the work that no other role is asked about." It says what
director does today without naming who holds it, so it stays true when people (slice 2) and agents (#839) hold roles.
`roles.director.description` in config overrides it; unsetting it removes `roles.director` (an empty group holds no
value), and the built-in comes back.

### D5. Projection and files

`.troupe/roles/<name>.yaml`, field order `("$schema", "description")`, rendered by the same `_render_fields` as
runtimes and sources: only what config sets, so `director` has a file only when config overrides it. `roles` joins
`CONFIG_DIRECTORIES`, the file-kind registry, reading's schema pattern and write-back's field orders.

### D6. Renames

`roles` joins `moves.MOVABLE`, so `config mv` and hand moves work as for actors, runtimes and flows. `director` is
refused as a built-in runtime is, with `config.move-built-in`; the error's details name the `role` instead of the
`runtime` (the error schema allows exactly one of the two). A hand move to or from `director`'s file gets the
built-in `config.move-not-detected` notice. Renaming to `troupe` needs no rule of its own: the config the rename makes
fails D3, so it's refused with the reserved-name problem.

No kind refers to a role in config yet (`to` and `approvers` take only `director`, which is never renamed), so
`changes.rename` carries no references for a role. Slices 2, 4 and 5 add theirs there, as the actor's rename carries
flows.

### D7. Merges

Merge groups each entity's problems by its kind and name; the list of kinds it groups becomes `KINDS` itself rather
than a hand-kept tuple, so a kind added later can't be missed. Two branches declaring the same role with different
descriptions conflict as any value does.

## Risks / Trade-offs

- [Slices 4 and 5 are built at the same time against an API still in review] → D1 is the whole API, and the pull
  request names it. Any change to it in review is told to the orchestrator for those slices.
- [`director` has a file only when overridden, so `.troupe/roles/` doesn't list every role] → as runtimes and sources
  do for their built-ins; the docs say so, and later slices show declared roles in status.
- [A protocol change to `config.move-built-in`'s details] → additive (`role` beside `runtime`), a minor bump.

## Migration Plan

None: no theatre declares roles yet, and nothing that's accepted today is refused.
