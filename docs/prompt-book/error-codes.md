---
title: Error codes
description: Every error code troupe can return, with its exit code, what it means and what its details hold.
status: written
prerelease: false
---

When troupe refuses something or something fails, it reports an **error**. Each has these parts:

- **`code`**: a stable name for what happened, such as `lock.timeout`. Each surface (the CLI, the run server, a UI)
  shows the error in its own words; the code is how a script, or you, tells which one it is.
- **`problem`**: what went wrong this time, in words written for it, with the names and values involved.
- **`fix`**: what to do about it.
- **`path`**, when a file or directory is involved.
- **`details`**: the values a script needs, as structured data.

The CLI prints the problem and the fix on standard error ([Errors](cli.md#errors)), and exits with the code's exit
code ([Exit codes](cli.md#exit-codes)). While troupe works it can also tell you something without failing: those are
[notices](notice-codes.md), which have the same parts.

Each code's meaning says what the code identifies, whatever a particular problem text says. Its details list each
field's name and kind, marked optional when it can be absent; what each field means is in the family's schema,
linked under its heading. The whole shape is in
[`error.schema.json`](https://github.com/troupe-run/troupe/blob/main/protocol/schemas/error.schema.json).

## The codes

The codes are grouped by family: the part of the code before the dot.

<!-- generated: error-codes (from troupe.core.error_codes.CODES and protocol/schemas/error/; regenerate with `uv run scripts/docs_reference.py`) -->
### actor

Details schema: [`error/actor.schema.json`](https://github.com/troupe-run/troupe/blob/main/protocol/schemas/error/actor.schema.json).

| Code | Exit code | Meaning | Details |
|---|---|---|---|
| `actor.cannot-pause` | 1 (`FAILURE`) | An actor is offered pausing tools mid-step, but its runner can't pause a run and carry it on. | `actor` (string); `runner` (string); `tools` (list of string); `step` (string, optional) |

### artifact

Details schema: [`error/artifact.schema.json`](https://github.com/troupe-run/troupe/blob/main/protocol/schemas/error/artifact.schema.json).

| Code | Exit code | Meaning | Details |
|---|---|---|---|
| `artifact.corrupt` | 1 (`FAILURE`) | A stored artifact's bytes have changed since it was stored, so they no longer match its hash. | `ref` (string); `actual` (string) |
| `artifact.missing` | 1 (`FAILURE`) | An artifact a reference names isn't in this artifact store. | `ref` (string) |
| `artifact.unknown-store` | 1 (`FAILURE`) | No artifact store with the configured name is installed. | `store` (string); `installed` (list of string) |
| `artifact.write-failed` | 1 (`FAILURE`) | troupe couldn't store an artifact in the artifact store. | None |

### cli

Details schema: [`error/cli.schema.json`](https://github.com/troupe-run/troupe/blob/main/protocol/schemas/error/cli.schema.json).

| Code | Exit code | Meaning | Details |
|---|---|---|---|
| `cli.removed` | 2 (`USAGE`) | A command troupe had before 0.8.0 was given: it's gone, and the refusal names what replaced it. | `command` (one of `"approve"`, `"reject"`) |

### client

Details schema: [`error/client.schema.json`](https://github.com/troupe-run/troupe/blob/main/protocol/schemas/error/client.schema.json).

| Code | Exit code | Meaning | Details |
|---|---|---|---|
| `client.invalid-request` | 2 (`USAGE`) | A request sent to troupe doesn't match the schema for its command or query. | `method` (string); `reason` (string) |
| `client.unknown-method` | 2 (`USAGE`) | A request asked troupe for a command or query it doesn't offer. | `method` (string); `known` (list of string) |

### clone

Details schema: [`error/clone.schema.json`](https://github.com/troupe-run/troupe/blob/main/protocol/schemas/error/clone.schema.json).

| Code | Exit code | Meaning | Details |
|---|---|---|---|
| `clone.failed` | 1 (`FAILURE`) | troupe couldn't copy a file to its destination, or the destination already exists. | `source` (string); `destination` (string); `reason` (string) |

### command

Details schema: [`error/command.schema.json`](https://github.com/troupe-run/troupe/blob/main/protocol/schemas/error/command.schema.json).

| Code | Exit code | Meaning | Details |
|---|---|---|---|
| `command.not-found` | 1 (`FAILURE`) | A command troupe needed to run wasn't found on the path. | `command` (string) |
| `command.output-too-large` | 1 (`FAILURE`) | A command troupe ran wrote more output than its limit allows, so it was stopped. | `command` (string); `limitBytes` (integer) |
| `command.timeout` | 1 (`FAILURE`) | A command troupe ran was still running at its timeout, so it and every process it started were stopped. | `command` (string); `timeoutSeconds` (number) |

### config

Details schema: [`error/config.schema.json`](https://github.com/troupe-run/troupe/blob/main/protocol/schemas/error/config.schema.json).

| Code | Exit code | Meaning | Details |
|---|---|---|---|
| `config.conflict` | 1 (`FAILURE`) | Branches' config changes conflict, so config can't be used until they're resolved. | `conflicts` (list of object) |
| `config.file-changing` | 1 (`FAILURE`) | A config file changed while troupe was reading or writing it, so nothing was recorded. | `file` (string) |
| `config.file-invalid` | 1 (`FAILURE`) | A config file under .troupe/ can't be read as config, so nothing from any config file was recorded. | `file` (string); `rule` (one of `"empty"`, `"not-utf-8"`, `"syntax"`, `"duplicate-key"`, `"anchor"`, `"tag"`, `"merge-key"`, `"not-a-mapping"`, `"key-not-text"`, `"null"`, `"not-json"`, `"schema-url"`, `"invalid"`); `line` (integer, optional); `column` (integer, optional); `path` (list of string, optional) |
| `config.file-not-troupes` | 1 (`FAILURE`) | A config file troupe would replace isn't a version troupe wrote, or git merged it, so troupe won't replace it unasked. | `paths` (list of string) |
| `config.invalid` | 1 (`FAILURE`) | A config change, or a value given for one, would break one of config's rules, or a command named a runtime config doesn't have. | `path` (list of string); `rule` (string); `line` (integer, optional); `column` (integer, optional) |
| `config.local-malformed` | 1 (`FAILURE`) | This clone's record of the config files troupe wrote has a malformed line. | None |
| `config.move-ambiguous` | 1 (`FAILURE`) | Config files were moved by hand, and troupe can't tell which old name became which new one. | `files` (list of string) |
| `config.move-built-in` | 1 (`FAILURE`) | `troupe config mv` names one of troupe's built-in runtimes, or the built-in role director, which is never renamed to or from. | `path` (list of string); `from` (list of string); `runtime` (string, optional); `role` (string, optional) |
| `config.move-not-entity` | 1 (`FAILURE`) | `troupe config mv` was given something other than a whole actor, runtime, flow, role or person, or would change its kind. | `path` (list of string); `from` (list of string); `rule` (string) |
| `config.move-source-missing` | 1 (`FAILURE`) | `troupe config mv` names an actor, runtime, flow, role or person that isn't in config. | `path` (list of string); `from` (list of string) |
| `config.move-target-exists` | 1 (`FAILURE`) | `troupe config mv` would rename to a name config already has. | `path` (list of string); `from` (list of string) |
| `config.no-round-trip` | 1 (`FAILURE`) | `troupe config drop` or `troupe config keep` named a change that put no config file back to what it was. | `change` (string) |
| `config.not-resolvable` | 2 (`USAGE`) | `troupe config get --resolved` was given a path other than runtimes or one runtime, and only runtimes have resolved values. | `path` (list of string) |
| `config.path-malformed` | 2 (`USAGE`) | A config path typed in a command can't be read as a path. | `text` (string); `offset` (integer); `rule` (string) |
| `config.round-trip-kept` | 1 (`FAILURE`) | `troupe config drop` can't remove the changes of an abandoned config edit, so they stay in history. | `change` (string); `reason` (one of `"changes-more"`, `"built-on"`, `"run"`, `"committed"`, `"shares-segment"`); `blocker` (string, optional) |
| `config.unknown-actor` | 1 (`FAILURE`) | Config has no actor, or flow for `troupe perform`, of the name given. | `actor` (string); `known` (list of string); `renamedTo` (string, optional) |
| `config.unknown-file` | 1 (`FAILURE`) | A file under .troupe/ is named like no kind of config file, so troupe doesn't know what it is. | `paths` (list of string) |
| `config.version-unknown` | 1 (`FAILURE`) | A command needed config as it was at a recorded version, such as a waiting flow's start, that isn't on this branch. | `heads` (list of string); `missing` (list of string) |
| `config.write-back-failed` | 1 (`FAILURE`) | troupe couldn't write a change into a config file without changing what else the file says, so nothing was written or recorded. | `file` (string) |

### effects

Details schema: [`error/effects.schema.json`](https://github.com/troupe-run/troupe/blob/main/protocol/schemas/error/effects.schema.json).

| Code | Exit code | Meaning | Details |
|---|---|---|---|
| `effects.audit-failed` | 1 (`FAILURE`) | troupe couldn't read a run's workspace to check its changes against its actor's declared effects. | `error` (object (Error fields)) |
| `effects.check-failed` | 1 (`FAILURE`) | A run's effect check failed in more than one way, and each failure is listed. | `errors` (list of object (Error fields)) |
| `effects.outside-declared` | 1 (`FAILURE`) | A run reported success but changed files its actor's declared effects don't allow. | `actor` (string); `changes` (list of object (Change outside the declaration)) |

### environment

Details schema: [`error/environment.schema.json`](https://github.com/troupe-run/troupe/blob/main/protocol/schemas/error/environment.schema.json).

| Code | Exit code | Meaning | Details |
|---|---|---|---|
| `environment.policy-invalid` | 1 (`FAILURE`) | An environment variable was to be passed in a way its environment policy doesn't allow, such as by widening the policy. | `name` (string); `reason` (string) |
| `environment.zone-unknown` | 1 (`FAILURE`) | troupe can't name this machine's time zone, or TZ isn't an IANA zone name, so it can't read times and dates in it. | `reason` (one of `"tz-not-a-zone"`, `"not-found"`); `tz` (string, optional) |

### events

Details schema: [`error/events.schema.json`](https://github.com/troupe-run/troupe/blob/main/protocol/schemas/error/events.schema.json).

| Code | Exit code | Meaning | Details |
|---|---|---|---|
| `events.cause-unknown` | 1 (`FAILURE`) | An event names as its cause an event that isn't recorded here, or one that carries no change to continue. | `cause` (string) |
| `events.history-not-here` | 1 (`FAILURE`) | Events would continue a history whose earlier events aren't on this branch, so recording them would start a second history. | `what` (one of `"stream"`, `"performance"`); `id` (string); `segment` (string, optional); `branch` (string, optional); `visibleVersion` (integer, optional); `batchVersion` (integer, optional) |
| `events.lineage-invalid` | 1 (`FAILURE`) | troupe tried to record an event whose lineage (who, how, when, and why) is incomplete or inconsistent. | `problem` (string) Or: `cause` (string); `change` (string) |
| `events.malformed-record` | 1 (`FAILURE`) | A line in an event file under .troupe/events/, or in troupe's local files under .troupe/local/, isn't a valid record. | `line` (integer); `reason` (string) |
| `events.missing-parent` | 1 (`FAILURE`) | An event in .troupe/events/ follows an event that isn't there, because its file was removed or is only on another branch. | `line` (integer); `event` (string); `missingParent` (string); `onlyIn` (list of string) |
| `events.not-droppable` | 1 (`FAILURE`) | Events a drop names can't be removed whole, for instance because they're committed, share a file, or a later event follows them. | `reason` (one of `"committed"`, `"shares-segment"`, `"parent"`, `"unknown-event"`, `"remove-failed"`); `segments` (list of string); `event` (string, optional) |
| `events.required-missing` | 1 (`FAILURE`) | Events a command depends on were dropped, or their file removed, after the command read them, so nothing was recorded. | `missing` (list of string) |
| `events.settle-incomplete` | 1 (`FAILURE`) | An event meant to settle a forked history doesn't name exactly the fork's current ends, or the history isn't forked. | `stream` (string); `heads` (list of string); `leftOut` (list of string); `unknown` (list of string) |
| `events.stream-forked` | 1 (`FAILURE`) | A run's or performance's history was added to on two branches that were then merged, and troupe can't pick one end to carry on from. | `stream` (string); `heads` (list of object) |
| `events.subscription-not-stopped` | 1 (`FAILURE`) | A watch on the event store was stopped, but it was still running afterwards, so troupe can't be sure the store is quiet. | `waitedSeconds` (number); `limitSeconds` (number) |
| `events.unknown-format` | 1 (`FAILURE`) | An event file was written in a record format this troupe doesn't read, by an older or newer troupe. | `line` (integer); `format` (string) |
| `events.unknown-store` | 1 (`FAILURE`) | The event store troupe was asked to open isn't installed. | `store` (string); `installed` (list of string) |
| `events.version-conflict` | 1 (`FAILURE`) | Another change was recorded on the same stream first, so this one, based on older state, wasn't recorded. | `reason` (string) |

### identity

Details schema: [`error/identity.schema.json`](https://github.com/troupe-run/troupe/blob/main/protocol/schemas/error/identity.schema.json).

| Code | Exit code | Meaning | Details |
|---|---|---|---|
| `identity.ambiguous` | 1 (`FAILURE`) | The version control configuration holds more than one identity, so troupe can't tell which one is acting. | `source` (`"vcs"`); `adapter` (string); `values` (list of string) |
| `identity.invalid-override` | 1 (`FAILURE`) | TROUPE_ACTOR is set to a value that isn't an identity troupe can use. | `source` (`"env"`); `variable` (string); `value` (string) |
| `identity.unknown-source` | 1 (`FAILURE`) | The identity chain names an identity source that isn't installed. | `unknown` (list of string); `installed` (list of string); `chain` (list of string) |
| `identity.unresolved` | 1 (`FAILURE`) | troupe couldn't work out who is acting, because no identity source had an answer. | `tried` (list of string) |

### internal

Details schema: [`error/internal.schema.json`](https://github.com/troupe-run/troupe/blob/main/protocol/schemas/error/internal.schema.json).

| Code | Exit code | Meaning | Details |
|---|---|---|---|
| `internal.unexpected` | 1 (`FAILURE`) | troupe has hit a fault in itself that it didn't expect, which is a bug in troupe. | None |

### lock

Details schema: [`error/lock.schema.json`](https://github.com/troupe-run/troupe/blob/main/protocol/schemas/error/lock.schema.json).

| Code | Exit code | Meaning | Details |
|---|---|---|---|
| `lock.already-held` | 1 (`FAILURE`) | A troupe command tried to take a directory lock it already holds, which is a bug in troupe. | None |
| `lock.timeout` | 1 (`FAILURE`) | troupe gave up waiting for another troupe process to release its lock on a directory. | `waitedSeconds` (number) |

### performance

Details schema: [`error/performance.schema.json`](https://github.com/troupe-run/troupe/blob/main/protocol/schemas/error/performance.schema.json).

| Code | Exit code | Meaning | Details |
|---|---|---|---|
| `performance.asking` | 1 (`FAILURE`) | A performance waits for an answer to its question, so resume can't carry it on: it needs answering, or its deadline to pass. | `performance` (string); `run` (string); `until` (string, optional) |
| `performance.cannot-cut-short` | 1 (`FAILURE`) | A performance paused on a wait-for, or waiting for a person to do a step, can't be cut short with --now: only troupe seeing the transition carries a wait-for on, and only troupe done or its deadline ends a person's step. | `performance` (string); `run` (string) |
| `performance.elsewhere` | 1 (`FAILURE`) | A performance was run, or carried on, in another clone or worktree, so only that one can answer or settle it. | `performance` (string) |
| `performance.input-refused` | 2 (`USAGE`) | An input given to perform is unknown, missing, repeated or of the wrong type, or was given to an actor, so nothing was recorded. | `flow` (string); `input` (string); `type` (string, optional); `step` (string, optional); `problem` (string); `valid` (string) |
| `performance.lock-held` | 1 (`FAILURE`) | A performance's lock is still held, though the process that held it has ended. | `performance` (string) |
| `performance.not-asking` | 1 (`FAILURE`) | A performance has no open question to show or answer, including one already answered. | `performance` (string) |
| `performance.not-due` | 1 (`FAILURE`) | A paused performance's time to resume hasn't come yet. | `performance` (string); `run` (string); `until` (string, optional) |
| `performance.not-paused` | 1 (`FAILURE`) | A performance asked to resume isn't paused. | `performance` (string) |
| `performance.out-of-sequence` | 1 (`FAILURE`) | A performance's recorded history is out of order or incomplete, such as runs recorded without its start, so nothing more was recorded. | `performance` (string) |
| `performance.recorded-before` | 1 (`FAILURE`) | A performance was recorded by troupe before 0.8.0, which can't carry it on or settle it: only troupe discard ends it. | `performance` (string) |
| `performance.runner-lacks-step-tools` | 1 (`FAILURE`) | An actor declares outputs, or performs a step of several exits, but its runner doesn't offer the step tools its agent sets them or chooses an exit with. | `actor` (string); `runner` (string); `step` (string, optional) |
| `performance.running` | 1 (`FAILURE`) | A performance is in use: a perform, resume or answer is driving it, or another accept or discard is settling it. | `performance` (string) |
| `performance.settled-whole` | 1 (`FAILURE`) | A run is one step of a multi-step flow, whose work is settled only as a whole, through its performance. | `performance` (string); `run` (string); `runs` (list of string) |
| `performance.split` | 1 (`FAILURE`) | A performance's history was carried on in branches that were merged, and troupe picks none of what they left. | `performance` (string); `outcome` (one of `"completed"`, `"failed"`, `"timed-out"`, `"stopped"`, `"rejected"`, `"cancelled"`, optional); `ends` (list of object (A performance's end, one of several), optional); `open` (list of object (A run a split performance's branches left open)) |
| `performance.still-waiting` | 1 (`FAILURE`) | A performance paused on a wait-for is still waiting: its source says the pull request hasn't made the transition yet. | `performance` (string); `run` (string); `source` (string); `pr` (integer); `repo` (string); `transition` (one of `"opened"`, `"ready"`, `"blocked"`, `"merged"`, `"closed"`); `status` (one of `"draft"`, `"open"`, `"merged"`, `"closed"`); `observedAt` (string) |
| `performance.timeout-refused` | 2 (`USAGE`) | perform's --timeout value is malformed, so nothing was performed. | `problem` (string); `valid` (string) |
| `performance.waiting` | 1 (`FAILURE`) | A performance is paused, waiting for an answer, or waiting for a person to do a step, so its work can't be accepted until the flow ends. | `performance` (string); `run` (string); `until` (string, optional) |

### policy

Details schema: [`error/policy.schema.json`](https://github.com/troupe-run/troupe/blob/main/protocol/schemas/error/policy.schema.json).

| Code | Exit code | Meaning | Details |
|---|---|---|---|
| `policy.compaction-forbidden` | 1 (`FAILURE`) | An actor asks to compact its context when it fills, and the compaction policy forbids it. | `actor` (string); `variable` (string) |
| `policy.invalid-value` | 1 (`FAILURE`) | A policy variable is set to a value its policy doesn't accept. | `variable` (string); `value` (string); `accepted` (list of string) |
| `policy.limit-exceeded` | 1 (`FAILURE`) | A run limit someone set is beyond the ceiling policy allows, or turns off fail-fast where policy requires it. | `actor` (string); `setting` (string); `value` (string); `ceiling` (string); `variable` (string) |
| `policy.runner-env-forbidden` | 1 (`FAILURE`) | A run's pass-through list names a variable that policy doesn't allow passing to a runner. | `setBy` (string); `name` (string); `variable` (string); `pattern` (string, optional) |
| `policy.runner-env-unmasked` | 1 (`FAILURE`) | A run's pass-through list passes a variable unmasked, and policy forbids passing variables unmasked. | `setBy` (string); `name` (string); `variable` (string) |

### question

Details schema: [`error/question.schema.json`](https://github.com/troupe-run/troupe/blob/main/protocol/schemas/error/question.schema.json).

| Code | Exit code | Meaning | Details |
|---|---|---|---|
| `question.invalid-answer` | 1 (`FAILURE`) | An answer, or the recommendation taken as one, isn't a value the question's answer type takes. | `field` (string); `valid` (string) |
| `question.no-longer-fits` | 1 (`FAILURE`) | An agent's question stopped fitting its answer type between the runner's check and troupe's, as the day changed, so its run ended. | `field` (string); `valid` (string) |
| `question.no-recommendation` | 1 (`FAILURE`) | The recommended answer was asked for, but the question has no recommendation. | `performance` (string); `run` (string) |
| `question.not-a-holder` | 1 (`FAILURE`) | Someone other than a person, such as an agent, tried to answer a question for a role: for now, only a person can answer for one. | `role` (string); `kind` (one of `"agent"`) |
| `question.not-held` | 1 (`FAILURE`) | A person answered a question for a role they don't hold without --override: roles say whom to ask, and anyone may answer in their place, but they must say so. | `role` (string); `holders` (list of string) |

### replace

Details schema: [`error/replace.schema.json`](https://github.com/troupe-run/troupe/blob/main/protocol/schemas/error/replace.schema.json).

| Code | Exit code | Meaning | Details |
|---|---|---|---|
| `replace.failed` | 1 (`FAILURE`) | troupe couldn't write a file it was replacing. | None |
| `replace.in-use` | 1 (`FAILURE`) | troupe couldn't replace or read a file because another program kept it open. | `waitedSeconds` (number) |

### run

Details schema: [`error/run.schema.json`](https://github.com/troupe-run/troupe/blob/main/protocol/schemas/error/run.schema.json).

| Code | Exit code | Meaning | Details |
|---|---|---|---|
| `run.ambiguous-id` | 1 (`FAILURE`) | More than one run or performance has an id starting with the one given. | `run` (string); `matches` (list of string) |
| `run.authentication` | 1 (`FAILURE`) | A run's engine couldn't authenticate, so the run was stopped rather than left retrying. | None |
| `run.cannot-carry-on` | 1 (`FAILURE`) | A run paused mid-step can't be carried on, because its conversation, worktree or recorded limits are gone. | `run` (string); `missing` (list of one of `"conversation"`, `"worktree"`, `"baseline"`, `"ownBaseline"`, `"limits"`) |
| `run.changes-conflict` | 1 (`FAILURE`) | A run's diff doesn't apply cleanly to the theatre's working tree, so nothing was changed. | `run` (string); `diff` (string); `files` (list of string); `worktree` (string, optional) |
| `run.changes-settled` | 1 (`FAILURE`) | A run's changes were already accepted, discarded or taken on by the flow's next step, so they can't be settled again. | `run` (string); `settled` (one of `"went-on"`, `"accepted"`, `"discarded"`); `at` (string, optional) |
| `run.changes-uncaptured` | 1 (`FAILURE`) | A worktree run's changes weren't captured, because it was interrupted or capturing failed, so they can't be accepted. | `run` (string); `worktree` (string, optional); `error` (object (Error fields), optional) |
| `run.effect-missing` | 1 (`FAILURE`) | A run's runner reported success, but a file the run was expected to produce is missing or unchanged. | None |
| `run.error-result` | 1 (`FAILURE`) | A run's runner reported an error result, such as a refused credential, no quota or repeated rate limiting, so the run failed. | `reason` (one of `"authentication"`, `"quota"`, `"rate-limit"`, `"network"`, `"server"`, `"configuration"`, `"context-length"`, `"output-limit"`, `"refused"`, `"turn-limit"`, `"budget"`, `"cancelled"`, `"engine"`, `"runner"`, `"other"`); `notRetried` (one of `"side-effect"`, optional); `message` (string) |
| `run.limit-invalid` | 1 (`FAILURE`) | A run limit set for an actor is malformed, so the actor can't run. | `actor` (string); `setting` (string); `problem` (string); `valid` (string) |
| `run.no-changes` | 1 (`FAILURE`) | A worktree run changed nothing, so there's nothing to accept. | `run` (string); `worktree` (string, optional) |
| `run.not-a-worktree` | 1 (`FAILURE`) | A run has no work of its own to show, accept or discard: it worked in the theatre, or is a tool's run that changes no files. | `run` (string) |
| `run.not-ended` | 1 (`FAILURE`) | A run has no recorded end yet, so its changes aren't captured and can't be shown or settled. | `run` (string); `state` (one of `"running"`, `"interrupted"`, `"unfinished-elsewhere"`, `"paused"`, optional) |
| `run.not-found` | 1 (`FAILURE`) | No run or performance here has an id starting with the one given. | `run` (string) |
| `run.out-of-sequence` | 1 (`FAILURE`) | An event for a run came in an order its history doesn't allow, so nothing was recorded; it's a fault in troupe or a replay. | `run` (string); `seq` (integer, optional); `expected` (integer, optional) |
| `run.output-missing` | 1 (`FAILURE`) | A run's actor didn't set a required output, so the run failed. | `actor` (string); `output` (string); `type` (string) |
| `run.output-refused` | 1 (`FAILURE`) | A run ended with an output the actor doesn't declare, or whose value doesn't fit its type, so the run failed. | `actor` (string); `output` (string); `problem` (string); `valid` (string) |
| `run.recording-failed` | 1 (`FAILURE`) | A run's events couldn't be recorded, so the run was stopped and may show as interrupted. | `run` (string); `failedAt` (integer, optional); `notice` (string, optional); `error` (object (Error fields)); `endError` (object (Error fields), optional); `transcript` (string, optional); `transcriptFormat` (one of `"native"`, `"kinds"`, optional) |
| `run.reference-refused` | 1 (`FAILURE`) | A step's input refers to an earlier step's output that wasn't set or doesn't fit, so the step couldn't start. | `step` (string); `input` (string); `reference` (object (Input reference) or object (Step reference)); `problem` (string); `valid` (string) |
| `run.scratch-in-theatre` | 1 (`FAILURE`) | The directory where runs' scratch directories are made is inside the theatre, so troupe refuses to start the run. | `scratchRoot` (string) |
| `run.step-tools-unsupported` | 1 (`FAILURE`) | An actor declares outputs, or performs a step of several exits, but its runner didn't take the step-tools capability when the run started, so the run couldn't start. | `actor` (string); `runner` (string); `exits` (list of string, optional) |
| `run.timeout` | 1 (`FAILURE`) | A run was still going when it reached its time limit, so it was stopped. | `limitSeconds` (number); `source` (one of `"flag"`, `"step"`, `"actor"`, `"theatre"`, `"env"`, `"policy"`, `"default"`, `"caller"`); `setBy` (string, optional) |
| `run.transcript-too-large` | 1 (`FAILURE`) | A run's transcript passed its size limit, so the run was stopped and the transcript kept up to that point. | `limitBytes` (integer); `source` (one of `"flag"`, `"step"`, `"actor"`, `"theatre"`, `"env"`, `"policy"`, `"default"`, `"caller"`); `setBy` (string, optional) |
| `run.unclean-exit` | 1 (`FAILURE`) | A run's runner reported success or a pause but then exited with an error or had to be killed, so the run's state is uncertain. | `exitCode` (integer, optional); `ending` (one of `"exited"`, `"killed"`, `"never-started"`) |

### runner

Details schema: [`error/runner.schema.json`](https://github.com/troupe-run/troupe/blob/main/protocol/schemas/error/runner.schema.json).

| Code | Exit code | Meaning | Details |
|---|---|---|---|
| `runner.cannot-resume` | 1 (`FAILURE`) | A run offers pausing tools or carries a paused run on, but its runner doesn't accept resume. | `runner` (string) |
| `runner.crashed` | 1 (`FAILURE`) | A runner stopped without reporting a result. | `exitCode` (integer, optional); `ending` (one of `"exited"`, `"killed"`, `"never-started"`) |
| `runner.incompatible` | 1 (`FAILURE`) | A runner refused the handshake because it doesn't speak a protocol version troupe offers. | `runnerError` (object (Error fields) or object (an extension point, filled by the runner's options schema)) |
| `runner.not-installed` | 1 (`FAILURE`) | A runner troupe knows isn't installed here, because its package can't be found. | `runner` (string); `package` (string); `path` (list of string, optional); `extra` (string, optional) |
| `runner.protocol` | 1 (`FAILURE`) | A runner sent troupe something the runner contract doesn't allow, so its run crashed. | `line` (integer, optional); `limitBytes` (integer, optional) |
| `runner.start-failed` | 1 (`FAILURE`) | A runner couldn't be started, ended before answering, or refused the handshake or the run. | `command` (string, optional); `runnerError` (object (Error fields) or object (an extension point, filled by the runner's options schema), optional) |
| `runner.start-timeout` | 1 (`FAILURE`) | A runner didn't answer troupe's handshake within its start timeout. | `limitSeconds` (number); `source` (one of `"flag"`, `"step"`, `"actor"`, `"theatre"`, `"env"`, `"policy"`, `"default"`, `"caller"`); `setBy` (string, optional) |
| `runner.unknown` | 1 (`FAILURE`) | troupe doesn't know a runner by the name given. | `runner` (string); `known` (list of string) |

### runner-env

Details schema: [`error/runner-env.schema.json`](https://github.com/troupe-run/troupe/blob/main/protocol/schemas/error/runner-env.schema.json).

| Code | Exit code | Meaning | Details |
|---|---|---|---|
| `runner-env.credential` | 1 (`FAILURE`) | A run's pass-through list names the variable its runtime's credential is read from. | `setBy` (string); `name` (string); `runtime` (string) |
| `runner-env.duplicate` | 1 (`FAILURE`) | A run's pass-through list names one variable twice, as names ignore case on Windows. | `setBy` (string); `names` (list of string) |
| `runner-env.reserved` | 1 (`FAILURE`) | A run's pass-through list names one of troupe's own TROUPE_ variables, which never pass to a runner. | `setBy` (string); `name` (string) |
| `runner-env.too-short` | 1 (`FAILURE`) | A variable a run's pass-through list names holds a value too short for troupe to mask. | `setBy` (string); `name` (string); `length` (integer); `minimum` (integer) |

### runtime

Details schema: [`error/runtime.schema.json`](https://github.com/troupe-run/troupe/blob/main/protocol/schemas/error/runtime.schema.json).

| Code | Exit code | Meaning | Details |
|---|---|---|---|
| `runtime.credential-malformed` | 1 (`FAILURE`) | A run's credential holds a character a request header can't carry, such as a space or a line ending. | `runtime` (string); `variable` (string, optional); `namedBy` (string, optional) |
| `runtime.credential-too-short` | 1 (`FAILURE`) | A run's credential is too short for troupe to keep it out of what it records. | `runtime` (string); `variable` (string, optional); `namedBy` (string, optional); `minimumBytes` (integer) |
| `runtime.credential-unset` | 1 (`FAILURE`) | The variable a run's runtime reads its credential from isn't set. | `runtime` (string); `variable` (string, optional); `namedBy` (string, optional) |
| `runtime.insecure-endpoint` | 1 (`FAILURE`) | A run's runtime would send its credential over plain HTTP to a host that isn't this machine. | `runtime` (string); `endpoint` (string) |
| `runtime.invalid-value` | 1 (`FAILURE`) | A runtime variable is set to a value its field doesn't accept, such as an endpoint for a runtime that takes none. | `variable` (string); `accepted` (list of string) |
| `runtime.no-model` | 1 (`FAILURE`) | Nothing sets the model for an actor's runs on its runtime. | `runtime` (string); `actor` (string); `places` (list of string) |
| `runtime.unfit` | 1 (`FAILURE`) | An actor's runtime, as it resolves here, doesn't fit the actor's runner. | `actor` (string); `runner` (string); `runtime` (string); `reasons` (list of one of `"credential"`, `"endpoint-path"`, `"endpoint-no-path"`, `"endpoint-version"`, `"endpoint-missing"`, `"endpoint-unwanted"`, `"built-in"`); `from` (object); `fits` (list of string) |

### schemas

Details schema: [`error/schemas.schema.json`](https://github.com/troupe-run/troupe/blob/main/protocol/schemas/error/schemas.schema.json).

| Code | Exit code | Meaning | Details |
|---|---|---|---|
| `schemas.plugin-missing` | 1 (`FAILURE`) | A plugin's package isn't installed, or doesn't publish the schemas troupe needs from it. | `package` (string) |
| `schemas.protocol-version-invalid` | 1 (`FAILURE`) | troupe's own record of the protocol version it carries is missing, unreadable or holds something other than a version. | None |

### settings

Details schema: [`error/settings.schema.json`](https://github.com/troupe-run/troupe/blob/main/protocol/schemas/error/settings.schema.json).

| Code | Exit code | Meaning | Details |
|---|---|---|---|
| `settings.invalid-value` | 1 (`FAILURE`) | A setting variable is set to a value its setting doesn't accept. | `variable` (string); `value` (string); `accepted` (list of string) |

### source

Details schema: [`error/source.schema.json`](https://github.com/troupe-run/troupe/blob/main/protocol/schemas/error/source.schema.json).

| Code | Exit code | Meaning | Details |
|---|---|---|---|
| `source.credential-invalid` | 1 (`FAILURE`) | A source's credential, from its variable or the gh login, is too short or holds characters a request can't carry. | `source` (string); `from` (string) |
| `source.insecure-endpoint` | 1 (`FAILURE`) | A source with a credential would send it over plain HTTP to a machine other than this one. | `source` (string) |
| `source.invalid-value` | 1 (`FAILURE`) | A TROUPE_SOURCE_ variable is set to something its source setting doesn't accept. | `variable` (string); `accepted` (list of string) |
| `source.no-remote` | 1 (`FAILURE`) | A check names no repository, and the theatre's repository has no origin remote to take one from. | `remote` (string) |
| `source.not-installed` | 1 (`FAILURE`) | A source troupe knows can't be started, because its package or command isn't installed here. | `source` (string); `package` (string) |
| `source.protocol-violation` | 1 (`FAILURE`) | A source sent troupe something the source contract doesn't allow. | `source` (string) |
| `source.refused` | 1 (`FAILURE`) | A source answered a request with one of the source contract's errors. | `source` (string); `error` (object (Error fields)) |
| `source.timeout` | 1 (`FAILURE`) | A source, or gh fetching its credential, didn't answer within its time limit and was stopped. | `source` (string); `step` (one of `"gh"`, `"initialize"`, `"source/check"`, `"shutdown"`); `seconds` (number) |
| `source.unknown` | 1 (`FAILURE`) | A source was named that troupe doesn't know. | `source` (string); `known` (list of string) |

### stage

Details schema: [`error/stage.schema.json`](https://github.com/troupe-run/troupe/blob/main/protocol/schemas/error/stage.schema.json).

| Code | Exit code | Meaning | Details |
|---|---|---|---|
| `stage.effects-unenforced` | 1 (`FAILURE`) | The local stage can't enforce what an actor may touch, and policy doesn't allow running actors on it. | `stage` (string); `setting` (string); `source` (string); `variable` (string) |
| `stage.unknown` | 1 (`FAILURE`) | No stage with the given name is installed. | `stage` (string); `installed` (list of string) |

### step

Details schema: [`error/step.schema.json`](https://github.com/troupe-run/troupe/blob/main/protocol/schemas/error/step.schema.json).

| Code | Exit code | Meaning | Details |
|---|---|---|---|
| `step.already-done` | 1 (`FAILURE`) | troupe done named a person's step that's already done, or already took its timeout exit. | `step` (string); `run` (string); `exit` (string) |
| `step.branch-exists` | 1 (`FAILURE`) | The branch troupe makes for a person's step already exists. | `branch` (string) |
| `step.branch-moved` | 1 (`FAILURE`) | troupe done without --commit says the step changed nothing, and its branch has commits since it started. | `step` (string); `branch` (string); `commits` (integer) |
| `step.exit-needed` | 1 (`FAILURE`) | troupe done gave no --exit for a step with more than one way out. | `step` (string); `exits` (list of string) |
| `step.no-commit` | 1 (`FAILURE`) | troupe done's --commit names no commit git has. | `step` (string); `commit` (string) |
| `step.no-such-exit` | 1 (`FAILURE`) | troupe done's --exit isn't one of the step's exits. | `step` (string); `exits` (list of string); `exit` (string) |
| `step.not-a-person` | 1 (`FAILURE`) | Someone other than a person, such as an agent, ran troupe done: only a person does a person's step. | `step` (string); `role` (string); `kind` (one of `"agent"`) |
| `step.not-descended` | 1 (`FAILURE`) | troupe done's --commit isn't built on the commit the step's branch started at. | `step` (string); `commit` (string); `branch` (string) |
| `step.not-held` | 1 (`FAILURE`) | A person ran troupe done for a step whose role they don't hold, without --override. | `step` (string); `role` (string); `holders` (list of string) |
| `step.not-waiting` | 1 (`FAILURE`) | troupe done named a performance that isn't waiting for a person to do a step. | `performance` (string) |
| `step.uncommitted` | 1 (`FAILURE`) | troupe done without --commit says the step changed nothing, and its worktree has changes that aren't committed. | `step` (string); `files` (list of string) |
| `step.visit-limit` | 1 (`FAILURE`) | A person's troupe done chose an exit to a step that has had its visit limit's runs, without --override. | `step` (string); `visitLimit` (object (Visit limit)); `exits` (list of string) |

### theatre

Details schema: [`error/theatre.schema.json`](https://github.com/troupe-run/troupe/blob/main/protocol/schemas/error/theatre.schema.json).

| Code | Exit code | Meaning | Details |
|---|---|---|---|
| `theatre.exists` | 1 (`FAILURE`) | troupe init found a theatre already here or above, or a .troupe that isn't a directory in the way. | `theatre` (string); `directory` (boolean) |
| `theatre.not-found` | 1 (`FAILURE`) | There's no theatre here: no .troupe directory in this directory or any directory above it. | None |

### usage

Details schema: [`error/usage.schema.json`](https://github.com/troupe-run/troupe/blob/main/protocol/schemas/error/usage.schema.json).

| Code | Exit code | Meaning | Details |
|---|---|---|---|
| `usage.conflicting-options` | 2 (`USAGE`) | A command was given two options that can't be used together. | `command` (string); `options` (list of string) |
| `usage.dash-value` | 2 (`USAGE`) | A value starts with `-`, so it was read as an option rather than as the value meant. | `value` (string) |
| `usage.extra-argument` | 2 (`USAGE`) | A command was given more values than it takes. | `command` (string); `value` (string) |
| `usage.invalid` | 2 (`USAGE`) | A command line was refused as not valid, for a reason none of troupe's more specific usage codes names. | `command` (string) |
| `usage.invalid-value` | 2 (`USAGE`) | A command was given a value its argument or option can't take. | `command` (string); `argument` (string); `value` (string, optional) |
| `usage.missing-argument` | 2 (`USAGE`) | A command was given without an argument or subcommand it needs, or an option needs another option alongside it. | `command` (string); `argument` (string) |
| `usage.missing-one-of` | 2 (`USAGE`) | A command needs one of several options, and none of them was given. | `command` (string); `options` (list of string) |
| `usage.missing-value` | 2 (`USAGE`) | An option that takes a value was given without one. | `command` (string); `option` (string) |
| `usage.unknown-command` | 2 (`USAGE`) | A command or subcommand isn't one troupe has, or is empty, or `--` came before any command. | `command` (string); `suggestion` (string, optional) |
| `usage.unknown-flag` | 2 (`USAGE`) | An option isn't one troupe, or the command given, takes. | `flag` (string); `suggestion` (string, optional); `command` (string, optional) |

### vcs

Details schema: [`error/vcs.schema.json`](https://github.com/troupe-run/troupe/blob/main/protocol/schemas/error/vcs.schema.json).

| Code | Exit code | Meaning | Details |
|---|---|---|---|
| `vcs.failed` | 1 (`FAILURE`) | A version control operation troupe ran, such as a git command, failed or was refused. | `command` (string); `exitStatus` (integer) |
| `vcs.not-a-repository` | 1 (`FAILURE`) | A directory isn't in a version control repository, so troupe can't make a theatre there. | `directory` (string); `adapter` (string) |
| `vcs.short-name-undecided` | 1 (`FAILURE`) | git can't tell troupe the short name of an unborn branch, because other refs share its name. | `branch` (string); `name` (string); `refs` (list of string) |
| `vcs.unknown-adapter` | 1 (`FAILURE`) | No version control adapter with the configured name is installed. | `adapter` (string); `installed` (list of string) |
| `vcs.worktrees-unsupported` | 1 (`FAILURE`) | The theatre's version control adapter can't make worktrees, so a run can't work in one of its own. | `adapter` (string) |

### workspace

Details schema: [`error/workspace.schema.json`](https://github.com/troupe-run/troupe/blob/main/protocol/schemas/error/workspace.schema.json).

| Code | Exit code | Meaning | Details |
|---|---|---|---|
| `workspace.diff-too-large` | 1 (`FAILURE`) | A run's changes in its worktree make a diff larger than the limit, so they weren't captured. | `worktree` (string); `limitBytes` (integer) |
| `workspace.no-head` | 1 (`FAILURE`) | An actor that works in its own worktree, or a person's step, done on a branch troupe makes at HEAD, can't run because the theatre's repository has no commit yet. | `actor` (string, optional); `step` (string, optional) |
| `workspace.not-removed` | 1 (`FAILURE`) | A run's worktree directory couldn't be deleted, for instance because a program has a file in it open. | `worktree` (string); `reason` (string) |
<!-- end generated: error-codes -->
