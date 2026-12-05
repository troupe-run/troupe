## ADDED Requirements

### Requirement: A failed append leaves the file as it was
A durable append that fails part-way SHALL leave the file as it was before the append: the bytes it wrote SHALL be
cut off, and a file the append created SHALL be removed. The failure SHALL still be raised. When the file can't be
put back, the original failure SHALL be raised with a note saying why.

#### Scenario: A write fails after part of the data went in
- **WHEN** an append to an existing file writes part of its data and then fails
- **THEN** the failure is raised and the file holds exactly the bytes it held before

#### Scenario: The first append to a new file fails
- **WHEN** an append that would create a file fails, with or without part of its data written
- **THEN** the failure is raised and there is no file

#### Scenario: The sync fails after every byte went in
- **WHEN** an append writes all its data and then fails to sync it
- **THEN** the failure is raised and the file holds exactly the bytes it held before
