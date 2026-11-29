# Spec Delta

## ADDED Requirements

### Requirement: The error catalogue has one entry point, split by code family
`error.schema.json` SHALL be the one schema an error is validated against. Each code family's branches (a family is
the code's first dotted segment) SHALL live in their own file under `error/`, which `error.schema.json` refers to.
Splitting the catalogue SHALL NOT change what validates.

#### Scenario: A code's details are checked through the entry point
- **WHEN** an error is validated against `error.schema.json`, with every protocol schema found by its `$id`
- **THEN** it is checked against the details schema its code's family file lists for that code

#### Scenario: The split and the flat catalogue agree
- **WHEN** an error is validated against `error.schema.json`, and against one schema listing every family's
  branches in a single `oneOf`
- **THEN** both give the same verdict

#### Scenario: A new code goes in its family's file
- **WHEN** a code is added to the catalogue
- **THEN** its branch is in the file named for its family, and a code in a file not named for its family fails the
  build, naming the code and the file
