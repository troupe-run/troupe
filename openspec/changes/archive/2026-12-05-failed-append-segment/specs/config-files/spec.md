## ADDED Requirements

### Requirement: Flush's record of the files it wrote survives a failed append
A flush that writes a file with no event SHALL record it in troupe's local record of the files it wrote. Before it
appends to that record, a torn last line, left by an append that was interrupted, SHALL be cut off. An append to the
record that fails SHALL leave the record as it was.

#### Scenario: The record ends with a torn line
- **WHEN** the record ends with part of a line, because an append to it was interrupted, and a flush writes a file
  with no event
- **THEN** the record reads with no `config.local-malformed` error and holds the new file's entry

#### Scenario: An append to the record fails part-way
- **WHEN** a flush's append to the record fails after part of its line went in, and a later flush writes a file
  with no event
- **THEN** the record reads with no `config.local-malformed` error and holds the later file's entry
