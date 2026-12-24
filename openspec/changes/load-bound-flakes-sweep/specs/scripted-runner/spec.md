# Spec Delta

## MODIFIED Requirements

### Requirement: A script's steps cover what a runner can send or do
The steps SHALL cover: send a run event, send a transcript record, write to standard error, wait, wait for a file,
write a file in the workspace, write the runner's time to a file in the workspace, carry out a tool call, hang, exit
with a code, and write a raw line to standard output.

#### Scenario: The options schema defines each step
- **WHEN** the scripted runner's published options schema is read
- **THEN** it defines a step for each of a run event, a transcript record, standard error, a wait, a wait for a file,
  a file write, a time write, a tool call, a hang, an exit and a raw standard output line

### Requirement: Steps that don't wait play without reading troupe's messages
The runner SHALL play consecutive steps that don't wait one after another without reading troupe's messages in
between, and SHALL answer what troupe sent at a `wait`, at a `waitForFile`, at a `hang`, during a replay's delays, and
once the script ends. A script's steps therefore play the same way whenever troupe's messages arrive.

#### Scenario: A message is answered during a wait
- **WHEN** troupe sends `run/cancel` while the runner is at a `wait` step, with cancel ignored
- **THEN** the runner answers the cancel before the wait ends, and plays the steps after it

#### Scenario: A message is answered during a replay's delays
- **WHEN** troupe sends `run/cancel` while the runner replays a recording with its delays, with cancel ignored
- **THEN** the runner answers the cancel before the replay ends, and sends every recorded event

## ADDED Requirements

### Requirement: A script can wait for a file, for a test to say when it goes on
A `{"waitForFile": "<path>"}` step SHALL wait until a file exists at the given absolute path, answering troupe's
messages meanwhile, and then play the next step. A path that isn't absolute SHALL be refused when the script is
read, naming the step. The step is for tests: it lets a test hold a run at a point, such as a cancelled run with
cancel ignored, for exactly as long as the test needs, instead of for a fixed time.

#### Scenario: A cancelled run is held until the test lets it go
- **WHEN** a script with cancel ignored is at a `waitForFile` step, troupe sends `run/cancel`, and the file is made
  later
- **THEN** the runner answers the cancel at once, stays at the step until the file exists, and then plays the steps
  after it

#### Scenario: A relative path is refused
- **WHEN** a script has a `waitForFile` step whose path is relative
- **THEN** reading the script fails, naming the step and saying the path must be absolute

### Requirement: A script can record when the runner did something, for a test
A `{"writeTime": "<path>"}` step SHALL write the runner's wall clock, as integer nanoseconds since the epoch in
decimal, to the given path under the workspace, with the same path rules as `writeFile`. The step is for tests: a test
compares it with its own wall clock to tell when the runner acted apart from when troupe read what it sent.

#### Scenario: A script records the runner's own time
- **WHEN** a script has a `writeTime` step
- **THEN** the file holds a time between the test's readings of its own clock before the run started and after it
  ended

#### Scenario: A path that could leave the workspace is refused
- **WHEN** a script has a `writeTime` step whose path is absolute, climbs out with `..`, or is empty
- **THEN** reading the script fails, saying the path must stay in the workspace
