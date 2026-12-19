# Design: lineage-person

## Context

Every event's lineage names its actor. A human or agent actor is `{kind, id, source}`, the `Identity` the identity
chain resolved (`troupe.core.identity`), and `EventStore.identify()` is the one place a command resolves it: every
`store.command(...)` and `record_reaction(...)` either calls it or is handed an actor that came from it earlier in the
same command (`prepared.person`, `answering["identity"]`). Agents troupe runs are built directly as
`Identity(kind="agent", source="troupe")`, and hand edits and troupe itself as `Unknown()` and `System(...)`.

#843 added `troupe.core.people`: `declared(config)`, `person_for(config, identity)` (case-insensitive, and `None` for
anything that isn't an email), `holders(config, role)` and `is_email`. Config is read with
`troupe.core.config.stream.read(store)`, which merges the config stream's history and records nothing.

The client protocol refers to `lineage.schema.json#/$defs/actor` for every actor it shows (a run's `startedBy`, a gate
step's `actor`, a pause's `resumed.by` and `answered.by`, the logged resume and answer), so the field reaches status
and logs `--json` with no schema change there. The CLI shows those actors in five places in `cli/render.py`, each as
`actor.get("id", actor["kind"])`.

People config is unreleased: it landed on main with #843, after protocol 0.6.0. So no store written by a released
troupe has people configured.

## Goals / Non-Goals

**Goals:**

- Every human actor troupe records names the person its identity mapped to at the time, `none`, or nothing when no
  people are configured, with one lookup (#843's `person_for`).
- One schema shape, checked by the schema and by the hand-written lineage check alike.
- Status and logs show it, in one helper.
- A shape #847 can build on without a second lookup.

**Non-Goals:**

- Whether the actor holds the role it acted in, recording the role and `holder`, and `--override` (#847).
- Showing a person's name now after `troupe config mv people.ada people.ada-l` (`ada (now ada-l)`, as actors do):
  #862. See Risks.
- A projection that re-maps history from the raw identity.
- Verified identity (#12, #838).

## Decisions

### D1. `person` is an object on the human actor, `{kind: person, handle}` or `{kind: none}`

```json
{"kind": "human", "id": "ada@personal.dev", "source": "vcs", "person": {"kind": "person", "handle": "ada"}}
{"kind": "human", "id": "bob@example.com", "source": "vcs", "person": {"kind": "none"}}
{"kind": "human", "id": "ada@example.com", "source": "vcs"}
```

The last is "no people were configured when this was recorded", which is what an absent `person`'s description says.
The schema splits today's human-or-agent branch of `actor` in two: the human branch allows `person`, the agent
branch doesn't. The handle has the entity-name pattern (`^[a-z][a-z0-9-]*$`, at most 64).

Why an object with `kind`: `none` can't be a string, because `none` is a valid handle; `false` or `null` would be a
sentinel (and null needs a marker the protocol reserves for `clear` and `external`). A `kind` discriminator is how
`actor`, `cause` and `stage` already tell their forms apart, and it leaves room for a later form, such as a verified
person (#12), without reshaping.

Alternatives rejected: a string handle with `none` reserved as a handle (one more reserved name, and a value that
collides with a namespace); `person` and `matched: false` as two fields (two fields that must agree); recording the
person beside the actor in lineage rather than in it (approvals carry an actor too, and would need the same field
again).

### D2. Only a human actor has a person

The issue says the person belongs to a human actor's identity. An agent identity, even `TROUPE_ACTOR=agent:<email>`,
gets no `person`: agents don't answer for roles (still refused), and agents holding roles later is a `roles` field on
actors (#61 question 1), not a person. `person_for` itself stays kind-agnostic, as the people spec says; lineage
decides which actors it's asked about.

### D3. `EventStore.identify()` attaches the person

`Identity` gains `person: PersonMatch | None = None`, where `PersonMatch` holds `handle: str | None` (`None` is
`none`). `identify()` resolves the chain as now, and for a human identity reads config (`stream.read(self)`) and
replaces the identity with one carrying:

- `None` when `people.declared(config)` is empty;
- `PersonMatch(person_for(config, identity.id))` otherwise.

`actor_data` writes `person` from it. Because every human actor in a command comes from `identify()`, every event and
approval that command records names the same person, and #847 reads `actor.person` from the command it's already
handling. `troupe.core.events` imports `troupe.core.config.stream` inside `identify()`, since config imports events;
`troupe.core.people` already does the same with `kinds`. `Identity.__post_init__` refuses a person on an agent, so
the rule in D2 holds in code as well as in the schema.

Alternatives rejected: a second lookup at render time (re-attributes history, which #44 rejected); passing config
into every `store.command(...)` call (thirteen call sites, each a chance to forget); a person resolved by the
identity sources (they'd each need config, and the sources are plugins).

### D4. Config as it stood when the command resolved who is acting

`identify()` reads config when it's called, which is before the command's own change is recorded. So a
`troupe config set` that adds you as a person records no person (or `none`) on that change, and your next command
names you. Every later read shows what was recorded: no projection maps the identity again, so a later edit to
people never changes an earlier event or its display.

### D5. One way to show an actor

`cli/render.py` gets `actor_shown_by(actor)`, used by all five places that show a human actor today: the ID, then
` (person ada)` or ` (no person)` when lineage recorded one; a system actor's ID; `unknown` for an unknown actor.

### D6. Older stores need no error

Absence already means "no people configured", and nothing written before this change could have had people (people
config is unreleased). So older records read as they always did, and nothing refuses them. The schema change is
still breaking for a reader of lineage (a closed object gains a field), so the commit carries a `BREAKING CHANGE`
footer and the protocol's next release is a minor bump.

## Risks / Trade-offs

- **A config read per resolved identity.** `identify()` now merges the config stream's history. Commands that record
  already read config, and the merge is the same one they run; `identify()` is called once or twice per command.
  Measured (task 1.3) on a theatre with 40 config changes: 4.7 ms per `identify()`, against 159 ms for one
  `troupe config set`, so the store doesn't cache it.
- **A renamed person shows the old handle.** `troupe config mv people.ada people.ada-l` leaves history naming `ada`,
  and status shows `ada`, not `ada (now ada-l)` as it does for actors. Showing the current name means a `now` beside
  every shown actor in the client protocol. That's #862, not this slice.
- **An identity resolved before people existed, used after.** A long-running command (a perform that waits) records
  later events with the actor it resolved at the start, so their person is the one config named at the start. That
  is D4's rule, and it keeps one command's events consistent.
