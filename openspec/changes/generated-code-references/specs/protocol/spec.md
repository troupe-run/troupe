# Spec Delta

## ADDED Requirements

### Requirement: Every error and notice code has a one-line meaning
troupe's catalogue of codes SHALL give every error and notice code a meaning: one line saying what the code
identifies, whatever any one failure's problem text says. A code with no meaning, or a meaning of more than one line,
SHALL be refused when troupe's code is checked, naming the code.

#### Scenario: A new code without a meaning
- **WHEN** a change declares an error code with an empty meaning
- **THEN** the check fails, naming the code

#### Scenario: A meaning across two lines
- **WHEN** a notice code's meaning holds a line break
- **THEN** the check fails, naming the code and saying a meaning is one line
