"""Performing a flow, in process against a real git theatre: its steps run in order as one
performance, each built on the work before it, told what came before, with gates between steps
and the last step's gate landing the whole flow (spec: flows; actor-sequences design D2 to D6)."""

import asyncio
from pathlib import Path
from typing import Any

import pytest

from event_service_shared import recorded_lines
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
from run_workspaces_shared import Recording, write
from runtesting import INIT, OK, Harness, committed
from troupe.core.artifacts import load_store
from troupe.core.client import messages as m
from troupe.core.errors import TroupeError
from troupe.core.masking import MARKER
from troupe.core.runs import queries
from troupe.core.runs.perform import perform
from troupe.core.workspaces import worktree_path


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


# Requirement: Performing a flow runs its steps in order


def test_a_flow_runs_each_step_in_order_as_one_performance_and_lands_the_whole_work(
    repo: Repo,
) -> None:
    made = Harness(repo)
    three_steps(made)
    last = run_flow(made, "review", "Add the feature.")
    performance = last.performance_id
    runs = runs_of(made, performance)
    assert len(runs) == 3
    assert last.run_id == runs[-1]
    assert last.step == 3
    # The last gate kept the whole performance's work: every step's file is in the theatre.
    for name, text in (("a", "writer"), ("b", "reviewer"), ("c", "tester")):
        assert (repo.path / "src" / f"{name}.txt").read_text(encoding="utf-8") == (
            f"from the {text}\n"
        )
    [(started, start), *_, (ended, end)] = events(made, performance)
    assert started == "Performance.Started"
    assert start["performed"] == {"kind": "flow", "name": "review"}
    assert [s["actor"] for s in start["steps"]] == ["writer", "reviewer", "tester"]
    assert ended == "Performance.Ended"
    assert end["outcome"] == "completed"
    # One Performance.Started, no matter how many steps.
    assert [t for t, _ in events(made, performance)].count("Performance.Started") == 1


def test_each_steps_start_names_its_place_and_actor_in_perform_updates(repo: Repo) -> None:
    made = Harness(repo)
    three_steps(made)
    run_flow(made, "review")
    [begun] = [u for u in made.updates if u.get("kind") == "performance-started"]
    assert begun["performed"] == {"kind": "flow", "name": "review"}
    assert begun["steps"] == 3
    started = [(u["step"], u["actor"]) for u in made.updates if u.get("kind") == "started"]
    assert started == [(1, "writer"), (2, "reviewer"), (3, "tester")]


# Requirement: Each step works on the steps before it


def test_a_later_step_records_what_it_was_built_on_and_its_own_diff_beside_the_sofar(
    repo: Repo,
) -> None:
    made = Harness(repo)
    three_steps(made)
    last = run_flow(made, "review")
    first, second, third = runs_of(made, last.performance_id)
    [(_, started), *_] = events(made, second)
    assert started["workspace"]["builtOn"] == first
    [(_, started3), *_] = events(made, third)
    assert started3["workspace"]["builtOn"] == second
    ended = dict(events(made, second))["Run.Ended"]
    assert "diff" in ended["changes"]
    assert "sofar" in ended["changes"]
    # The step before's worktree is gone once the next was made from it.
    for run_id in (first, second, third):
        assert not worktree_path(repo.path, run_id).exists()


def test_a_steps_own_diff_omits_the_earlier_work_and_the_theatre_is_untouched_mid_flow(
    repo: Repo,
) -> None:
    before = (repo.path / "src" / "a.txt").read_bytes()
    made = _Watching(repo)
    three_steps(made)
    last = run_flow(made, "review")
    # While each step ran, the person's files were as they were before the flow.
    assert made.theatre == [before, before, before]
    # Each later step's worktree holds the writer's file when its runner starts (the writer's own
    # is read after it may have written it, so it proves nothing).
    assert made.worktree[1:] == [b"from the writer\n", b"from the writer\n"]
    _, second, _ = runs_of(made, last.performance_id)
    artifacts = load_store("local", repo.path / ".troupe" / "local" / "artifacts")
    changes = dict(events(made, second))["Run.Ended"]["changes"]
    own = artifacts.read(changes["diff"])
    assert b"src/b.txt" in own
    assert b"src/a.txt" not in own
    sofar = artifacts.read(changes["sofar"])
    assert b"src/a.txt" in sofar
    assert b"src/b.txt" in sofar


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


def test_troupe_lets_each_earlier_step_through_at_once_recording_its_approval(
    repo: Repo,
) -> None:
    made = Harness(repo)
    three_steps(made)
    last = run_flow(made, "review")
    first, *_ = runs_of(made, last.performance_id)
    history = events(made, first)
    topics = [t for t, _ in history]
    assert topics[-2:] == ["Run.Ended", "Run.ChangesApproved"]
    approved = history[-1][1]
    assert approved["role"] == "troupe"
    [approval] = approved["_lineage"]["approvals"]
    assert approval["role"] == "troupe"
    assert approved["_lineage"]["performance"] == last.performance_id


def test_a_step_that_changes_nothing_reaches_no_gate_and_the_next_goes_on(repo: Repo) -> None:
    made = Harness(repo)
    actor(made, "looker", INIT, OK)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    flow(made, "look", [{"actor": "looker"}, {"actor": "writer"}])
    last = run_flow(made, "look")
    first, _second = runs_of(made, last.performance_id)
    assert "Run.ChangesApproved" not in [t for t, _ in events(made, first)]
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "written\n"


@pytest.mark.parametrize("approvers", [None, ["director"]], ids=["troupe first", "person first"])
def test_a_middle_step_that_changes_nothing_reaches_no_gate_and_the_last_step_runs(
    repo: Repo, approvers: list[str] | None
) -> None:
    before = (repo.path / "src" / "a.txt").read_bytes()
    made = _Watching(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "looker", INIT, OK)
    actor(made, "tester", INIT, write("src/c.txt", "tested\n"), OK)
    looker: dict[str, Any] = {"actor": "looker"}
    if approvers is not None:
        looker["approvers"] = approvers
    flow(made, "look", [{"actor": "writer"}, looker, {"actor": "tester"}])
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


def test_a_person_first_between_steps_stops_the_flow_waiting_at_that_steps_gate(
    repo: Repo,
) -> None:
    made = Harness(repo)
    three_steps(made)
    flow(
        made,
        "review",
        [
            {"actor": "writer", "approvers": ["director"]},
            {"actor": "reviewer"},
            {"actor": "tester"},
        ],
    )
    last = run_flow(made, "review")
    assert last.step == 1
    assert last.changes is not None
    assert last.changes.state == "waiting"
    assert len(runs_of(made, last.performance_id)) == 1
    [(_, start), *_] = events(made, last.run_id)
    assert start["approvers"] == {"value": ["director"], "source": "step"}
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
    assert last.step == 2
    assert last.outcome == "failed"
    assert len(runs_of(made, last.performance_id)) == 2
    *_, (ended, end) = events(made, last.performance_id)
    assert ended == "Performance.Ended"
    assert end["outcome"] == "failed"
    # Nothing reached the person's files: a stopped flow's work waits to be settled whole.
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") != "written\n"


# Requirement: A step is told the performance's direction, its own, and the step before


def test_a_step_is_told_the_direction_its_own_and_the_step_before(repo: Repo) -> None:
    made = Harness(repo)
    three_steps(made)
    last = run_flow(made, "review", "Add the feature.")
    first, second, third = runs_of(made, last.performance_id)
    assert direction_of(made, first) == "Add the feature."
    told = direction_of(made, second)
    assert told.startswith("Add the feature.\n\nReview what the writer changed.")
    assert "Step 1, writer: succeeded." in told
    assert "Files it changed: src/a.txt." in told
    assert "What it said last: done" in told
    told3 = direction_of(made, third)
    assert "Step 2, reviewer: succeeded." in told3
    assert "1 writer, succeeded, 1 file: .troupe/performance/1-writer/" in told3
    assert "2 reviewer, succeeded, 1 file: .troupe/performance/2-reviewer/" in told3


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


def test_each_step_can_read_the_earlier_steps_brief_diff_and_log(repo: Repo) -> None:
    made = _Watching(repo)
    three_steps(made)
    run_flow(made, "review")
    assert made.seen[0] == []
    assert made.seen[1] == ["1-writer/brief.md", "1-writer/changes.diff", "1-writer/log.md"]
    assert made.seen[2] == [
        "1-writer/brief.md",
        "1-writer/changes.diff",
        "1-writer/log.md",
        "2-reviewer/brief.md",
        "2-reviewer/changes.diff",
        "2-reviewer/log.md",
    ]
    assert made.brief.startswith("Step 1, writer: succeeded.")


def test_history_files_never_reach_the_theatre_or_a_diff(repo: Repo) -> None:
    made = Harness(repo)
    three_steps(made)
    last = run_flow(made, "review")
    assert not (repo.path / ".troupe" / "performance").exists()
    artifacts = load_store("local", repo.path / ".troupe" / "local" / "artifacts")
    ended = dict(events(made, last.run_id))["Run.Ended"]
    assert b".troupe/performance" not in artifacts.read(ended["changes"]["sofar"])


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


def test_each_history_file_holds_the_earlier_steps_brief_diff_and_log(repo: Repo) -> None:
    made = _Watching(repo)
    three_steps(made)
    last = run_flow(made, "review")
    first, *_ = runs_of(made, last.performance_id)
    artifacts = load_store("local", repo.path / ".troupe" / "local" / "artifacts")
    ended = dict(events(made, first))["Run.Ended"]
    assert made.files["1-writer/changes.diff"] == artifacts.read(ended["changes"]["diff"])
    assert made.files["1-writer/brief.md"] == (
        b"Step 1, writer: succeeded.\nFiles it changed: src/a.txt.\nWhat it said last: done\n"
    )
    log = made.files["1-writer/log.md"].decode("utf-8")
    assert "init" in log
    assert "result" in log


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
    three_steps(made)
    flow(
        made,
        "review",
        [
            {"actor": "writer"},
            {"actor": "reviewer", "direction": "Review it.", "approvers": ["director"]},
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
    assert approvers.to_data() == {"value": ["director"], "source": "step"}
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
    assert last.step == 2
    assert last.outcome == "succeeded"
    assert last.changes is not None
    assert last.changes.state == "uncaptured"
    assert len(runs_of(made, last.performance_id)) == 2
    *_, (ended, end) = events(made, last.performance_id)
    assert ended == "Performance.Ended"
    assert end["outcome"] == "failed"


def test_a_later_step_counts_nothing_left_out_for_the_history_troupe_wrote(repo: Repo) -> None:
    made = Harness(repo)
    three_steps(made)
    last = run_flow(made, "review")
    for run_id in runs_of(made, last.performance_id):
        assert dict(events(made, run_id))["Run.Ended"]["changes"]["leftOut"] == 0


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


@pytest.mark.parametrize("third_writes", [False, True], ids=["third changes nothing", "third adds"])
def test_a_step_that_undoes_the_work_so_far_hands_on_nothing_to_undo(
    repo: Repo, third_writes: bool
) -> None:
    before = (repo.path / "src" / "a.txt").read_bytes()
    made = Harness(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "reverter", INIT, write("src/a.txt", before.decode("utf-8")), OK)
    third = [write("src/c.txt", "third\n")] if third_writes else []
    actor(made, "third", INIT, *third, OK)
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
    if third_writes:
        assert last.changes.state == "accepted"
        assert (repo.path / "src" / "c.txt").read_text(encoding="utf-8") == "third\n"
    else:
        assert last.changes.state == "none"
        assert not (repo.path / "src" / "c.txt").exists()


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
    asyncio.run(
        queries.status(
            m.StatusRequest.from_data({"run": last.performance_id}),
            made.session(),
            made.send,
            backends=made.backends(),
        )
    )


@pytest.mark.parametrize(
    "last_changes", [False, True], ids=["last changed nothing", "last changed"]
)
def test_a_conflict_at_the_last_gate_asks_director_about_the_whole_flow(
    repo: Repo, last_changes: bool
) -> None:
    # The person edits src/a.txt while the last step runs, so troupe's keep of the work so far
    # conflicts and passes to director (#553 deep review F1).
    made = Recording(repo)
    actor(made, "writer", INIT, write("src/a.txt", "from the writer\n"), OK)
    own = [write("src/c.txt", "from the tester\n")] if last_changes else []
    actor(made, "tester", INIT, *own, OK)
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
    assert (brief["added"], brief["modified"], brief["deleted"]) == (
        (1, 1, 0) if last_changes else (0, 1, 0)
    )
