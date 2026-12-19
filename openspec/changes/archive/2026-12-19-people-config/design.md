# Design: people-config

## Context

#842 made roles a config kind (`roles`, six kinds in all) and added `troupe.core.roles`, the one place other code
reads the declared roles from (`declared`, `names`, `DIRECTOR`, `TROUPE`, `BUILT_IN`). Every named kind is wired
through the same places: `troupe.core.config.kinds` (key, schema `$id` and URL, `CONFIG_DIRECTORIES`, the file-kind
registry, the rules dispatch), projection and its field order, reading's schema pattern, write-back, moves, the rename
in `changes.rename`, `cli/values.py`'s typing of a value, and the generated models. Roles are the nearest precedent,
and this slice follows them.

Nothing yet says who holds a role. Answers and approvals are refused only for an agent identity, with messages saying
config can't yet say who holds a role. Matching an identity to a person in lineage is #844, checking holders when
someone answers is #847, and status showing holders is #848: each builds on this slice's lookup.

`kinds.py` is 48,147 bytes, 1,005 below the size gate's 49,152 block, so the new kind's wiring may not fit without
something moving out.

## Goals / Non-Goals

**Goals:**

- `people` as a seventh kind, wired everywhere the others are, with #44's email rules and a person's roles checked
  against the declared roles.
- One small, stable API for #844, #847 and #848: the declared people, the person an identity maps to, and a role's
  holders.
- The messages and docs that said config can't yet say who holds a role say what's still to come instead, without
  naming issues.

**Non-Goals:**

- Recording the person in lineage (#844), refusing or marking an answer by someone who doesn't hold the role, and
  `--override` (#847), showing holders in status (#848), agents holding roles (#839).
- Warnings about a role nobody holds. The owner's amendment to #44 says troupe warns, not refuses, when a role named in
  `approvers` or `to` has no holder. Nothing names a role other than `director` there until #845 and #846, and they
  warn when they let roles be named. This slice refuses nothing for want of a holder.

## Decisions

### D1. `troupe.core.people` is the reading API

A new module beside `troupe.core.roles`, holding everything other code needs to know about people:

```python
PEOPLE = "people"   # the kind's key
EMAILS = "emails"
ROLES = "roles"     # a person's field, the roles they hold

@dataclass(frozen=True)
class Person:
    handle: str
    emails: tuple[str, ...]   # as config holds them
    roles: tuple[str, ...]    # as config holds them

def declared(config: Mapping[str, Any]) -> dict[str, Person]   # in handle order
def person_for(config: Mapping[str, Any], identity: str) -> str | None
def holders(config: Mapping[str, Any], role: str) -> tuple[str, ...]   # handles, in order
def is_email(value: str) -> bool
```

- `config` is a config tree, as `kinds.problems` receives it. Every function is pure and never raises on a malformed
  tree: an entry that isn't a group, or a field that isn't a list of text, is left out, since `kinds.problems` reports
  it.
- `person_for` takes the raw identity the chain resolved (`Identity.id`, an email from git's `user.email` or from
  `TROUPE_ACTOR`, or an OS login), and returns the handle of the person whose `emails` hold it, compared
  case-insensitively (`str.casefold`), or `None`. A value that isn't an email never matches, so an OS login never
  maps to a person. It takes the id, not the `Identity`, so the lookup is the same whatever kind of actor the identity
  is: whether an agent identity may be recorded as a person is #844's to decide, and nothing here assumes a holder is
  a person.
- `holders(config, "director")` with no people configured is empty. "With no people configured, whoever runs troupe
  holds director" (#61 question 4) is a rule about answering, so it's #847's, in its own words; the lookup stays a
  plain read of config.

#844 needs exactly `person_for`; #847 and #848 need `holders` and `declared`. The pull request names them.

Alternatives: putting the lookup in `troupe.core.identity` (identity resolves who is acting and knows nothing of
config, and #844 records both); in `troupe.core.roles` (roles are kind-agnostic, and a role says nothing about who
holds it); a reverse index built once per config (premature: a theatre has a handful of people).

### D2. The person schema

`protocol/schemas/config/person.schema.json`: `$schema` (written by troupe), `emails`, a list of text items of at
least one character, and `roles`, a list of text items of at least one character with no repeats
(`uniqueItems`), each optional, with no other field (`additionalProperties: false`). Nothing in it says the holder is
a person rather than an agent beyond its kind's name; an agent holding roles later is a `roles` field on actors
(#61 question 2).

The schema doesn't hold an email pattern: a schema problem doesn't name the value (spec: config-commands, "A refused
config value is repeated nowhere"), and #44 asks for the value to be named. The value has passed its shape check (it's
text), and the rule is about that value, so the person's own check (D3) names it.

### D3. What an email is, and the person's checks in `person_checks.py`

An email is text with exactly one `@`, at least one character on each side, and no white space. That's deliberately
loose: it tells a bare name (`ada`, `bob`) from an email, which is #44's rule, and doesn't try to validate addresses
(git accepts any `user.email`, and a stricter rule would refuse a real identity). `ada@localhost` is accepted.

`troupe.core.config.person_checks.person_problems(name, person, typed, config)` checks one person, in this order:

1. A handle that isn't an entity name is refused, as a role's is (naming the group when it came from inside a value).
2. A person that isn't a group is refused.
3. The schema's problems (an unknown field, a value that isn't a list of text).
4. Each value in `emails` that isn't an email is refused at `people.<handle>.emails`, naming the value and asking for
   an email: "ada isn't an email: only an email identifies a person, so list the email ada commits or answers as".
5. An email listed twice in one person, compared case-insensitively, is refused, naming it.
6. Each role in `roles` that isn't declared (`troupe.core.roles.names(config)`) is refused at
   `people.<handle>.roles`, naming it and the declared roles. `troupe` is never declared, so it's refused here too.

`people_problems(config)` then checks across people: an email in two people's lists, compared case-insensitively, is
refused at the later handle's `emails`, naming the email and both handles. Both run from `kinds.problems`, imported
lazily as `role_checks` is.

Because the roles check runs on the config a change would make, unsetting `roles.qa` while sam holds it is refused at
`people.sam.roles`, and a merge that removes a role on one line while another gives it to someone is a conflict,
exactly as for a runtime an actor names.

### D4. A person with no emails gets a notice

A person may have no emails (an `emails: []`, or only `roles`). They can't be matched to anyone acting, so config
says so: a new notice, `config.person-unmatched`, naming `people.<handle>` and saying they can't be matched until they
have an email. It's raised by `config set` (rehearsed or not) and `troupe sync` for each person the recorded entries
touch who has no emails afterwards, so a person is told once when they're made or edited, not on every command.

### D5. Projection and files

`.troupe/people/<handle>.yaml`, field order `("$schema", "emails", "roles")`, rendered by the same `_render_fields`
as roles: only what config sets. `people` joins `CONFIG_DIRECTORIES`, the file-kind registry, reading's schema
pattern, write-back's field orders and `cli/values.py`'s kinds, so `troupe config set
'people.sam.emails=["sam@example.com"]'` reads the value as a list without `--json`.

### D6. Renames

`people` joins `moves.MOVABLE`, so `troupe config mv people.ada people.ada-l` and hand moves work as for the other
kinds. No person is built in, so none is refused as `director` is.

A role's rename carries the people who hold it: `changes.rename` adds, for a role, an entry setting `roles` on each
person whose list names the old role, in handle order, as a runtime's rename carries actors. A person's rename
carries nothing, since nothing in config names a person.

Across lines, a rename on one line and a person given the old role on another make a merged config whose person names
an undeclared role. Merge used to leave rename entries out of the changes it counts as touching what broke, so this
merged with no conflict. That's troupe#855, fixed in its own pull request (#859), which merged first: this change's
integration test for the case is a plain test, and the two changes are in conflict, naming the person.

### D7. Making room in `kinds.py`

`PEOPLE` is defined in `troupe.core.people` and imported into `kinds` (as `ROLES` is), and `person_file` and
`person_schema_url` follow the roles' pattern. If the file would pass the size gate's block, a self-contained part
moves out unchanged, as #842 moved `source_problems`: the per-kind `*_file` path helpers to a new
`troupe.core.config.files_of_kinds` module, re-exported from `kinds` so no import changes. The pull request says
which moved. The ceiling isn't raised.

### D8. What the messages say now

Config can now say who holds a role, but troupe doesn't yet check who answers for one, and only a person can answer:

- `gate.not-a-holder` and `question.not-a-holder`: "An agent can't answer for director: for now, only a person can
  answer for a role." The fix is unchanged.
- The question's `to` (`question.schema.json`): "The role a question is for. In this troupe only director can be
  asked, and any person can answer for it: config can say who holds a role, but troupe doesn't yet check who
  answers." The run schema's approver role says the same of director. The copies in
  `packages/troupe/src/troupe/protocol/`, `packages/troupe-plugin-sdk/tests/ask_pausing.json` and
  `packages/troupe/tests/fixtures/mid-step-unchanged.json` follow.
- The gates and questions specs' requirements of who answers for director say the same, and are renamed for it.
- Docs: `docs/the-company/escalation.md`, `contributing/runs.md`'s two rows, and every page that said config can't
  yet say who holds a role.

None names an issue number or a later slice.

### D9. Docs

`docs/stagecraft/configure-roles.md` gains "Say who holds each role": a person's file, the handle, the emails rule,
renaming a person, and, before any example, a warning box: every email listed is visible to anyone who can read the
repository; for a public repository use your host's no-reply address (such as `123+sam@users.noreply.github.com`),
and set it as git's `user.email` too, so it's the identity troupe sees. It also says local roles are claims for
routing and attribution, not access control, and that nothing yet checks who answers. The config reference (generated
schema page, `contributing/config.md`), the theatre's layout (`docs/the-company/theatres.md`), the first theatre's
files, `docs/the-company/roles-and-actors.md` and every other page listing config kinds or files are swept in one go.

## Risks / Trade-offs

- [#844 builds on `person_for` while this is in review] → D1 is the whole API, and the pull request names it. Any
  change to it in review is told to the orchestrator for #844.
- [A loose email rule accepts addresses no mail server would] → identities are claims (#44's trust model); the rule
  exists to keep bare names out, and a stricter one would refuse real `user.email` values.
- [Emails in a public repository] → the docs say so prominently and recommend no-reply addresses (D9).
- [A role rename on one line and a holder added on another conflict] → the same as every reference across kinds;
  resolved like any conflict.

## Migration Plan

None: no theatre lists people yet, and nothing accepted today is refused.
