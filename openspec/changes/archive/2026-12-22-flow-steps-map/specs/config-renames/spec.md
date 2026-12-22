# Spec Delta

## MODIFIED Requirements

### Requirement: An actor's rename carries the flows that name it
When an actor is renamed, the same change SHALL set `performer` on every flow step that names the old name, one entry per step
(`flows.<flow>.steps.<step>.performer`).

#### Scenario: A flow naming the actor twice
- **WHEN** the flow `review`'s steps `draft` and `redraft` are performed by writer, and a person runs `troupe config mv
  actors.writer actors.author`
- **THEN** one change holds the rename and the entries setting `flows.review.steps.draft.performer` and
  `flows.review.steps.redraft.performer` to `author`, and no other step

### Requirement: A role's rename carries the approvers that name it
When a role is renamed, the same change SHALL set `approvers` on every actor whose `approvers` name the old name, replacing the old name with the new one in place, each as an ordinary entry. A
list's order and every other name in it SHALL be kept.

#### Scenario: An actor's approvers
- **WHEN** `tester`'s approvers are `[troupe, qa]`, and a person runs `troupe config mv roles.qa roles.quality`
- **THEN** one change holds the rename and an entry setting `actors.tester.approvers` to `[troupe, quality]`

#### Scenario: A flow step's approvers
- **WHEN** the flow `review`'s step `review` is performed by `reviewer`, whose approvers are `[qa]`, and a person runs
  `troupe config mv roles.qa roles.quality`
- **THEN** one change holds the rename and an entry setting `actors.reviewer.approvers` to `[quality]`, and nothing
  on the flow, whose steps have no approvers

#### Scenario: An actor that names another role
- **WHEN** `writer`'s approvers are `[troupe, director]`, and a person renames `roles.qa`
- **THEN** the change sets nothing on `writer`

#### Scenario: A flow that asks and approves the same role
- **WHEN** the flow `release` has an `ask` step `sign-off` with `to: qa`, and its step `ship` is performed by `shipper`,
  whose approvers are `[qa]`, and a person runs `troupe config mv roles.qa roles.quality`
- **THEN** one change holds the rename, an entry setting `flows.release.steps.sign-off.with.to` to `quality`, and one
  setting `actors.shipper.approvers` to `[quality]`

### Requirement: A role's rename carries every to that names it
When a role is renamed, by `config mv` or by moving its file by hand, the same change SHALL set to the new name the
theatre's `questions.to`, each actor's `questions.to`, and the `with.to` of each flow's `ask` steps, wherever they name
the old name, each ask step's as its own entry. Nothing else in them SHALL change.

#### Scenario: A role an actor, the theatre and a flow ask
- **WHEN** `theatre.questions.to` and `actors.writer.questions.to` are `qa`, the flow `release` has an `ask` step
  `sign-off` with `to: qa` and another, `confirm`, with `to: director`, and a person runs `troupe config mv roles.qa
  roles.quality`
- **THEN** one change holds the rename, sets `theatre.questions.to` and `actors.writer.questions.to` to `quality`, and
  sets `flows.release.steps.sign-off.with.to` to `quality`, leaving `confirm`'s `to: director`

#### Scenario: A role's file moved by hand
- **WHEN** `actors.writer.questions.to` is `qa`, and a person runs `git mv .troupe/roles/qa.yaml
  .troupe/roles/quality.yaml` and then `troupe sync`
- **THEN** one change holds the rename and sets `actors.writer.questions.to` to `quality`

#### Scenario: A role nothing names
- **WHEN** no `to` names `qa`, and a person runs `troupe config mv roles.qa roles.quality`
- **THEN** one change holds the rename alone
