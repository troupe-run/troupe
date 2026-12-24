"""What a flow's step is told, and what it can read of the steps before it (spec: flows, "A step
is told the performance's direction, its own, and the step before", "Earlier steps' history is
readable in each step's worktree"; actor-sequences design D6).

A step's direction holds, in order: the performance's direction, the step's own direction, the
previous step's brief in full, and one line for each earlier step. It's stored by reference, as
every direction is, so the run's start records exactly what the step was told. Before its runner
starts, the step's worktree also holds ``.troupe/performance/<seq>-<step id>/`` for each
earlier step: its ``step.json`` (every kind of step's read-back), its brief, its diff (an
actor's) or its output (a tool's, as ``output.json``), and its log, and ``inputs.json`` holds the
performance's inputs when it has any (step-references design D8). ``.troupe/`` is never part of
a diff, and no runner's tools change anything under it.
"""

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol

from troupe.core.client import messages as m
from troupe.core.value_text import value_text
from troupe.core.workspaces import HISTORY
from troupe_plugin_sdk import values

_HEADER = re.compile(rb"^diff --git (.*)$", re.MULTILINE)
_QUOTED = rb'"((?:[^"\\]|\\.)*)"'
_TARGET = re.compile(rb"\A(?:" + _QUOTED + rb"|a/\S+) (?:" + _QUOTED + rb"|b/(.+))\Z")
_ESCAPES = {b"a": 7, b"b": 8, b"t": 9, b"n": 10, b"v": 11, b"f": 12, b"r": 13, b'"': 34, b"\\": 92}


def _unquote(quoted: bytes) -> bytes:
    """A path git quoted C-style (core.quotepath): its escapes and octal bytes undone."""
    out = bytearray()
    index = 0
    while index < len(quoted):
        char = quoted[index : index + 1]
        if char != b"\\":
            out += char
            index += 1
            continue
        following = quoted[index + 1 : index + 2]
        if following.isdigit():
            out.append(int(quoted[index + 1 : index + 4], 8))
            index += 4
        else:
            out.append(_ESCAPES.get(following, following[0] if following else 92))
            index += 2
    return bytes(out)


def _instant(data: object) -> datetime:
    """A recorded datetime value as an instant."""
    value = values.read_value(data, field="output")
    if not isinstance(value, values.DateTimeValue):
        raise TypeError("a tool's due and resumed are datetimes")
    return value.value


@dataclass(frozen=True)
class ToolBrief:
    """What a tool's step did, as its run recorded it: its inputs, its output, and its pause and
    resume, each as recorded data (pause-and-resume D12)."""

    inputs: dict[str, Any]
    output: dict[str, Any]
    pause: dict[str, Any] | None = None

    @property
    def question(self) -> dict[str, Any] | None:
        """The question an ask asked, as recorded in its pause's cue; None for any other tool."""
        cue = (self.pause or {}).get("cue") or {}
        question = cue.get("question")
        return question if cue.get("kind") == "answer" and isinstance(question, dict) else None

    def given(self) -> str:
        """Its inputs as a phrase: ``for 10m``."""
        return ", ".join(f"{key} {value_text(value)}" for key, value in self.inputs.items())

    def asked_for(self) -> str | None:
        """What an ask asked for, and what it recommended, as its inputs read: ``It asked for
        choice: ship, hold, recommending ship (it's one line).`` (ask-inputs-text design D6). None
        when it has no answer input, as no other tool does."""
        if "answer" not in self.inputs:
            return None
        said = f"It asked for {value_text(self.inputs['answer'])}"
        if "recommendation" in self.inputs:
            said += f", recommending {value_text(self.inputs['recommendation'])}"
        return said + "."

    def said(self) -> str:
        """What it did, in a sentence: for an answered ask, what it asked for, then its answer."""
        if self.question is not None and "answer" in self.output:
            output = self.output
            answered = (
                f"Answered {value_text(output['answer'])} by {value_text(output.get('by'))}, as "
                f"{value_text(output.get('role'))}: {value_text(output.get('reason'))}."
            )
            asked = self.asked_for()
            return answered if asked is None else f"{asked}\n{answered}"
        if {"pr", "transition", "at"} <= self.output.keys():
            return _saw(self.output)
        due, resumed = self.output.get("due"), self.output.get("resumed")
        if due is None or resumed is None:
            parts = [f"{key} {value_text(value)}" for key, value in self.output.items()]
            return ("Its output: " + ", ".join(parts) + ".") if parts else "It had no output."
        if self.pause is None and _instant(due) < _instant(resumed):
            # Due before its run started, so it never paused (wait-until design D6).
            return (
                f"Already due {value_text(due)} when it started; carried on {value_text(resumed)}."
            )
        text = f"Due {value_text(due)}, carried on {value_text(resumed)}"
        resume = (self.pause or {}).get("resumed") or {}
        if resume.get("early"):
            who = (resume.get("by") or {}).get("id", "someone")
            reason = resume.get("reason")
            text += f", cut short by {who}" + (f": {reason}" if reason else "")
        return text + "."


_SAW = {
    "opened": "opened",
    "ready": "marked ready",
    "blocked": "seen blocked",
    "merged": "merged",
    "closed": "closed",
}
"""What a wait-for saw happen, as its brief says it (wait-for design D6)."""


def _saw(output: dict[str, Any]) -> str:
    """A wait-for's output in a sentence: ``PR #12 merged by ada at 10:31 UTC on 2026-12-05.``,
    and for blocked, ``PR #12 seen blocked at 10:42 UTC on 2026-12-05: conflict, failing-check.``
    (wait-for design D6). ``at`` is recorded in UTC, so it reads the same on every machine."""
    [transition] = output["transition"]["value"]
    at = _instant(output["at"]).astimezone(UTC)
    said = f"PR #{value_text(output['pr'])} {_SAW[transition]}"
    if "by" in output:
        said += f" by {value_text(output['by'])}"
    said += f" at {at:%H:%M} UTC on {at:%Y-%m-%d}"
    reasons = (output.get("reasons") or {}).get("value")
    return said + (f": {', '.join(reasons)}." if reasons else ".")


@dataclass(frozen=True)
class Earlier:
    """A step that has run: where it was, its actor, how it ended, what it changed, what it
    said last, and its log, as its run's events recorded them."""

    index: int
    actor: str
    outcome: str
    files: tuple[str, ...]
    message: str | None
    diff: bytes | None
    log: Sequence[m.LogEntry]
    tool: ToolBrief | None = None
    """A tool's step: what it was given and did; None for an actor's (``actor`` then names the
    tool)."""
    step_id: str | None = None
    """The step's id, as its run's start recorded it; None for a run an older troupe recorded,
    which named its step by number (flow-steps-map design D5, D8)."""
    exit: str | None = None
    """The exit its run took, ``done``, ``failed`` or ``timeout``; None when it recorded none."""
    changes: str | None = None
    """What has been done with an actor step's changes (its changes' state); None for a tool's
    step, or an actor's step in the theatre."""
    outputs: Mapping[str, Any] | None = None
    """An actor's step's outputs, by name, as its run's end recorded them, empty when its run set
    none or didn't succeed; None when the actor declares none, or for a tool's step
    (agent-step-tools design D10)."""
    person: Mapping[str, Any] | None = None
    """A person's step: ``by``, who did it (None when troupe took its timeout exit), and
    ``holder``, whether they hold its role; its ``message`` is theirs (person-steps, flows spec).
    None for any other step."""

    def read_back(self, visit: int = 1) -> dict[str, Any]:
        """Its ``step.json``: the shape every kind of step reads back in
        (protocol/schemas/performance/step.schema.json; step-references design D8), with
        ``visit``, its run's visit of its step (step-loops design D6)."""
        status: dict[str, Any] = {"outcome": self.outcome}
        if self.tool is None and self.changes is not None:
            status["changes"] = self.changes
        kind = "tool" if self.tool is not None else "actor" if self.person is None else "person"
        data: dict[str, Any] = {
            "step": self.named,
            "seq": self.index,
            "visit": visit,
            "kind": kind,
            ("tool" if self.tool is not None else "performer"): self.actor,
            "inputs": dict(self.tool.inputs) if self.tool is not None else {},
            "outputs": dict(self.tool.output if self.tool is not None else self.outputs or {}),
            "status": status,
        }
        if self.person is not None and self.person.get("by") is not None:
            # Who did it; none when nobody did by its deadline (person-steps design D20).
            data["person"] = {"by": self.person["by"], "holder": self.person.get("holder", True)}
        if self.exit is not None:
            data["exit"] = self.exit
        return data

    @property
    def named(self) -> str:
        """The step's id; for a run an older troupe recorded, its actor's or tool's name."""
        return self.step_id if self.step_id is not None else self.actor

    @property
    def said(self) -> str:
        """How a brief names the step: ``pause (wait)``, its id and its tool or actor, or just
        ``write`` when its id is that name (flow-steps-map design D5)."""
        return self.named if self.named == self.actor else f"{self.named} ({self.actor})"

    @property
    def folder(self) -> str:
        """Its history folder, relative to the theatre's place in a later step's worktree."""
        return f"{HISTORY}/{self.index}-{self.named}"

    def brief(self) -> str:
        """Its brief, in full."""
        if self.tool is not None and self.tool.question is not None:
            question = self.tool.question
            asked = f'{self.said} {question.get("to")} "{question.get("headline")}"'
            return f"Step {asked}: {self.outcome}.\n{self.tool.said()}"
        if self.tool is not None:
            given = f" {self.tool.given()}" if self.tool.inputs else ""
            return f"Step {self.said}{given}: {self.outcome}.\n{self.tool.said()}"
        files = ", ".join(self.files) if self.files else "nothing"
        if self.person is not None:
            return self._person_brief(files)
        lines = [
            f"Step {self.said}: {self.outcome}.",
            f"Files it changed: {files}.",
        ]
        if self.message:
            lines.append(f"What it said last: {self.message}")
        if self.outputs:
            said = ", ".join(f"{key}: {value_text(value)}" for key, value in self.outputs.items())
            lines.append(f"Outputs: {said}")
        return "\n".join(lines)

    def _person_brief(self, files: str) -> str:
        """A person's step's brief: who did it, as which role, the exit they took, the files
        their commit changed, and their message in full (person-steps, flows spec)."""
        person = self.person or {}
        by = person.get("by")
        if by is None:
            return (
                f"Step {self.said}: nobody did it by its deadline, so it took its exit "
                f"{self.exit or 'timeout'}.\nFiles it changed: {files}."
            )
        held = "" if person.get("holder", True) else f", though they don't hold {self.actor}"
        lines = [
            f"Step {self.said}: done by {by}, as {self.actor}{held}, with the exit {self.exit}.",
            f"Files {by}'s commit changed: {files}.",
        ]
        if self.message:
            lines.append(f"What {by} said: {self.message}")
        return "\n".join(lines)

    def line(self) -> str:
        """Its one line in a later step's direction."""
        if self.tool is not None:
            return f"{self.said}, {self.outcome}: {self.folder}/"
        count = len(self.files)
        noun = "file" if count == 1 else "files"
        said = self.said
        if self.person is not None:
            by = self.person.get("by")
            who = f"done by {by}" if by else "nobody by its deadline"
            said = f"{self.named} ({self.actor}, {who})"
        return f"{said}, {self.outcome}, {count} {noun}: {self.folder}/"


def changed_files(diff: bytes | None) -> tuple[str, ...]:
    """The files a git diff changes, from its ``diff --git`` headers, in its order, including the
    paths git quotes, such as non-ASCII ones."""
    if not diff:
        return ()
    found: list[str] = []
    for header in _HEADER.findall(diff):
        if b'"' not in header and header.startswith(b"a/"):
            # Unquoted, it names the same path twice (diffs are taken with --no-renames), and a
            # path may hold " b/" itself: read it by length, not at the first " b/".
            rest = header[2:]
            path = rest[: (len(rest) - 3) // 2]
        else:
            target = _TARGET.match(header)
            if target is None:
                continue
            quoted_b, plain_b = target.group(2), target.group(3)
            path = _unquote(quoted_b)[2:] if quoted_b is not None else plain_b
        name = path.decode("utf-8", "replace")
        if name not in found:
            found.append(name)
    return tuple(found)


def diff_counts(diff: bytes) -> tuple[int, int, int]:
    """How many files a git diff adds, modifies and deletes, from each file's header block, as
    ``--name-status`` counts them. A type change (a symlink becoming a file, or the reverse) is
    written as two blocks under one header, a deletion then an addition; it counts as one
    modified file, as name-status's ``T`` does (#553 deep review pass 8, N8-1)."""
    counts = {"added": 0, "modified": 0, "deleted": 0}
    found = list(_HEADER.finditer(diff))
    previous: tuple[bytes, str] | None = None
    for index, match in enumerate(found):
        end = found[index + 1].start() if index + 1 < len(found) else len(diff)
        block = diff[match.start() : end]
        header = match.group(0).splitlines()[0]
        if b"\nnew file mode " in block:
            kind = "added"
        elif b"\ndeleted file mode " in block:
            kind = "deleted"
        else:
            kind = "modified"
        if previous is not None and previous[0] == header:
            counts[previous[1]] -= 1  # the first half of a type change
            kind = "modified"
            previous = None
        else:
            previous = (header, kind)
        counts[kind] += 1
    return counts["added"], counts["modified"], counts["deleted"]


class StepEnd(Protocol):
    """What a brief reads of a run's view: a RunView, which this module mustn't import."""

    @property
    def person(self) -> dict[str, Any] | None: ...
    @property
    def exited(self) -> dict[str, Any] | None: ...
    @property
    def exited_by(self) -> dict[str, Any] | None: ...
    @property
    def ended(self) -> dict[str, Any] | None: ...


def said_last(view: StepEnd) -> str | None:
    """What a step said last: a person's ``--message``, its exit's reason, or its run's result's
    message (person-steps, flows spec)."""
    if view.person is None:
        return final_message(view.ended)
    reason = (view.exited or {}).get("reason")
    return str(reason) if reason else None


def done_by(view: StepEnd) -> dict[str, Any] | None:
    """Who did a person's step, by handle or identity, and whether they hold its role, or None
    for ``by`` when troupe took its timeout exit; None for any other step, or one not yet exited
    (person-steps, flows spec)."""
    if view.person is None or view.exited is None:
        return None
    by = view.exited_by or {}
    if by.get("kind") != "human":
        return {"by": None, "holder": True}
    handle = (by.get("person") or {}).get("handle")
    return {"by": str(handle or by.get("id")), "holder": (view.exited or {}).get("holder", True)}


def final_message(ended: dict[str, Any] | None) -> str | None:
    """The message of a run's result, as its end recorded it; None when it has none."""
    result = ((ended or {}).get("outcome") or {}).get("result") or {}
    message = result.get("message") if isinstance(result, dict) else None
    return message if isinstance(message, str) and message else None


def direction_for(
    performance: str,
    own: str | None,
    earlier: Sequence[Earlier],
    inputs: Mapping[str, Any] | None = None,
    exits: Sequence[str] = (),
) -> str:
    """What a step is told: the performance's direction, its inputs (each as recorded, a line
    each, in name order), its own, the previous step's brief in full, a line for each earlier
    step, and, for a step of several exits, which they are and to choose one with Finish
    (step-exits design D3). A first step of a performance with no inputs and one exit is told
    the performance's direction alone, as a single run is (step-references design D9)."""
    if not earlier and own is None and not inputs and not exits:
        return performance
    parts = [performance] if performance else []
    if inputs:
        lines = "\n".join(f"{name}: {value_text(inputs[name])}" for name in sorted(inputs))
        parts.append("The performance's inputs:\n" + lines)
    if own:
        parts.append(own)
    if earlier:
        parts.append("The step before this one:\n" + earlier[-1].brief())
        lines = "\n".join(step.line() for step in earlier)
        parts.append(
            "Earlier steps, each with its brief, diff and log in the folder named:\n" + lines
        )
    if exits:
        parts.append(finishing(exits))
    return "\n\n".join(parts)


def finishing(exits: Sequence[str]) -> str:
    """What a step of several exits is told about them (step-exits design D3)."""
    listed = f"{', '.join(exits[:-1])} or {exits[-1]}"
    return (
        f"This step can go on in more than one way, by its exits: {listed}. Before you end your "
        "turn, call the Finish tool with the exit your work calls for and your reason; the last "
        "one you choose is taken. If you choose none, the step fails."
    )


def log_text(log: Sequence[m.LogEntry]) -> str:
    """A run's log as plain text, one line per event, notice, pause or resume, as it was recorded
    (credentials already masked when it was)."""
    lines: list[str] = []
    for entry in log:
        data = entry.to_data()
        if data.get("kind") == "event":
            event = data["event"]
            detail = {k: v for k, v in event.items() if k not in ("runId", "seq", "type")}
            lines.append(f"{data['at']} {event.get('type')}: {detail}")
        elif data.get("kind") == "run-paused":
            call = data["call"]
            lines.append(f"{data['at']} paused on {call['tool']} {call['callId']}: {data['cue']}")
        elif data.get("kind") == "run-resumed":
            lines.append(f"{data['at']} resumed by {data['by']}, early: {data['early']}")
        elif data.get("kind") == "run-observed":
            seen = f"{data['by']} saw PR #{data['subject']['number']} {data['state']['status']}"
            if "event" in data:
                seen += f": {data['transition']} at {data['event'].get('at')}"
            lines.append(f"{data['at']} {seen}")
        elif data.get("kind") == "run-answered":
            lines.append(
                f"{data['at']} answered {data['answer']} by {data['by']}, as {data['role']}: "
                f"{data['reason']}"
            )
        else:
            notice = data.get("notice", {})
            lines.append(f"{data.get('at')} notice {notice.get('code')}: {notice.get('problem')}")
    return "\n".join(lines) + ("\n" if lines else "")


def _json(data: Mapping[str, Any]) -> bytes:
    return (json.dumps(data, indent=2, sort_keys=True) + "\n").encode("utf-8")


def history_files(
    earlier: Sequence[Earlier], inputs: Mapping[str, Any] | None = None
) -> dict[str, bytes]:
    """The history files a step's worktree holds, by path relative to the theatre's place in
    it: each earlier step's ``step.json``, its visit counted in the order the runs ran, brief, diff
    (when it had one), output (a tool's, or an actor's that declares outputs),
    question (an ask's: questions D12) and log, and the performance's ``inputs.json`` (its inputs
    as recorded) when it has any (step-references design D8)."""
    files: dict[str, bytes] = {}
    if inputs:
        files[f"{HISTORY}/inputs.json"] = _json(inputs)
    had: dict[str, int] = {}
    for step in sorted(earlier, key=lambda step: step.index):
        had[step.named] = visit = had.get(step.named, 0) + 1
        files[f"{step.folder}/step.json"] = _json(step.read_back(visit))
        files[f"{step.folder}/brief.md"] = (step.brief() + "\n").encode("utf-8")
        if step.diff:
            files[f"{step.folder}/changes.diff"] = step.diff
        if step.tool is not None:
            files[f"{step.folder}/output.json"] = _json(step.tool.output)
        elif step.outputs is not None:
            files[f"{step.folder}/output.json"] = _json(step.outputs)
        if step.tool is not None and step.tool.question is not None:
            files[f"{step.folder}/question.json"] = _json(step.tool.question)
        files[f"{step.folder}/log.md"] = log_text(step.log).encode("utf-8")
    return files
