# Proposal: lineage names the person a human identity maps to

Issue: troupe-run/troupe#844, slice 3 of 0.7.0 ("Roles", under #61). It builds on slice 2, #843 (people in config,
pull request #857). The owner decided the rules on 2026-12-18:
[#61 questions 1 to 4](https://github.com/troupe-run/troupe/issues/61#issuecomment-7836014727) and
[#44](https://github.com/troupe-run/troupe/issues/44)'s closing decision ("what lineage records") and its amendment.

## Why

Config now says who works in a theatre and which emails are them (#843), but lineage still records only the raw
identity, such as `ada@personal.dev` from git. Nothing says that was Ada, so status and logs can't name her, and
#847 has nothing to check an answer's holder against. #44 decided that lineage records the person an identity mapped
to *when it was recorded*, so that a later edit to people can't quietly re-attribute past approvals.

## What Changes

- **When troupe resolves who is acting, a human identity is matched against people** with #843's `person_for`: the
  raw value the chain resolved (git's `user.email`, or `TROUPE_ACTOR=human:<email>`), compared case-insensitively. An
  OS login is a bare name, so it never matches.
- **A human actor's lineage records the result beside its id and source** (`ada@personal.dev (vcs) → person ada`):
  - `person: {kind: person, handle: ada}` when someone lists the identity;
  - `person: {kind: none}` when people are configured and nobody lists it. Such an actor can still run every command;
  - no `person` at all when no people are configured, as today.
  The approval in a gate's lineage carries the same actor, so it names the same person.
- **History isn't re-attributed.** The person is what config said when the event was recorded. A later config edit,
  such as a new email or a renamed or removed person, doesn't change what earlier events record or what status and
  logs show for them.
- **BREAKING (protocol):** the lineage schema's human actor gains `person`; an agent, system or unknown actor has none.
  Readers of lineage, and of the client protocol's actors that refer to it, must accept it. Pre-1.0, there is no
  other form kept: troupe writes `person` on every human actor whenever people are configured. Records written before
  this change predate people config, so they read correctly as "no people configured", and no store needs migrating.
- **Shown:** `troupe status <run>` and `troupe logs <run>` name the person beside the identity wherever they show a
  human actor (who started the run, who answered at its gate, who answered its question, who resumed it):
  `ada@personal.dev (person ada)`, or `bob@example.com (no person)`.
- **Kind-agnostic:** the person belongs to a human actor's identity. Nothing here says a role's holder must be a
  person, or checks whether the actor holds the role it acted in.
- **Docs:** the lineage, read-the-lineage and configure-roles pages say what lineage records and that history isn't
  re-attributed, and drop the "doesn't yet record the person" notes.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `lineage`: a human actor names the person its identity mapped to when recorded, `none`, or nothing when no people
  are configured; history isn't re-attributed.
- `status-and-logs`: status and logs name the person beside a human actor's identity.

## Impact

- `protocol/schemas/lineage.schema.json` (the human actor's `person`) and its packaged copy; the generated client
  models that embed the actor. A breaking protocol change, so the next protocol release is a minor bump pre-1.0.
- `packages/troupe`: `troupe.core.identity` (the identity carries its person), `troupe.core.events` (the store
  attaches it when it resolves who is acting, and the lineage check), `troupe.cli.render` (one way to show an actor),
  and docs.
- What #847 can use: every human actor in a command, and in its recorded lineage, already carries its person (or
  `none`), so a holder check is `person.handle in people.holders(config, role)` with no second lookup.
- Out of scope: whether the actor holds the role it acted in, recording the role and `holder`, and `--override`
  (#847); showing a role's holders (#848); verified identity (#12, #838); a projection that re-maps history from the raw
  identity, which may come later only when asked for explicitly.
