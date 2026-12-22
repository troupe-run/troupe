"""Performing a flow, in process against a real git theatre: its steps run in order as one
performance, each built on the work before it, told what came before, with gates between steps
and the last step's gate landing the whole flow (spec: flows; actor-sequences design D2 to D6)."""

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from configrecording import record_change
from event_service_shared import recorded_lines
from flowmodel import capture_disagrees
from flowtesting import (
    FAIL,
    actor,
    direction_of,
    events,
    flow,
    run_flow,
    runs_of,
    three_steps,
)
from gitrepo import Repo
from protocol_schemas import PROTOCOL_BASE, SCRIPTED, validator_for
from run_workspaces_shared import Recording, write
from runtesting import ADA, INIT, OK, Harness, committed
from storetesting import git_service
from troupe.core.artifacts import load_store
from troupe.core.client import messages as m
from troupe.core.config.projection import flush
from troupe.core.config.stream import read as read_config
from troupe.core.errors import TroupeError
from troupe.core.masking import MARKER
from troupe.core.runs import queries
from troupe.core.runs.perform import perform
from troupe.core.workspaces import worktree_path

STEP = validator_for(PROTOCOL_BASE + "performance/step.schema.json", SCRIPTED)


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


def _recorded(made: Harness, performance: str) -> list[dict[str, Any] | None]:
    """Each step's changes as its end recorded them, in step order."""
    return [
        dict(events(made, run_id))["Run.Ended"].get("changes")
        for run_id in runs_of(made, performance)
    ]


# Requirement: Each step works on the steps before it


def test_a_rehearsal_refused_by_the_second_step_records_nothing(repo: Repo) -> None:
    made = Harness(repo)
    actor(made, "writer", INIT, OK)
    actor(made, "keyless", INIT, OK, runtime="openai", model="gpt-test")
    flow(made, "two", [{"actor": "writer"}, {"actor": "keyless"}])
    made.env = {k: v for k, v in made.env.items() if k != "OPENAI_API_KEY"}
    before = [line["topic"] for line in recorded_lines(repo.path)]
    parsed = m.PerformRequest.from_data({"actor": "two", "rehearse": True})
    with pytest.raises(TroupeError) as refused:
        asyncio.run(perform(parsed, made.session(), made.send, backends=made.backends()))
    assert refused.value.code == "runtime.credential-unset"
    assert [line["topic"] for line in recorded_lines(repo.path)] == before
    assert not [u for u in made.updates if u.get("kind") in ("performance-started", "started")]


# Requirement: Before the last step, approving lets the work go on


def test_a_step_that_changes_nothing_reaches_no_gate_and_the_next_goes_on(repo: Repo) -> None:
    made = Harness(repo)
    actor(made, "looker", INIT, OK)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    flow(made, "look", [{"actor": "looker"}, {"actor": "writer"}])
    last = run_flow(made, "look")
    first, _second = runs_of(made, last.performance_id)
    assert "Run.ChangesApproved" not in [t for t, _ in events(made, first)]
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "written\n"
    # The model the store-layer tests build states with captures what this perform recorded.
    assert not capture_disagrees(_recorded(made, last.performance_id), ("nothing", "work"))


# troupe first only: with a role first, the empty middle step reaches no gate either, which is
# the decider's (test_flow_decider_unit.py's
# test_a_step_that_changed_nothing_reaches_no_gate_whoever_is_first); the git path is the same.
def test_a_middle_step_that_changes_nothing_reaches_no_gate_and_the_last_step_runs(
    repo: Repo,
) -> None:
    before = (repo.path / "src" / "a.txt").read_bytes()
    made = _Watching(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "looker", INIT, OK)
    actor(made, "tester", INIT, write("src/c.txt", "tested\n"), OK)
    flow(made, "look", [{"actor": "writer"}, {"actor": "looker"}, {"actor": "tester"}])
    last = run_flow(made, "look")
    _, middle, third = runs_of(made, last.performance_id)
    assert last.run_id == third
    # Nothing reached the person's files before the last step ran.
    assert made.theatre == [before, before, before]
    middle_events = events(made, middle)
    topics = [t for t, _ in middle_events]
    assert "Run.ChangesApproved" not in topics
    assert "Run.CueRaised" not in topics
    assert "sofar" not in dict(middle_events)["Run.Ended"]["changes"]
    # The last step was built on the writer's work, and its gate landed both.
    [(_, started), *_] = events(made, third)
    assert started["workspace"]["builtOn"] == middle
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "written\n"
    assert (repo.path / "src" / "c.txt").read_text(encoding="utf-8") == "tested\n"
    *_, (ended, end) = events(made, last.performance_id)
    assert ended == "Performance.Ended"
    assert end["outcome"] == "completed"
    # The model the store-layer tests build states with captures what this perform recorded.
    assert not capture_disagrees(_recorded(made, last.performance_id), ("work", "nothing", "work"))


def test_a_role_first_between_steps_stops_the_flow_waiting_at_that_steps_gate(
    repo: Repo,
) -> None:
    made = Harness(repo)
    actor(made, "writer", INIT, write("src/a.txt", "from the writer\n"), OK, approvers=["director"])
    actor(made, "reviewer", INIT, write("src/b.txt", "from the reviewer\n"), OK)
    actor(made, "tester", INIT, write("src/c.txt", "from the tester\n"), OK)
    flow(
        made,
        "review",
        [
            {"actor": "writer"},
            {"actor": "reviewer"},
            {"actor": "tester"},
        ],
    )
    last = run_flow(made, "review")
    assert (last.step, last.seq) == ("writer", 1)
    assert last.changes is not None
    assert last.changes.state == "waiting"
    assert len(runs_of(made, last.performance_id)) == 1
    [(_, start), *_] = events(made, last.run_id)
    assert start["approvers"] == {"value": ["director"], "source": "actor"}
    # The performance waits with its step: it isn't ended.
    assert "Performance.Ended" not in [t for t, _ in events(made, last.performance_id)]


# Requirement: The last step's gate lands the whole flow


def test_the_last_steps_gate_is_reached_with_only_the_earlier_steps_work(repo: Repo) -> None:
    made = Harness(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "checker", INIT, OK)
    flow(made, "check", [{"actor": "writer"}, {"actor": "checker"}])
    last = run_flow(made, "check")
    assert last.changes is not None
    assert last.changes.state == "accepted"
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "written\n"


def test_a_failed_step_stops_the_flow_and_ends_the_performance_failed(repo: Repo) -> None:
    made = Harness(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "breaker", INIT, FAIL)
    actor(made, "tester", INIT, OK)
    flow(made, "broken", [{"actor": "writer"}, {"actor": "breaker"}, {"actor": "tester"}])
    last = run_flow(made, "broken")
    assert (last.step, last.seq) == ("breaker", 2)
    assert last.outcome == "failed"
    assert len(runs_of(made, last.performance_id)) == 2
    *_, (ended, end) = events(made, last.performance_id)
    assert ended == "Performance.Ended"
    assert end["outcome"] == "failed"
    # Nothing reached the person's files: a stopped flow's work waits to be settled whole.
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") != "written\n"


# Requirement: Performing a flow runs its steps in order
# Requirement: A step is told the performance's direction, its own, and the step before
# Requirement: Earlier steps' history is readable in each step's worktree


class _Watching(Recording):
    """Records what the history folder holds when each step's runner starts."""

    seen: list[list[str]]

    def __init__(self, repo: Repo) -> None:
        super().__init__(repo)
        self.seen = []
        self.held = []
        self.theatre = []
        self.worktree = []
        self.files: dict[str, bytes] = {}
        self.on_running = self._look

    def _look(self) -> None:
        [run_id] = [u["runId"] for u in self.updates if u.get("kind") == "started"][-1:]
        folder = worktree_path(self.repo.path, run_id) / ".troupe" / "performance"
        self.seen.append(
            sorted(
                str(p.relative_to(folder)).replace("\\", "/")
                for p in folder.rglob("*")
                if p.is_file()
            )
            if folder.exists()
            else []
        )
        self.theatre.append((self.repo.path / "src" / "a.txt").read_bytes())
        self.worktree.append((worktree_path(self.repo.path, run_id) / "src" / "a.txt").read_bytes())
        if folder.exists():
            self.held.extend(p.read_bytes() for p in folder.rglob("*") if p.is_file())
            self.files.update(
                {
                    str(p.relative_to(folder)).replace("\\", "/"): p.read_bytes()
                    for p in folder.rglob("*")
                    if p.is_file()
                }
            )
            brief = folder / "1-writer" / "brief.md"
            if brief.exists():
                self.brief = brief.read_text(encoding="utf-8")

    brief = ""
    held: list[bytes]
    theatre: list[bytes]
    worktree: list[bytes]


# One three-step flow, performed once, read for every claim below (#587's test layers, design D5):
# each subtest is named for the test it was, and checks what that test checked.


def test_a_three_step_flow_performed_once(repo: Repo, subtests: pytest.Subtests) -> None:
    before = (repo.path / "src" / "a.txt").read_bytes()
    made = _Watching(repo)
    three_steps(made)
    last = run_flow(made, "review", "Add the feature.")
    performance = last.performance_id
    runs = runs_of(made, performance)
    first, second, third = runs
    artifacts = load_store("local", repo.path / ".troupe" / "local" / "artifacts")

    with subtests.test(
        "a flow runs each step in order as one performance and lands the whole work"
    ):
        assert len(runs) == 3
        assert last.run_id == runs[-1]
        assert (last.step, last.seq) == ("tester", 3)
        # The last gate kept the whole performance's work: every step's file is in the theatre.
        for name, text in (("a", "writer"), ("b", "reviewer"), ("c", "tester")):
            assert (repo.path / "src" / f"{name}.txt").read_text(encoding="utf-8") == (
                f"from the {text}\n"
            )
        [(started, start), *_, (ended, end)] = events(made, performance)
        assert started == "Performance.Started"
        assert start["performed"] == {"kind": "flow", "name": "review"}
        assert start["start"] == "writer"
        assert {sid: s["performer"] for sid, s in start["steps"].items()} == {
            "writer": "writer",
            "reviewer": "reviewer",
            "tester": "tester",
        }
        assert ended == "Performance.Ended"
        assert end["outcome"] == "completed"
        # One Performance.Started, no matter how many steps.
        assert [t for t, _ in events(made, performance)].count("Performance.Started") == 1

    with subtests.test("each step's start names its place and actor in perform's updates"):
        [begun] = [u for u in made.updates if u.get("kind") == "performance-started"]
        assert begun["performed"] == {"kind": "flow", "name": "review"}
        assert begun["steps"] == 3
        started_at = [
            (u["seq"], u["step"], u["actor"]) for u in made.updates if u.get("kind") == "started"
        ]
        assert started_at == [
            (1, "writer", "writer"),
            (2, "reviewer", "reviewer"),
            (3, "tester", "tester"),
        ]

    with subtests.test(
        "a later step records what it was built on and its own diff beside the sofar"
    ):
        [(_, started2), *_] = events(made, second)
        assert started2["workspace"]["builtOn"] == first
        [(_, started3), *_] = events(made, third)
        assert started3["workspace"]["builtOn"] == second
        ended2 = dict(events(made, second))["Run.Ended"]
        assert "diff" in ended2["changes"]
        assert "sofar" in ended2["changes"]
        # The step before's worktree is gone once the next was made from it.
        for run_id in runs:
            assert not worktree_path(repo.path, run_id).exists()

    with subtests.test("a step's own diff omits the earlier work and the theatre is untouched"):
        # While each step ran, the person's files were as they were before the flow.
        assert made.theatre == [before, before, before]
        # Each later step's worktree holds the writer's file when its runner starts.
        assert made.worktree[1:] == [b"from the writer\n", b"from the writer\n"]
        changes = dict(events(made, second))["Run.Ended"]["changes"]
        own = artifacts.read(changes["diff"])
        assert b"src/b.txt" in own
        assert b"src/a.txt" not in own
        sofar = artifacts.read(changes["sofar"])
        assert b"src/a.txt" in sofar
        assert b"src/b.txt" in sofar

    with subtests.test("troupe lets each earlier step through at once, recording its approval"):
        history = events(made, first)
        assert [t for t, _ in history][-3:] == ["Run.Ended", "Run.Exited", "Run.ChangesApproved"]
        approved = history[-1][1]
        assert approved["role"] == "troupe"
        [approval] = approved["_lineage"]["approvals"]
        assert approval["role"] == "troupe"
        assert approved["_lineage"]["performance"] == performance

    with subtests.test("a step is told the direction, its own, and the step before"):
        # What the text is, case by case, is unit/test_step_builders_unit.py's; this is perform
        # handing it to each step's runner.
        assert direction_of(made, first) == "Add the feature."
        told = direction_of(made, second)
        assert told.startswith("Add the feature.\n\nReview what the writer changed.")
        assert "Step writer: succeeded." in told
        assert "Files it changed: src/a.txt." in told
        assert "What it said last: done" in told
        told3 = direction_of(made, third)
        assert "Step reviewer: succeeded." in told3
        assert "writer, succeeded, 1 file: .troupe/performance/1-writer/" in told3
        assert "reviewer, succeeded, 1 file: .troupe/performance/2-reviewer/" in told3

    with subtests.test("each step can read the earlier steps' brief, diff and log"):
        assert made.seen[0] == []
        assert made.seen[1] == [
            "1-writer/brief.md",
            "1-writer/changes.diff",
            "1-writer/log.md",
            "1-writer/step.json",
        ]
        assert made.seen[2] == [
            "1-writer/brief.md",
            "1-writer/changes.diff",
            "1-writer/log.md",
            "1-writer/step.json",
            "2-reviewer/brief.md",
            "2-reviewer/changes.diff",
            "2-reviewer/log.md",
            "2-reviewer/step.json",
        ]
        assert made.brief.startswith("Step writer: succeeded.")

    with subtests.test("each history file holds the earlier steps' brief, diff and log"):
        ended1 = dict(events(made, first))["Run.Ended"]
        assert made.files["1-writer/changes.diff"] == artifacts.read(ended1["changes"]["diff"])
        assert made.files["1-writer/brief.md"] == (
            b"Step writer: succeeded.\nFiles it changed: src/a.txt.\nWhat it said last: done\n"
        )
        log = made.files["1-writer/log.md"].decode("utf-8")
        assert "init" in log
        assert "result" in log

    with subtests.test("an actor step reads back its kind, outcome and changes' state"):
        # spec: step-references' flows delta, "An actor step read back"
        read_back = json.loads(made.files["1-writer/step.json"])
        assert read_back == {
            "step": "writer",
            "seq": 1,
            "kind": "actor",
            "performer": "writer",
            "inputs": {},
            "outputs": {},
            "status": {"outcome": "succeeded", "changes": "approved"},
            "exit": "done",
        }
        assert list(STEP.iter_errors(read_back)) == []
        assert list(STEP.iter_errors(json.loads(made.files["2-reviewer/step.json"]))) == []

    with subtests.test("a flow with no inputs writes no inputs.json and tells none"):
        # spec: step-references' flows delta, "No inputs, no file", "A flow with no inputs"
        assert not [seen for seen in made.seen if "inputs.json" in seen]
        assert not [run for run in runs if "The performance's inputs" in direction_of(made, run)]

    with subtests.test("history files never reach the theatre or a diff"):
        assert not (repo.path / ".troupe" / "performance").exists()
        ended3 = dict(events(made, third))["Run.Ended"]
        assert b".troupe/performance" not in artifacts.read(ended3["changes"]["sofar"])

    with subtests.test("a later step counts nothing left out for the history troupe wrote"):
        for run_id in runs:
            assert dict(events(made, run_id))["Run.Ended"]["changes"]["leftOut"] == 0


def test_a_credential_an_earlier_step_printed_is_masked_in_the_history_a_later_step_reads(
    repo: Repo,
) -> None:
    key = "sk-test/canary-0123456789abcdef"
    made = _Watching(repo)
    made.env = {**made.env, "OPENAI_API_KEY": key}
    runtime = {"runtime": "openai", "model": "gpt-test"}
    actor(made, "writer", INIT, {"echoCredential": True}, write("src/a.txt", "x\n"), OK, **runtime)
    actor(made, "reader", INIT, OK)
    flow(made, "leak", [{"actor": "writer"}, {"actor": "reader"}])
    run_flow(made, "leak")
    assert made.held, "the second step's worktree held history files"
    joined = b"".join(made.held)
    assert MARKER.encode() in joined
    for part in (key, key[:10], key[10:]):
        assert part.encode() not in joined


def test_a_steps_audit_judges_only_its_own_changes(repo: Repo) -> None:
    made = Harness(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    # May write only src/b.txt: the writer's src/a.txt, already in its worktree, isn't its effect.
    actor(
        made,
        "narrow",
        INIT,
        write("src/b.txt", "narrow\n"),
        OK,
        effects={"write": ["src/b.txt"]},
    )
    flow(made, "narrowed", [{"actor": "writer"}, {"actor": "narrow"}])
    last = run_flow(made, "narrowed")
    assert last.outcome == "succeeded"
    assert (repo.path / "src" / "b.txt").read_text(encoding="utf-8") == "narrow\n"


def test_a_flows_rehearsal_shows_every_step_and_records_nothing(repo: Repo) -> None:
    made = Harness(repo)
    actor(made, "writer", INIT, write("src/a.txt", "from the writer\n"), OK)
    actor(
        made,
        "reviewer",
        INIT,
        write("src/b.txt", "from the reviewer\n"),
        OK,
        approvers=["director"],
    )
    actor(made, "tester", INIT, write("src/c.txt", "from the tester\n"), OK)
    flow(
        made,
        "review",
        [
            {"actor": "writer"},
            {"actor": "reviewer", "direction": "Review it."},
            {"actor": "tester"},
        ],
    )
    before = [line["topic"] for line in recorded_lines(repo.path)]
    parsed = m.PerformRequest.from_data({"actor": "review", "rehearse": True})
    result = asyncio.run(perform(parsed, made.session(), made.send, backends=made.backends()))
    rehearsal = result.rehearsal
    assert rehearsal is not None
    assert rehearsal.flow == "review"
    assert rehearsal.steps is not None
    assert [step.actor for step in rehearsal.steps] == ["writer", "reviewer", "tester"]
    assert rehearsal.actor == "writer"
    approvers = rehearsal.steps[1].approvers
    assert approvers is not None
    assert approvers.to_data() == {"value": ["director"], "source": "actor"}
    # Each step's direction is its own on top of the flow's, so they differ.
    directions = [step.direction for step in rehearsal.steps]
    assert directions[1] != directions[0]
    assert [line["topic"] for line in recorded_lines(repo.path)] == before


def _failing_capture_of(marker: str) -> Any:  # noqa: ANN401
    """A store wrapper whose VCS fails to capture a worktree holding ``marker``."""

    def wrap(store: Any) -> Any:  # noqa: ANN401
        inner = store.vcs
        real = inner.capture

        def capture(path: Path, *args: Any) -> Any:  # noqa: ANN401
            if (path / marker).exists():
                raise TroupeError(
                    "vcs.failed",
                    problem="git diff failed",
                    fix="f",
                    details={"command": "git diff", "exitStatus": 128},
                )
            return real(path, *args)

        class _Vcs:
            def __getattr__(self, name: str) -> Any:  # noqa: ANN401
                return capture if name == "capture" else getattr(inner, name)

        store.vcs = _Vcs()
        return store

    return wrap


def test_a_middle_step_whose_changes_cant_be_captured_ends_the_flow_failed(repo: Repo) -> None:
    made = Harness(repo, store_wrapper=_failing_capture_of("src/uncapturable.txt"))
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "big", INIT, write("src/uncapturable.txt", "big\n"), OK)
    actor(made, "tester", INIT, OK)
    flow(made, "stuck", [{"actor": "writer"}, {"actor": "big"}, {"actor": "tester"}])
    request = m.PerformRequest.from_data({"actor": "stuck"})
    result = asyncio.run(perform(request, made.session(), made.send, backends=made.backends()))
    last = result.run
    assert last is not None
    # The result carries the failed performance, which perform's exit code follows.
    assert result.performance is not None
    assert (result.performance.state, result.performance.outcome) == ("ended", "failed")
    assert (last.step, last.seq) == ("big", 2)
    assert last.outcome == "succeeded"
    assert last.changes is not None
    assert last.changes.state == "uncaptured"
    assert len(runs_of(made, last.performance_id)) == 2
    *_, (ended, end) = events(made, last.performance_id)
    assert ended == "Performance.Ended"
    assert end["outcome"] == "failed"


def test_a_step_that_changes_a_non_ascii_file_is_named_in_the_next_steps_brief(
    repo: Repo,
) -> None:
    made = Harness(repo)
    actor(made, "writer", INIT, write("src/café.txt", "new\n"), OK)
    actor(made, "reader", INIT, OK)
    flow(made, "accents", [{"actor": "writer"}, {"actor": "reader"}])
    last = run_flow(made, "accents")
    _, second = runs_of(made, last.performance_id)
    assert "Files it changed: src/café.txt." in direction_of(made, second)


# The third adding only: one that changes nothing reaches no gate, which is gate.reaches_gate's
# (unit/test_step_builders_unit.py); the revert's capture is the same either way.
def test_a_step_that_undoes_the_work_so_far_hands_on_nothing_to_undo(repo: Repo) -> None:
    before = (repo.path / "src" / "a.txt").read_bytes()
    made = Harness(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "reverter", INIT, write("src/a.txt", before.decode("utf-8")), OK)
    actor(made, "third", INIT, write("src/c.txt", "third\n"), OK)
    flow(made, "undo", [{"actor": "writer"}, {"actor": "reverter"}, {"actor": "third"}])
    last = run_flow(made, "undo")
    _, middle, final = runs_of(made, last.performance_id)
    assert last.run_id == final
    assert last.outcome == "succeeded"
    middle_end = dict(events(made, middle))["Run.Ended"]["changes"]
    assert "diff" in middle_end  # the revert is the reverter's own change
    assert "sofar" not in middle_end  # and leaves nothing so far
    # The third step started from the base, as nothing so far changed it.
    assert (repo.path / "src" / "a.txt").read_bytes() == before
    *_, (ended, end) = events(made, last.performance_id)
    assert ended == "Performance.Ended"
    assert end["outcome"] == "completed"
    assert last.changes is not None
    assert last.changes.state == "accepted"
    assert (repo.path / "src" / "c.txt").read_text(encoding="utf-8") == "third\n"
    # The model the store-layer tests build states with captures what this perform recorded.
    kinds = ("work", "undo", "work")
    assert not capture_disagrees(_recorded(made, last.performance_id), kinds)


def test_a_last_step_that_undoes_the_flow_lands_nothing_and_reads_back(repo: Repo) -> None:
    # Push 9's review: the last step's own diff is the revert, and nothing is left so far.
    before = (repo.path / "src" / "a.txt").read_bytes()
    made = Harness(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "reverter", INIT, write("src/a.txt", before.decode("utf-8")), OK)
    flow(made, "undo", [{"actor": "writer"}, {"actor": "reverter"}])
    last = run_flow(made, "undo")
    assert last.changes is not None
    assert last.changes.state == "none"
    assert last.changes.diff is None
    assert (repo.path / "src" / "a.txt").read_bytes() == before
    *_, (ended, end) = events(made, last.performance_id)
    assert (ended, end["outcome"]) == ("Performance.Ended", "completed")
    # status reads it back.
    store = made.backends().event_store(made.session())
    summary = queries.summarise_performance(store, last.performance_id, repo.path)
    assert (summary.state, summary.outcome) == ("ended", "completed")
    assert not capture_disagrees(_recorded(made, last.performance_id), ("work", "undo"))
    asyncio.run(
        queries.status(
            m.StatusRequest.from_data({"run": last.performance_id}),
            made.session(),
            made.send,
            backends=made.backends(),
        )
    )


# The last step changing too: with no own diff, the cue's counts are the work so far's, which is
# gate.cue_changes's (unit/test_step_builders_unit.py); the conflict is the same git path.
def test_a_conflict_at_the_last_gate_asks_director_about_the_whole_flow(repo: Repo) -> None:
    # The person edits src/a.txt while the last step runs, so troupe's keep of the work so far
    # conflicts and passes to director (#553 deep review F1).
    made = Recording(repo)
    actor(made, "writer", INIT, write("src/a.txt", "from the writer\n"), OK)
    actor(made, "tester", INIT, write("src/c.txt", "from the tester\n"), OK)
    flow(made, "review", [{"actor": "writer"}, {"actor": "tester"}])
    count = {"n": 0}

    def edit() -> None:
        count["n"] += 1
        if count["n"] == 2:  # while the tester runs
            (repo.path / "src" / "a.txt").write_bytes(b"mine\n")

    made.on_running = edit
    last = run_flow(made, "review")
    assert last.changes is not None
    assert last.changes.state == "waiting"
    *_, (ended, _) = events(made, last.performance_id)
    assert ended == "Performance.Started"  # open, waiting for director
    cue = next(state for topic, state in events(made, last.run_id) if topic == "Run.CueRaised")
    brief = cue["brief"]
    sofar = dict(events(made, last.run_id))["Run.Ended"]["changes"]["sofar"]
    assert brief["diff"] == sofar
    # Its counts are the whole flow's: the writer's modified file, and the tester's added one.
    assert (brief["added"], brief["modified"], brief["deleted"]) == (1, 1, 0)


# Requirement (step-references): every earlier step reads back the same way; the performance's
# inputs are readable in each step's worktree


def test_each_step_reads_the_inputs_and_a_tool_steps_read_back(
    repo: Repo, subtests: pytest.Subtests
) -> None:
    made = _Watching(repo)
    made.env = {**made.env, "TZ": "Australia/Sydney"}
    actor(made, "writer", INIT, write("src/a.txt", "from the writer\n"), OK)
    actor(made, "reviewer", INIT, write("src/b.txt", "from the reviewer\n"), OK)
    store = git_service(made.repo, env={**ADA, **made.env})
    record_change(
        store,
        [
            (
                ["flows", "release"],
                {
                    "inputs": {"pr": {"type": "number"}},
                    "start": "writer",
                    "steps": {
                        "writer": {"performer": "writer", "next": "pause"},
                        "pause": {"tool": "wait", "with": {"for": "0s"}, "next": "reviewer"},
                        "reviewer": {"performer": "reviewer"},
                    },
                },
            )
        ],
    )
    flush(made.repo.path, read_config(store).config, {})
    made.repo.commit_all("config")
    parsed = m.PerformRequest.from_data({"actor": "release", "inputs": {"pr": "12"}})
    result = asyncio.run(perform(parsed, made.session(), made.send, backends=made.backends()))
    assert result.performance is not None
    assert result.performance.outcome == "completed"
    artifacts = load_store("local", repo.path / ".troupe" / "local" / "artifacts")

    with subtests.test("the first step reads the performance's inputs as recorded"):
        # spec: step-references' flows delta, "Reading the performance's inputs"
        assert made.seen[0] == ["inputs.json"]
        assert json.loads(made.files["inputs.json"]) == {"pr": {"type": "number", "value": 12}}

    with subtests.test("every step is told the performance's inputs"):
        # spec: step-references' flows delta, "A first step told the inputs"
        assert result.run is not None
        for run in runs_of(made, result.run.performance_id)[::2]:
            assert "The performance's inputs:\npr: 12" in direction_of(made, run)

    with subtests.test("a tool step reads back its id, tool, typed values and outcome"):
        # spec: step-references' flows delta, "A tool step read back"
        assert result.run is not None
        _writer, wait, _reviewer = runs_of(made, result.run.performance_id)
        ended = dict(events(made, wait))["Run.Ended"]
        read_back = json.loads(made.files["2-pause/step.json"])
        assert read_back == {
            "step": "pause",
            "seq": 2,
            "kind": "tool",
            "tool": "wait",
            "inputs": {"for": {"type": "duration", "value": 0}},
            "outputs": ended["output"],
            "status": {"outcome": "succeeded"},
            "exit": "done",
        }
        assert list(STEP.iter_errors(read_back)) == []

    with subtests.test("a tool step's folder holds its read-back, brief, output and log"):
        # spec: step-references' flows delta, "A tool step's folder"
        assert [path for path in made.seen[1] if path.startswith("2-pause/")] == [
            "2-pause/brief.md",
            "2-pause/log.md",
            "2-pause/output.json",
            "2-pause/step.json",
        ]
        assert "inputs.json" in made.seen[1]

    with subtests.test("neither file reaches the theatre or a diff"):
        assert not (repo.path / ".troupe" / "performance").exists()
        reviewer_ended = dict(events(made, _reviewer))["Run.Ended"]
        assert b".troupe/" not in artifacts.read(reviewer_ended["changes"]["sofar"])
