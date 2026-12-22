"""Property: for any branching flow of named exits, performed in process through the scripted
runner, the runs recorded follow the routes (spec: flows, "Performing a flow follows the exit each
run took"; step-exits design D2, D7, tasks 4.2).

A flow of two to four actor steps is drawn: each step's exits, one to three of ``done``,
``approve`` and ``reject``, each routed on to a later step or to ``land``, ``discard`` or
``stop``, and maybe ``failed`` routed on to a later step or to ``discard`` or ``stop``. Every step
is reached, as config requires, since each step's first exit goes on to the step after it. Each
step's run is drawn too: it fails, or succeeds choosing one of its exits with Finish when it has
several. A reference walk of the map says which steps run, by which exits, and how the performance
ends; what perform records must agree: each run's step, seq and ``came_from``, each run's exit,
and the performance's outcome.
"""

import json
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from configrecording import record_change
from flowtesting import ADA, FAIL, actor, events, run_flow, runs_of
from gitrepo import Repo
from runtesting import INIT, OK, Harness, committed
from storetesting import git_service
from troupe.core.config.projection import flush
from troupe.core.config.stream import read as read_config

NAMES = ("done", "approve", "reject")
ENDED = {"land": "completed", "discard": "rejected", "stop": "stopped"}


@st.composite
def _flows(draw: st.DrawFn) -> tuple[dict[str, Any], dict[str, Any]]:
    """A flow's steps by id, and each step's run as drawn: ``{"fails": True}`` or the exit it
    chooses."""
    count = draw(st.integers(2, 4), label="steps")
    ids = [f"s{n}" for n in range(1, count + 1)]
    steps: dict[str, Any] = {}
    runs: dict[str, Any] = {}
    for at, sid in enumerate(ids):
        later = ids[at + 1 :]
        names = draw(st.lists(st.sampled_from(NAMES), min_size=1, max_size=3, unique=True))
        targets = [*later, "land", "discard", "stop"]
        routes = {name: draw(st.sampled_from(targets), label=f"{sid} {name}") for name in names}
        if later:
            routes[names[0]] = later[0]  # every step is reached from start
        if draw(st.booleans(), label=f"{sid} routes failed"):
            routes["failed"] = draw(st.sampled_from([*later, "discard", "stop"]))
        steps[sid] = {"performer": f"a{at + 1}", "next": routes}
        fails = draw(st.integers(0, 4), label=f"{sid} fails") == 0
        runs[sid] = {"fails": True} if fails else {"exit": draw(st.sampled_from(names))}
    return steps, runs


def _walk(steps: dict[str, Any], runs: dict[str, Any]) -> tuple[list[tuple[str, str]], str]:
    """The reference: each step that runs with the exit it takes, in order, and the outcome."""
    taken: list[tuple[str, str]] = []
    at = "s1"
    while True:
        exit_ = "failed" if runs[at].get("fails") else runs[at]["exit"]
        taken.append((at, exit_))
        to = steps[at]["next"].get(exit_)
        if to is None:
            return taken, "failed"
        if to in ENDED:
            return taken, ENDED[to]
        at = to


def _script(steps: dict[str, Any], sid: str, run: dict[str, Any]) -> list[dict[str, Any]]:
    if run.get("fails"):
        return [INIT, FAIL]
    choosable = [name for name in steps[sid]["next"] if name != "failed"]
    if len(choosable) == 1:
        return [INIT, OK]
    finish = {"tool": {"name": "Finish", "input": {"exit": run["exit"], "reason": "drawn"}}}
    return [INIT, finish, OK]


@settings(
    max_examples=12,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture, HealthCheck.too_slow],
)
@given(drawn=_flows())
def test_the_runs_recorded_follow_the_routes_of_any_branching_flow(
    tmp_path_factory: pytest.TempPathFactory, drawn: tuple[dict[str, Any], dict[str, Any]]
) -> None:
    steps, runs = drawn
    repo: Repo = committed(tmp_path_factory.mktemp("theatre"))
    made = Harness(repo)
    for at, sid in enumerate(steps, start=1):
        actor(made, f"a{at}", *_script(steps, sid, runs[sid]))
    store = git_service(made.repo, env={**ADA, **made.env})
    record_change(store, [(["flows", "post"], {"start": "s1", "steps": steps})])
    flush(made.repo.path, read_config(store).config, {})
    made.repo.commit_all("config")
    expected, outcome = _walk(steps, runs)
    last = run_flow(made, "post")
    recorded = runs_of(made, last.performance_id)
    said = json.dumps(steps)
    started = [
        next(data for topic, data in events(made, run) if topic == "Run.Started")
        for run in recorded
    ]
    exited = [
        next(data for topic, data in events(made, run) if topic == "Run.Exited")["exit"]
        for run in recorded
    ]
    assert [(s["step"], e) for s, e in zip(started, exited, strict=True)] == expected, said
    assert [s["seq"] for s in started] == list(range(1, len(expected) + 1)), said
    for seq in range(1, len(recorded)):
        came = {"run": recorded[seq - 1], "exit": expected[seq - 1][1]}
        assert started[seq]["came_from"] == came, said
    [ended] = [d for t, d in events(made, last.performance_id) if t == "Performance.Ended"]
    assert ended["outcome"] == outcome, said
