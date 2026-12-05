## ADDED Requirements

### Requirement: A failed write leaves nothing a later write builds on
When writing a batch fails, the session SHALL NOT append to that segment again: its next write SHALL start a new
segment with its header. The failed batch SHALL NOT be recorded, and the store SHALL read cleanly and accept the next
write, in the same process or any other. A segment whose failed write couldn't be undone SHALL read as one ending
with an interrupted write.

#### Scenario: A batch torn part-way through a line
- **WHEN** writing a batch fails after part of one of its lines went in, and the session records again
- **THEN** reads succeed with no `events.malformed-record`, and hold every earlier batch and the new one but nothing
  of the failed batch

#### Scenario: The first write of a segment fails before anything went in
- **WHEN** a session's first write to a new segment fails having written nothing, and the session records again
- **THEN** the new write is in a segment that starts with its header, and reads hold it

#### Scenario: A multi-line batch torn on a line boundary
- **WHEN** writing a batch of two events fails after its first line went in whole, and the session records again
- **THEN** reads succeed with no `events.malformed-record` and hold the new batch but neither event of the failed
  one

#### Scenario: A failed write that couldn't be undone
- **WHEN** writing a batch fails part-way and its bytes can't be cut off, and the session records again
- **THEN** reads hold the new batch and report a notice naming the failed segment as ending with an incomplete batch
