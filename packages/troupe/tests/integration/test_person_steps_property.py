"""Property: for any branching flow of agent and person steps, performed in process through the
scripted runner and ``troupe done``, the runs recorded follow the routes, and each person step's
``Run.Exited`` names who did it and whether they hold its role (person-steps design D1, D2, D10,
D15; tasks 5.1).

A flow of two to four steps is drawn, each an agent's (``a<n>``, an actor) or a person's (``r<n>``,
a role sam holds), with one to three of ``done``, ``approve`` and ``reject`` as its exits, each
routed on to a later step or to ``land``, ``discard`` or ``stop``. An agent step may also route
``failed``, and its run may fail. A person step is done by sam, who holds its role, or by bob,
who holds none and gives ``--override``, choosing one of its exits when it has several. A
reference walk of the map says which steps run, by which exits, and how the performance ends;
what perform and done record must agree.
"""

import json
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from configrecording import record_change
from flowtesting import ADA, FAIL, actor, events, run_flow, runs_of, settle
from gitrepo import Repo
from runtesting import INIT, OK, Harness, committed
from storetesting import git_service
from troupe.core.client import messages as m
from troupe.core.config.projection import flush
from troupe.core.config.stream import read as read_config
from troupe.core.runs.done import done

NAMES = ("done", "approve", "reject")
ENDED = {"land": "completed", "discard": "rejected", "stop": "stopped"}
PEOPLE = {"sam": "sam@example.com", "bob": "bob@example.com"}


@st.composite
def _flows(draw: st.DrawFn) -> tuple[dict[str, Any], dict[str, Any]]:
    """A flow's steps by id, and each step's run as drawn: ``{"fails": True}``, or the exit it
    takes and, for a person's step, who does it."""
    count = draw(st.integers(2, 4), label="steps")
    ids = [f"s{n}" for n in range(1, count + 1)]
    steps: dict[str, Any] = {}
    runs: dict[str, Any] = {}
    for at, sid in enumerate(ids):
        later = ids[at + 1 :]
        person = draw(st.booleans(), label=f"{sid} is a person's")
        names = draw(st.lists(st.sampled_from(NAMES), min_size=1, max_size=3, unique=True))
        targets = [*later, "land", "discard", "stop"]
        routes = {name: draw(st.sampled_from(targets), label=f"{sid} {name}") for name in names}
        if later:
            routes[names[0]] = later[0]  # every step is reached from start
        if not person and draw(st.booleans(), label=f"{sid} routes failed"):
            routes["failed"] = draw(st.sampled_from([*later, "discard", "stop"]))
        steps[sid] = {"performer": f"{'r' if person else 'a'}{at + 1}", "next": routes}
        if not person and draw(st.integers(0, 4), label=f"{sid} fails") == 0:
            runs[sid] = {"fails": True}
            continue
        runs[sid] = {"exit": draw(st.sampled_from(names))}
        if person:
            runs[sid]["by"] = draw(st.sampled_from(sorted(PEOPLE)), label=f"{sid} done by")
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


def _choosable(steps: dict[str, Any], sid: str) -> list[str]:
    return [name for name in steps[sid]["next"] if name != "failed"]


def _script(steps: dict[str, Any], sid: str, run: dict[str, Any]) -> list[dict[str, Any]]:
    if run.get("fails"):
        return [INIT, FAIL]
    if len(_choosable(steps, sid)) == 1:
        return [INIT, OK]
    finish = {"tool": {"name": "Finish", "input": {"exit": run["exit"], "reason": "drawn"}}}
    return [INIT, finish, OK]


def _cast(made: Harness, steps: dict[str, Any], runs: dict[str, Any]) -> None:
    """Each agent step's scripted actor; each person step's role, which sam holds, and bob, who
    holds none."""
    roles = {}
    for sid, step in steps.items():
        if step["performer"].startswith("a"):
            actor(made, step["performer"], *_script(steps, sid, runs[sid]))
        else:
            roles[step["performer"]] = {"description": f"Does {sid}"}
    sam = {"emails": [PEOPLE["sam"]], "roles": sorted(roles)}
    people = [(["people", "sam"], sam), (["people", "bob"], {"emails": [PEOPLE["bob"]]})]
    store = git_service(made.repo, env={**ADA, **made.env})
    config = [(["roles"], roles), *people] if roles else []
    record_change(store, [*config, (["flows", "post"], {"start": "s1", "steps": steps})])
    flush(made.repo.path, read_config(store).config, {})
    made.repo.commit_all("config")


def _waiting_at(made: Harness, performance: str) -> str | None:
    """The step a person's run of the performance waits at, if one does."""
    last = runs_of(made, performance)[-1]
    recorded = dict(events(made, last))
    if "person" in recorded["Run.Started"] and "Run.Ended" not in recorded:
        return str(recorded["Run.Started"]["step"])
    return None


def _do_person_steps(
    made: Harness, steps: dict[str, Any], runs: dict[str, Any], performance: str
) -> None:
    """Do each person step the performance reaches, as its drawn doer, until none waits."""
    while (sid := _waiting_at(made, performance)) is not None:
        run = runs[sid]
        given: dict[str, Any] = {"run": performance, "message": f"{run['by']} did {sid}"}
        if len(_choosable(steps, sid)) > 1:
            given["exit"] = run["exit"]
        if run["by"] == "bob":
            given["override"] = True
        made.env = {**made.env, "TROUPE_ACTOR": f"human:{PEOPLE[run['by']]}"}
        settle(made, done, m.DoneRequest.from_data(given))


@settings(
    max_examples=10,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture, HealthCheck.too_slow],
)
@given(drawn=_flows())
def test_the_runs_follow_the_routes_and_each_person_steps_exit_names_its_doer(
    tmp_path_factory: pytest.TempPathFactory, drawn: tuple[dict[str, Any], dict[str, Any]]
) -> None:
    steps, runs = drawn
    repo: Repo = committed(tmp_path_factory.mktemp("theatre"))
    made = Harness(repo)
    _cast(made, steps, runs)
    expected, outcome = _walk(steps, runs)
    performance = run_flow(made, "post").performance_id
    _do_person_steps(made, steps, runs, performance)
    said = json.dumps({"steps": steps, "runs": runs})
    recorded = [dict(events(made, run)) for run in runs_of(made, performance)]
    taken = [(r["Run.Started"]["step"], r["Run.Exited"]["exit"]) for r in recorded]
    assert taken == expected, said
    for run in recorded:
        sid = run["Run.Started"]["step"]
        exited = run["Run.Exited"]
        if steps[sid]["performer"].startswith("a"):
            assert "person" not in run["Run.Started"], said
            continue
        by = runs[sid]["by"]
        assert exited["_lineage"]["actor"]["id"] == PEOPLE[by], said
        assert (exited["role"], exited["holder"]) == (steps[sid]["performer"], by == "sam"), said
        assert exited["reason"] == f"{by} did {sid}", said
    [ended] = [d for t, d in events(made, performance) if t == "Performance.Ended"]
    assert ended["outcome"] == outcome, said
