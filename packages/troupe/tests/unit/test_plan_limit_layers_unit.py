"""The config layers ``plan`` gives an actor's step: a flow's step's own ``runs``, then its actor's,
then the theatre's, each limit taken from the nearest that sets it and named by the path that set
it (spec: run-limits, "Each limit comes from the nearest layer that sets it"; run-limits design
D3; run-limits-runtime-tests design D3). Resolving the layers themselves is in
test_run_limit_layers.py."""

import asyncio
from pathlib import Path

import pytest

from resumetesting import SYDNEY, Theatre, files_theatre, wait
from troupe.core.config.stream import read as read_config
from troupe.core.errors import TroupeError
from troupe.core.runners.limit_layers import ResolvedLimit
from troupe.core.runs.perform import _ready, prepare
from troupe.core.runs.plan import _from_config, _StepPlan, plan_steps
from troupe.core.settings import read_step_visits


@pytest.fixture
def theatre(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Theatre:
    made = files_theatre(tmp_path, monkeypatch)
    made.writer()
    return made


def _run_timeout(theatre: Theatre, performed: str, index: int = 0) -> ResolvedLimit:
    """The run timeout ``performed``'s actor step ``index`` resolves to, with no flag."""
    merged = read_config(theatre.store())
    _, plan = plan_steps(
        merged, performed, theatre.now, lambda: SYDNEY, visits=read_step_visits({})
    )
    actors = [step for step in plan.steps.values() if isinstance(step, _StepPlan)]
    prepared = asyncio.run(prepare(theatre.session(), theatre.sent.append, theatre.backends))
    ready = _ready(prepared, actors[index], merged)
    assert ready.limits.actor == "writer"
    return ready.limits["run_timeout"]


def _shown(limit: ResolvedLimit) -> tuple[object, str, str | None]:
    return (limit.value, limit.source, limit.set_by)


def test_a_flow_step_s_own_timeout_beats_its_actor_s_and_the_theatre_s(theatre: Theatre) -> None:
    # A step's timeout is its run's timeout (flow-steps-map D2).
    theatre.configure(["theatre", "runs"], {"timeout": "4h"})
    theatre.configure(["actors", "writer", "runs"], {"timeout": "3h"})
    theatre.flow("release", [wait(5), {"actor": "writer", "timeout": "2h"}])
    assert _shown(_run_timeout(theatre, "release")) == (
        7200.0,
        "step",
        "flows.release.steps.writer.timeout",
    )


def test_an_actor_s_runs_beat_the_theatre_s(theatre: Theatre) -> None:
    theatre.configure(["theatre", "runs"], {"timeout": "4h"})
    theatre.configure(["actors", "writer", "runs"], {"timeout": "3h"})
    theatre.flow("release", [wait(5), {"actor": "writer"}])
    assert _shown(_run_timeout(theatre, "release")) == (
        10800.0,
        "actor",
        "actors.writer.runs.timeout",
    )


def test_the_theatre_s_runs_hold_when_nothing_nearer_sets_the_limit(theatre: Theatre) -> None:
    theatre.configure(["theatre", "runs"], {"timeout": "4h"})
    assert _shown(_run_timeout(theatre, "writer")) == (14400.0, "theatre", "theatre.runs.timeout")


def test_an_actor_performed_alone_takes_its_own_runs(theatre: Theatre) -> None:
    """Its own ``runs`` hold: there's no flow step to beat them."""
    theatre.configure(["actors", "writer", "runs"], {"timeout": "3h"})
    assert _shown(_run_timeout(theatre, "writer"))[1] == "actor"


def test_an_unknown_actor_planned_by_name_alone_is_refused_naming_only_actors(
    theatre: Theatre,
) -> None:
    merged = read_config(theatre.store())
    with pytest.raises(TroupeError) as caught:
        _from_config(merged, "nobody")
    assert caught.value.problem == "Config has no actor named 'nobody' (it has: writer)."
