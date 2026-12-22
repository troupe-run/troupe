## MODIFIED Requirements

### Requirement: director is built in
`director` SHALL always be declared, with a built-in description, whether or not config sets anything under it.
`roles.director.description` in config SHALL override the built-in description, and unsetting it SHALL bring the
built-in description back. `director` SHALL stay the default role for questions, and SHALL be the role a landing
conflict is recorded for (spec: landing-check), until it stops being built in.

#### Scenario: No roles in config
- **WHEN** config has no `roles`
- **THEN** the declared roles are `director` alone, with its built-in description

#### Scenario: Overriding director's description
- **WHEN** a person runs `troupe config set roles.director.description="Signs off each release"`
- **THEN** `director` is declared with that description, and `.troupe/roles/director.yaml` holds it

#### Scenario: Unsetting the override
- **WHEN** config overrides director's description, and a person runs `troupe config unset roles.director`
- **THEN** `director` is still declared, with its built-in description, and there's no `.troupe/roles/director.yaml`

#### Scenario: A landing conflict is recorded for director
- **WHEN** a flow's landing conflicts in `NOTES.md`, in a theatre that declares only `qa` besides `director`
- **THEN** the landing run's `Run.LandingConflicted` names role `director`
