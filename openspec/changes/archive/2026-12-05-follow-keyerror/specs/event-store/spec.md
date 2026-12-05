## MODIFIED Requirements

### Requirement: Notification IDs are local, dense and never renumbered
Notification IDs SHALL be assigned locally, per branch, from 1 with no gaps until the order is rebuilt; a rebuilt
order SHALL be numbered with no gaps from after the highest ID ever issued on the branch, so an ID is never reused
there. Once issued on a branch, an ID SHALL always name the same event there. Nothing that orders events SHALL
be stored in a tracked file. This SHALL hold however many stores, in one process or several, read and write one
theatre at once.

#### Scenario: IDs survive a restart
- **WHEN** events are recorded, the store is closed and opened again
- **THEN** every notification ID names the same event as before

#### Scenario: A merge appends, it never renumbers
- **WHEN** a merge brings in events, including events recorded earlier than ones already numbered
- **THEN** every previously issued notification ID still names the same event
- **AND** the incoming events get the next IDs, in a deterministic order

#### Scenario: The ordering is not in git
- **WHEN** events are recorded
- **THEN** no tracked file holds notification IDs

#### Scenario: Two stores on one theatre
- **WHEN** two stores on one theatre take turns recording events and reading notifications, in one process or in
  two
- **THEN** each event gets exactly one notification ID, and both stores give every ID the same event
- **AND** a store opened afterwards loads the order without error

#### Scenario: A rebuilt order never reuses an ID
- **WHEN** events have been given IDs 1 to 3, and the order is rebuilt with the same three events
- **THEN** the rebuilt order gives them IDs after 3, with no gaps between them
- **AND** no ID from 1 to 3 names an event any more

#### Scenario: Reading while another store records
- **WHEN** one store reads notifications, and another store on the theatre records an event and gives it the next
  ID after the reader has checked the order and before it gives what it found
- **THEN** the read succeeds, and gives only IDs whose events the reader can give
- **AND** the reader's next read gives the new event, under its ID
