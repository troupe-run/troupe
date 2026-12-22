"""A theatre with no version control where flows of tool steps are performed, resumed and answered
in this process, at a clock the test moves: what resume's unit tests run on (#694; unit-tests-runs-
resume design D1). A tool step runs in process, so nothing here starts a process; the same commands
against a git theatre, with actor steps, are in integration/test_flows_resume.py and its siblings.

The files version control is opened by name, as troupe opens git (``config_commands_shared``)."""

import asyncio
import contextlib
import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest

from configrecording import record_change
from flowmaps import as_map
from protocol_guard import unchecked
from runtesting import ALLOW, INIT, OK, script
from sourcetesting import raising
from storetesting import ADA
from troupe.core import defaults
from troupe.core.artifacts import MemoryArtifactStore
from troupe.core.client import messages as m
from troupe.core.client.session import CancelSignal, Session
from troupe.core.config.projection import flush
from troupe.core.config.stream import read as read_config
from troupe.core.errors import TroupeError
from troupe.core.events import EventStore
from troupe.core.runs import resume as resuming
from troupe.core.runs.aggregate import Run
from troupe.core.runs.answer import answer
from troupe.core.runs.backends import PERFORM_PID_FILE, Backends, lease_dir
from troupe.core.runs.perform import perform
from troupe.core.runs.resume import resume
from troupe.core.sources.observe import Checkers
from troupe_plugin_sdk.messages import Message
from troupe_store_text.store import TextStore
from troupe_vcs_files import FilesAdapter

NOW = datetime(2026, 12, 11, 9, 0, tzinfo=UTC)
SYDNEY = ZoneInfo("Australia/Sydney")
BASE = "ba5e" + "0" * 36
"""The commit a flow's worktrees are made at, as the stand-in's HEAD."""
PREFIX = "app/"
"""The theatre's prefix in its repository, as the stand-in answers it."""


class Worktrees(FilesAdapter):
    """The files adapter, answering the theatre's HEAD and prefix as git would, so a flow with a
    worktree actor can be planned and performed up to its first wait, and whether it has the trees
    ``trees`` names. Making a worktree is still refused: no actor's step runs here."""

    def __init__(self, theatre: Path, trees: frozenset[str] = frozenset()) -> None:
        super().__init__(theatre)
        self.trees = trees

    def has_tree(self, tree: str) -> bool:
        return tree in self.trees

    def theatre_prefix(self) -> str:
        return PREFIX

    def head(self) -> str | None:
        return BASE


QUESTION: dict[str, Any] = {
    "headline": "Ship the writer's change to reviewers?",
    "synopsis": "writer changed the CLI's flags; see the diff.",
    "answer": {"type": "yes-no"},
    "recommendation": {"answer": "yes", "rationale": "the tests pass"},
}
DEADLINE = "2026-12-11T21:00:00+11:00"
"""An hour after NOW, in Sydney, where the sessions' zone is."""
WORKED_AT = "feed" + "0" * 36
"""The commit the actor's run paused mid-step was made at: not the stand-in's HEAD (``BASE``)."""
BASELINE = "b0a5" + "0" * 36
"""The tree the paused run's changes are taken from."""
SCRATCH = "/scratch/troupe-test"
DIRECTION = "Write the release notes."
"""What the mid-step flow's performance is told."""
MID_STEP_FIXTURE = Path(__file__).parent / "fixtures" / "mid-step-paused.json"
"""What a real perform records for the scripted runner's ``writer`` calling wait mid-step, at step
2 after a flow's wait, with what changes from run to run put as placeholders (``normalised``).
integration/test_resume_mid_step_fixture.py records it again for real and fails if it differs."""
_DROPPED = {"_lineage", "lineage", "timestamp", "originator_topic"}


def normalised(events: list[tuple[str, dict[str, Any]]]) -> dict[str, Any]:
    """An actor's run's events up to its pause mid-step, as ``MID_STEP_FIXTURE`` holds them: each
    payload without its lineage and timestamp, the run's id, base, baseline tree, conversation,
    config, direction, cue, scratch directory and the run it came from as placeholders, its
    active time 0, and its clones none (they differ by file system)."""
    held: dict[str, Any] = {"reported": []}
    for topic, data in events:
        payload = {key: value for key, value in data.items() if key not in _DROPPED}
        if topic == "Run.Started":
            held["started"] = payload
        elif topic == "Run.WorktreeMade":
            held["worktreeMade"] = {**payload, "clones": []}
        elif topic == "Run.Reported":
            held["reported"].append(payload)
        elif topic == "Run.Paused":
            held["paused"] = payload
        else:
            raise AssertionError(f"{topic} isn't recorded before an actor's first pause")
    started, paused = held["started"], held["paused"]
    volatile = {
        started["run_id"]: "<run>",
        started["workspace"]["base"]: "<base>",
        paused["workspace"]["baseline"]: "<baseline>",
        paused["conversation"]: "<conversation>",
        started["config"][0]: "<config>",
        started["direction"]: "<direction>",
        paused["cue"]["until"]: "<until>",
        paused["scratch"]: "<scratch>",
    }
    if "came_from" in started:
        volatile[started["came_from"]["run"]] = "<came-from>"
    result: dict[str, Any] = substituted(held, volatile)
    result["paused"]["part"]["activeMs"] = 0
    return result


def substituted(document: dict[str, Any], replacements: Mapping[str, str]) -> dict[str, Any]:
    """``document``, parsed JSON, with each key of ``replacements`` replaced by its value in every
    string it holds. Substituting in the strings rather than in the document's JSON text keeps a
    Windows path's backslashes matching, which JSON escapes."""

    def walk(value: object) -> object:
        if isinstance(value, str):
            for old, new in replacements.items():
                value = value.replace(old, new)
            return value
        if isinstance(value, dict):
            return {key: walk(item) for key, item in value.items()}
        if isinstance(value, list):
            return [walk(item) for item in value]
        return value

    return {key: walk(item) for key, item in document.items()}


def ask(*, limited: bool = False, **step: Any) -> dict[str, Any]:  # noqa: ANN401
    """A flow step asking ``QUESTION``, with a 1 hour limit when ``limited``, whose deadline takes
    its ``timeout`` exit (step-exits design D9), and the rest of ``step`` (its ``next``)."""
    limit = {"timeout": "1h"} if limited else {}
    return {"tool": "ask", **limit, "with": QUESTION, **step}


def wait(minutes: int) -> dict[str, Any]:
    """A flow step that waits ``minutes``."""
    return {"tool": "wait", "with": {"for": f"{minutes}m"}}


@dataclass(frozen=True)
class MidStep:
    """A flow whose actor's run is paused mid-step at step 2, after a wait: the performance, the
    wait's run, the actor's run, and when it's due."""

    performance: str
    waited: str
    run: str
    due: datetime


@dataclass
class Theatre:
    """A theatre whose store troupe opens by name, the artifacts its runs keep, the clock its
    sessions read, and the updates each command sent."""

    path: Path
    now: datetime = NOW
    env: dict[str, str] = field(default_factory=lambda: {**ADA, **ALLOW})
    cancel: CancelSignal = field(default_factory=CancelSignal)
    artifacts: MemoryArtifactStore = field(default_factory=MemoryArtifactStore)
    sent: list[Message] = field(default_factory=list)
    trees: set[str] = field(default_factory=set)
    """The trees the stand-in version control has."""
    sources: Checkers = field(default_factory=lambda: raising)
    """What a wait-for asks its source with: by default, nothing may ask one (wait-for design,
    must-stay 7); a wait-for test pins a ``sourcetesting.FakeSource``'s ``checkers``."""

    def __post_init__(self) -> None:
        (self.path / ".troupe").mkdir(parents=True, exist_ok=True)

    def store(self, env: Mapping[str, str] | None = None) -> EventStore:
        vcs = Worktrees(self.path, frozenset(self.trees))
        recorder = TextStore(self.path, vcs)
        return EventStore(self.path, vcs=vcs, recorder=recorder, env=dict(env or self.env))

    @property
    def backends(self) -> Backends:
        return Backends(event_store=lambda s: self.store(s.env), artifact_store=self._artifacts)

    def _artifacts(self, session: Session) -> MemoryArtifactStore:
        """The theatre's artifact store, for a session in it."""
        assert session.theatre == self.path
        return self.artifacts

    def session(self) -> Session:
        return Session(
            theatre=self.path,
            env=self.env,
            cancel=self.cancel,
            clock=lambda: self.now,
            zone=lambda _: SYDNEY,
            sources=self.sources,
        )

    def configure(self, path: list[str], value: object) -> None:
        """Set ``path`` in config, and write its files, as config set does."""
        store = self.store()
        record_change(store, [(path, value)])
        flush(self.path, read_config(store).config, {})

    def flow(self, name: str, steps: list[dict[str, Any]]) -> None:
        self.configure(["flows", name], as_map(steps))

    def writer(self) -> None:
        """Define writer, a scripted actor that works in its own worktree and may call wait."""
        self.configure(
            ["actors", "writer"],
            {
                "runner": "scripted",
                "options": script(INIT, OK),
                "workspace": "worktree",
                "effects": {"write": ["**"]},
                "expect": [],
                "character": "You write.",
                "tools": ["wait"],
            },
        )

    def perform(self, name: str, direction: str | None = None) -> m.RunSummary:
        """Perform the flow ``name``, told ``direction``: the run it stopped at."""
        asked = {"actor": name, **({"direction": direction} if direction is not None else {})}
        result = self.call(perform, m.PerformRequest.from_data(asked))
        assert isinstance(result, m.PerformResult)
        assert result.run is not None
        return result.run

    def resume(self, run: str, **asked: Any) -> m.ResumeResult:  # noqa: ANN401
        result = self.call(resume, m.ResumeRequest.from_data({"run": run, **asked}))
        assert isinstance(result, m.ResumeResult)
        return result

    def answer(self, run: str, **asked: Any) -> m.AnswerResult:  # noqa: ANN401
        result = self.call(answer, m.AnswerRequest.from_data({"run": run, **asked}))
        assert isinstance(result, m.AnswerResult)
        return result

    def call(self, command: Any, request: Message) -> Any:  # noqa: ANN401
        """``command`` answering ``request`` here, as the client protocol calls it."""
        return asyncio.run(
            command(request, self.session(), self.sent.append, backends=self.backends)
        )

    def refused(self, command: Any, request: Message) -> TroupeError:  # noqa: ANN401
        with pytest.raises(TroupeError) as caught:
            self.call(command, request)
        return caught.value

    def events(self, stream: str) -> list[tuple[str, dict[str, Any]]]:
        """``stream``'s events: each topic, and its state with its lineage under ``_lineage``."""
        return [
            (event.topic.split(":")[1], {**json.loads(event.state), "_lineage": event.lineage})
            for event in self.store().history(UUID(stream))
        ]

    def topics(self, stream: str) -> list[str]:
        return [topic for topic, _ in self.events(stream)]

    def event(self, stream: str, topic: str) -> dict[str, Any]:
        """``stream``'s one event of ``topic``."""
        [found] = [data for name, data in self.events(stream) if name == topic]
        return found

    def paused_mid_step(
        self,
        monkeypatch: pytest.MonkeyPatch,
        *,
        conversation: bool = True,
        worktree: bool = True,
        baseline: bool = True,
        limits: bool = True,
    ) -> MidStep:
        """A flow of a wait, the worktree actor writer, and another wait, performed and carried
        past the first wait, with writer's run then recorded paused mid-step exactly as
        ``MID_STEP_FIXTURE`` holds it, a real perform's record (runner-resume design D8).
        writer's step never runs here, since its runner is a process: carrying the wait on drives
        nothing (its driver is replaced while it's resumed), and writer's run is recorded from the
        fixture, with its lease's pid as perform writes it. ``conversation``, ``worktree`` and
        ``baseline``: whether what re-entering needs is there (D11). ``limits``: whether its start
        records its limits, which a run started before runs recorded them doesn't (run-limits
        design D8)."""
        self.writer()
        self.flow("mid", [wait(10), {"actor": "writer"}, wait(5)])
        waited = self.perform("mid", DIRECTION)
        self.now = self.now + timedelta(minutes=10)

        async def nothing(*_: object, **__: object) -> None:
            return None

        with monkeypatch.context() as patched:
            patched.setattr(resuming, "_drive", nothing)
            self.resume(waited.performance_id)
        started = self.event(waited.performance_id, "Performance.Started")
        run_id = str(uuid4())
        held = (
            self.artifacts.put(b"the conversation so far") if conversation else "sha256:" + "c" * 64
        )
        due = self.now + timedelta(minutes=10)
        if baseline:
            self.trees.add(BASELINE)
        recorded = substituted(
            json.loads(MID_STEP_FIXTURE.read_text(encoding="utf-8")),
            {
                "<run>": run_id,
                "<came-from>": waited.run_id,
                "<base>": WORKED_AT,
                "<baseline>": BASELINE,
                "<conversation>": held,
                "<config>": started["config"][0],
                "<direction>": started["direction"],
                "<until>": due.astimezone(SYDNEY).isoformat(),
                "<scratch>": SCRATCH,
            },
        )
        if not limits:
            del recorded["started"]["limits"]
        # Captured before remove-gates, when a worktree run's start recorded its approvers: today's
        # has none (design D1).
        recorded["started"].pop("approvers", None)
        run = Run(**recorded["started"])
        run.made_worktree(recorded["worktreeMade"]["clones"])
        for reported in recorded["reported"]:
            run.report(reported["seq"], reported["event"])
        paused = dict(recorded["paused"])
        run.pause(paused.pop("cue"), paused)
        lease = lease_dir(self.path, run_id)
        lease.mkdir(parents=True)
        (lease / PERFORM_PID_FILE).write_bytes(b"1\nended\n")
        if worktree:
            (self.path / ".troupe" / "local" / "worktrees" / run_id).mkdir(parents=True)
        command = self.store().command(via="cli", performance=waited.performance_id)
        # A run that started before runs recorded their limits has the older Run.Started, which
        # today's schema refuses, so it's recorded as that troupe recorded it, unchecked.
        with contextlib.nullcontext() if limits else unchecked():
            command.record(list(run.collect_events()))
        return MidStep(waited.performance_id, waited.run_id, run_id, due)

    def notices(self) -> list[str]:
        return [u.notice.code for u in self.sent if isinstance(u, m.NoticeUpdate)]


def files_theatre(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Theatre:
    """A theatre with the files version control, opened by name where troupe names git: each
    test module's ``theatre`` fixture."""
    monkeypatch.setattr(defaults, "VCS", "files")
    return Theatre(tmp_path / "theatre")
