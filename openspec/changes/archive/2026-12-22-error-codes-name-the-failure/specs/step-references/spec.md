# Spec Delta

## MODIFIED Requirements

### Requirement: A missing or malformed input is refused before anything is recorded
A perform SHALL be refused, recording nothing, when a declared input isn't given, an input the flow doesn't declare
is given, an input that isn't a choice of several is given twice, a value has no `=`, or a value its type refuses is
given. The refusal SHALL name the input and its type, but one with no `=` SHALL be named by its position, and it SHALL
NOT repeat a refused value. A rehearsal SHALL check inputs the same way.

#### Scenario: A missing input
- **WHEN** a person runs `troupe perform release` and `release` declares `pr`, a number
- **THEN** it is refused, naming `pr` as required and its type, a number, and no performance is recorded

#### Scenario: A malformed input
- **WHEN** a person runs `troupe perform release --input pr=twelve`
- **THEN** it is refused, naming `pr` and the number form, without `twelve`, and no performance is recorded

#### Scenario: An input with no `=`
- **WHEN** a person runs `troupe perform release --input pr=12 --input <canary>`
- **THEN** it is refused with `usage.invalid-value`, exiting 2, naming `--input 2` as giving no value, with its details
  naming `perform` and `--input 2` and holding no value, the canary nowhere in the error, and no performance is
  recorded

#### Scenario: An input the flow doesn't declare
- **WHEN** a person runs `troupe perform release --input pr=12 --input branch=main`
- **THEN** it is refused, naming `branch` and that `release` takes `pr`

#### Scenario: An input given twice
- **WHEN** a person runs `troupe perform release --input pr=12 --input pr=13`
- **THEN** it is refused, naming `pr` as given twice

#### Scenario: A rehearsal with a missing input
- **WHEN** a person runs `troupe perform release --rehearse` without `--input pr=...`
- **THEN** it is refused as the perform would be, and nothing is recorded
