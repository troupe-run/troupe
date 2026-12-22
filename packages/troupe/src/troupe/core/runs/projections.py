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
    NOTICED,
    OBSERVED,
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
    gate: list[dict[str, Any]] = field(default_factory=list)
    """The gate's steps, in recorded order, as gateStep data (manual-gates design D6)."""
    cue: dict[str, Any] | None = None
    """The cue raised at the gate: its role and when."""
    kept_files: list[str] | None = None
    """The files an acceptance changed."""
    went_on_as: tuple[str, str] | None = None
    """For a flow's step let go on (Run.ChangesApproved): the approval's role and the change id
    in its lineage, which tells the clone that approved it from any other (#553 deep review pass
    6, P6-1)."""
    at_end: bool = False
    """Its changes were approved to be kept at the flow's end (pause-and-resume D13)."""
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
        elif recording.topic == GATE_PASSED:
            self.gate.append(
                {
                    "step": "passed",
                    "approver": state["approver"],
                    "to": state["to"],
                    "files": state["files"],
                    "at": _at(recording),
                }
            )
        elif recording.topic in (PAUSED, RESUMED, ANSWERED):
            self._pause_event(recording, state)
            if keep_log:
                self._log_pause(recording.topic)
        elif recording.topic == OBSERVED:
            self._observed(recording, state, keep_log=keep_log)
        elif recording.topic == CUE_RAISED:
            if self.settled == "approved" and self.at_end:
                # The landing's cue, after an approval to keep at the end: the changes wait
                # again (pause-and-resume D13).
                self.settled = None
                self.settled_at = None
            self.cue = {"role": state["role"], "raisedAt": _at(recording)}
            self.gate.append({"step": "cue", "role": state["role"], "at": _at(recording)})
        elif recording.topic in (
            CHANGES_ACCEPTED,
            CHANGES_DISCARDED,
            CHANGES_REJECTED,
            CHANGES_APPROVED,
        ):
            self.settled = {
                CHANGES_ACCEPTED: "accepted",
                CHANGES_DISCARDED: "discarded",
                CHANGES_REJECTED: "rejected",
                CHANGES_APPROVED: "approved",
            }[recording.topic]
            self.settled_at = _at(recording)
            self.kept_files = state.get("files")
            if recording.topic == CHANGES_APPROVED:
                self.at_end = bool(state.get("atEnd"))
            self._answered(recording, state)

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

    def _answered(self, recording: Recording, state: dict[str, Any]) -> None:
        """The gate's answer, when the settling event is one: an acceptance whose lineage carries
        an approval, or a rejection."""
        lineage = recording.lineage or {}
        if recording.topic in (CHANGES_ACCEPTED, CHANGES_APPROVED):
            # The gate's approval comes after a landing's path of exits (step-exits design D12).
            gates = [entry for entry in lineage.get("approvals") or [] if "exit" not in entry]
            if not gates:
                return
            role, held, step = gates[-1]["role"], gates[-1]["holder"], "approved"
            if recording.topic == CHANGES_APPROVED:
                self.went_on_as = (str(role), str(lineage.get("change")))
        elif recording.topic == CHANGES_REJECTED:
            role, held, step = state["role"], state["holder"], "rejected"
        else:
            return
        self.gate.append(
            _present(
                {
                    "step": step,
                    "role": role,
                    "holder": held,
                    "actor": lineage.get("actor"),
                    "reason": lineage.get("reason"),
                    "at": _at(recording),
                }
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
        """The run's actor, or its tool's name."""
        if self.started is None:
            raise ValueError(f"run {self.run_id} has no recorded start to name it from")
        tool = self.tool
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
            # the same on every branch, which ended the run once, before its gate.
            data["state"] = "forked"
            data["ends"] = list(self.ends)
            return data
        if self.settled is not None:
            data["state"] = self.settled
            data["settledAt"] = self.settled_at
            if self.settled == "approved" and self.at_end:
                data["atEnd"] = True
            if self.kept_files:
                data["files"] = self.kept_files
            return data
        data["worktree"] = workspace["path"]
        if self.cue is not None:
            data["state"] = "waiting"
            data["cue"] = self.cue
        elif self.captured is None or "error" in captured:
            data["state"] = "uncaptured"
        else:
            # A flow's later step's work is the diff so far; any other run's, its own diff.
            built = bool(workspace.get("builtOn"))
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
            "approvers": started.get("approvers"),
            "gate": list(self.gate) or None,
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
        """The exit its step took and why, ``{exit, reason?}``, as a summary shows it."""
        if self.exited is None:
            return None
        return {key: self.exited[key] for key in ("exit", "reason") if self.exited.get(key)}

    def _parts(self, outcome: dict[str, Any]) -> list[dict[str, Any]] | None:
        """Each runner process's transcript and stderr, for an actor's run that paused: the parts
        before each pause, then the last, once its end records one (runner-resume D9)."""
        if not self.parts:
            return None
        last = {key: outcome.get(key) for key in _PART_FILES}
        return [*self.parts, last] if last["transcript"] is not None else list(self.parts)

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

    def open_cue(self, who: Reader) -> m.OpenCue | None:
        """The run's open cue, as status lists it, with its role's holders as ``who`` reads them
        (status-holders design D3); None when nothing waits at its gate."""
        if self.cue is None or self.settled is not None or self.started is None or self.ends:
            return None
        holding = who.holding(str(self.cue["role"]))
        return m.OpenCue(
            run=self.run_id,
            actor=self.started["actor"],
            role=self.cue["role"],
            holders=holding.holders,
            yours=holding.yours,
            raised_at=self.cue["raisedAt"],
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
    """Every run in ``recordings``, in the order each was first seen."""
    runs: dict[str, RunView] = {}
    for recording in recordings:
        run_id = run_id_of(recording)
        runs.setdefault(run_id, RunView(run_id)).apply(recording, keep_log=keep_log)
    return runs
