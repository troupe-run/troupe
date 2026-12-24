"""Notices, mirroring protocol/schemas/notice.schema.json (runner-contract design D7).

A notice tells a person something while troupe works: a long silence, a retry. It has the same
fields as an error (code, problem, fix, and optionally path and details), so every surface renders
both the same way. Each code is declared once, in CODES.
"""

from dataclasses import dataclass, field
from typing import Any

QUESTION_TIMED_OUT = "question.timed-out"
"""The notice recorded when resume fails a step whose question's deadline passed unanswered
(question-timeouts design D6)."""

WAIT_FOR_TIMED_OUT = "wait-for.timed-out"
"""The notice recorded when resume fails a wait-for step whose deadline passed before troupe saw
its transition (wait-for design D9)."""

WAIT_FOR_NO_SUCH_PR = "wait-for.no-such-pr"
"""The notice recorded when a wait-for's source says its pull request, or its repository, isn't
there: the step fails, or an agent's call is carried on with the error (wait-for design D7)."""

PERFORMANCE_VISIT_LIMIT = "performance.visit-limit"
"""The notice perform sends when a step's chosen exit routes to a step that has had its visit
limit's runs, so that step doesn't run again and the routing step exits failed (step-loops
design D2)."""

CODES: dict[str, str] = {
    "run.silent": "A run has sent no event for the silence threshold.",
    "run.retrying": "A runner reported that its engine is retrying.",
    # The run host's, like the two above: contributing/runners.md lists them.
    "run.estimate-dropped": "A runner sent an estimated cost troupe gave it no price for, so the "
    "estimate was left out of what troupe records.",
    # The event store (event-store design D12). contributing/event-store.md lists them.
    "events.other-branch": "Uncommitted events made on another branch were left out of a read.",
    "events.order-rebuilt": "The local notification order was rebuilt, so followers start again.",
    "events.order-repaired": "The local notification order repeated lines, which were dropped; "
    "followers keep their place.",
    "events.incomplete-batch": "A segment ends in an interrupted batch, which was left out.",
    "events.subscription-polling": "A subscription can't be told of other writers' events as "
    "they're recorded, so it looks for them on a timer.",
    # Runs (perform-status-logs design D10, D11). contributing/runs.md lists them.
    "run.cancelling": "Cancel was asked for, and the run is stopping within its grace period.",
    "run.interrupted": "A run has no recorded end, and the perform that ran it has stopped.",
    "run.unfinished-elsewhere": "A run started in another clone has no recorded end here.",
    "run.scratch-not-removed": "A run's scratch directory couldn't be removed when it ended.",
    "run.scratch-lost": "A run carried on after a pause found its scratch directory gone, and "
    "made it again, empty.",
    # env-passthrough design D5.
    "run.passthrough-unset": "Variables a run's pass-through list names aren't set where it "
    "started, so its runner doesn't get them.",
    "question.no-longer-fits": "An ask's recommendation fitted its answer type when the flow was "
    "set, or when an agent asked, but not when troupe recorded the question (a today bound moved "
    "past it): the step failed.",
    QUESTION_TIMED_OUT: "A question's deadline passed unanswered, and its limit fails the step, "
    "or takes a recommendation that no longer fits: troupe resume failed it.",
    "wait-for.no-such-pr": "A wait-for's source says the pull request or its repository isn't "
    "there, or there's no repository to take it from: the step failed.",
    "wait-for.not-checked": "A wait-for's source couldn't be asked, or couldn't answer: the step "
    "waits, unchecked, and troupe resume asks again.",
    WAIT_FOR_TIMED_OUT: "A wait-for's deadline passed before troupe saw its transition: troupe "
    "resume failed the step.",
    PERFORMANCE_VISIT_LIMIT: "A step's exit routed to a step that has had its visit limit's "
    "runs, so it didn't run again, and the step exits failed (visit-limit) instead.",
    "step.uncommitted-left-out": "troupe done took a commit for a person's step while its "
    "worktree had changes that weren't committed, or was gone: they aren't in the step's work.",
    "step.branch-kept": "troupe kept a person's step's branch once its work settled: it's "
    "checked out somewhere, or has moved on since the step was done.",
    "performance.older-record": "A performance was recorded by troupe before 0.8.0: status and "
    "logs show it as recorded, and only troupe discard ends it while it's open.",
    "performance.split": "A performance's history isn't one line: branches that each carried "
    "it on were merged, and troupe picks none of what they left.",
    "run.forked": "A run's own history forked: branches that each settled it differently were "
    "merged, and troupe picks none of its ends.",
    # Warming a runner's engine (in-process-runner design D4). contributing/runners.md lists them.
    "runner.warming-up": "A runner's engine is being prepared outside any run, which can take a "
    "while.",
    "runner.warmed-up": "A runner's engine was prepared outside any run, so its first run starts "
    "quickly.",
    "runner.warm-up-failed": "A runner couldn't prepare its engine outside any run, and says why.",
    "runner.warm-up-cut-off": "Preparing a runner's engine took longer than its limit, and was "
    "stopped; its first run finishes it.",
    # Config (config-model design D8). contributing/config.md lists them.
    "config.file-rewritten": "A config file troupe wrote was missing or older, so it was written "
    "again from config.",
    "config.merge-rewritten": "A config file git merged from versions troupe wrote was written "
    "again from the merged config, its bytes kept first; unless troupe marked it resolved, it "
    "needs a git add.",
    "config.waiting": "Another troupe command is writing config files, and this one is waiting.",
    "config.write-unfinished": "A config change was recorded, but writing its files stopped part "
    "way; the next sync finishes it.",
    # Reading hand edits back (hand-edit-sweep design D8, D11). contributing/config.md lists them.
    "config.hand-edit-recorded": "The sweep recorded a person's edit to a config file, by the "
    "unknown author.",
    "config.conflict-resolved": "A hand edit resolved a config conflict, taking the value its "
    "file holds.",
    "config.hand-edit-unrecorded": "Hand edits weren't recorded, because config has conflicts "
    "they leave unresolved.",
    "config.present-unreadable": "troupe's record of the config files this clone had can't be "
    "read, so missing files were written again rather than read as removed.",
    # Abandoned edits (abandoned-edits design D5, D7). contributing/config.md lists them.
    "config.edit-abandoned": "A hand edit put a config file's values back to what they were, so "
    "the changes since can be kept or dropped.",
    "config.kept-unreadable": "troupe's record of the abandoned edits a person kept can't be "
    "read, so it may ask about one again.",
    # Hand moves (config-mv design D6). contributing/config.md lists them.
    "config.hand-move-recorded": "The sweep recorded files a person moved as renaming an actor, "
    "runtime, flow, role or person, by the unknown author.",
    "config.move-not-detected": "Files a person moved were read as a removal and an addition, "
    "not a rename: their values differ, or a built-in runtime's, source's or role's name is "
    "involved.",
    # People (people-config design D4). contributing/config.md lists it.
    "config.person-unmatched": "A change left a person with no emails, so nobody acting can be "
    "matched to them.",
    # Run workspaces (worktree-stage design D9). contributing/runs.md lists them.
    "workspace.waiting": "Making, filling, capturing or removing a run's worktree is taking a "
    "while.",
    "workspace.uncommitted-unseen": "The theatre has changes that differ from HEAD, which a "
    "worktree run won't see.",
    "workspace.shared-git-changed": "Refs, config or hooks every worktree shares changed during "
    "a run, which discarding it won't undo.",
    "workspace.not-removed": (
        "A run's changes are settled, or its work went on to its flow's next step, and its "
        "worktree couldn't be removed."
    ),
}
"""Every notice code, with what it means."""


@dataclass(frozen=True)
class Notice:
    code: str
    problem: str
    fix: str
    path: str | None = None
    details: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.code not in CODES:
            msg = f"undeclared notice code {self.code!r}: add it to troupe.core.notices.CODES"
            raise ValueError(msg)

    def to_data(self) -> dict[str, Any]:
        """The notice as protocol data (notice.schema.json)."""
        data: dict[str, Any] = {"code": self.code, "problem": self.problem, "fix": self.fix}
        if self.path is not None:
            data["path"] = self.path
        if self.details:
            data["details"] = self.details
        return data
