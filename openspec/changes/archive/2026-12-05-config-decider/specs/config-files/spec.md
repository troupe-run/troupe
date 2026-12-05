## MODIFIED Requirements

### Requirement: A file is replaced only while it's what the sweep read
Holding the config files' lock, troupe SHALL check before recording, and again before replacing or removing a file,
that its bytes are still those the sweep read. A file that changed before the record SHALL refuse the command with
`config.file-changing`, naming the file, recording and writing nothing. One that changed after it SHALL be left as it
is and named in a `config.write-unfinished` notice whose cause is `config.file-changing`.

#### Scenario: An edit between the sweep and the write
- **WHEN** a person saves `.troupe/actors/tester.yaml` after the sweep read it and before troupe records the change
- **THEN** the command is refused with `config.file-changing`, nothing is recorded, and the person's file is unchanged

#### Scenario: An edit after the record
- **WHEN** a person saves `.troupe/actors/tester.yaml` after troupe recorded the change and before it replaces the
  file
- **THEN** the change stays recorded, the person's file is unchanged, and a `config.write-unfinished` notice names it,
  with `config.file-changing` as its cause, and says to run `troupe sync`

### Requirement: Config writes queue
Syncs and config changes, and their rehearsals, SHALL hold a lock for the whole of sweeping, checking, staging,
recording and replacing, so two commands writing config files never interleave. A wait SHALL be announced and
bounded.

#### Scenario: Two terminals
- **WHEN** two `troupe config set` commands run at once in one theatre
- **THEN** one waits, says it is waiting, and runs after the other has replaced its files

#### Scenario: A rehearsal waits too
- **WHEN** a `troupe sync --rehearse` starts while a `troupe config set` holds the config files' lock
- **THEN** it says it is waiting, and sweeps once the other has replaced its files
