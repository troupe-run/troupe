"""The runs projections: pure folds over recorded run events (spec: runs; perform-status-logs
design D12).

Each fold takes one recorded event at a time (its topic, its state and its lineage), so a query can
rebuild what it needs from the store, and a later follower can run the same fold and keep its
position in the store's tracking log. A run's state isn't recorded; it is derived (design D11),
so the summary takes it as an argument. So is the state of a worktree run's changes
(worktree-stage design D7): pending, accepted, discarded, none or uncaptured.

A run's reported runner is read from its init, its first reported event, and a worktree's clone
mechanisms from Run.WorktreeMade (account-for-every-worktree design D3, D4, D7;
require-always-written-fields design D2, D3).

A run's usage and cost are read from its result, once it is recorded (run-usage-display D2).

A run's recorded notices are kept always, since a run has few, and in its log among its events in
the order they were recorded (run-notices-in-history design D8).
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Protocol
from uuid import UUID

from troupe.core import strict_json
from troupe.core.client import messages as m
from troupe.core.runs import visits
from troupe.core.runs.aggregate import (
    ANSWERED,
    CHANGES_ACCEPTED,
    CHANGES_APPROVED,
    CHANGES_DISCARDED,
    CHANGES_REJECTED,
    CUE_RAISED,
    ENDED,
    EXITED,
    GATE_PASSED,
    LANDING_CONFLICTED,
    NOTICED,
    OBSERVED,
    OLD_TOPICS,
    PAUSED,
    REPORTED,
    RESUMED,
    STARTED,
    WORKTREE_MADE,
)

if TYPE_CHECKING:
    from troupe.core.runs.holding import Reader

_OBSERVED = ("source", "subject", "transition", "outcome", "state", "event")
"""What a Run.Observed holds, as the run's summary shows it (wait-for design D10)."""


class Recording(Protocol):
    """What a fold needs of a recorded event."""

    @property
    def stream(self) -> UUID | str: ...
    @property
    def topic(self) -> str: ...
    @property
    def state(self) -> bytes: ...
    @property
    def lineage(self) -> dict[str, Any] | None: ...


def _state(recording: Recording) -> dict[str, Any]:
    state = strict_json.loads(recording.state)
    if not isinstance(state, dict):
        raise TypeError("a run event's state is a JSON object")
    return state


def _at(recording: Recording) -> str:
    lineage = recording.lineage or {}
    at = lineage.get("at")
    if not isinstance(at, str):
        raise TypeError("a run event troupe recorded carries its lineage time")
    return at


_PART_FILES = ("transcript", "transcriptFormat", "stderr")
"""What a run summary's part holds of each runner process (runner-resume D9)."""


@dataclass
class RunView:
    """What the runs projection knows about one run."""

    run_id: str
    started: dict[str, Any] | None = None
    started_by: dict[str, Any] | None = None
    started_at: str | None = None
    events: int = 0
    reported: dict[str, Any] | None = None
    clones: list[str] | None = None
    branch_base: str | None = None
    """A person's step's branch's first commit, from its Run.WorktreeMade (person-steps D9)."""
    usage: dict[str, Any] | None = None
    cost: dict[str, Any] | None = None
    turns: int | None = None
    """The turns its results counted, summed across its parts; None when none counted them."""
    paused_active_ms: int = 0
    """How long the runner processes before its pauses ran, summed: what's taken off its timeout
    when it's carried on (runner-resume design D9)."""
    ended: dict[str, Any] | None = None
    ended_at: str | None = None
    exited: dict[str, Any] | None = None
    """Its ``Run.Exited``: the exit its step took, ``{exit, reason?}``; None before its end, for a
    cancelled run, or one an older troupe recorded (flow-steps-map design D4, D8)."""
    exited_by: dict[str, Any] | None = None
    """Who chose its exit, as its ``Run.Exited`` lineage names them (step-exits design D4)."""
    exited_at: str | None = None
    settled: str | None = None
    settled_at: str | None = None
    notices: list[m.RunNotice] = field(default_factory=list)
    log: list[m.LogEntry] = field(default_factory=list)
    conflict: dict[str, Any] | None = None
    """Its landing conflict, the open cue: its files, role and when (remove-gates design D3)."""
    landing: dict[str, Any] | None = None
    """What troupe's landing check did with its work, as the summary's landing data: clean, or
    conflict with its files, and how a person settled a conflict (remove-gates design D2, D5)."""
    kept_files: list[str] | None = None
    """The files an acceptance changed."""
    gated_before: bool = False
    """It holds a gate's event, which a troupe before remove-gates recorded: an older record, read
    only as history and discarded (remove-gates design D10)."""
    went_on_at: str | None = None
    """When the step its exit routed to started on its work: a later run's ``came_from`` names
    it (remove-gates design D7). Set by ``fold_runs``, which sees the performance's runs."""
    pauses: list[dict[str, Any]] = field(default_factory=list)
    """Each pause, in recorded order, as the summary's pause data: its cue, when, and its resume or
    answer once carried on (pause-and-resume D6, D10). A tool's run has at most one; an actor's
    run any number, each with the call it paused on (runner-resume design D8)."""
    observations: list[dict[str, Any]] = field(default_factory=list)
    """What a wait-for's source answered, in recorded order: each Run.Observed's payload, with
    who saw it (``by``, the source's actor id) and when it was recorded (``at``) (wait-for design
    D5, D10)."""
    observed_since_resume: int = 0
    """How many observations were recorded before the run's latest resume: those after it belong
    to the pause that follows (its start's check is recorded just before it), never to an earlier
    one (wait-for design D10)."""
    pause_observations: tuple[int, int | None] = (0, None)
    """The latest pause's observations, as a slice of ``observations``: from the first recorded
    since the resume before it, to its own resume (None while it's paused)."""
    mid_step: dict[str, Any] | None = None
    """An actor's run's latest pause as recorded: its call (with its input), conversation, part,
    workspace and scratch directory, what carrying it on needs (runner-resume design D10, D11).
    Not in the summary, which names only the call."""
    part_audits: list[dict[str, Any]] = field(default_factory=list)
    """Each paused part's audit, in recorded order: the run's end merges them into its own (D10)."""
    part_shared: list[dict[str, Any]] = field(default_factory=list)
    """Each paused part's shared-state changes, in recorded order: the run's end composes them
    with its own (D10)."""
    parts: list[dict[str, Any]] = field(default_factory=list)
    """Each paused part's transcript, its format and stderr, in recorded order (D9)."""
    performance: str | None = None
    """The performance the run is a step of, from its start's lineage (spec: performances). Never
    None for a run recorded now: the store refuses recording a run event without one, and refuses
    format 1 records, from before performances."""
    ends: tuple[dict[str, Any], ...] = ()
    """Every end its own stream holds, as runEnd data, when branches that each recorded on it
    were merged; empty when its history is one line. Set by the query that reads the store's
    heads, never by the fold (#572, merge-fork-winner design D1, D2)."""

    def apply(self, recording: Recording, *, keep_log: bool) -> None:
        state = _state(recording)
        if recording.topic == STARTED:
            self.started = state
            self.started_by = (recording.lineage or {}).get("actor")
            self.started_at = _at(recording)
            self.performance = (recording.lineage or {}).get("performance")
        elif recording.topic == WORKTREE_MADE:
            self.clones = state["clones"]
            self.branch_base = state.get("base")
        elif recording.topic == REPORTED:
            self.events += 1
            event = state["event"]
            if state["seq"] == 0 and event.get("type") == "init":
                runner = event["runner"]
                self.reported = {"name": runner["name"], "version": runner["version"]}
            elif event.get("type") == "result":
                # A paused result's counts and cost are its part's: the run's are the sum of its
                # parts' (runner-resume design D9).
                usage, cost = _usage_and_cost(event)
                self.usage = _sum_usage(self.usage, usage)
                self.cost = _sum_cost(self.cost, cost)
                if "turns" in event:
                    self.turns = (self.turns or 0) + event["turns"]
            if keep_log:
                self.log.append(logged(self.run_id, state, _at(recording)))
        elif recording.topic == NOTICED:
            at = _at(recording)
            notice = m.NoticeData.from_data(state["notice"])
            self.notices.append(m.RunNotice(at=at, notice=notice))
            if keep_log:
                self.log.append(m.LoggedNotice(run_id=self.run_id, at=at, notice=notice))
        elif recording.topic == ENDED:
            self.ended = state
            self.ended_at = _at(recording)
        elif recording.topic == EXITED:
            self._exited(recording, state)
        elif recording.topic in (PAUSED, RESUMED, ANSWERED):
            self._pause_event(recording, state)
            if keep_log:
                self._log_pause(recording.topic)
        elif recording.topic == OBSERVED:
            self._observed(recording, state, keep_log=keep_log)
        elif recording.topic == LANDING_CONFLICTED:
            at = _at(recording)
            self.conflict = {"files": state["files"], "role": state["role"], "at": at}
            self.landing = {"outcome": "conflict", "files": state["files"], "at": at}
        elif recording.topic in (CHANGES_ACCEPTED, CHANGES_DISCARDED):
            self.settled = "accepted" if recording.topic == CHANGES_ACCEPTED else "discarded"
            self.settled_at = _at(recording)
            self.kept_files = state.get("files")
            self._landed(recording, state)
        elif recording.topic in OLD_TOPICS:
            self._old(recording, state, keep_log=keep_log)

    def _landed(self, recording: Recording, state: dict[str, Any]) -> None:
        """What a settle says of the landing: troupe's clean landing (its acceptance carries
        troupe's landing entry), or how a person settled a conflict (remove-gates design D5)."""
        lineage = recording.lineage or {}
        if "role" in state:
            settled = {
                "by": self.settled,
                "actor": lineage.get("actor"),
                "role": state["role"],
                "holder": state["holder"],
                "reason": lineage.get("reason"),
                "at": _at(recording),
            }
            if self.landing is not None:
                self.landing["settled"] = _present(settled)
            return
        for approval in lineage.get("approvals") or []:
            if (approval.get("landing") or {}).get("outcome") == "clean":
                self.landing = {"outcome": "clean", "at": _at(recording)}

    def _old(self, recording: Recording, state: dict[str, Any], *, keep_log: bool) -> None:
        """A gate's event an older troupe recorded, read as history (remove-gates design D10): an
        approval between steps is the work going on, a rejection a discard, and an approval to
        keep at the end or a cue leave the changes as they were. Logs show each as recorded."""
        self.gated_before = True
        if recording.topic == CHANGES_APPROVED and not state.get("atEnd"):
            self.went_on_at = _at(recording)
        elif recording.topic == CHANGES_REJECTED:
            self.settled = "discarded"
            self.settled_at = _at(recording)
        if keep_log and self.performance is not None:
            at = _at(recording)
            notice = m.NoticeData.from_data(
                {
                    "code": "performance.older-record",
                    "problem": f"Recorded by an older troupe: {_gate_said(recording, state)}.",
                    "fix": "Nothing to do: this is history.",
                    "details": {"performance": self.performance},
                }
            )
            self.log.append(m.LoggedNotice(run_id=self.run_id, at=at, notice=notice))

    def _pause_event(self, recording: Recording, state: dict[str, Any]) -> None:
        """A tool's run's pause, and its resume or answer (pause-and-resume D10; questions
        D13)."""
        lineage = recording.lineage or {}
        if recording.topic == PAUSED:
            pause = {"cue": state["cue"], "pausedAt": _at(recording)}
            if "call" in state:
                pause["call"] = {"callId": state["call"]["callId"], "tool": state["call"]["tool"]}
                self.paused_active_ms += state["part"]["activeMs"]
                part = state["part"]
                self.parts.append({key: part[key] for key in _PART_FILES})
                if "audit" in state["part"]:
                    self.part_audits.append(state["part"]["audit"])
                if "shared" in state["part"]:
                    self.part_shared.append(state["part"]["shared"])
                self.mid_step = {
                    key: state[key]
                    for key in ("call", "conversation", "part", "workspace", "scratch", "expected")
                    if key in state
                }
            self.pauses.append(pause)
            self.pause_observations = (self.observed_since_resume, None)
            return
        if self.pause is None:
            return
        if recording.topic == RESUMED:
            self.observed_since_resume = len(self.observations)
            self.pause_observations = (self.pause_observations[0], self.observed_since_resume)
            self.pause["resumed"] = _present(
                {
                    "by": lineage.get("actor"),
                    "at": _at(recording),
                    "early": state["early"],
                    "reason": lineage.get("reason"),
                }
            )
        else:
            self.pause["answered"] = _present(
                {
                    "by": lineage.get("actor"),
                    "at": _at(recording),
                    "role": state["role"],
                    "holder": state.get("holder"),
                    "answer": state["answer"],
                    "reason": lineage.get("reason"),
                    "recommended": state["recommended"],
                }
            )

    def _observed(self, recording: Recording, state: dict[str, Any], *, keep_log: bool) -> None:
        """What a wait-for's source saw, with its system actor and when (wait-for design D10): an
        actor's run's among its events too; a tool's run's are in its summary."""
        actor = (recording.lineage or {}).get("actor") or {}
        seen = {key: state[key] for key in _OBSERVED if key in state}
        observed = {**seen, "by": actor.get("id"), "at": _at(recording)}
        self.observations.append(observed)
        if keep_log and self.tool is None:
            self.log.append(
                m.LoggedObservation.from_data(
                    {"kind": "run-observed", "runId": self.run_id, **observed}
                )
            )

    def _log_pause(self, topic: str) -> None:
        """An actor's run's pause, resume or answer, in its place among the run's events
        (runner-resume D12; mid-step-ask D10). A tool's run has no events: its summary shows its
        pause."""
        pause = self.pause
        if pause is None or "call" not in pause:
            return
        if topic == PAUSED:
            self.log.append(
                m.LoggedPause.from_data(
                    {"kind": "run-paused", "runId": self.run_id, "at": pause["pausedAt"]}
                    | {"cue": pause["cue"], "call": pause["call"]}
                )
            )
        elif topic == RESUMED:
            self.log.append(
                m.LoggedResume.from_data(
                    {"kind": "run-resumed", "runId": self.run_id, **pause["resumed"]}
                )
            )
        elif topic == ANSWERED:
            self.log.append(
                m.LoggedAnswer.from_data(
                    {"kind": "run-answered", "runId": self.run_id, **pause["answered"]}
                )
            )

    @property
    def workspace(self) -> dict[str, Any]:
        """The run's workspace as its start recorded it, with a worktree's clone mechanisms once
        it is made."""
        if self.started is None:
            raise ValueError(f"run {self.run_id} has no recorded start to read its workspace from")
        if self.tool is not None:
            raise ValueError(f"run {self.run_id} is a tool's, which has no workspace")
        recorded: dict[str, Any] = self.started["workspace"]
        if self.clones is not None:
            return {**recorded, "clones": self.clones}
        return recorded

    @property
    def captured(self) -> dict[str, Any] | None:
        """The changes the run's end recorded, if it has an end that recorded any."""
        changes = (self.ended or {}).get("changes")
        return changes if isinstance(changes, dict) else None

    @property
    def tool(self) -> dict[str, Any] | None:
        """A tool's run's tool and inputs; None for an actor's run (pause-and-resume D4)."""
        tool = (self.started or {}).get("tool")
        return tool if isinstance(tool, dict) else None

    @property
    def person(self) -> dict[str, Any] | None:
        """A person's step's ``{role}``; None for an actor's or a tool's run (person-steps D9)."""
        person = (self.started or {}).get("person")
        return person if isinstance(person, dict) else None

    @property
    def pause(self) -> dict[str, Any] | None:
        """The run's latest pause, as the summary's pause data; None when it never paused."""
        return self.pauses[-1] if self.pauses else None

    @property
    def latest_observations(self) -> list[dict[str, Any]]:
        """What a wait-for's source answered for the run's latest pause, in recorded order: none
        of an earlier pause's, which an actor's run may have had (wait-for design D10)."""
        start, end = self.pause_observations
        return self.observations[start:end]

    def pause_shown(self) -> dict[str, Any] | None:
        """The latest pause as the summary shows it: a wait-for's with its last check, from its
        own observations (wait-for design D10)."""
        if self.pause is None or self.pause["cue"].get("kind") != "event":
            return self.pause
        seen = self.latest_observations
        if not seen:
            return self.pause
        state = seen[-1]["state"]
        return {
            **self.pause,
            "last": {"status": state["status"], "observedAt": state["observedAt"]},
        }

    @property
    def paused(self) -> bool:
        """Whether the run is paused on its cue: a pause with no end, and for an actor's run, no
        resume or answer of its latest pause either, since its next part then runs (runner-resume
        D8; mid-step-ask design D7)."""
        if self.pause is None or self.ended is not None:
            return False
        return self.tool is not None or not ({"resumed", "answered"} & self.pause.keys())

    @property
    def name(self) -> str:
        """The run's actor, its tool's name, or a person's step's role."""
        if self.started is None:
            raise ValueError(f"run {self.run_id} has no recorded start to name it from")
        tool, person = self.tool, self.person
        if person is not None:
            return str(person["role"])
        return str(tool["name"] if tool is not None else self.started["actor"])

    def changes(self) -> dict[str, Any] | None:
        """A worktree run's changes and their state; None for a run in the theatre or a tool's."""
        if self.tool is not None:
            return None
        workspace = self.workspace
        if workspace.get("kind") != "worktree":
            return None
        captured = self.captured or {}
        data: dict[str, Any] = {
            key: captured[key]
            for key in (
                "diff",
                "sofar",
                "added",
                "modified",
                "deleted",
                "leftOut",
                "shared",
                "error",
            )
            if key in captured
        }
        if self.ends:
            # Its own history forked: no branch's settle is the run's (#572). The captured work is
            # the same on every branch, which ended the run once, before it was settled.
            data["state"] = "forked"
            data["ends"] = list(self.ends)
            return data
        if self.settled is not None:
            data["state"] = self.settled
            data["settledAt"] = self.settled_at
            if self.kept_files:
                data["files"] = self.kept_files
            return data
        if self.conflict is not None:
            data["state"] = "conflicted"
            data["conflict"] = dict(self.conflict)
            data["worktree"] = workspace["path"]
            return data
        built = bool(workspace.get("builtOn"))
        if self.went_on_at is not None and ("sofar" if built else "diff") in captured:
            # Its exit routed to a step, which started on its work (remove-gates design D7).
            data["state"] = "went-on"
            data["settledAt"] = self.went_on_at
            return data
        data["worktree"] = workspace["path"]
        if self.captured is None or "error" in captured:
            data["state"] = "uncaptured"
        else:
            # A flow's later step's work is the diff so far; any other run's, its own diff.
            has_work = ("sofar" if built else "diff") in captured
            data["state"] = "pending" if has_work else "none"
            if not has_work:
                # A flow's step that undid the work so far: its own diff is the undo, and none
                # of it is left to keep (push 9's review of #553).
                data.pop("diff", None)
        return data

    @property
    def visible(self) -> bool:
        """Whether the run's start is recorded: a run without one isn't shown yet."""
        return self.started is not None

    def summary(self, state: m.State) -> m.RunSummary:
        if self.started is None or self.started_by is None or self.started_at is None:
            raise ValueError(f"run {self.run_id} has no recorded start to summarise")
        started = self.started
        outcome: dict[str, Any] = (self.ended or {}).get("outcome") or {}
        if self.tool is not None:
            return m.RunSummary.from_data(_present(self._tool_summary(state, outcome)))
        if self.person is not None:
            return m.RunSummary.from_data(_present(self._person_summary(state, outcome)))
        summary = {
            "runId": self.run_id,
            "performanceId": self.performance,
            "step": visits.step_name(started),
            "seq": visits.seq_of(started),
            "actor": started["actor"],
            "startedBy": self.started_by,
            "runner": _present(
                {
                    "requested": started["runner_requested"],
                    "reported": self.reported,
                }
            ),
            "stage": started["stage"],
            "effectCheck": started["effect_check"],
            "workspace": self.workspace,
            "state": state,
            "outcome": outcome.get("outcome"),
            "error": outcome.get("error"),
            "exit": self.exit_taken(),
            "audit": outcome.get("audit"),
            "events": self.events,
            "startedAt": self.started_at,
            "endedAt": self.ended_at,
            "transcript": outcome.get("transcript"),
            "transcriptFormat": outcome.get("transcriptFormat"),
            "stderr": outcome.get("stderr"),
            "parts": self._parts(outcome),
            "recording": (self.ended or {}).get("recording"),
            "notices": [notice.to_data() for notice in self.notices] or None,
            "changes": self.changes(),
            "usage": self.usage,
            "cost": self.cost,
            "landing": self.landing,
            "pause": self.pause_shown(),
            "observations": list(self.observations) or None,
        }
        return m.RunSummary.from_data(_present(summary))

    def _exited(self, recording: Recording, state: dict[str, Any]) -> None:
        """Its ``Run.Exited``: the exit, and who chose it and when, from its lineage (step-exits
        design D4)."""
        self.exited = state
        self.exited_by = (recording.lineage or {}).get("actor")
        self.exited_at = _at(recording)

    def exit_taken(self) -> dict[str, Any] | None:
        """The exit its step took and why, ``{exit, reason?, visitLimit?}``, as a summary shows
        it, with the agent that took it and its role, ``by`` and ``role``, when it's a role's
        step's agent's (agent-roles design D5)."""
        if self.exited is None:
            return None
        taken = {
            key: self.exited[key]
            for key in ("exit", "reason", "visitLimit")
            if self.exited.get(key)
        }
        by = self.exited_by or {}
        if self.exited.get("role") and by.get("kind") == "agent":
            taken |= {"by": by["id"], "role": self.exited["role"]}
        return taken

    def _parts(self, outcome: dict[str, Any]) -> list[dict[str, Any]] | None:
        """Each runner process's transcript and stderr, for an actor's run that paused: the parts
        before each pause, then the last, once its end records one (runner-resume D9)."""
        if not self.parts:
            return None
        last = {key: outcome.get(key) for key in _PART_FILES}
        return [*self.parts, last] if last["transcript"] is not None else list(self.parts)

    def _person_summary(self, state: m.State, outcome: dict[str, Any]) -> dict[str, Any]:
        person = self.person or {}
        return {
            "runId": self.run_id,
            "performanceId": self.performance,
            "step": visits.step_name(self.started),
            "seq": visits.seq_of(self.started),
            "person": _present(
                {"role": person.get("role"), "base": self.branch_base, **self._done()}
            ),
            "startedBy": self.started_by,
            "workspace": self.workspace,
            "state": state,
            "outcome": outcome.get("outcome"),
            "error": outcome.get("error"),
            "exit": self.exit_taken(),
            "events": self.events,
            "startedAt": self.started_at,
            "endedAt": self.ended_at,
            "notices": [notice.to_data() for notice in self.notices] or None,
            "changes": self.changes(),
            "landing": self.landing,
            "pause": self.pause_shown(),
        }

    def _done(self) -> dict[str, Any]:
        """Who did a person's step, whether they held its role, and the commit taken: none until
        it's done, nor for an end troupe recorded (person-steps design D16)."""
        by = self.exited_by or {}
        done: dict[str, Any] = {}
        if self.exited is not None and by.get("kind") == "human":
            handle = (by.get("person") or {}).get("handle")
            done = {"doneBy": str(handle or by.get("id")), "holder": self.exited.get("holder")}
        commit = (self.ended or {}).get("commit")
        return done | ({"commit": commit} if commit else {})

    def _tool_summary(self, state: m.State, outcome: dict[str, Any]) -> dict[str, Any]:
        return {
            "runId": self.run_id,
            "performanceId": self.performance,
            "step": visits.step_name(self.started),
            "seq": visits.seq_of(self.started),
            "tool": self.tool,
            "startedBy": self.started_by,
            "state": state,
            "outcome": outcome.get("outcome"),
            "events": self.events,
            "startedAt": self.started_at,
            "endedAt": self.ended_at,
            "notices": [notice.to_data() for notice in self.notices] or None,
            "pause": self.pause_shown(),
            "observations": list(self.observations) or None,
            "output": (self.ended or {}).get("output"),
            # A tool's run that couldn't start: a reference its tool input refused (D6).
            "error": outcome.get("error"),
            "exit": self.exit_taken(),
        }

    def open_cue(self, who: Reader, performed: m.Performed) -> m.OpenCue | None:
        """The run's open landing conflict, as status lists it, with its role's holders as
        ``who`` reads them (status-holders design D3; remove-gates design D3); None when its
        landing doesn't wait. ``performed``: what its performance performed."""
        conflict = self.conflict
        if conflict is None or self.settled is not None or self.started is None or self.ends:
            return None
        if self.performance is None:
            return None
        holding = who.holding(str(conflict["role"]))
        return m.OpenCue(
            performance=self.performance,
            run=self.run_id,
            performed=performed,
            role=conflict["role"],
            files=list(conflict["files"]),
            holders=holding.holders,
            yours=holding.yours,
            raised_at=conflict["at"],
        )


def _usage_and_cost(
    result: Mapping[str, Any],
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """A result event's usage, as it carries it, and its cost with the kind of figure it is:
    ``costUsd`` is reported, ``estimatedCostUsd`` estimated, and a result carries one or neither
    (run-usage-display D1, D2)."""
    cost = None
    if "costUsd" in result:
        cost = {"usd": result["costUsd"], "kind": "reported"}
    elif "estimatedCostUsd" in result:
        cost = {"usd": result["estimatedCostUsd"], "kind": "estimated"}
    return result.get("usage"), cost


def _sum_usage(total: dict[str, Any] | None, part: dict[str, Any] | None) -> dict[str, Any] | None:
    """Two parts' usage, each counter summed; a counter only one reports is that one's."""
    if total is None or part is None:
        return part if total is None else total
    return {key: total.get(key, 0) + part.get(key, 0) for key in {**total, **part}}


def _sum_cost(total: dict[str, Any] | None, part: dict[str, Any] | None) -> dict[str, Any] | None:
    """Two parts' cost, summed: estimated when either is."""
    if total is None or part is None:
        return part if total is None else total
    kind = "reported" if total["kind"] == part["kind"] == "reported" else "estimated"
    return {"usd": total["usd"] + part["usd"], "kind": kind}


def _present(data: dict[str, Any]) -> dict[str, Any]:
    """``data`` without the fields that have nothing to say: absent, never null (omit-nulls)."""
    return {key: value for key, value in data.items() if value is not None}


def logged(run_id: str, reported: Mapping[str, Any], at: str) -> m.LoggedEvent:
    """A Run.Reported event's state as a logged event."""
    return m.LoggedEvent.from_data(
        {
            "kind": "event",
            "runId": run_id,
            "seq": reported["seq"],
            "at": at,
            "event": reported["event"],
        }
    )


def run_id_of(recording: Recording) -> str:
    return str(UUID(str(recording.stream)))


def fold_runs(recordings: Iterable[Recording], *, keep_log: bool = False) -> dict[str, RunView]:
    """Every run in ``recordings``, in the order each was first seen. A run a later run's
    ``came_from`` names, among them, went on: its work was taken on by the step its exit routed
    to (remove-gates design D7)."""
    runs: dict[str, RunView] = {}
    for recording in recordings:
        run_id = run_id_of(recording)
        runs.setdefault(run_id, RunView(run_id)).apply(recording, keep_log=keep_log)
    for view in runs.values():
        came_from = (view.started or {}).get("came_from") or {}
        before = runs.get(str(came_from.get("run")))
        if before is not None and view.started_at is not None and before.went_on_at is None:
            before.went_on_at = view.started_at
    return runs


def _gate_said(recording: Recording, state: dict[str, Any]) -> str:
    """What a gate's event an older troupe recorded said, in a line (remove-gates design D10)."""
    actor = ((recording.lineage or {}).get("actor") or {}).get("id") or "unknown"
    if recording.topic == GATE_PASSED:
        files = ", ".join(state.get("files") or [])
        return f"{state.get('approver')} passed the gate to {state.get('to')}: {files} conflict"
    if recording.topic == CUE_RAISED:
        return f"its gate waited for {state.get('role')}"
    if recording.topic == CHANGES_APPROVED:
        return f"approved by {actor} as {state.get('role')}"
    return f"rejected by {actor} as {state.get('role')}"
