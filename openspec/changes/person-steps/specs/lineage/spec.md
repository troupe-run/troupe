## ADDED Requirements

### Requirement: A person step's exit names the person, the role and holder
The `Run.Exited` of a person step that a person finished SHALL carry that person's lineage, its payload the step's
role and `holder` (true when they hold it, false with `--override`), and the landing's approvals entry for it SHALL
name the same. When troupe took the step's `timeout` exit, `Run.Exited` SHALL carry troupe's lineage, the role and
`holder: true`.

#### Scenario: The landing after a person's approval
- **WHEN** `write` exits `done`, sam does `review` as `editor` with `--exit approve`, and the landing is clean
- **THEN** the acceptance's approvals are `write` visit 1 `done` by writer's agent, `review` visit 1 `approve` by sam,
  role `editor`, `holder` true, then troupe's landing entry `clean`

#### Scenario: Done with an override
- **WHEN** bob, who doesn't hold `editor`, does `review` with `--override`
- **THEN** `review`'s `Run.Exited` names bob, role `editor`, `holder` false

#### Scenario: The deadline passed
- **WHEN** `review`'s deadline passes and a person resumes
- **THEN** `review`'s `Run.Exited` is `timeout`, with troupe's lineage, role `editor` and `holder` true
