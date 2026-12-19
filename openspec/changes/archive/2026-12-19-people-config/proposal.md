# Proposal: people, each with a handle, the emails that are them, and the roles they hold

Issue: troupe-run/troupe#843, slice 2 of 0.7.0 ("Roles", under #61). It builds on slice 1, #842 (roles declared in
config, pull request #850). The owner decided the rules on 2026-12-18:
[#61 questions 1 to 4](https://github.com/troupe-run/troupe/issues/61#issuecomment-7836014727) (what a role is, where
people and roles live, roles are advisory), [#148 questions 5 to 9](https://github.com/troupe-run/troupe/issues/148#issuecomment-7836015263),
and [#44](https://github.com/troupe-run/troupe/issues/44)'s closing decision and its amendment (people by handle and
emails; only emails identify a person; roles are claims for routing and attribution, not access control).

## Why

Roles are declared (#842), but config can't yet say who holds one, so questions and gates can't be routed to a
person, and lineage can't say which person acted. This slice adds the people: who works in the theatre, the emails
that are them, and the roles each holds. Later slices map an identity to a person in lineage (#844), check holders when
someone answers (#847), and show holders in status (#848).

## What Changes

- **A `people` config kind**, one file per person at `.troupe/people/<handle>.yaml`, recorded, merged, swept,
  hand-edited and projected like every other kind, with its own schema, `protocol/schemas/config/person.schema.json`.
  Config's kinds grow from six to seven.

  ```yaml
  # .troupe/people/ada.yaml
  emails: [ada@example.com, ada@personal.dev]
  roles: [director, qa]
  ```

- **The handle is the person's name in config**, following the rule for every entity's name. It's what lineage and
  status will name; troupe never matches an identity against it. `troupe config mv people.ada people.ada-l` renames a
  person, and history follows.
- **Only emails identify a person** (#44):
  - A value in `emails` that isn't an email (a bare name, such as an OS login `ada` or a service username) is
    refused, naming the value and asking for an email.
  - Emails are compared case-insensitively, and an email may appear only once across all people. A duplicate is
    refused, naming both people (or the person, when one lists it twice).
  - A person with no emails is accepted, and a notice says they can't be matched to anyone acting.
- **A person's `roles` must name declared roles** (#842): `director` and every role config declares. An undeclared
  role (`troupe` among them) is refused, naming the roles there are. Unsetting a role a person holds is refused,
  naming the person's `roles`, as unsetting a runtime an actor uses is. Renaming a role carries people's lists with it.
- **Roles are advisory.** Nothing is refused because a role has no holder, or because nobody holds `director`.
  `director` stays today's default, with no new special case. Holding a role is the same whatever holds it: nothing in
  a role says its holder is a person, so agents holding roles later is a field on actors, not a change to people or
  roles (#839).
- **A small reading API for later slices** (design D1): the declared people, the person an identity maps to, and a
  role's holders, in one module, `troupe.core.people`. #844 uses the lookup to record the person in lineage.
- **Messages that said config can't yet say who holds a role** now say what still can't be done: troupe doesn't yet
  check who answers for a role, and only a person can answer for one for now (`gate.not-a-holder`,
  `question.not-a-holder`, the question and run schemas' role descriptions and their copies, and the docs that say
  the same).
- **Docs**, prominent rather than a footnote: every email listed is visible to anyone who can read the repository, and
  for a public repository the docs recommend a host's no-reply address (such as `123+sam@users.noreply.github.com`),
  set as git's `user.email` too. Local roles are claims for routing and attribution, not access control.

## Capabilities

### New Capabilities

- `people`: what a person is (a handle, emails, roles), the email rules, roles naming declared roles, advisory roles,
  and the lookup from an identity to a person.

### Modified Capabilities

- `config`: config's kinds are seven, adding `people`.
- `config-files`: each person in config is projected to its own file, and person files are a known kind.
- `config-renames`: a person is renamed like an actor, runtime, flow or role, and a role's rename carries the people
  who hold it.
- `gates`, `questions`: until troupe checks who answers for a role, any person may answer for `director`; the
  agent refusal says only a person can answer for a role for now.

## Impact

- `protocol/schemas/config/person.schema.json` (new); the descriptions of the question's `to` and the run schema's
  approver role change (protocol text only). A protocol change, so the next protocol release is a minor bump.
- `packages/troupe`: `troupe.core.people` (new), the kind's wiring (kinds, checks, projection, reading, write-back,
  moves, the role rename, `cli/values.py`, generated models), one new notice code, and the two refusals' text.
- Out of scope: mapping an identity to a person in lineage (#844); showing holders in status (#848); checking
  holders and `--override` when someone answers (#847); agents holding roles (#839, #465).
- A new spec, so troupe-run/infrastructure's `oob/troupe-spec-purposes.json` gains the `people` Purpose in a pull
  request merged after this one.
