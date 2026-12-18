## ADDED Requirements

### Requirement: A role's file moved by hand is renamed like any entity's
A role's file moved by hand SHALL be read as a rename when its values are unchanged, as for an actor, a runtime or a
flow. A move to or from `director`'s file SHALL instead be read as a removal and an addition, with a
`config.move-not-detected` notice saying the built-in role's name is never renamed.

#### Scenario: A role moved by hand
- **WHEN** a person runs `git mv .troupe/roles/qa.yaml .troupe/roles/quality.yaml`, then `troupe sync`
- **THEN** one change by the `unknown` actor renames `roles.qa` to `roles.quality`, and a `config.hand-move-recorded`
  notice names both names

#### Scenario: director's file moved
- **WHEN** config overrides `roles.director.description`, and a person moves `.troupe/roles/director.yaml` to
  `.troupe/roles/lead.yaml` and runs `troupe sync`
- **THEN** the sweep records removing `roles.director` and declaring `roles.lead`, and a `config.move-not-detected`
  notice says the built-in role's name is never renamed
