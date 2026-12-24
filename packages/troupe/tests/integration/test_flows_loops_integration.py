"""A flow whose exits lead back to an earlier step, in process against a real git theatre through
the scripted runner: each run of a step is a visit, and the visit past a step's limit doesn't run,
its routing step exiting ``failed`` with reason ``visit-limit`` (spec: step-visits, "An exit may
lead back to an earlier step", "Each run of a step is a visit, numbered from 1", "The visit past
the limit doesn't run"; step-loops design D2, D3, D6)."""

import json
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from client_schemas import check
from configrecording import record_change
from flowtesting import ADA, actor, events, flow, run_flow, runs_of, settle
from gitrepo import Repo
from protocol_schemas import PROTOCOL_BASE, SCRIPTED, validator_for
from run_workspaces_shared import write
from runtesting import INIT, OK, Harness, committed
from storetesting import git_service
from troupe.cli.render import exit_lines, step_and_visit
from troupe.core.client import messages as m
from troupe.core.config.projection import flush
from troupe.core.config.stream import read as read_config
from troupe.core.events.decider import Allowed
from troupe.core.runs import flow_stopped, flow_turns, handling
from troupe.core.runs.answer import answer
from troupe.core.runs.queries import logs, status

EXITED = validator_for(PROTOCOL_BASE + "events/run-exited.schema.json", SCRIPTED)


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


def _finish(exit_: str) -> dict[str, Any]:
    return {"tool": {"name": "Finish", "input": {"exit": exit_, "reason": "needs work"}}}


def _post(made: Harness, review: dict[str, Any], write_step: dict[str, Any] | None = None) -> None:
    """The flow ``post``: ``write`` goes on to ``review``, whose exits are ``review``, and, when
    one routes to it, a step ``escalate`` that lands."""
    store = git_service(made.repo, env={**ADA, **made.env})
    flow: dict[str, Any] = {
        "start": "write",
        "steps": {
            "write": {"performer": "writer", "next": "review", **(write_step or {})},
            "review": {"performer": "reviewer", "next": review},
        },
    }
    if "escalate" in review.values():
        flow["steps"]["escalate"] = {"performer": "escalator", "next": "land"}
    record_change(store, [(["flows", "post"], flow)])
    flush(made.repo.path, read_config(store).config, {})
    made.repo.commit_all("config")


def _actors(made: Harness) -> None:
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "reviewer", INIT, _finish("amend"), OK)
    actor(made, "escalator", INIT, OK)


def _found(made: Harness, stream: str, topic: str) -> dict[str, Any]:
    [found] = [data for name, data in events(made, stream) if name == topic]
    return found


def _steps(made: Harness, performance: str) -> list[tuple[str, int]]:
    """Each run's step and visit, as perform's started updates sent them."""
    return [
        (u["step"], u["visit"])
        for u in made.updates
        if u.get("kind") == "started" and u["performanceId"] == performance
    ]


def _valid_exit(made: Harness, run: str) -> dict[str, Any]:
    store = made.backends().event_store(made.session())
    [record] = [r for r in store.history(UUID(run)) if r.topic.endswith(":Run.Exited")]
    data = {**json.loads(record.state), "lineage": record.lineage}
    assert list(EXITED.iter_errors(data)) == []
    return data


def test_amends_past_the_limit_end_the_flow_failed(repo: Repo) -> None:
    # spec: step-visits, "Ten amends", with a limit of 2
    made = Harness(repo)
    _actors(made)
    _post(made, {"approve": "land", "amend": "write"}, {"visits": 2})
    last = run_flow(made, "post")
    assert _steps(made, last.performance_id) == [
        ("write", 1),
        ("review", 1),
        ("write", 2),
        ("review", 2),
    ]
    reviewer = runs_of(made, last.performance_id)[-1]
    exited = _valid_exit(made, reviewer)
    assert (exited["exit"], exited["reason"]) == ("failed", "visit-limit")
    assert exited["visitLimit"] == {"step": "write", "visit": 3, "limit": 2, "chose": "amend"}
    assert exited["lineage"]["actor"]["kind"] == "system"
    # spec: step-visits, "Said on standard error": perform's notice of it.
    [notice] = [
        u["notice"]
        for u in made.updates
        if u.get("kind") == "notice" and u["notice"]["code"] == "performance.visit-limit"
    ]
    assert notice["problem"] == (
        "Step review chose its exit amend, which goes to step write, but write has already run 2 "
        "times in this performance, its visit limit (set by write's visits in the flow post). So "
        "write doesn't run again, and review takes its failed exit instead (reason visit-limit)."
    )
    assert "troupe config set flows.post.steps.write.visits <n>" in notice["fix"]
    assert notice["details"]["source"] == "step"
    # spec: settings, "A step tightens it": the start records the step's limit and its source.
    start = _found(made, last.performance_id, "Performance.Started")
    assert start["steps"]["write"]["visits"] == {"limit": 2, "source": "step"}
    assert start["steps"]["review"]["visits"] == {"limit": 10, "source": "default"}
    assert _found(made, last.performance_id, "Performance.Ended")["outcome"] == "failed"
    # The work is held, not landed.
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") != "written\n"


def test_the_setting_sets_the_limit_and_the_start_records_it(repo: Repo) -> None:
    made = Harness(repo)
    made.env["TROUPE_SETTING_STEP_VISITS"] = "1"
    _actors(made)
    _post(made, {"approve": "land", "amend": "write"})
    last = run_flow(made, "post")
    assert _steps(made, last.performance_id) == [("write", 1), ("review", 1)]
    start = _found(made, last.performance_id, "Performance.Started")
    assert start["steps"]["write"]["visits"] == {"limit": 1, "source": "env"}
    exited = _valid_exit(made, runs_of(made, last.performance_id)[-1])
    assert exited["visitLimit"] == {"step": "write", "visit": 2, "limit": 1, "chose": "amend"}


def test_a_failed_exit_routed_on_takes_its_route(repo: Repo) -> None:
    # spec: step-visits, "A failed exit routed on"
    made = Harness(repo)
    _actors(made)
    _post(made, {"approve": "land", "amend": "write", "failed": "escalate"}, {"visits": 1})
    last = run_flow(made, "post")
    assert _steps(made, last.performance_id) == [("write", 1), ("review", 1), ("escalate", 1)]
    reviewer = runs_of(made, last.performance_id)[1]
    assert _valid_exit(made, reviewer)["reason"] == "visit-limit"
    assert _found(made, last.performance_id, "Performance.Ended")["outcome"] == "completed"


def test_a_failed_exit_routed_past_its_limit_too_ends_the_flow(repo: Repo) -> None:
    # spec: step-visits, "A failed exit routed past its limit too"
    made = Harness(repo)
    _actors(made)
    _post(made, {"approve": "land", "amend": "write", "failed": "write"}, {"visits": 1})
    last = run_flow(made, "post")
    assert _steps(made, last.performance_id) == [("write", 1), ("review", 1)]
    exited = _valid_exit(made, runs_of(made, last.performance_id)[-1])
    assert exited["visitLimit"]["step"] == "write"
    assert _found(made, last.performance_id, "Performance.Ended")["outcome"] == "failed"


def test_one_runs_status_reads_its_route_as_its_performances_does(repo: Repo) -> None:
    # Its route counts its performance's runs, not only the one shown (step-loops D3; #931 review)
    made = Harness(repo)
    _actors(made)
    _post(made, {"approve": "land", "amend": "write", "failed": "write"}, {"visits": 1})
    last = run_flow(made, "post")
    review = runs_of(made, last.performance_id)[-1]
    alone: m.StatusResult = settle(made, status, m.StatusRequest(run=review))
    every: m.StatusResult = settle(made, status, m.StatusRequest(run=last.performance_id))
    [shown] = [run.to_data() for run in alone.runs]
    [listed] = [run.to_data() for run in every.runs if run.run_id == review]
    assert exit_lines(shown) == exit_lines(listed)
    assert exit_lines(shown)[-1].endswith(", ending the performance failed")


class _Killed(BaseException):
    """perform dying (SIGKILL, power loss)."""


def test_a_loop_stopped_part_way_reads_gone_on_not_at_its_end(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Its latest run's exit routes back to a step, so it isn't at its end, though it has had a
    # run for each of its steps (step-loops design D3; #931 review).
    real = flow_turns.decide_advance
    starts = {"n": 0}

    def dies(move: flow_turns.Advance) -> Allowed:
        decided = real(move)
        if (decided.result or {}).get("move") == "start":
            starts["n"] += 1
            if starts["n"] == 2:  # review chose amend: before write's second visit starts
                raise _Killed()
        return decided

    monkeypatch.setattr(flow_turns, "decide_advance", dies)
    made = Harness(repo)
    _actors(made)
    _post(made, {"approve": "land", "amend": "write"})
    with pytest.raises(_Killed):
        run_flow(made, "post")
    monkeypatch.undo()
    [started] = [u for u in made.updates if u.get("kind") == "performance-started"]
    performance = str(started["performanceId"])
    assert _steps(made, performance) == [("write", 1), ("review", 1)]
    store = git_service(repo)
    state, _ = handling.read_state(store, repo.path, performance)
    assert state.phase == "gone-on"
    hint = flow_stopped.hint_after(store, repo.path, performance) or ""
    assert "flow's end" not in hint, hint


def test_a_one_step_flow_round_its_own_loop_is_settled_through_its_performance(
    repo: Repo,
) -> None:
    # More than one run: a flow's work, settled whole (step-loops; #931 review).
    made = Harness(repo)
    actor(made, "reviewer", INIT, write("src/a.txt", "written\n"), _finish("amend"), OK)
    store = git_service(repo, env={**ADA, **made.env})
    looped = {"performer": "reviewer", "next": {"approve": "land", "amend": "solo"}, "visits": 2}
    record_change(store, [(["flows", "solo"], {"start": "solo", "steps": {"solo": looped}})])
    flush(repo.path, read_config(store).config, {})
    repo.commit_all("config")
    last = run_flow(made, "solo")
    assert _steps(made, last.performance_id) == [("solo", 1), ("solo", 2)]
    state, _ = handling.read_state(git_service(repo), repo.path, last.performance_id)
    assert (state.steps, state.multi) == (1, True)
    # Its logs read every visit, not only the last run's (#931 review).
    read: m.LogsResult = settle(made, logs, m.LogsRequest(run=last.performance_id))
    assert [step.run_id for step in read.steps or []] == runs_of(made, last.performance_id)


def test_a_one_step_loop_with_one_run_so_far_reads_as_its_performance(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Its step can run again, so logs, and following them, go on to its next visit (#931 review).
    real = flow_turns.decide_advance

    def dies(move: flow_turns.Advance) -> Allowed:
        decided = real(move)
        if (decided.result or {}).get("move") == "start":
            raise _Killed()  # the step chose amend: before its second visit starts
        return decided

    made = Harness(repo)
    actor(made, "reviewer", INIT, _finish("amend"), OK)
    store = git_service(repo, env={**ADA, **made.env})
    looped = {"performer": "reviewer", "next": {"approve": "land", "amend": "solo"}, "visits": 2}
    record_change(store, [(["flows", "solo"], {"start": "solo", "steps": {"solo": looped}})])
    flush(repo.path, read_config(store).config, {})
    repo.commit_all("config")
    monkeypatch.setattr(flow_turns, "decide_advance", dies)
    with pytest.raises(_Killed):
        run_flow(made, "solo")
    monkeypatch.undo()
    [started] = [u for u in made.updates if u.get("kind") == "performance-started"]
    performance = str(started["performanceId"])
    assert _steps(made, performance) == [("solo", 1)]
    # Followed, it's followed as a performance: each run's start is sent as it's reached, which
    # following a run alone doesn't send, and it stops once nothing drives the performance.
    before = len(made.updates)
    settle(made, logs, m.LogsRequest(run=performance, follow=True))
    followed = [u for u in made.updates[before:] if u.get("kind") == "started"]
    assert [(u["runId"], u["step"], u["visit"]) for u in followed] == [
        (runs_of(made, performance)[0], "solo", 1)
    ]


# The answer that carries a flow on routes the same way (step-loops design D2, D3)


def _asked(repo: Repo, visits: int) -> tuple[Harness, str]:
    """``write``, then an ask whose ``no`` goes back to it: performed, waiting on the question."""
    made = Harness(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    ask = {
        "id": "confirm",
        "tool": "ask",
        "with": {"headline": "Ship it?", "synopsis": "See the diff.", "answer": {"type": "yes-no"}},
        "next": {"yes": "land", "no": "write"},
    }
    flow(made, "post", [{"id": "write", "actor": "writer", "visits": visits}, ask])
    last = run_flow(made, "post")
    assert last.state == "waiting"
    return made, last.performance_id


def _no(made: Harness, performance: str) -> m.AnswerResult:
    request = m.AnswerRequest.from_data({"run": performance, "value": "no", "reason": "again"})
    result: m.AnswerResult = settle(made, answer, request)
    return result


def test_an_answer_routed_back_with_a_visit_to_spare_runs_the_step_again(repo: Repo) -> None:
    made, performance = _asked(repo, 2)
    result = _no(made, performance)
    assert _steps(made, performance) == [("write", 1), ("confirm", 1), ("write", 2), ("confirm", 2)]
    assert result.carried_on.run is not None
    assert result.carried_on.run.state == "waiting"


def test_an_answer_routed_back_past_the_limit_ends_the_flow_failed(repo: Repo) -> None:
    made, performance = _asked(repo, 1)
    _no(made, performance)
    assert _steps(made, performance) == [("write", 1), ("confirm", 1)]
    exited = _valid_exit(made, runs_of(made, performance)[-1])
    assert exited["visitLimit"] == {"step": "write", "visit": 2, "limit": 1, "chose": "no"}
    assert exited["lineage"]["actor"]["kind"] == "system"
    assert _found(made, performance, "Performance.Ended")["outcome"] == "failed"
    assert any(
        u.get("kind") == "notice" and u["notice"]["code"] == "performance.visit-limit"
        for u in made.updates
    )


def test_the_landing_numbers_each_steps_visits(repo: Repo) -> None:
    # spec: lineage, "The landing's approvals number each step's visits"
    made, performance = _asked(repo, 2)
    _no(made, performance)
    request = m.AnswerRequest.from_data({"run": performance, "value": "yes", "reason": "ship"})
    settle(made, answer, request)
    assert _found(made, performance, "Performance.Ended")["outcome"] == "completed"
    [accepted] = [
        data
        for run in runs_of(made, performance)
        for topic, data in events(made, run)
        if topic == "Run.ChangesAccepted"
    ]
    approvals = accepted["_lineage"]["approvals"]
    path = [(entry["step"], entry["visit"], entry["exit"]) for entry in approvals[:-1]]
    assert path == [
        ("write", 1, "done"),
        ("confirm", 1, "no"),
        ("write", 2, "done"),
        ("confirm", 2, "yes"),
    ]
    # Each answer's role, as the person answered it, beside its visit (remove-gates design D6).
    assert [entry.get("role") for entry in approvals[:-1]] == [None, "director", None, "director"]


def test_status_names_each_visit_and_the_exit_the_limit_stopped(repo: Repo) -> None:
    # spec: step-visits, "A step's read-back names its visit"; status shows the stop (D2, D6)
    made = Harness(repo)
    _actors(made)
    _post(made, {"approve": "land", "amend": "write"}, {"visits": 2})
    last = run_flow(made, "post")
    result: m.StatusResult = settle(made, status, m.StatusRequest(run=last.performance_id))
    check(result.to_data(), "status-result.schema.json")
    runs = sorted((run.to_data() for run in result.runs), key=lambda run: run["seq"])
    assert [step_and_visit(run) for run in runs] == [
        "write",
        "review",
        "write, visit 2",
        "review, visit 2",
    ]
    assert exit_lines(runs[1]) == ['  exit: amend ("needs work") on to write']
    assert exit_lines(runs[-1]) == [
        "  exit: failed (it chose amend, but write had already run 2 times, its visit limit), "
        "ending the performance failed"
    ]


def test_the_environment_lower_than_the_step_wins(repo: Repo) -> None:
    # spec: settings, "The environment is lower than the step"
    made = Harness(repo)
    made.env["TROUPE_SETTING_STEP_VISITS"] = "1"
    _actors(made)
    _post(made, {"approve": "land", "amend": "write"}, {"visits": 3})
    last = run_flow(made, "post")
    start = _found(made, last.performance_id, "Performance.Started")
    assert start["steps"]["write"]["visits"] == {"limit": 1, "source": "env"}
    assert _steps(made, last.performance_id) == [("write", 1), ("review", 1)]


def test_carrying_on_keeps_the_limits_the_start_recorded(repo: Repo) -> None:
    # spec: step-visits, "The limit stays the start's"
    made, performance = _asked(repo, 2)
    made.env["TROUPE_SETTING_STEP_VISITS"] = "1"
    _no(made, performance)
    assert _steps(made, performance) == [("write", 1), ("confirm", 1), ("write", 2), ("confirm", 2)]


def test_a_second_visit_reads_each_earlier_run_in_its_own_folder(repo: Repo) -> None:
    # spec: step-visits, "A second visit's folder"
    from troupe.core.workspaces import worktree_path

    made = Harness(repo)
    _actors(made)
    _post(made, {"approve": "land", "amend": "write"}, {"visits": 2})
    last = run_flow(made, "post")
    review = runs_of(made, last.performance_id)[-1]
    history = worktree_path(repo.path, review) / ".troupe" / "performance"
    folders = sorted(path.name for path in history.iterdir())
    assert folders == ["1-write", "2-review", "3-write"]
    read = [
        json.loads((history / name / "step.json").read_text(encoding="utf-8")) for name in folders
    ]
    assert [(step["step"], step["seq"], step["visit"]) for step in read] == [
        ("write", 1, 1),
        ("review", 2, 1),
        ("write", 3, 2),
    ]


def test_a_resume_that_routes_back_past_the_limit_ends_the_flow_failed(repo: Repo) -> None:
    # step-loops design D2, D3: resume's carry-on routes as the drive does
    from troupe.core.runs.resume import resume

    made, performance = _asked_then_waits(repo)
    _no(made, performance)
    assert _steps(made, performance) == [("write", 1), ("confirm", 1), ("hold", 1)]
    request = m.ResumeRequest.from_data({"run": performance, "now": True, "reason": "now"})
    settle(made, resume, request)
    assert _steps(made, performance) == [("write", 1), ("confirm", 1), ("hold", 1)]
    exited = _valid_exit(made, runs_of(made, performance)[-1])
    assert exited["visitLimit"] == {"step": "write", "visit": 2, "limit": 1, "chose": "done"}
    assert _found(made, performance, "Performance.Ended")["outcome"] == "failed"
    assert any(
        u.get("kind") == "notice" and u["notice"]["code"] == "performance.visit-limit"
        for u in made.updates
    )


def _asked_then_waits(repo: Repo, visits: int = 1) -> tuple[Harness, str]:
    """``write`` (``visits`` visits), then an ask whose ``no`` waits at ``hold`` before going
    back to ``write``: performed, waiting on the question."""
    made = Harness(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    ask = {
        "id": "confirm",
        "tool": "ask",
        "with": {"headline": "Ship it?", "synopsis": "See the diff.", "answer": {"type": "yes-no"}},
        "next": {"yes": "land", "no": "hold"},
    }
    hold = {"id": "hold", "tool": "wait", "with": {"for": "1h"}, "next": "write"}
    flow(made, "post", [{"id": "write", "actor": "writer", "visits": visits}, ask, hold])
    last = run_flow(made, "post")
    assert last.state == "waiting"
    return made, last.performance_id


def test_a_resume_that_routes_back_with_a_visit_to_spare_runs_the_step_again(repo: Repo) -> None:
    from troupe.core.runs.resume import resume

    made, performance = _asked_then_waits(repo, 2)
    _no(made, performance)
    request = m.ResumeRequest.from_data({"run": performance, "now": True, "reason": "now"})
    settle(made, resume, request)
    assert _steps(made, performance) == [
        ("write", 1),
        ("confirm", 1),
        ("hold", 1),
        ("write", 2),
        ("confirm", 2),
    ]


def _approved_on_the_second_round(made: Harness, performance: str) -> None:
    _no(made, performance)
    request = m.AnswerRequest.from_data({"run": performance, "value": "yes", "reason": "ship"})
    settle(made, answer, request)


def test_round_the_loop_and_out_lands_after_four_runs(repo: Repo) -> None:
    # spec: step-visits, "Round the loop and out"
    made, performance = _asked(repo, 2)
    _approved_on_the_second_round(made, performance)
    assert len(runs_of(made, performance)) == 4
    assert _found(made, performance, "Performance.Ended")["outcome"] == "completed"
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "written\n"


def test_round_a_loop_through_a_fixer_and_out_lands_both_changes(repo: Repo) -> None:
    # spec: step-visits, "Round the loop and out", the step looped through changing files of its own
    made = Harness(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "fixer", INIT, write("src/b.txt", "fixed\n"), OK)
    ask: dict[str, Any] = {
        "id": "confirm",
        "tool": "ask",
        "with": {"headline": "Ship it?", "synopsis": "See the diff.", "answer": {"type": "yes-no"}},
        "next": {"yes": "land", "no": "fix"},
    }
    steps = [
        {"id": "write", "actor": "writer", "next": "confirm"},
        ask,
        {"id": "fix", "actor": "fixer", "next": "confirm"},
    ]
    flow(made, "post", steps)
    performance = run_flow(made, "post").performance_id
    _approved_on_the_second_round(made, performance)
    assert _steps(made, performance) == [("write", 1), ("confirm", 1), ("fix", 1), ("confirm", 2)]
    assert _found(made, performance, "Performance.Ended")["outcome"] == "completed"
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "written\n"
    assert (repo.path / "src" / "b.txt").read_text(encoding="utf-8") == "fixed\n"
