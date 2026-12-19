# Proposal: status shows each role's holders, and what's yours first

Issue: troupe-run/troupe#848, slice 7 of 0.7.0 ("Roles", under #148). The owner decided the rules on 2026-12-18:
[#148 question 9](https://github.com/troupe-run/troupe/issues/148#issuecomment-7836015263) and
[#61 question 4](https://github.com/troupe-run/troupe/issues/61#issuecomment-7836014727). It builds on #844 (lineage's
person), #845 (questions to roles) and #846 (gates to roles).

## Why

Questions and gates now go to declared roles, and config says which people hold each one, but `troupe status` still
only names the role: `asks qa`. Nobody can tell from it who is being asked, whether anyone is, or which of the waiting
items are theirs. Until notification channels exist, status is how a question reaches its role's holders locally.

## What Changes

- **Whether an identity holds a role is decided in one place**: an identity holds a role when it maps to a person
  config lists as holding it. With no people configured, whoever runs troupe holds `director`, as today, and no other
  role. The rule looks only at the identity, never at its kind, so it stays kind-agnostic. #847's holder checks use
  the same rule.
- **Holders shown:** each open question and open cue in `troupe status` names its role's holders:
  `asks qa (held by you, sam)`, `for qa (held by sam)`; and warns when nobody holds the role: `asks qa (nobody holds
  qa)`. `troupe question` names them beside the role it's for.
- **Yours first:** the questions and cues for roles you hold are listed before the rest and marked `→`. Nothing is
  hidden by default.
- **`troupe status --mine`** lists only the questions and cues for roles you hold, and says so when nothing waits for
  you.
- **`--json`:** each open question and cue in status's result, and the question result, gain `holders` (the handles
  of the people holding its role) and `yours`; each result gains `you`, the handle of the person your identity maps
  to, when it maps to one. `perform`'s result (and so `answer`'s and `resume`'s) gains `waits`: the role it stopped
  for, with its holders and whether it's yours.
- **`perform`'s stop names the holders:** `waiting for an answer from qa (held by sam)`, and at a gate, `its work
  waits at its gate for qa (held by sam)`.
- **With no people configured nothing changes:** everything for `director` is yours, shown as today, with no mark and
  no holders. Only a role other than `director` says nobody holds it.
- **BREAKING (protocol):** the status, question and perform results gain the fields above, required where they're
  always known. Pre-1.0, no other form is kept.
- **Docs:** the `status`, `question` and `perform` CLI reference, and the configure-roles page drops its "doesn't yet
  show who holds a role" note.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `people`: whether an identity holds a role, including the rule with no people configured.
- `status-and-logs`: status names each waiting item's holders, lists yours first and marks them, takes `--mine`, and
  gives `holders`, `yours` and `you` as JSON; `troupe question` and `perform`'s stop name the holders.
- `questions`: status lists open questions with yours first, rather than only newest first before the cues.

## Impact

- `protocol/schemas/client/status-request.schema.json` (`mine`), `status-result.schema.json`,
  `question-result.schema.json` and `perform-result.schema.json`, their packaged copies and the generated models. A
  breaking protocol change, so the next protocol release is a minor bump pre-1.0.
- `packages/troupe`: `troupe.core.people` (`holds`), the status, question and perform queries in `troupe.core.runs`,
  `troupe.core.client` messages, `troupe.cli` (the `--mine` flag and rendering), and docs.
- Shared with #847: `troupe.core.people.holds` is the one lookup both slices use. Whichever pull request merges first
  carries it, and the other rebases onto it.
- Out of scope: `--override` and recording the role and `holder` on an answer or approval (#847); notification
  channels (`cap:notifications`).
