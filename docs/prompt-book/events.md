---
title: Events
description: Every event troupe records, and its fields.
status: written
prerelease: false
---

troupe records what happens as events, in your theatre's `.troupe/events/`: one line per event, appended and never
rewritten, so git can merge two people's history. Everything else troupe shows you, such as a run's state, is read
back from these events.

Every event carries its [lineage](../the-company/lineage.md): who made it, through what, when, why, as part of which
command, with whose approval, and in what version-control state. Lineage is listed once, at the end.

Today troupe records config changes, performances and runs. A performance records its start and its end, and each
of its steps is a run. A run records its first event, the worktree made for it if it has one, one event for each
thing its runner reports, the notices troupe raised while it went, and its last event. Keeping or discarding its
changes is an event too. A tool's step records its pause with its cue: for `wait` or `wait-until`, the absolute
instant it's due with the offset of the machine that recorded it, then its resume; for `ask`, its question, then its
answer. Then it ends with its output, or `failed` with a notice and none, as an `ask` whose recommendation no longer
fits does. More events arrive as troupe grows, each listed here as it
does. The tables below are generated from troupe's schemas, so they can't drift from what troupe writes.

## The events

<!-- generated: events (from protocol/schemas/events/ and lineage; regenerate with `uv run scripts/docs_reference.py`) -->
### Config.Changed

The payload of one config change (topic troupe.core.config.aggregate:Config.Changed): every value one command changed (or the entity it renamed), and every config file it wrote or removed. A command records exactly one for its own change; the sweep before it records one more for each config file a person edited, by the unknown author, with the file in its lineage's vcs.source. Field names are as recorded.

| Field | Holds | Always there | What it is |
|---|---|---|---|
| `lineage` | object (Lineage) | Yes | Where the event came from. It names no performance: config isn't part of one. |
| `timestamp` | object (Library timestamp) | Yes | When the event-sourcing library created the event, as its transcoder writes a datetime. |
| `changes` | list of object (Change entry) or object (Rename entry) | Yes | Each value the change sets or unsets, at most once each. A change that would change nothing isn't recorded. |
| `files` | list of object (File written) | Yes | Each config file the change wrote or removed, so troupe can tell its own files from a person's. |

### Config.Settled

The payload of config's settling event (topic troupe.core.config.aggregate:Config.Settled), which ends a fork in the config stream: its parents are every head, and its state is the config the merge worked out from them. It's recorded with the first change after a merge, in the same batch. Field names are as recorded.

| Field | Holds | Always there | What it is |
|---|---|---|---|
| `lineage` | object (Lineage) | Yes | Where the event came from. It names no performance: config isn't part of one. |
| `timestamp` | object (Library timestamp) | Yes | When the event-sourcing library created the event, as its transcoder writes a datetime. |
| `topic` | `"troupe.core.config.aggregate:Config"` | Yes | The aggregate whose stream the event settles: config's. |
| `state` | object | Yes | The settled state: the config the merge worked out from every head. |

### Performance.Ended

The payload of a performance's end (topic troupe.core.runs.performance:Performance.Ended): nothing more will happen in it. Recorded in the same batch as the event that settled it: its run's end, troupe's acceptance at the landing, or a person's answer, accept or discard. At most one. Absent: the performance waits (at a question, a pause or a landing conflict), or its perform stopped without an end.

| Field | Holds | Always there | What it is |
|---|---|---|---|
| `lineage` | object (Lineage) | Yes | Where the event came from. It names this performance. |
| `timestamp` | object (Library timestamp) | Yes | When the event-sourcing library created the event, as its transcoder writes a datetime. |
| `outcome` | one of `"completed"`, `"failed"`, `"timed-out"`, `"stopped"`, `"rejected"`, `"cancelled"` | Yes | How it ended: completed when its path landed and its work was kept or there was none; failed when a step exited failed with nothing routed, or its changes couldn't be captured; timed-out when a step exited timeout with nothing routed; stopped when an exit went to stop; rejected when its work was discarded, by an exit routed to discard or by troupe discard; cancelled when a step was cancelled. failed, timed-out and stopped hold its work for troupe accept or troupe discard. |

### Performance.Started

The payload of a performance's first event (topic troupe.core.runs.performance:Performance.Started): what was performed and its steps, recorded in the same batch as its first run's start, so neither is recorded without the other. Field names are as recorded.

| Field | Holds | Always there | What it is |
|---|---|---|---|
| `lineage` | object (Lineage) | Yes | Where the event came from. It names this performance. |
| `timestamp` | object (Library timestamp) | Yes | When the event-sourcing library created the event, as its transcoder writes a datetime. |
| `originator_topic` | `"troupe.core.runs.performance:Performance"` | Yes | The event-sourcing library's name for the aggregate the stream holds. |
| `performance_id` | string | Yes | The performance's id, which is also its stream's. |
| `performed` | object | Yes | What was performed: an actor or a flow, by its name then. |
| `start` | string | Yes | The id of the step the performance starts at: the flow's start, or for an actor's performance the actor's name. |
| `steps` | object | Yes | The performance's steps by id, as config said when it started: one, named for the actor, for an actor's performance; the flow's steps for a flow's. Every step is reached from start. |
| `direction` | string | Yes | The direction the performance was given, as a reference to the artifact holding it. |
| `config` | list of string | Yes | The config version the performance started with: the ids of the config stream's heads, sorted. |
| `inputs` | object | Yes | The performance's inputs, by name, each a typed value as given with troupe perform --input and parsed by the flow's declaration of it (spec: step-references). Empty for an actor, and for a flow that declares none. |
| `timeout` | number | No | The run timeout troupe perform --timeout gave, in seconds: every actor step the performance runs takes it, including steps run when answer or resume carries the flow on. Absent: perform wasn't given one. |

### Run.Answered

The payload of the question a paused run asked being answered (topic troupe.core.runs.aggregate:Run.Answered), recorded in one batch with the run's end. Its lineage names the person who answered, with their reason. At most one, only after a pause on an answer cue, and never beside a Run.Resumed.

| Field | Holds | Always there | What it is |
|---|---|---|---|
| `lineage` | object (Lineage) | Yes | Where the event came from. It names the performance the run is a step of, and the person who answered. |
| `timestamp` | object (Library timestamp) | Yes | When the event-sourcing library created the event, as its transcoder writes a datetime. |
| `answer` | object (Text value) or object (Number value) or object (Duration value) or object (Date value) or object (Time value) or object (Datetime value) or object (Zone value) or object (Yes-no value) or object (Choice value) | Yes | The answer, as a typed value checked against the question's answer type. |
| `role` | string | Yes | The role the person answered in: the role the question was for. |
| `holder` | boolean | No | Whether the person who answered held the role, by config when they answered: false for an answer given with --override. Absent on troupe's own answer, taken when the question's deadline passed (its lineage's actor is of kind system), and required on every other. It says whether the actor held the role, never what kind of actor it is. |
| `recommended` | boolean | Yes | Whether the person answered with the question's recommendation (troupe answer --recommended). |

### Run.ChangesAccepted

The payload of a run's acceptance (topic troupe.core.runs.aggregate:Run.ChangesAccepted): the person, or troupe's landing check, applied its captured diff to the theatre's working tree, unstaged. Recorded after the diff applied. Final: nothing else settles the run's changes after it. When it settles a landing conflict, it names the conflict's role and whether the person held it.

| Field | Holds | Always there | What it is |
|---|---|---|---|
| `lineage` | object (Lineage) | Yes | Where the event came from. It names the performance the run is a step of. |
| `timestamp` | object (Library timestamp) | Yes | When the event-sourcing library created the event, as its transcoder writes a datetime. |
| `diff` | string | Yes | The diff that was applied: the reference the run's end recorded. |
| `files` | list of string | Yes | The files it changed, relative to the repository's top level. |
| `role` | string | No | The role the landing conflict's cue was for, when this settles one: director. Present exactly when this event settles a landing conflict, with holder. |
| `holder` | boolean | No | Whether the person who settled the landing conflict held its role, by config when they settled it. Anyone may settle one; it says whether they held the role, never what kind of actor they are. Present exactly with role. |

### Run.ChangesDiscarded

The payload of a run's discard (topic troupe.core.runs.aggregate:Run.ChangesDiscarded): the person removed its worktree, or an exit routed to discard did, and nothing reached the theatre. The diff's artifact is kept. It doesn't undo what the run changed in the repository's shared state. Final: nothing else settles the run's changes after it. When it settles a landing conflict, it names the conflict's role and whether the person held it.

| Field | Holds | Always there | What it is |
|---|---|---|---|
| `lineage` | object (Lineage) | Yes | Where the event came from. It names the performance the run is a step of. |
| `timestamp` | object (Library timestamp) | Yes | When the event-sourcing library created the event, as its transcoder writes a datetime. |
| `role` | string | No | The role the landing conflict's cue was for, when this settles one: director. Present exactly when this event settles a landing conflict, with holder. |
| `holder` | boolean | No | Whether the person who settled the landing conflict held its role, by config when they settled it. Anyone may settle one; it says whether they held the role, never what kind of actor they are. Present exactly with role. |

### Run.Ended

The payload of a run's last event (topic troupe.core.runs.aggregate:Run.Ended): the outcome the run host derived, with what the audit of the run's changes found, and whether recording failed part-way. A tool's run ends with its output instead, or cancelled with none when its performance is discarded while it's paused. A person's step ends with an outcome of a tool's shape and no output: succeeded with its changes once done, failed with them when its deadline takes its timeout exit, cancelled when its performance is discarded, or could-not-start. An actor's run paused mid-step ends with an outcome of the same shape: cancelled when its performance is discarded, or failed when its question's time limit fails the step, then with its changes when it ran in a worktree.

| Field | Holds | Always there | What it is |
|---|---|---|---|
| `lineage` | object (Lineage) | Yes | Where the event came from. It names the performance the run is a step of. |
| `timestamp` | object (Library timestamp) | Yes | When the event-sourcing library created the event, as its transcoder writes a datetime. |
| `outcome` | object | Yes | How the run ended, as the run host derived it from what the runner reported, never from its exit code alone: the outcome, whether the runner exited, was killed or never started, the limits it ran under, and what the audit of its changes found. A tool's run's outcome holds only the outcome, succeeded, failed, cancelled, or could-not-start with its error (a reference resolved to a value its tool input refuses): it has no ending. |
| `recording` | object (A run event wasn't recorded) or object (A notice wasn't recorded) | No | What wasn't recorded first, and why: the first run event, by its seq, or a notice troupe raised for the run, by its code. Absent: recording didn't fail. |
| `changes` | object | No | What a worktree run changed, captured when it ended. Present exactly when the run's workspace was a worktree. |
| `commit` | string | No | The commit troupe done took as a person's step's work, from its --commit: its full id. Absent: any other run, or a person's step done with no commit, whose branch stayed at its first commit, or that ended any other way. |
| `output` | object | No | A tool's run's output: each output its tool declares, as a typed or shaped value. Present exactly when a tool's run succeeded; a person's step, which succeeds with its changes, has none. |

### Run.Exited

The payload of a run's exit (topic troupe.core.runs.aggregate:Run.Exited): the exit its step took, recorded in the same batch as the run's end, Run.Ended, and only then. done: the run succeeded; failed: it failed, crashed or couldn't start, or its agent ended without the exit it had to choose; timeout: its time limit ran out, or its question's or wait-for's deadline failed the step. A cancelled run records none. Field names are as recorded.

| Field | Holds | Always there | What it is |
|---|---|---|---|
| `lineage` | object (Lineage) | Yes | Where the event came from: who chose the exit, the run's agent, the person who answered its question, the person who did its step with troupe done, or troupe for failed and timeout. It names the performance the run is a step of. |
| `timestamp` | object (Library timestamp) | Yes | When the event-sourcing library created the event, as its transcoder writes a datetime. |
| `exit` | string | Yes | An exit a step took, by its name: one its step declares, chosen by its agent with Finish, by the person who did it with troupe done, or by the answer to its question, done when the step has that single exit, or failed or timeout, which every step has. |
| `reason` | string | No | Why the step took this exit: for an exit its agent chose, Finish's reason; for failed, the error code of the run's end, exit-not-chosen when its agent ended without choosing one of several exits, its outcome when it has none, or visit-limit when the step its exit routed to had had its visit limit's runs. Absent: an exit that needs none. |
| `role` | string | No | The role the step was taken as, when its performer is a role: one an agent holds, which ran that agent, or one no agent holds, which made it a person's step. Absent: its performer is an actor, or it runs a tool. |
| `holder` | boolean | No | Whether the one who took the exit held the role: true for the agent that holds it, for a person who holds it, for anyone when no people are configured, and for troupe when it took failed or timeout; false for a person who did it with --override. Present exactly when role is. |
| `visitLimit` | object (Visit limit) | No | The stop when the step the run's exit routed to had had its visit limit's runs, so it didn't run again and the run exits failed instead: that step, the visit that didn't run, the limit, and the exit the run chose. Present exactly when the reason is visit-limit. |

### Run.LandingConflicted

The payload of a landing that conflicted (topic troupe.core.runs.aggregate:Run.LandingConflicted): at its flow's landing, troupe's check found that the work so far, held by this run, doesn't apply cleanly to the working tree, so it changed no file and kept the worktrees. Recorded by troupe itself. It's the open cue: the performance waits until a person accepts the work (once it applies) or discards it. At most one, after the run's end and before any settle.

| Field | Holds | Always there | What it is |
|---|---|---|---|
| `lineage` | object (Lineage) | Yes | Where the event came from. It names the performance the run is a step of. |
| `timestamp` | object (Library timestamp) | Yes | When the event-sourcing library created the event, as its transcoder writes a datetime. |
| `files` | list of string | Yes | The files whose part of the diff doesn't apply to the working tree, relative to the theatre. |
| `role` | string | Yes | The role the cue is for: director, until the built-in role goes (#900). |

### Run.Noticed

The payload of one notice troupe raised for a run (topic troupe.core.runs.aggregate:Run.Noticed), kept in the run's stream in the order troupe raised it among the run's events, so status and logs show it after the run. Recorded by the person's command, between the run's start and its end; a notice raised before the start is recorded straight after it.

| Field | Holds | Always there | What it is |
|---|---|---|---|
| `lineage` | object (Lineage) | Yes | Where the event came from. It names the performance the run is a step of. |
| `timestamp` | object (Library timestamp) | Yes | When the event-sourcing library created the event, as its transcoder writes a datetime. |
| `notice` | object (Notice fields) | Yes | The notice as troupe raised it and sent it live, with the run's credential masked. |

### Run.Observed

The payload of troupe seeing, through a source, whether a pull request has reached the transition a wait-for waits on (topic troupe.core.runs.aggregate:Run.Observed). Recorded for each answer the source gives: when a wait-for step starts or an agent calls it (before the pause, or before the end when it has already happened) and on each troupe resume. Its lineage's actor is the source's system actor, <source>@<host>, inside the command of the person whose perform or resume made the check. Status and logs read it, so neither asks the source.

| Field | Holds | Always there | What it is |
|---|---|---|---|
| `lineage` | object (Lineage) | Yes | Where the event came from. It names the performance the run is a step of, and the source's system actor. |
| `timestamp` | object (Library timestamp) | Yes | When the event-sourcing library created the event, as its transcoder writes a datetime. |
| `source` | string | Yes | The source asked, by the name troupe knows it by, such as github. |
| `subject` | object (Resolved subject) | Yes | The pull request, as the source resolved it. |
| `transition` | one of `"opened"`, `"ready"`, `"blocked"`, `"merged"`, `"closed"` | Yes | The transition waited for. |
| `outcome` | one of `"reached"`, `"not-yet"` | Yes | reached: the transition has happened, and event says when and who by; not-yet: it hasn't. |
| `state` | object (State) | Yes | The pull request as the source saw it, and when. |
| `event` | object | No | The transition, when it was reached: when the host says it happened, and who did it. Present exactly when outcome is reached. |

### Run.Paused

The payload of a run pausing (topic troupe.core.runs.aggregate:Run.Paused): the run stops with no end, and waits for its cue. A tool's run pauses at most once, with troupe's lineage. An actor's run pauses when its agent calls a pausing tool mid-step, any number of times, one at a time, with the agent's lineage: the pause names the call, the conversation the runner wrote, what the part of the run before it used, and for a worktree run the trees its changes are taken from.

| Field | Holds | Always there | What it is |
|---|---|---|---|
| `lineage` | object (Lineage) | Yes | Where the event came from. It names the performance the run is a step of. |
| `timestamp` | object (Library timestamp) | Yes | When troupe received the paused result: the instant the call was recorded, from which a wait's cue is due. |
| `cue` | object (Time cue) or object (Answer cue) or object (Event cue) or object (Step cue) | Yes | What the run waits for: for an actor's run, the time its pausing tool's call waits for, or the answer to the question its agent asked; for a person's step, the person. |
| `call` | object | No | The pausing tool's call an actor's run paused on. Absent: the run is a tool's. |
| `conversation` | string | No | The artifact reference of the conversation an actor's runner wrote, which carrying the run on gives it back. Present exactly when call is. |
| `part` | object (Run part) | No | What the actor's runner process before the pause used. Present exactly when call is. |
| `workspace` | object | No | An actor's worktree run's trees, as its VCS names them, which its changes and audit are taken from: kept so a later process can carry the run on in the same worktree. Absent: the run is a tool's, or in the theatre. |
| `scratch` | string | No | The absolute path of the run's scratch directory, kept while it waits: carrying it on runs in it again, and discarding it removes it. Absent: the run is a tool's. |
| `expected` | object | No | An actor's run's expected files (its effect check's paths, as configured) that existed at the run's start, each with its sha256 in hex; one it leaves out didn't exist then. Taken once, at the run's first part, so a file written before a pause counts as made or changed at its end. Absent: the run is a tool's, or expects no files. |

### Run.Reported

The payload of one run event (topic troupe.core.runs.aggregate:Run.Reported): the runner's seq, and the event as troupe received it, or the oversized event troupe wrote in its place.

| Field | Holds | Always there | What it is |
|---|---|---|---|
| `lineage` | object (Lineage) | Yes | Where the event came from. It names the performance the run is a step of. |
| `timestamp` | object (Library timestamp) | Yes | When the event-sourcing library created the event, as its transcoder writes a datetime. |
| `seq` | integer | Yes | The runner's number for the event, counting from 0. Each run event is recorded in seq order, and one that isn't the next is refused. |
| `event` | object (init) or object (turn) or object (tool_call) or object (tool_result) or object (retry) or object (context) or object (log) or object (served_model) or object (result) or object (oversized) | Yes | A run event, or the oversized event troupe writes in place of one larger than the maximum event size. |

### Run.Resumed

The payload of a paused run carried on (topic troupe.core.runs.aggregate:Run.Resumed). Its lineage names the person who resumed it, with their reason when they gave one. A tool's run's is recorded in one batch with the run's end, at most once; an actor's run's before its next part runs, once after each pause troupe resume carries on (an answer to its agent's question records Run.Answered instead). Only after a pause.

| Field | Holds | Always there | What it is |
|---|---|---|---|
| `lineage` | object (Lineage) | Yes | Where the event came from. It names the performance the run is a step of. |
| `timestamp` | object (Library timestamp) | Yes | When the event-sourcing library created the event, as its transcoder writes a datetime. |
| `early` | boolean | Yes | Whether it was cut short (troupe resume --now) before its cue was due. |

### Run.Started

The payload of a run's first event (topic troupe.core.runs.aggregate:Run.Started): who and what the run is, an actor's, a tool's or a person's step, recorded before its workspace is made and its runner starts, once every check that can refuse it has passed. Field names are as recorded.

| Field | Holds | Always there | What it is |
|---|---|---|---|
| `lineage` | object (Lineage) | Yes | Where the event came from. It names the performance the run is a step of. |
| `timestamp` | object (Library timestamp) | Yes | When the event-sourcing library created the event, as its transcoder writes a datetime. |
| `originator_topic` | `"troupe.core.runs.aggregate:Run"` | Yes | The event-sourcing library's name for the aggregate the stream holds. |
| `run_id` | string | Yes | Chosen by troupe for each run attempt: a UUID in canonical lowercase form. |
| `actor` | string | No | The actor the run is of. Absent: the run is a tool's, or a person's step. |
| `runner_requested` | string | No | The runner the actor's config asked for. Absent: the run is a tool's, or a person's step. |
| `stage` | object | No | The stage's admission of the run. Absent: the run is a tool's, or a person's step. |
| `effect_check` | object | No | How the run's changes are audited against the actor's declared effects. Absent: the run is a tool's, or a person's step, whose changes aren't checked against declared effects. |
| `direction` | string | No | The artifact reference of the run's direction: what the actor, or the person doing the step, was asked to do. Absent: the run is a tool's. |
| `config` | list of string | Yes | The config version the run used: the ids of the config stream's heads, sorted. Working out config at that version gives the actor's runner, options, effect check and character. |
| `workspace` | object (In the theatre) or object (In its own worktree) or object (In its own worktree, on a branch) | No | Where the run works: an actor's workspace, or a person's step's worktree on its branch. Absent: the run is a tool's. |
| `on_context_full` | object | No | What the run does when its engine's context fills, as troupe resolved it when the run started, and where that came from: actor when the actor's onContextFull set it, policy when the compaction policy (all or none) decided it, default otherwise. Absent: the run is a tool's, or a person's step. |
| `passthrough` | object | No | The environment variables the run passes through to its runner and tools, by name, as troupe resolved them when the run started: never a value. Present exactly when the run is an actor's. |
| `limits` | object | No | Every limit the run is held to, as troupe resolved them when the run started, each with where it came from; every later part of the run runs under these. Absent: the run is a tool's, or a person's step. |
| `step` | string | Yes | The run's step in its performance, by the step's id: the flow's step id, or for an actor's performance the actor's name. |
| `seq` | integer | Yes | The run's place in the order its performance's runs started, counting from 1: always 1 for an actor's performance. |
| `came_from` | object | No | The run before this one in its performance and the exit it took, which routed here. Absent: the run is its performance's first. |
| `runtime` | object (Resolved runtime) | No | The runtime the run talked to, as troupe resolved it when the run started, each value with its source: the model is always resolved, and a credential is named by its variable, never its value. Absent: the actor named no runtime. |
| `tool` | object (Tool) | No | A tool's run: the tool and its inputs, each a typed value. Absent: the run is an actor's. |
| `person` | object (Person) | No | A person's step: the role whose holders do it. Absent: the run is an actor's or a tool's. |

### Run.WorktreeMade

The payload of a worktree run's second event (topic troupe.core.runs.aggregate:Run.WorktreeMade): its worktree, named by the run's start, is made and filled, and the runner hasn't started yet. Recorded by the person's command, which made it. Absent from a run: its worktree wasn't made.

| Field | Holds | Always there | What it is |
|---|---|---|---|
| `lineage` | object (Lineage) | Yes | Where the event came from. It names the performance the run is a step of. |
| `timestamp` | object (Library timestamp) | Yes | When the event-sourcing library created the event, as its transcoder writes a datetime. |
| `clones` | list of one of `"clonefile"`, `"ficlone"`, `"copyfile2"`, `"copy"`, `"symlink"` | Yes | The clone mechanisms used for the files that matched HEAD, sorted. Empty: every file was checked out. |
| `base` | string | No | A person's step's branch's first commit: the theatre's HEAD, or troupe's commit of the work so far on it. Absent: the worktree is an actor's run's, made at the start's base. |

### Lineage

Where an event came from: who made it, through what, when, why, as part of which command and in reaction to what, with whose approval, and in what version-control state. Every event troupe records carries it. It is left out of the event's content hash, so two clones that make the same change agree on the event's id.

| Field | Holds | Always there | What it is |
|---|---|---|---|
| `actor` | object or object (System actor) | Yes | Who made the event: a person or an agent resolved through an identity source, troupe itself (system), or, where nobody can be known, such as a hand edit to a file, an explicit unknown. Never null. |
| `via` | one of `"cli"`, `"file"`, `"runner"`, `"server"` | Yes | The surface the event came through. A closed set: a new surface is a schema change. |
| `at` | string | Yes | When troupe recorded the event, in UTC. |
| `reason` | string | No | Why, in the actor's words. Absent: none was given. |
| `change` | string | Yes | The correlation id: minted by the command that started this, and carried by every event that follows from it, reactions included. |
| `cause` | object | Yes | What made the event happen: the command that recorded it directly (its id is the change id), or the event it reacts to. Never null. |
| `approvals` | list of object (Exit approval) or object (troupe's landing check) | Yes | Who approved the event, and in which role: on the event that lands a flow's work, every exit chosen on its path and troupe's landing check. Empty on every other event. |
| `vcs` | object (Version-control state) | Yes | The state the event was made in. |
| `stage` | object | No | Absent: the event was recorded outside a stage, such as by a person's command. |
| `performance` | string | No | The performance the event belongs to: every event in a performance's stream or a run's stream names one, whoever recorded it. Absent: the event isn't part of any performance, such as a config change. Each event's own schema says which. |
<!-- end generated: events -->
