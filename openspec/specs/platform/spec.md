# platform Specification

## Purpose

Capability: `cap:platform`

The single seam for OS-specific behaviour, so that troupe's file writes, locking, child processes, interrupts,
directory watching and path display behave the same on Linux, macOS and Windows. Later: daemon IPC.

## Requirements

### Requirement: Supported platforms
Every requirement in this capability SHALL hold on Linux, macOS and Windows. A platform difference SHALL be handled
inside this capability, so callers see one behaviour.

#### Scenario: The same tests pass on every platform
- **WHEN** the platform test suite runs on Linux, macOS and Windows
- **THEN** every test passes on each, and none is skipped for a missing platform implementation

### Requirement: Atomic file replacement
Replacing a file's contents SHALL be atomic: any reader sees either the complete old contents or the complete new
contents, never a partial file. The new file SHALL keep the original file's permission bits.

#### Scenario: Reader never sees a partial write
- **WHEN** a file is replaced while another process reads it repeatedly
- **THEN** every read returns either the complete old contents or the complete new contents

#### Scenario: Permissions are kept
- **WHEN** a file with non-default permission bits is replaced
- **THEN** the replaced file has the same permission bits

### Requirement: A failed replacement changes nothing
If a replacement fails at any point, the original file SHALL be unchanged and no temporary file SHALL be left
behind.

#### Scenario: Write fails part-way
- **WHEN** writing the new contents fails before the replacement completes
- **THEN** the original file's bytes are unchanged
- **AND** the directory contains no leftover temporary file

### Requirement: Replacing a file that is open elsewhere is bounded and announced
When the target file can't be replaced yet because another process has it open, the replacement SHALL retry, say
which file it is waiting for, and give up after a timeout with an error naming the path and the fix. It SHALL NOT
wait silently or indefinitely, and SHALL NOT leave a partial file.

#### Scenario: Target held open by another process
- **WHEN** a file is replaced while another process holds it open in a way that blocks replacement
- **THEN** troupe reports which file it is waiting for
- **AND** if the file is still held when the timeout passes, the replacement fails with an error naming the path
- **AND** the original file is unchanged and no temporary file is left

#### Scenario: A stall past the timeout is still announced
- **WHEN** the waiting process is stalled past both the announce time and the timeout before it could announce
- **THEN** it reports which file it is waiting for before it fails with the error naming the path

### Requirement: Lock waits are bounded and announced
A process waiting for a lock held by another process SHALL say what it is waiting for, and SHALL give up after a
timeout with an error naming the lock and the fix. It SHALL NOT wait silently or indefinitely.

#### Scenario: Lock held by another process
- **WHEN** a process tries to take a lock that another process holds
- **THEN** it reports which lock it is waiting for before the wait becomes noticeable
- **AND** if the lock is not released within the timeout, it fails with an error naming the lock

#### Scenario: Timeout comes from a named setting
- **WHEN** the lock timeout is read
- **THEN** its default value is defined in one named place and can be overridden

#### Scenario: A stall past the timeout is still announced
- **WHEN** the waiting process is stalled past both the announce time and the timeout before it could announce
- **THEN** it reports which lock it is waiting for before it fails with the error naming the lock

### Requirement: A process cannot deadlock on its own lock
Taking a lock that the same process already holds SHALL fail immediately with an error, rather than wait.

#### Scenario: Nested acquisition
- **WHEN** a process that holds a lock tries to take the same lock again
- **THEN** the attempt fails immediately with an error naming the lock

### Requirement: Paths are shown in a friendly full form
Any path shown to a user SHALL be absolute, with the user's home directory abbreviated to `~`. It SHALL NOT be shown
as `.` or as a path relative to the working directory.

#### Scenario: Path under the home directory
- **WHEN** a path inside the user's home directory is shown
- **THEN** it is shown as `~` followed by the platform's path separator and the rest of the path

#### Scenario: Path outside the home directory
- **WHEN** a path outside the user's home directory is shown
- **THEN** it is shown as an absolute path

#### Scenario: Current directory
- **WHEN** the path to show is the current working directory
- **THEN** it is shown in full form, not as `.`

### Requirement: A child's environment is explicit and built from a declared policy
A child SHALL receive exactly the environment its caller passes; nothing SHALL be inherited implicitly. The
environment SHALL be built from the platform minimum plus a declared policy: variables selected from the parent by
exact name or by prefix, minus names never passed (exactly or by prefix), plus explicit values. An explicit value
for a never-passed name SHALL be refused with an error, not dropped or passed.

#### Scenario: Only selected variables pass
- **WHEN** a policy selects `A` exactly and `GIT_` by prefix, and the parent has `A`, `GIT_X` and `B`
- **THEN** the environment holds `A` and `GIT_X` and the platform minimum, and not `B`

#### Scenario: Never-passed names win
- **WHEN** a policy selects the prefix `GIT_` but never passes `GIT_DIR`, and the parent has `GIT_DIR`
- **THEN** the environment has no `GIT_DIR`
- **AND** if `GIT_DIR` is also given explicitly, building the environment fails with an error naming `GIT_DIR`

#### Scenario: Never-passed prefixes win
- **WHEN** a policy selects the prefix `GIT_` but never passes the prefix `GIT_INDEX`, and the parent has `GIT_INDEX_FILE`
- **THEN** the environment has no `GIT_INDEX_FILE`

#### Scenario: Names match case-insensitively on Windows
- **WHEN** a policy selects `Path` and the parent has `PATH`, on Windows
- **THEN** the environment holds it; on Linux and macOS it does not

#### Scenario: Caller's variables only
- **WHEN** a child is started with an environment naming one variable while the parent has others
- **THEN** the child sees the named variable and none of the parent's others, apart from the platform minimum

#### Scenario: Platform minimum on Windows
- **WHEN** a Python child is started on Windows with an empty policy and no explicit values
- **THEN** it starts and runs successfully

### Requirement: Environment policies can be narrowed but never widened
Each port or adapter SHALL declare its environment policy as a named default in one place. A policy SHALL offer
only narrowing: removing selected names or prefixes, or adding never-passed names or prefixes. Nothing SHALL widen a declared
policy.

#### Scenario: Narrowing removes
- **WHEN** a policy that selects `A` and `B` is narrowed to drop `B`
- **THEN** the narrowed policy selects `A` only

#### Scenario: Narrowing cannot add
- **WHEN** narrowing is asked to select a name, or a prefix wider than one, the policy does not select
- **THEN** it is refused with an error naming the name

### Requirement: Killing a child kills its whole process tree
A child process SHALL start in its own process group (or the platform's equivalent), so that killing it also kills
every process it started, including grandchildren, on Linux, macOS and Windows. This SHALL hold for a grandchild the
child starts the moment it begins running, before troupe could act, whether the child was started to be talked to
or run to completion.

#### Scenario: Grandchild is killed
- **WHEN** a child that has started a grandchild process is killed
- **THEN** both the child and the grandchild are no longer running

#### Scenario: A grandchild started straight away is killed
- **WHEN** a child starts a grandchild as the first thing it does, the grandchild holds the child's output open, and
  the child is then killed
- **THEN** the child and the grandchild are both no longer running, and waiting for the child ends

#### Scenario: A command run to completion that starts a grandchild straight away
- **WHEN** a command run to completion starts a grandchild as the first thing it does and is still running when its
  timeout passes
- **THEN** the command and the grandchild are both killed, and the failure names the command and the timeout

### Requirement: A child's end says whether troupe's kill ended it
After a child process has ended, the platform seam SHALL say whether troupe's kill ended it. This SHALL be true only
when troupe killed the child and the child's exit status is the one that kill produces, on Linux, macOS and Windows.
On Windows, a kill SHALL end the child with an exit code troupe names, distinct from the codes a program commonly
exits with.

#### Scenario: A child troupe killed
- **WHEN** troupe kills a running child and waits for it
- **THEN** the seam says the kill ended it

#### Scenario: A child that exited before a late kill
- **WHEN** a child exits with code 0 and troupe then kills it before it has seen the exit
- **THEN** the child's exit code is 0 and the seam says the kill did not end it

#### Scenario: A child that exits with the kill's status by itself
- **WHEN** a child that troupe never killed ends with the same exit status a kill produces
- **THEN** the seam says the kill did not end it

### Requirement: Whether a process has ended has one meaning on every platform
Asking whether a process is running SHALL answer one question on Linux, macOS and Windows: has it ended? It SHALL
say "running" when the process hasn't ended, including when the OS refuses access to it; "ended" only when the OS
reports no such process or that it has exited; and otherwise SHALL fail with an error naming the process id and
the OS error, never a guess.

#### Scenario: A live child is running
- **WHEN** a child process that is still running is asked about
- **THEN** it reads as running

#### Scenario: A process that has exited and been waited for has ended
- **WHEN** a child process has exited, its parent has waited for it, and its id is asked about
- **THEN** it reads as ended

#### Scenario: A refused process is running
- **WHEN** the OS refuses access to a process that exists, because it belongs to another user or is protected
- **THEN** it reads as running, on every platform

#### Scenario: An exited process still held open has ended on Windows
- **WHEN** on Windows a child has exited but its parent still holds a handle to it
- **THEN** it reads as ended

#### Scenario: An exit code equal to Windows' "still active" value has ended
- **WHEN** a child exits with code 259 and is asked about while its parent still holds it (Windows) or after it
  is waited for (Linux and macOS)
- **THEN** it reads as ended

#### Scenario: The OS can't say
- **WHEN** the OS fails the query for a reason that is neither "no such process" nor "access refused"
- **THEN** the query fails with an error naming the process id and the OS error

#### Scenario: A pid that can't name one process is refused
- **WHEN** the id asked about is zero, negative, larger than any platform's process ids, or not an integer
- **THEN** the query fails with an error naming the value, and no signal is sent

#### Scenario: An unreaped child on Linux and macOS is a documented limit
- **WHEN** on Linux or macOS a child has exited but its parent hasn't waited for it yet
- **THEN** it reads as running, and the platform documentation names this limit

### Requirement: A process id's namespace can be named
The platform seam SHALL name, as a token, the pid namespace this process's ids belong to: the same for two
processes to which a process id means the same process, and different across machines, pid namespaces and
restarts. When the OS can't say, there SHALL be no token, never a guess.

#### Scenario: The same namespace gives the same token
- **WHEN** a process and a child it starts each ask for the token
- **THEN** both get the same token, on Linux, macOS and Windows

#### Scenario: What the token is made of
- **WHEN** the token is read on Linux
- **THEN** it holds the pid namespace's identity and the boot id; on macOS and Windows, the host name and the boot
  time

#### Scenario: Asked twice, the token doesn't change
- **WHEN** one process asks for the token twice, some time apart
- **THEN** both answers are the same

### Requirement: Child output lines are not limited to 64 KiB
Reading a child's standard output line by line SHALL accept lines up to a maximum the caller sets, and a line
longer than that maximum SHALL be reported as an error naming the limit, not as a hang or a silent truncation.

#### Scenario: Line of several megabytes
- **WHEN** a child writes a 5 MiB line and the maximum is larger
- **THEN** the line is read whole

#### Scenario: Line over the maximum
- **WHEN** a child writes a line longer than the maximum
- **THEN** reading reports an error naming the maximum

### Requirement: A command can be run to completion within a bound
Running a short command to completion SHALL return its exit code and output, SHALL work whether or not the caller
is inside a running event loop, and SHALL never wait silently or without limit: a wait is announced after a set
time, and past the timeout or the output limit the whole process tree is killed and the failure is reported.

#### Scenario: Command finishes
- **WHEN** a command writes to standard output and standard error and exits with code 3
- **THEN** the result holds both outputs and the exit code 3

#### Scenario: Command passes its timeout
- **WHEN** a command, which has started a child of its own, is still running when the timeout passes
- **THEN** both are killed, and the failure names the command and the timeout and carries the output so far

#### Scenario: Output passes its limit
- **WHEN** a command writes more output than the limit
- **THEN** its process tree is killed and the failure names the limit

#### Scenario: Called from inside an event loop
- **WHEN** the command is run from a coroutine in a running event loop
- **THEN** it completes the same way as outside one

#### Scenario: A long wait is announced
- **WHEN** a command is still running when the announce time passes
- **THEN** the caller is told which command it is waiting for and how long it has waited

### Requirement: A directory can be watched for changes
Watching a directory SHALL wake a waiter when a file directly inside it is created, grows, is replaced or is
removed, by any process. A change made between two waits SHALL NOT be lost: the next wait returns at once. A wait
SHALL take a timeout and SHALL say whether anything changed. It MAY report a change that wasn't one, never miss one.

#### Scenario: Another process appends to a file
- **WHEN** a process waits on a watched directory and another process appends a line to a file in it, five times,
  and then, while no delay so far is under 0.25 s, once more at a time for up to a 60 s allowance for a slow stretch
- **THEN** each wait returns saying something changed, the fastest of the delays is within 0.25 s of the OS reporting
  the append, on a second, independent watch of the directory, and the median of the first five is within 0.25 s of
  it plus an allowance for a loaded machine

#### Scenario: Another process creates a file
- **WHEN** a process waits on a watched directory and another process creates a file in it
- **THEN** the wait returns saying something changed, within 30 s of a second, independent watch's report of it
- **AND** an OS that reports nothing for 120 s after the change, on the watch and on the second watch alike, skips the
  test naming the OS's silence, not a lost change; a change the second watch reported and the wait didn't still fails

#### Scenario: A file is removed
- **WHEN** a file in a watched directory is removed while a process waits
- **THEN** the wait returns, saying something changed, within 30 s of a second, independent watch's report of it
- **AND** an OS that reports nothing for 120 s after the change, on the watch and on the second watch alike, skips the
  test naming the OS's silence, not a lost change; a change the second watch reported and the wait didn't still fails

#### Scenario: A change between waits is kept
- **WHEN** another process appends to a file in a watched directory while nobody is waiting, and half a second later
  a process waits with a timeout of zero, and, while that wait hasn't reported a change, the same again for up to a
  60 s allowance for a slow stretch
- **THEN** a wait with a timeout of zero says something changed, and every change a zero-timeout wait didn't report
  yet is reported by the next wait that has a timeout, within 30 s of a second, independent watch's report of it
- **AND** an OS that reports nothing for 120 s after the change, on the watch and on the second watch alike, skips the
  test naming the OS's silence, not a lost change; a change the second watch reported and the wait didn't still fails

#### Scenario: Nothing changes
- **WHEN** a process waits on a watched directory with a timeout and nothing in it changes, waiting again after any
  wait that reports a change that wasn't one, for up to a 60 s allowance for a slow stretch
- **THEN** a wait returns after the timeout, saying nothing changed

#### Scenario: The platform's own wait ends early
- **WHEN** the platform's wait gives up before the timeout has passed by `time.monotonic()`, as Windows' timer can,
  or reports ready with nothing to read, as Linux's `poll` can
- **THEN** the wait waits again for what is left, and returns no earlier than its timeout

### Requirement: Watching uses bounded resources
Watching a directory SHALL hold a fixed number of OS handles, whatever the number of files in the directory.
Closing a watch SHALL release them and SHALL wake any wait on it.

#### Scenario: A directory with many files
- **WHEN** a directory holding 10,000 files, more than the default open-file limit on Linux and macOS, is watched,
  and one of them grows
- **THEN** the watch is set up and the wait returns, saying something changed, waiting up to 30 s past the 120 s a
  second, independent watch of the directory has to report it
- **AND** when neither watch reports the change, the test skips naming the OS's silence; a wait that saw nothing
  while the second watch reported the change still fails, as a watch the file limit broke

#### Scenario: Closing wakes a waiter
- **WHEN** a watch is closed while another thread waits on it
- **THEN** that wait returns at once

### Requirement: A directory that can't be watched fails clearly
When a directory can't be watched (it doesn't exist, the OS refuses the watch or has no watches left, or the
platform's watching service won't start), watching SHALL fail with an error naming the directory and the reason,
never return a watch that doesn't wake.

#### Scenario: The directory doesn't exist
- **WHEN** a directory that doesn't exist is watched
- **THEN** watching fails with an error naming the directory

#### Scenario: The OS refuses the watch
- **WHEN** the OS refuses to set up the watch
- **THEN** watching fails with an error naming the directory and the OS's reason

#### Scenario: The watched directory is removed
- **WHEN** the watched directory is removed, including on Windows while the watch still holds it open and it is
  pending deletion
- **THEN** the next wait fails with an error saying the directory is missing, not that it can't be watched
- **AND** a wait during the removal returns within 30 s of a second, independent watch's report of it, and an OS that
  reports nothing for 120 s on either skips the test naming the OS's silence

### Requirement: A file can be cloned copy-on-write
The platform seam SHALL clone a file copy-on-write where the filesystem supports it: `clonefile` on macOS, the
`FICLONE` reflink on Linux, and `CopyFile2` on Windows, which block-clones on a Dev Drive or ReFS. Where the clone
isn't supported it SHALL fall back to a plain copy. Either way it SHALL keep the file's bytes and executable bit, copy
a symbolic link as a link, and report which mechanism it used.

#### Scenario: A clone on APFS
- **WHEN** a file on an APFS volume is cloned
- **THEN** the copy has the same bytes and mode, and the mechanism reported is `clonefile`

#### Scenario: A filesystem that can't clone
- **WHEN** a file is cloned on a Linux filesystem that refuses `FICLONE`, such as ext4 or tmpfs
- **THEN** it is copied instead, with the same bytes and mode, and the mechanism reported is `copy`

#### Scenario: A symbolic link
- **WHEN** a symbolic link is cloned on a platform where the theatre has symbolic links
- **THEN** the copy is a symbolic link to the same target, and the target isn't read

#### Scenario: An executable file
- **WHEN** an executable file is cloned on Linux or macOS
- **THEN** the copy is executable too

### Requirement: A clone never overwrites
Cloning a file SHALL fail when the destination already exists, and SHALL leave the existing file as it was. A clone
that fails part-way SHALL leave no destination file.

#### Scenario: The destination exists
- **WHEN** a file is cloned to a path that already holds a file
- **THEN** the clone fails, naming the path, and the existing file is unchanged

### Requirement: Waiting for a child ends once it has exited, whatever output was left unread
Once a child has exited, waiting for it SHALL end on Linux, macOS and Windows, even when a caller stopped reading its
output part-way, such as at a line longer than the maximum. The output the child wrote SHALL still be readable after
the wait, and none of it SHALL be dropped.

#### Scenario: A killed child whose over-long line was refused
- **WHEN** a child writes a line longer than the maximum and keeps running, reading that line reports the error
  naming the maximum, and the child is then killed
- **THEN** waiting for it ends, with the kill's exit status

#### Scenario: A child that exits by itself after an over-long line
- **WHEN** a child writes a line longer than the maximum and exits, and reading reports the error before the line
  has all arrived or after
- **THEN** waiting for it ends either way

### Requirement: A command run to completion returns as soon as it has ended
Running a short command to completion SHALL return as soon as the command has exited and its output has ended, on
Linux, macOS and Windows, without waiting out any fixed polling interval. While it waits, it SHALL wake only when the
command's output ends, when the output passes its limit, at the announce time and at the timeout.

#### Scenario: A command that exits at once returns at once
- **WHEN** a command that exits at once is run to completion
- **THEN** its result is returned without any wait for a fixed interval after the command has ended, so running it
  costs about what starting it directly costs

#### Scenario: The wait wakes only for the command and its deadlines
- **WHEN** a command runs to completion, whether it ends by itself, passes its timeout or is announced first
- **THEN** every wait is bounded by the next of the announce time and the timeout, and ends early only because the
  command's output ended or passed its limit

#### Scenario: Output past its limit is acted on at once
- **WHEN** a command writes more output than the limit and keeps running
- **THEN** its process tree is killed and the failure naming the limit is raised as soon as the limit is passed,
  without waiting for a polling interval

#### Scenario: A command whose child holds its output open still waits to its timeout
- **WHEN** a command exits while a process it started still holds its output open
- **THEN** it still counts as running, and at the timeout the tree is killed and the timeout failure is raised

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
