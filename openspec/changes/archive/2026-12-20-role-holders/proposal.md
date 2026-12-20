# Proposal: answering for a role: holders, --override, and the override record

Issue: troupe-run/troupe#847, slice 6 of 0.7.0 ("Roles", under #148). The owner decided the rules on 2026-12-18:
[#61 questions 3 and 4](https://github.com/troupe-run/troupe/issues/61#issuecomment-7836014727) (roles are advisory;
answering for a role you don't hold needs `--override`, and is recorded as one) and
[#148 question 8](https://github.com/troupe-run/troupe/issues/148#issuecomment-7836015263) (a gate's `approve` and
`reject` follow question 4's rule). It builds on #843 (people-config: `person_for`, `holders`), #844 (lineage-person),
#845 (questions to roles) and #846 (gates to roles).

## Why

A theatre can say that `sam` holds `qa`, and route questions and gates to `qa`, but troupe still lets anyone answer
for any role without a word: ada can answer sam's question by mistake, and nothing records that they weren't the one
asked. Roles stay advisory, so anyone may still answer, but they now have to say they mean to, and the record says
whether the actor held the role.

## What Changes

- **Holding a role:** an identity holds a role when it maps to a person (spec: people) who lists that role. With no
  people configured, whoever runs troupe holds `director`, as today, and nothing else. One lookup answers it for every
  command, shared with #848 (holders in status).
- **`troupe answer`, `troupe approve` and `troupe reject` take `--override`.** For a role the identity doesn't hold,
  an unmatched identity included, the command without it is refused, naming the role, its holders and the flag:
  `01JD6 is for qa (held by sam); you don't hold qa: add --override to answer anyway` (or `nobody holds qa`), and
  nothing is recorded. `--rehearse` makes the same check. With `--override` the answer is recorded.
- **Agent identities stay refused,** with or without `--override`, as today.
- **The record:** an answer (`Run.Answered`), an approval (lineage's `approvals`) and a rejection
  (`Run.ChangesRejected`) record the role and `holder: true|false` beside the actor's identity, source and person
  from #844. It says whether the actor held the role, never whether the actor is a person. troupe's own approvals
  record `holder: true`.
- **Shown:** logs and a run's summary say an override plainly: `answered yes by ada@example.com (person ada), for qa,
  as an override`, and `approved by ... for qa, as an override`. An answer by a holder reads as today (`as qa`).
- **Docs:** roles are advisory claims for routing and attribution, not access control; anyone who can edit the repo
  can edit the people list; `--override` in the answer, approve and reject references and in configure roles. The
  "not built yet" note about who answers for a role goes.
- **BREAKING (protocol):** `Run.Answered`, `Run.ChangesRejected` and lineage's approval gain a required `holder`;
  the answer, approve and reject requests gain an optional `override`; two new error codes, `question.not-held` and
  `gate.not-held`. Pre-1.0 there are no old records, so the field is required everywhere; the next protocol release
  is a minor bump.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `people`: none here. A role's holding ("An identity holds a role when it maps to a person who lists the role")
  came with #848 (status-holders), which merged first, and this change uses it.
- `questions`: answering for a role you don't hold needs `--override`; the answer records `holder`; logs show an
  override.
- `gates`: approving or rejecting for a role you don't hold needs `--override`; the approval or rejection records
  `holder`; a run's summary and logs show an override.
- `lineage`: an approval names whether its actor held the role.

## Impact

- `packages/troupe`: `troupe.core.people` (`holds`), the answer decider (`troupe.core.runs.flow_asking`) and the
  gate's answer check (`troupe.core.runs.gate`, used by `carry_on` too), the run aggregate's `Answered` and
  `ChangesRejected`, `troupe.core.events.lineage`'s `Approval`, the run projections and their client data, the CLI's
  answer, approve and reject flags and the log and summary lines (`troupe.cli.render`).
- `protocol/schemas`: `events/run-answered`, `events/run-changes-rejected`, `lineage`, `client/answer-request`,
  `client/approve-request`, `client/reject-request`, `client/run` (the logged answer and gate steps),
  `error/question`, `error/gate`, and their packaged copies; generated models.
- Docs: `docs/stagecraft/configure-roles.md`, `docs/the-company/roles-and-actors.md`,
  `docs/the-company/gates-and-decisions.md`, `docs/the-company/lineage.md`, `docs/prompt-book/cli.md` and
  `docs/prompt-book/events.md`.
- Shares `troupe.core.people.holds` with #848 (status-holders), built at the same time: whichever merges second
  rebases onto the other's and keeps one lookup.
- Out of scope: holders in `troupe status`, `troupe question` and `perform`'s stop message (#848); policies that
  forbid `--override`; agents holding roles (#839, #465).
