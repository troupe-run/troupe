"""Every error code troupe can produce, each with the exit code the CLI uses for it and its meaning
(spec: protocol; generated-code-references design D1).

troupe.core.errors.TroupeError refuses a code that isn't here, and the user docs' error code page is
generated from this table. It mirrors protocol/schemas/error.schema.json, which a test keeps it
matching both ways.
"""

from dataclasses import dataclass

from troupe.core.exit_codes import ExitCode


@dataclass(frozen=True)
class ErrorCode:
    """An error code's exit code and meaning: one line saying what the code identifies, whatever a
    failure's problem text says. The user docs' code reference is generated from it. ErrorCode
    itself takes any text: it can't name the code it belongs to. A unit test over CODES
    (test_errors.py) and the docs generator (scripts/docs_reference.py) each refuse a meaning that
    isn't one line, naming the code."""

    exit: ExitCode
    meaning: str


CODES: dict[str, ErrorCode] = {
    "internal.unexpected": ErrorCode(
        ExitCode.FAILURE,
        "troupe has hit a fault in itself that it didn't expect, which is a bug in troupe.",
    ),
    "usage.invalid": ErrorCode(
        ExitCode.USAGE,
        "A command line was refused as not valid, for a reason none of troupe's more specific "
        "usage codes names.",
    ),
    "usage.unknown-command": ErrorCode(
        ExitCode.USAGE,
        "A command or subcommand isn't one troupe has, or is empty, or `--` came before any "
        "command.",
    ),
    "usage.unknown-flag": ErrorCode(
        ExitCode.USAGE,
        "An option isn't one troupe, or the command given, takes.",
    ),
    "usage.dash-value": ErrorCode(
        ExitCode.USAGE,
        "A value starts with `-`, so it was read as an option rather than as the value meant.",
    ),
    "usage.missing-argument": ErrorCode(
        ExitCode.USAGE,
        "A command was given without an argument or subcommand it needs, or an option needs "
        "another option alongside it.",
    ),
    "usage.missing-one-of": ErrorCode(
        ExitCode.USAGE,
        "A command needs one of several options, and none of them was given.",
    ),
    "usage.conflicting-options": ErrorCode(
        ExitCode.USAGE,
        "A command was given two options that can't be used together.",
    ),
    "usage.extra-argument": ErrorCode(
        ExitCode.USAGE,
        "A command was given more values than it takes.",
    ),
    "usage.missing-value": ErrorCode(
        ExitCode.USAGE,
        "An option that takes a value was given without one.",
    ),
    "usage.invalid-value": ErrorCode(
        ExitCode.USAGE,
        "A command was given a value its argument or option can't take.",
    ),
    "lock.timeout": ErrorCode(
        ExitCode.FAILURE,
        "troupe gave up waiting for another troupe process to release its lock on a directory.",
    ),
    "lock.already-held": ErrorCode(
        ExitCode.FAILURE,
        "A troupe command tried to take a directory lock it already holds, which is a bug in "
        "troupe.",
    ),
    "replace.in-use": ErrorCode(
        ExitCode.FAILURE,
        "troupe couldn't replace or read a file because another program kept it open.",
    ),
    "replace.failed": ErrorCode(ExitCode.FAILURE, "troupe couldn't write a file it was replacing."),
    "clone.failed": ErrorCode(
        ExitCode.FAILURE,
        "troupe couldn't copy a file to its destination, or the destination already exists.",
    ),
    "runner.start-failed": ErrorCode(
        ExitCode.FAILURE,
        "A runner couldn't be started, ended before answering, or refused the handshake or the "
        "run.",
    ),
    "runner.incompatible": ErrorCode(
        ExitCode.FAILURE,
        "A runner refused the handshake because it doesn't speak a protocol version troupe offers.",
    ),
    "runner.start-timeout": ErrorCode(
        ExitCode.FAILURE,
        "A runner didn't answer troupe's handshake within its start timeout.",
    ),
    "runner.cannot-resume": ErrorCode(
        ExitCode.FAILURE,
        "A run offers pausing tools or carries a paused run on, but its runner doesn't accept "
        "resume.",
    ),
    "runner.protocol": ErrorCode(
        ExitCode.FAILURE,
        "A runner sent troupe something the runner contract doesn't allow, so its run crashed.",
    ),
    "runner.crashed": ErrorCode(ExitCode.FAILURE, "A runner stopped without reporting a result."),
    "run.error-result": ErrorCode(
        ExitCode.FAILURE,
        "A run's runner reported an error result, such as a refused credential, no quota or "
        "repeated rate limiting, so the run failed.",
    ),
    "run.effect-missing": ErrorCode(
        ExitCode.FAILURE,
        "A run's runner reported success, but a file the run was expected to produce is missing or "
        "unchanged.",
    ),
    "effects.outside-declared": ErrorCode(
        ExitCode.FAILURE,
        "A run reported success but changed files its actor's declared effects don't allow.",
    ),
    "effects.check-failed": ErrorCode(
        ExitCode.FAILURE,
        "A run's effect check failed in more than one way, and each failure is listed.",
    ),
    "effects.audit-failed": ErrorCode(
        ExitCode.FAILURE,
        "troupe couldn't read a run's workspace to check its changes against its actor's declared "
        "effects.",
    ),
    "run.scratch-in-theatre": ErrorCode(
        ExitCode.FAILURE,
        "The directory where runs' scratch directories are made is inside the theatre, so troupe "
        "refuses to start the run.",
    ),
    "run.timeout": ErrorCode(
        ExitCode.FAILURE,
        "A run was still going when it reached its time limit, so it was stopped.",
    ),
    "run.limit-invalid": ErrorCode(
        ExitCode.FAILURE,
        "A run limit set for an actor is malformed, so the actor can't run.",
    ),
    "run.authentication": ErrorCode(
        ExitCode.FAILURE,
        "A run's engine couldn't authenticate, so the run was stopped rather than left retrying.",
    ),
    "run.transcript-too-large": ErrorCode(
        ExitCode.FAILURE,
        "A run's transcript passed its size limit, so the run was stopped and the transcript kept "
        "up to that point.",
    ),
    "run.unclean-exit": ErrorCode(
        ExitCode.FAILURE,
        "A run's runner reported success or a pause but then exited with an error or had to be "
        "killed, so the run's state is uncertain.",
    ),
    "artifact.missing": ErrorCode(
        ExitCode.FAILURE,
        "An artifact a reference names isn't in this artifact store.",
    ),
    "artifact.corrupt": ErrorCode(
        ExitCode.FAILURE,
        "A stored artifact's bytes have changed since it was stored, so they no longer match its "
        "hash.",
    ),
    "artifact.write-failed": ErrorCode(
        ExitCode.FAILURE,
        "troupe couldn't store an artifact in the artifact store.",
    ),
    "artifact.unknown-store": ErrorCode(
        ExitCode.FAILURE,
        "No artifact store with the configured name is installed.",
    ),
    # The event store, identity and version control (event-store design D12).
    "events.version-conflict": ErrorCode(
        ExitCode.FAILURE,
        "Another change was recorded on the same stream first, so this one, based on older state, "
        "wasn't recorded.",
    ),
    "events.stream-forked": ErrorCode(
        ExitCode.FAILURE,
        "A run's or performance's history was added to on two branches that were then merged, and "
        "troupe can't pick one end to carry on from.",
    ),
    "events.history-not-here": ErrorCode(
        ExitCode.FAILURE,
        "Events would continue a history whose earlier events aren't on this branch, so recording "
        "them would start a second history.",
    ),
    "events.settle-incomplete": ErrorCode(
        ExitCode.FAILURE,
        "An event meant to settle a forked history doesn't name exactly the fork's current ends, "
        "or the history isn't forked.",
    ),
    "events.missing-parent": ErrorCode(
        ExitCode.FAILURE,
        "An event in .troupe/events/ follows an event that isn't there, because its file was "
        "removed or is only on another branch.",
    ),
    # A person's drop of an abandoned edit (abandoned-edits design D4).
    "events.not-droppable": ErrorCode(
        ExitCode.FAILURE,
        "Events a drop names can't be removed whole, for instance because they're committed, share "
        "a file, or a later event follows them.",
    ),
    "events.required-missing": ErrorCode(
        ExitCode.FAILURE,
        "Events a command depends on were dropped, or their file removed, after the command read "
        "them, so nothing was recorded.",
    ),
    "events.malformed-record": ErrorCode(
        ExitCode.FAILURE,
        "A line in an event file under .troupe/events/, or in troupe's local files under "
        ".troupe/local/, isn't a valid record.",
    ),
    "events.unknown-format": ErrorCode(
        ExitCode.FAILURE,
        "An event file was written in a record format this troupe doesn't read, by an older or "
        "newer troupe.",
    ),
    "events.lineage-invalid": ErrorCode(
        ExitCode.FAILURE,
        "troupe tried to record an event whose lineage (who, how, when, and why) is incomplete or "
        "inconsistent.",
    ),
    "events.cause-unknown": ErrorCode(
        ExitCode.FAILURE,
        "An event names as its cause an event that isn't recorded here, or one that carries no "
        "change to continue.",
    ),
    "events.unknown-store": ErrorCode(
        ExitCode.FAILURE,
        "The event store troupe was asked to open isn't installed.",
    ),
    "events.subscription-not-stopped": ErrorCode(
        ExitCode.FAILURE,
        "A watch on the event store was stopped, but it was still running afterwards, so troupe "
        "can't be sure the store is quiet.",
    ),
    "identity.unresolved": ErrorCode(
        ExitCode.FAILURE,
        "troupe couldn't work out who is acting, because no identity source had an answer.",
    ),
    "identity.invalid-override": ErrorCode(
        ExitCode.FAILURE,
        "TROUPE_ACTOR is set to a value that isn't an identity troupe can use.",
    ),
    "identity.ambiguous": ErrorCode(
        ExitCode.FAILURE,
        "The version control configuration holds more than one identity, so troupe can't tell "
        "which one is acting.",
    ),
    "identity.unknown-source": ErrorCode(
        ExitCode.FAILURE,
        "The identity chain names an identity source that isn't installed.",
    ),
    "vcs.unknown-adapter": ErrorCode(
        ExitCode.FAILURE,
        "No version control adapter with the configured name is installed.",
    ),
    "vcs.failed": ErrorCode(
        ExitCode.FAILURE,
        "A version control operation troupe ran, such as a git command, failed or was refused.",
    ),
    # A theatre is made only in a repository (init-and-audition design D7).
    "vcs.not-a-repository": ErrorCode(
        ExitCode.FAILURE,
        "A directory isn't in a version control repository, so troupe can't make a theatre there.",
    ),
    # Run worktrees (worktree-stage design D9). contributing/event-store.md lists the vcs one,
    # contributing/runs.md the others.
    "vcs.worktrees-unsupported": ErrorCode(
        ExitCode.FAILURE,
        "The theatre's version control adapter can't make worktrees, so a run can't work in one of "
        "its own.",
    ),
    # An unborn branch's short name git's answers can't settle (unborn-branch-short-name design D2).
    # contributing/event-store.md lists it.
    "vcs.short-name-undecided": ErrorCode(
        ExitCode.FAILURE,
        "git can't tell troupe the short name of an unborn branch, because other refs share its "
        "name.",
    ),
    "workspace.no-head": ErrorCode(
        ExitCode.FAILURE,
        "An actor that works in its own worktree, or a person's step, done on a branch troupe "
        "makes at HEAD, can't run because the theatre's repository has no commit yet.",
    ),
    "workspace.diff-too-large": ErrorCode(
        ExitCode.FAILURE,
        "A run's changes in its worktree make a diff larger than the limit, so they weren't "
        "captured.",
    ),
    "workspace.not-removed": ErrorCode(
        ExitCode.FAILURE,
        "A run's worktree directory couldn't be deleted, for instance because a program has a file "
        "in it open.",
    ),
    "command.timeout": ErrorCode(
        ExitCode.FAILURE,
        "A command troupe ran was still running at its timeout, so it and every process it started "
        "were stopped.",
    ),
    "command.not-found": ErrorCode(
        ExitCode.FAILURE,
        "A command troupe needed to run wasn't found on the path.",
    ),
    "command.output-too-large": ErrorCode(
        ExitCode.FAILURE,
        "A command troupe ran wrote more output than its limit allows, so it was stopped.",
    ),
    "environment.policy-invalid": ErrorCode(
        ExitCode.FAILURE,
        "An environment variable was to be passed in a way its environment policy doesn't allow, "
        "such as by widening the policy.",
    ),
    # The machine's zone can't be named (wait-until design D8). contributing/platform.md lists it.
    "environment.zone-unknown": ErrorCode(
        ExitCode.FAILURE,
        "troupe can't name this machine's time zone, or TZ isn't an IANA zone name, so it can't "
        "read times and dates in it.",
    ),
    # perform, status and logs (perform-status-logs design D15). contributing/runs.md lists them.
    "policy.invalid-value": ErrorCode(
        ExitCode.FAILURE,
        "A policy variable is set to a value its policy doesn't accept.",
    ),
    "policy.compaction-forbidden": ErrorCode(
        ExitCode.FAILURE,
        "An actor asks to compact its context when it fills, and the compaction policy forbids it.",
    ),
    "policy.runner-env-forbidden": ErrorCode(
        ExitCode.FAILURE,
        "A run's pass-through list names a variable that policy doesn't allow passing to a runner.",
    ),
    "policy.runner-env-unmasked": ErrorCode(
        ExitCode.FAILURE,
        "A run's pass-through list passes a variable unmasked, and policy forbids passing "
        "variables unmasked.",
    ),
    # A pass-through list troupe can't honour (env-passthrough design D6). contributing/runs.md
    # lists them.
    "runner-env.reserved": ErrorCode(
        ExitCode.FAILURE,
        "A run's pass-through list names one of troupe's own TROUPE_ variables, which never pass "
        "to a runner.",
    ),
    "runner-env.duplicate": ErrorCode(
        ExitCode.FAILURE,
        "A run's pass-through list names one variable twice, as names ignore case on Windows.",
    ),
    "runner-env.credential": ErrorCode(
        ExitCode.FAILURE,
        "A run's pass-through list names the variable its runtime's credential is read from.",
    ),
    "runner-env.too-short": ErrorCode(
        ExitCode.FAILURE,
        "A variable a run's pass-through list names holds a value too short for troupe to mask.",
    ),
    "policy.limit-exceeded": ErrorCode(
        ExitCode.FAILURE,
        "A run limit someone set is beyond the ceiling policy allows, or turns off fail-fast where "
        "policy requires it.",
    ),
    # Settings (mark-config-resolved design D1). contributing/config.md lists it.
    "settings.invalid-value": ErrorCode(
        ExitCode.FAILURE,
        "A setting variable is set to a value its setting doesn't accept.",
    ),
    "stage.unknown": ErrorCode(ExitCode.FAILURE, "No stage with the given name is installed."),
    "stage.effects-unenforced": ErrorCode(
        ExitCode.FAILURE,
        "The local stage can't enforce what an actor may touch, and policy doesn't allow running "
        "actors on it.",
    ),
    "theatre.not-found": ErrorCode(
        ExitCode.FAILURE,
        "There's no theatre here: no .troupe directory in this directory or any directory above "
        "it.",
    ),
    "theatre.exists": ErrorCode(
        ExitCode.FAILURE,
        "troupe init found a theatre already here or above, or a .troupe that isn't a directory in "
        "the way.",
    ),
    "runner.unknown": ErrorCode(
        ExitCode.FAILURE,
        "troupe doesn't know a runner by the name given.",
    ),
    "runner.not-installed": ErrorCode(
        ExitCode.FAILURE,
        "A runner troupe knows isn't installed here, because its package can't be found.",
    ),
    # Signal sources (signal-sources design D8). contributing/config.md lists them.
    "source.unknown": ErrorCode(ExitCode.FAILURE, "A source was named that troupe doesn't know."),
    "source.not-installed": ErrorCode(
        ExitCode.FAILURE,
        "A source troupe knows can't be started, because its package or command isn't installed "
        "here.",
    ),
    "source.invalid-value": ErrorCode(
        ExitCode.FAILURE,
        "A TROUPE_SOURCE_ variable is set to something its source setting doesn't accept.",
    ),
    "source.credential-invalid": ErrorCode(
        ExitCode.FAILURE,
        "A source's credential, from its variable or the gh login, is too short or holds "
        "characters a request can't carry.",
    ),
    "source.insecure-endpoint": ErrorCode(
        ExitCode.FAILURE,
        "A source with a credential would send it over plain HTTP to a machine other than this "
        "one.",
    ),
    "source.no-remote": ErrorCode(
        ExitCode.FAILURE,
        "A check names no repository, and the theatre's repository has no origin remote to take "
        "one from.",
    ),
    "source.timeout": ErrorCode(
        ExitCode.FAILURE,
        "A source, or gh fetching its credential, didn't answer within its time limit and was "
        "stopped.",
    ),
    "source.protocol-violation": ErrorCode(
        ExitCode.FAILURE,
        "A source sent troupe something the source contract doesn't allow.",
    ),
    "source.refused": ErrorCode(
        ExitCode.FAILURE,
        "A source answered a request with one of the source contract's errors.",
    ),
    # Runtimes (runtimes design D10). contributing/config.md lists them.
    "runtime.invalid-value": ErrorCode(
        ExitCode.FAILURE,
        "A runtime variable is set to a value its field doesn't accept, such as an endpoint for a "
        "runtime that takes none.",
    ),
    "runtime.no-model": ErrorCode(
        ExitCode.FAILURE,
        "Nothing sets the model for an actor's runs on its runtime.",
    ),
    "runtime.credential-unset": ErrorCode(
        ExitCode.FAILURE,
        "The variable a run's runtime reads its credential from isn't set.",
    ),
    "runtime.credential-malformed": ErrorCode(
        ExitCode.FAILURE,
        "A run's credential holds a character a request header can't carry, such as a space or a "
        "line ending.",
    ),
    "runtime.credential-too-short": ErrorCode(
        ExitCode.FAILURE,
        "A run's credential is too short for troupe to keep it out of what it records.",
    ),
    "runtime.insecure-endpoint": ErrorCode(
        ExitCode.FAILURE,
        "A run's runtime would send its credential over plain HTTP to a host that isn't this "
        "machine.",
    ),
    "runtime.unfit": ErrorCode(
        ExitCode.FAILURE,
        "An actor's runtime, as it resolves here, doesn't fit the actor's runner.",
    ),
    "config.not-resolvable": ErrorCode(
        ExitCode.USAGE,
        "`troupe config get --resolved` was given a path other than runtimes or one runtime, and "
        "only runtimes have resolved values.",
    ),
    "config.version-unknown": ErrorCode(
        ExitCode.FAILURE,
        "A command needed config as it was at a recorded version, such as a waiting flow's start, "
        "that isn't on this branch.",
    ),
    "run.out-of-sequence": ErrorCode(
        ExitCode.FAILURE,
        "An event for a run came in an order its history doesn't allow, so nothing was recorded; "
        "it's a fault in troupe or a replay.",
    ),
    "run.recording-failed": ErrorCode(
        ExitCode.FAILURE,
        "A run's events couldn't be recorded, so the run was stopped and may show as interrupted.",
    ),
    "run.not-found": ErrorCode(
        ExitCode.FAILURE,
        "No run or performance here has an id starting with the one given.",
    ),
    "run.ambiguous-id": ErrorCode(
        ExitCode.FAILURE,
        "More than one run or performance has an id starting with the one given.",
    ),
    # Performances (performances design D1, D6, D8). contributing/runs.md lists them.
    "performance.out-of-sequence": ErrorCode(
        ExitCode.FAILURE,
        "A performance's recorded history is out of order or incomplete, such as runs recorded "
        "without its start, so nothing more was recorded.",
    ),
    "performance.settled-whole": ErrorCode(
        ExitCode.FAILURE,
        "A run is one step of a multi-step flow, whose work is settled only as a whole, through "
        "its performance.",
    ),
    "performance.split": ErrorCode(
        ExitCode.FAILURE,
        "A performance's history was carried on in branches that were merged, and troupe picks "
        "none of what they left.",
    ),
    "performance.running": ErrorCode(
        ExitCode.FAILURE,
        "A performance is in use: a perform, resume or answer is driving it, or another accept or "
        "discard is settling it.",
    ),
    "performance.lock-held": ErrorCode(
        ExitCode.FAILURE,
        "A performance's lock is still held, though the process that held it has ended.",
    ),
    "performance.elsewhere": ErrorCode(
        ExitCode.FAILURE,
        "A performance was run, or carried on, in another clone or worktree, so only that one can "
        "answer or settle it.",
    ),
    # An open performance an older troupe recorded (flow-steps-map design D8).
    "performance.recorded-before": ErrorCode(
        ExitCode.FAILURE,
        "A performance was recorded by troupe before 0.8.0, which can't carry it on or settle it: "
        "only troupe discard ends it.",
    ),
    # A paused performance (pause-and-resume D8). contributing/runs.md lists them.
    "performance.not-due": ErrorCode(
        ExitCode.FAILURE,
        "A paused performance's time to resume hasn't come yet.",
    ),
    "performance.not-paused": ErrorCode(
        ExitCode.FAILURE,
        "A performance asked to resume isn't paused.",
    ),
    "performance.waiting": ErrorCode(
        ExitCode.FAILURE,
        "A performance is paused, waiting for an answer, or waiting for a person to do a step, so "
        "its work can't be accepted until the flow ends.",
    ),
    # A flow's inputs and references (step-references D4, D6). contributing/runs.md lists them.
    "performance.input-refused": ErrorCode(
        ExitCode.USAGE,
        "An input given to perform is unknown, missing, repeated or of the wrong type, or was "
        "given to an actor, so nothing was recorded.",
    ),
    "performance.timeout-refused": ErrorCode(
        ExitCode.USAGE,
        "perform's --timeout value is malformed, so nothing was performed.",
    ),
    "run.reference-refused": ErrorCode(
        ExitCode.FAILURE,
        "A step's input refers to an earlier step's output that wasn't set or doesn't fit, so the "
        "step couldn't start.",
    ),
    # An actor's outputs and a step's exits (agent-step-tools D8, D9; step-exits D3).
    # contributing/runs.md lists them.
    "performance.runner-lacks-step-tools": ErrorCode(
        ExitCode.FAILURE,
        "An actor declares outputs, or performs a step of several exits, but its runner doesn't "
        "offer the step tools its agent sets them or chooses an exit with.",
    ),
    "run.step-tools-unsupported": ErrorCode(
        ExitCode.FAILURE,
        "An actor declares outputs, or performs a step of several exits, but its runner didn't "
        "take the step-tools capability when the run started, so the run couldn't start.",
    ),
    "run.output-missing": ErrorCode(
        ExitCode.FAILURE,
        "A run's actor didn't set a required output, so the run failed.",
    ),
    "run.output-refused": ErrorCode(
        ExitCode.FAILURE,
        "A run ended with an output the actor doesn't declare, or whose value doesn't fit its "
        "type, so the run failed.",
    ),
    # A performance that asks a question (questions D9). contributing/runs.md lists them.
    "performance.asking": ErrorCode(
        ExitCode.FAILURE,
        "A performance waits for an answer to its question, so resume can't carry it on: it needs "
        "answering, or its deadline to pass.",
    ),
    "performance.not-asking": ErrorCode(
        ExitCode.FAILURE,
        "A performance has no open question to show or answer, including one already answered.",
    ),
    "question.invalid-answer": ErrorCode(
        ExitCode.FAILURE,
        "An answer, or the recommendation taken as one, isn't a value the question's answer type "
        "takes.",
    ),
    "question.not-a-holder": ErrorCode(
        ExitCode.FAILURE,
        "Someone other than a person, such as an agent, tried to answer a question for a role: for "
        "now, only a person can answer for one.",
    ),
    "question.not-held": ErrorCode(
        ExitCode.FAILURE,
        "A person answered a question for a role they don't hold without --override: roles say "
        "whom to ask, and anyone may answer in their place, but they must say so.",
    ),
    "question.no-recommendation": ErrorCode(
        ExitCode.FAILURE,
        "The recommended answer was asked for, but the question has no recommendation.",
    ),
    # A performance waiting on a wait-for (wait-for design D8). contributing/runs.md lists them.
    "performance.still-waiting": ErrorCode(
        ExitCode.FAILURE,
        "A performance paused on a wait-for is still waiting: its source says the pull request "
        "hasn't made the transition yet.",
    ),
    "performance.cannot-cut-short": ErrorCode(
        ExitCode.FAILURE,
        "A performance paused on a wait-for, or waiting for a person to do a step, can't be cut "
        "short with --now: only troupe seeing the transition carries a wait-for on, and only "
        "troupe done or its deadline ends a person's step.",
    ),
    # An agent's ask run's end: its recommendation stopped fitting between the runner's check and
    # troupe's (mid-step-ask design D5). A flow's ask step records only the notice of that name.
    "question.no-longer-fits": ErrorCode(
        ExitCode.FAILURE,
        "An agent's question stopped fitting its answer type between the runner's check and "
        "troupe's, as the day changed, so its run ended.",
    ),
    # A run's changes (worktree-stage design D6, D9). contributing/runs.md lists them.
    "run.not-ended": ErrorCode(
        ExitCode.FAILURE,
        "A run has no recorded end yet, so its changes aren't captured and can't be shown or "
        "settled.",
    ),
    "run.cannot-carry-on": ErrorCode(
        ExitCode.FAILURE,
        "A run paused mid-step can't be carried on, because its conversation, worktree or recorded "
        "limits are gone.",
    ),
    "run.no-changes": ErrorCode(
        ExitCode.FAILURE,
        "A worktree run changed nothing, so there's nothing to accept.",
    ),
    "run.changes-uncaptured": ErrorCode(
        ExitCode.FAILURE,
        "A worktree run's changes weren't captured, because it was interrupted or capturing "
        "failed, so they can't be accepted.",
    ),
    "run.changes-conflict": ErrorCode(
        ExitCode.FAILURE,
        "A run's diff doesn't apply cleanly to the theatre's working tree, so nothing was changed.",
    ),
    "run.changes-settled": ErrorCode(
        ExitCode.FAILURE,
        "A run's changes were already accepted, discarded or taken on by the flow's next step, so "
        "they can't be settled again.",
    ),
    "run.not-a-worktree": ErrorCode(
        ExitCode.FAILURE,
        "A run has no work of its own to show, accept or discard: it worked in the theatre, or is "
        "a tool's run that changes no files.",
    ),
    # A command that went in 0.8.0, refused until 1.0 so its old users learn what replaced it
    # (remove-gates design D4).
    "cli.removed": ErrorCode(
        ExitCode.USAGE,
        "A command troupe had before 0.8.0 was given: it's gone, and the refusal names what "
        "replaced it.",
    ),
    # A request that isn't understood is a usage error from any surface (design D15).
    "client.invalid-request": ErrorCode(
        ExitCode.USAGE,
        "A request sent to troupe doesn't match the schema for its command or query.",
    ),
    "client.unknown-method": ErrorCode(
        ExitCode.USAGE,
        "A request asked troupe for a command or query it doesn't offer.",
    ),
    # Config (config-model design). contributing/config.md lists them.
    "schemas.plugin-missing": ErrorCode(
        ExitCode.FAILURE,
        "A plugin's package isn't installed, or doesn't publish the schemas troupe needs from it.",
    ),
    # The protocol version troupe records (protocol-own-release design D4). protocol/README.md.
    "schemas.protocol-version-invalid": ErrorCode(
        ExitCode.FAILURE,
        "troupe's own record of the protocol version it carries is missing, unreadable or holds "
        "something other than a version.",
    ),
    "config.invalid": ErrorCode(
        ExitCode.FAILURE,
        "A config change, or a value given for one, would break one of config's rules, or a "
        "command named a runtime config doesn't have.",
    ),
    # A usage error: every path it reads is typed on the command line (#815's sweep).
    "config.path-malformed": ErrorCode(
        ExitCode.USAGE,
        "A config path typed in a command can't be read as a path.",
    ),
    "config.conflict": ErrorCode(
        ExitCode.FAILURE,
        "Branches' config changes conflict, so config can't be used until they're resolved.",
    ),
    "config.unknown-file": ErrorCode(
        ExitCode.FAILURE,
        "A file under .troupe/ is named like no kind of config file, so troupe doesn't know what "
        "it is.",
    ),
    "config.file-not-troupes": ErrorCode(
        ExitCode.FAILURE,
        "A config file troupe would replace isn't a version troupe wrote, or git merged it, so "
        "troupe won't replace it unasked.",
    ),
    "config.local-malformed": ErrorCode(
        ExitCode.FAILURE,
        "This clone's record of the config files troupe wrote has a malformed line.",
    ),
    # Reading hand edits back (hand-edit-sweep design D2, D4, D6, D10).
    "config.file-invalid": ErrorCode(
        ExitCode.FAILURE,
        "A config file under .troupe/ can't be read as config, so nothing from any config file was "
        "recorded.",
    ),
    "config.file-changing": ErrorCode(
        ExitCode.FAILURE,
        "A config file changed while troupe was reading or writing it, so nothing was recorded.",
    ),
    "config.write-back-failed": ErrorCode(
        ExitCode.FAILURE,
        "troupe couldn't write a change into a config file without changing what else the file "
        "says, so nothing was written or recorded.",
    ),
    # Dropping or keeping an abandoned edit (abandoned-edits design D6). contributing/config.md
    # lists them.
    "config.no-round-trip": ErrorCode(
        ExitCode.FAILURE,
        "`troupe config drop` or `troupe config keep` named a change that put no config file back "
        "to what it was.",
    ),
    "config.round-trip-kept": ErrorCode(
        ExitCode.FAILURE,
        "`troupe config drop` can't remove the changes of an abandoned config edit, so they stay "
        "in history.",
    ),
    "config.unknown-actor": ErrorCode(
        ExitCode.FAILURE,
        "Config has no actor, or flow for `troupe perform`, of the name given.",
    ),
    "actor.cannot-pause": ErrorCode(
        ExitCode.FAILURE,
        "An actor is offered pausing tools mid-step, but its runner can't pause a run and carry it "
        "on.",
    ),
    # Renaming an actor, runtime, flow, role or person (config-mv design D5, D6).
    "config.move-not-entity": ErrorCode(
        ExitCode.FAILURE,
        "`troupe config mv` was given something other than a whole actor, runtime, flow, role or "
        "person, or would change its kind.",
    ),
    "config.move-built-in": ErrorCode(
        ExitCode.FAILURE,
        "`troupe config mv` names one of troupe's built-in runtimes, or the built-in role "
        "director, which is never renamed to or from.",
    ),
    "config.move-source-missing": ErrorCode(
        ExitCode.FAILURE,
        "`troupe config mv` names an actor, runtime, flow, role or person that isn't in config.",
    ),
    "config.move-target-exists": ErrorCode(
        ExitCode.FAILURE,
        "`troupe config mv` would rename to a name config already has.",
    ),
    "config.move-ambiguous": ErrorCode(
        ExitCode.FAILURE,
        "Config files were moved by hand, and troupe can't tell which old name became which new "
        "one.",
    ),
    # A person's step: troupe done, and making its branch (person-steps design D17).
    "step.not-waiting": ErrorCode(
        ExitCode.FAILURE,
        "troupe done named a performance that isn't waiting for a person to do a step.",
    ),
    "step.already-done": ErrorCode(
        ExitCode.FAILURE,
        "troupe done named a person's step that's already done, or already took its timeout exit.",
    ),
    "step.not-held": ErrorCode(
        ExitCode.FAILURE,
        "A person ran troupe done for a step whose role they don't hold, without --override.",
    ),
    "step.not-a-person": ErrorCode(
        ExitCode.FAILURE,
        "Someone other than a person, such as an agent, ran troupe done: only a person does a "
        "person's step.",
    ),
    "step.exit-needed": ErrorCode(
        ExitCode.FAILURE,
        "troupe done gave no --exit for a step with more than one way out.",
    ),
    "step.no-such-exit": ErrorCode(
        ExitCode.FAILURE,
        "troupe done's --exit isn't one of the step's exits.",
    ),
    "step.no-commit": ErrorCode(
        ExitCode.FAILURE,
        "troupe done's --commit names no commit git has.",
    ),
    "step.not-descended": ErrorCode(
        ExitCode.FAILURE,
        "troupe done's --commit isn't built on the commit the step's branch started at.",
    ),
    "step.branch-moved": ErrorCode(
        ExitCode.FAILURE,
        "troupe done without --commit says the step changed nothing, and its branch has commits "
        "since it started.",
    ),
    "step.uncommitted": ErrorCode(
        ExitCode.FAILURE,
        "troupe done without --commit says the step changed nothing, and its worktree has "
        "changes that aren't committed.",
    ),
    "step.branch-exists": ErrorCode(
        ExitCode.FAILURE,
        "The branch troupe makes for a person's step already exists.",
    ),
    "step.visit-limit": ErrorCode(
        ExitCode.FAILURE,
        "A person's troupe done chose an exit to a step that has had its visit limit's runs, "
        "without --override.",
    ),
}
