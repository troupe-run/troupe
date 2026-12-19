## ADDED Requirements

### Requirement: A role's rename carries every to that names it
When a role is renamed, by `config mv` or by moving its file by hand, the same change SHALL set to the new name the
theatre's `questions.to`, each actor's `questions.to`, and the `with.to` of each flow's `ask` steps, wherever they name
the old name. Nothing else in them SHALL change.

#### Scenario: A role an actor, the theatre and a flow ask
- **WHEN** `theatre.questions.to` and `actors.writer.questions.to` are `qa`, the flow `release` has an `ask` step with
  `to: qa` and another with `to: director`, and a person runs `troupe config mv roles.qa roles.quality`
- **THEN** one change holds the rename, sets `theatre.questions.to` and `actors.writer.questions.to` to `quality`, and
  sets `release`'s steps so the first `ask` step has `to: quality` and the other still has `to: director`

#### Scenario: A role's file moved by hand
- **WHEN** `actors.writer.questions.to` is `qa`, and a person runs `git mv .troupe/roles/qa.yaml
  .troupe/roles/quality.yaml` and then `troupe sync`
- **THEN** one change holds the rename and sets `actors.writer.questions.to` to `quality`

#### Scenario: A role nothing names
- **WHEN** no `to` names `qa`, and a person runs `troupe config mv roles.qa roles.quality`
- **THEN** one change holds the rename alone
