## MODIFIED Requirements

### Requirement: The glossary is the single source of troupe's vocabulary
`docs/prompt-book/glossary.md` SHALL hold one table row per term, each term in plain text. It SHALL have rows for
stage, rehearsal, audition, system, cue, waiting, tool, approver, question and escalation. Cue's meaning SHALL say it's
what lets a waiting performance carry on. The glossary and the house's page SHALL NOT call the house's name unconfirmed ("TBC", "isn't final").

#### Scenario: A term in code font
- **WHEN** a glossary row's term is written `` `system` ``
- **THEN** the docs check fails, naming the row, and says to write the term plainly and name any literal in its
  meaning

#### Scenario: A missing term
- **WHEN** the glossary has no row for rehearsal
- **THEN** the docs check fails, naming rehearsal

#### Scenario: No question row
- **WHEN** the glossary has no row for question
- **THEN** the docs check fails, naming question

#### Scenario: No audition row
- **WHEN** the glossary has no row for audition
- **THEN** the docs check fails, naming audition

#### Scenario: A duplicate term
- **WHEN** the glossary has two rows for audition, at different places in the table
- **THEN** the docs check fails once, naming audition and that it has 2 rows, and says to keep one

#### Scenario: A duplicate that differs only in case or spacing
- **WHEN** the glossary has a row for "the house" and another for "The  House"
- **THEN** the docs check fails, naming the term as the first row writes it, and that it has 2 rows

#### Scenario: No approver row
- **WHEN** the glossary has no row for approver
- **THEN** the docs check fails, naming approver

#### Scenario: No waiting row
- **WHEN** the glossary has no row for waiting
- **THEN** the docs check fails, naming waiting

## ADDED Requirements

### Requirement: The glossary says what a question and an escalation are
The glossary's question meaning SHALL say it's a cue addressed to a role, carrying a brief. Its escalation meaning
SHALL say it's an agent asking a question mid-step, and SHALL NOT say troupe defines research steps.

#### Scenario: Escalation as research steps
- **WHEN** the glossary's escalation row says troupe defines research steps
- **THEN** the docs check fails, naming escalation
