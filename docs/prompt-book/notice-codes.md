---
title: Notice codes
description: Every notice code troupe can record, with what it means and what its details hold.
status: written
prerelease: false
---

While troupe works, it can tell you something you should know, such as a long silence or a retry: a **notice**. A
notice has the same parts as an [error](error-codes.md): a stable `code`, the `problem` in words written for it, the
`fix`, and optionally a `path` and `details`. `troupe perform` shows notices as they happen, and `troupe status` and
`troupe logs` show the ones a run recorded.

A notice has no exit code of its own. When one says why a step failed, the command's exit code says how the
performance ended.

Each code's meaning says what the code identifies, whatever a particular problem text says. Its details list each
field's name and kind, marked optional when it can be absent; what each field means is in
[`notice.schema.json`](https://github.com/troupe-run/troupe/blob/main/protocol/schemas/notice.schema.json).

## The codes

<!-- generated: notice-codes (from troupe.core.notices.CODES and protocol/schemas/notice.schema.json; regenerate with `uv run scripts/docs_reference.py`) -->
| Code | Meaning | Details |
|---|---|---|
| `config.conflict-resolved` | A hand edit resolved a config conflict, taking the value its file holds. | `path` (list of string); `file` (string); `value` (string or number or boolean or array, optional); `unset` (`true`, optional); `changes` (list of string); `rehearsal` (`true`, optional) |
| `config.edit-abandoned` | A hand edit put a config file's values back to what they were, so the changes since can be kept or dropped. | `change` (string); `files` (list of string); `changes` (list of string); `droppable` (boolean); `reason` (one of `"changes-more"`, `"built-on"`, `"run"`, `"committed"`, `"shares-segment"`, optional); `blocker` (string, optional) |
| `config.file-rewritten` | A config file troupe wrote was missing or older, so it was written again from config. | `reason` (string); `resolved` (`true`, optional) |
| `config.hand-edit-recorded` | The sweep recorded a person's edit to a config file, by the unknown author. | `file` (string); `change` (string, optional); `entries` (integer); `rehearsal` (`true`, optional); `removed` (`true`, optional) |
| `config.hand-edit-unrecorded` | Hand edits weren't recorded, because config has conflicts they leave unresolved. | `files` (list of string); `left` (list of list of string) |
| `config.hand-move-recorded` | The sweep recorded files a person moved as renaming an actor, runtime, flow, role or person, by the unknown author. | `file` (string); `from` (string); `to` (string); `change` (string, optional); `rehearsal` (`true`, optional) |
| `config.kept-unreadable` | troupe's record of the abandoned edits a person kept can't be read, so it may ask about one again. | None |
| `config.merge-rewritten` | A config file git merged from versions troupe wrote was written again from the merged config, its bytes kept first; unless troupe marked it resolved, it needs a git add. | `merge` (one of `"conflicted"`, `"clean"`); `action` (one of `"write"`, `"remove"`); `kept` (string); `resolved` (boolean); `unresolved` (one of `"setting"`, `"policy"`, `"index-changed"`, `"failed"`, `"no-index"`, optional) |
| `config.move-not-detected` | Files a person moved were read as a removal and an addition, not a rename: their values differ, or a built-in runtime's, source's or role's name is involved. | `removed` (list of string); `added` (list of string); `reason` (one of `"values differ"`, `"built-in"`) |
| `config.person-unmatched` | A change left a person with no emails, so nobody acting can be matched to them. | `person` (string) |
| `config.present-unreadable` | troupe's record of the config files this clone had can't be read, so missing files were written again rather than read as removed. | None |
| `config.waiting` | Another troupe command is writing config files, and this one is waiting. | `waitedSeconds` (number) |
| `config.write-unfinished` | A config change was recorded, but writing its files stopped part way; the next sync finishes it. | `cause` (string); `file` (string, optional); `change` (string, optional) |
| `events.incomplete-batch` | A segment ends in an interrupted batch, which was left out. | `line` (integer) |
| `events.order-rebuilt` | The local notification order was rebuilt, so followers start again. | `gone` (integer) Or: `line` (integer); `conflict` (string) |
| `events.order-repaired` | The local notification order repeated lines, which were dropped; followers keep their place. | `repeats` (integer) |
| `events.other-branch` | Uncommitted events made on another branch were left out of a read. | `branch` (string, optional); `session` (string) |
| `events.subscription-polling` | A subscription can't be told of other writers' events as they're recorded, so it looks for them on a timer. | `reason` (one of `"watch-refused"`, `"watch-missed-write"`); `detail` (string); `pollSeconds` (number) |
| `performance.older-record` | A performance was recorded by troupe before 0.8.0: status and logs show it as recorded, and only troupe discard ends it while it's open. | `performance` (string) |
| `performance.split` | A performance's history isn't one line: branches that each carried it on were merged, and troupe picks none of what they left. | `performance` (string); `outcome` (one of `"completed"`, `"failed"`, `"timed-out"`, `"stopped"`, `"rejected"`, `"cancelled"`, optional); `ends` (list of object (A performance's end, one of several), optional); `open` (list of object (A run a split performance's branches left open)) |
| `performance.visit-limit` | A step's exit routed to a step that has had its visit limit's runs, so it didn't run again, and the step exits failed (visit-limit) instead. | `routing` (string); `visitLimit` (object (Visit limit)); `source` (one of `"step"`, `"env"`, `"default"`) |
| `question.no-longer-fits` | An ask's recommendation fitted its answer type when the flow was set, or when an agent asked, but not when troupe recorded the question (a today bound moved past it): the step failed. | `field` (string); `valid` (string) |
| `question.timed-out` | A question's deadline passed unanswered, and its limit fails the step, or takes a recommendation that no longer fits: troupe resume failed it. | `until` (string) |
| `run.cancelling` | Cancel was asked for, and the run is stopping within its grace period. | `presses` (integer) |
| `run.estimate-dropped` | A runner sent an estimated cost troupe gave it no price for, so the estimate was left out of what troupe records. | `runner` (string) |
| `run.forked` | A run's own history forked: branches that each settled it differently were merged, and troupe picks none of its ends. | `run` (string); `performance` (string); `ends` (list of object (A run's end, one of several)) |
| `run.interrupted` | A run has no recorded end, and the perform that ran it has stopped. | `run` (string) |
| `run.passthrough-unset` | Variables a run's pass-through list names aren't set where it started, so its runner doesn't get them. | `names` (list of string); `setBy` (string) |
| `run.retrying` | A runner reported that its engine is retrying. | `attempt` (integer); `maxAttempts` (integer, optional); `delayMs` (integer); `reason` (one of `"authentication"`, `"rate-limit"`, `"network"`, `"server"`, `"other"`) |
| `run.scratch-lost` | A run carried on after a pause found its scratch directory gone, and made it again, empty. | `scratch` (string) |
| `run.scratch-not-removed` | A run's scratch directory couldn't be removed when it ended. | `scratch` (string) |
| `run.silent` | A run has sent no event for the silence threshold. | `seconds` (number) |
| `run.unfinished-elsewhere` | A run started in another clone has no recorded end here. | `run` (string) |
| `runner.warm-up-cut-off` | Preparing a runner's engine took longer than its limit, and was stopped; its first run finishes it. | `runner` (string); `seconds` (number) |
| `runner.warm-up-failed` | A runner couldn't prepare its engine outside any run, and says why. | `runner` (string); `code` (string, optional) |
| `runner.warmed-up` | A runner's engine was prepared outside any run, so its first run starts quickly. | `runner` (string); `seconds` (number) |
| `runner.warming-up` | A runner's engine is being prepared outside any run, which can take a while. | `runner` (string) |
| `step.branch-kept` | troupe kept a person's step's branch once its work settled: it's checked out somewhere, or has moved on since the step was done. | `branch` (string) |
| `step.uncommitted-left-out` | troupe done took a commit for a person's step while its worktree had changes that weren't committed, or was gone: they aren't in the step's work. | `step` (string); `files` (list of string, optional) |
| `wait-for.no-such-pr` | A wait-for's source says the pull request or its repository isn't there, or there's no repository to take it from: the step failed. | `source` (string); `pr` (integer); `repo` (string, optional); `error` (string); `sourceError` (string, optional) |
| `wait-for.not-checked` | A wait-for's source couldn't be asked, or couldn't answer: the step waits, unchecked, and troupe resume asks again. | `source` (string); `pr` (integer); `repo` (string, optional); `error` (string); `sourceError` (string, optional) |
| `wait-for.timed-out` | A wait-for's deadline passed before troupe saw its transition: troupe resume failed the step. | `until` (string) |
| `workspace.not-removed` | A run's changes are settled, or its work went on to its flow's next step, and its worktree couldn't be removed. | `worktree` (string) |
| `workspace.shared-git-changed` | Refs, config or hooks every worktree shares changed during a run, which discarding it won't undo. | `refs` (list of object, optional); `config` (list of object, optional); `hooks` (list of object, optional) |
| `workspace.uncommitted-unseen` | The theatre has changes that differ from HEAD, which a worktree run won't see. | `count` (integer); `paths` (list of string); `base` (string) |
| `workspace.waiting` | Making, filling, capturing or removing a run's worktree is taking a while. | `operation` (string); `waitedSeconds` (number) |
<!-- end generated: notice-codes -->
