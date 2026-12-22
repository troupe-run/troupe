"""A flow's typed inputs, given with perform and recorded with the performance's start, in process
against a real git theatre (spec: step-references, "Perform takes a flow's inputs by name", "A
missing or malformed input is refused before anything is recorded", "Only a flow takes inputs";
performances, "A performance's start is recorded with its first run's start"; step-references
design D4, D5)."""

import asyncio
from pathlib import Path
from typing import Any

import pytest

from configrecording import record_change
from event_service_shared import recorded_lines
from flowmaps import as_map
from flowtesting import ADA, actor, events
from gitrepo import Repo
from runtesting import INIT, OK, Harness, committed
from storetesting import git_service
from troupe.core.client import messages as m
from troupe.core.config.projection import flush
from troupe.core.config.stream import read as read_config
from troupe.core.errors import TroupeError
from troupe.core.runs.perform import perform

WAIT_0S: dict[str, Any] = {"tool": "wait", "with": {"for": "0s"}}
AREAS = {
    "type": "choice",
    "options": [{"label": "cli"}, {"label": "docs"}, {"label": "core"}],
    "several": True,
}


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


def _flow(made: Harness, name: str, flow: dict[str, Any]) -> None:
    store = git_service(made.repo, env={**ADA, **made.env})
    record_change(store, [(["flows", name], flow)])
    flush(made.repo.path, read_config(store).config, {})
    made.repo.commit_all("config")


def _perform(made: Harness, name: str, **asked: Any) -> m.PerformResult:  # noqa: ANN401
    parsed = m.PerformRequest.from_data({"actor": name, **asked})
    return asyncio.run(perform(parsed, made.session(), made.send, backends=made.backends()))


def _started(made: Harness, result: m.PerformResult) -> dict[str, Any]:
    assert result.run is not None
    [(topic, started), *_] = events(made, result.run.performance_id)
    assert topic == "Performance.Started"
    return started


def _release(made: Harness, **inputs: dict[str, Any]) -> None:
    made.env = {**made.env, "TZ": "Australia/Sydney"}
    _flow(made, "release", as_map([WAIT_0S], inputs=inputs))


def _refused(made: Harness, name: str, **asked: Any) -> TroupeError:  # noqa: ANN401
    before = [line["topic"] for line in recorded_lines(made.repo.path)]
    with pytest.raises(TroupeError) as refused:
        _perform(made, name, **asked)
    assert refused.value.code == "performance.input-refused"
    assert [line["topic"] for line in recorded_lines(made.repo.path)] == before
    assert not [u for u in made.updates if u.get("kind") in ("performance-started", "started")]
    return refused.value


# Requirement: Perform takes a flow's inputs by name


def test_a_flow_performed_with_its_input_records_it_typed_with_the_start(repo: Repo) -> None:
    made = Harness(repo)
    _release(made, pr={"type": "number"})
    started = _started(made, _perform(made, "release", inputs={"pr": "12"}))
    assert started["inputs"] == {"pr": {"type": "number", "value": 12}}


def test_a_choice_of_several_takes_one_input_per_label_in_the_declarations_order(
    repo: Repo,
) -> None:
    made = Harness(repo)
    _release(made, areas=AREAS)
    started = _started(made, _perform(made, "release", inputs={"areas": ["docs", "cli"]}))
    assert started["inputs"] == {"areas": {"type": "choice", "value": ["cli", "docs"]}}


def test_a_datetime_without_an_offset_is_read_in_the_machines_zone(repo: Repo) -> None:
    made = Harness(repo)
    _release(made, at={"type": "datetime"})
    started = _started(made, _perform(made, "release", inputs={"at": "2026-12-24T09:00"}))
    assert started["inputs"]["at"]["value"] == "2026-12-24T09:00:00+11:00"


# Requirement: A missing or malformed input is refused before anything is recorded


def test_a_missing_input_is_refused_naming_it_and_its_type(repo: Repo) -> None:
    made = Harness(repo)
    _release(made, pr={"type": "number"})
    refused = _refused(made, "release")
    assert refused.details["input"] == "pr"
    assert refused.details["type"] == "number"
    assert "pr is required: it's a number" in refused.problem


def test_a_malformed_input_is_refused_naming_the_form_without_the_value(repo: Repo) -> None:
    made = Harness(repo)
    _release(made, pr={"type": "number"})
    refused = _refused(made, "release", inputs={"pr": "twelve"})
    assert refused.details["input"] == "pr"
    assert "twelve" not in refused.problem + refused.fix + str(refused.details)
    assert "number" in refused.details["valid"]


def test_an_input_the_flow_doesnt_declare_is_refused_naming_what_it_takes(repo: Repo) -> None:
    made = Harness(repo)
    _release(made, pr={"type": "number"})
    refused = _refused(made, "release", inputs={"pr": "12", "branch": "main"})
    assert refused.details["input"] == "branch"
    assert "it takes pr" in refused.problem


def test_an_input_given_twice_is_refused_naming_it(repo: Repo) -> None:
    made = Harness(repo)
    _release(made, pr={"type": "number"})
    refused = _refused(made, "release", inputs={"pr": ["12", "13"]})
    assert "pr was given more than once" in refused.problem


def test_a_rehearsal_with_a_missing_input_is_refused_as_the_perform_would_be(repo: Repo) -> None:
    made = Harness(repo)
    _release(made, pr={"type": "number"})
    refused = _refused(made, "release", rehearse=True)
    assert refused.details["input"] == "pr"


def test_a_rehearsal_with_its_inputs_records_nothing(repo: Repo) -> None:
    made = Harness(repo)
    _release(made, pr={"type": "number"})
    before = [line["topic"] for line in recorded_lines(repo.path)]
    result = _perform(made, "release", inputs={"pr": "12"}, rehearse=True)
    assert result.rehearsal is not None
    assert [line["topic"] for line in recorded_lines(repo.path)] == before


# Requirement: Only a flow takes inputs; performances: an actor's performance has no inputs


def test_an_input_for_an_actor_is_refused_saying_only_a_flow_takes_inputs(repo: Repo) -> None:
    made = Harness(repo)
    actor(made, "tester", INIT, OK)
    refused = _refused(made, "tester", inputs={"pr": "12"})
    assert "only a flow takes inputs" in refused.problem


def test_an_actors_performance_records_empty_inputs(repo: Repo) -> None:
    made = Harness(repo)
    actor(made, "tester", INIT, OK)
    assert _started(made, _perform(made, "tester"))["inputs"] == {}


def test_a_flow_with_no_inputs_performs_on_a_machine_whose_zone_cant_be_told(repo: Repo) -> None:
    made = Harness(repo)
    made.env = {**made.env, "TZ": "Not/AZone"}
    _flow(made, "plain", as_map([WAIT_0S]))
    assert _started(made, _perform(made, "plain"))["inputs"] == {}


def test_a_flow_with_inputs_on_a_machine_whose_tz_isnt_a_zone_is_refused_naming_tz(
    repo: Repo,
) -> None:
    made = Harness(repo)
    _release(made, pr={"type": "number"})
    made.env = {**made.env, "TZ": "Not/AZone"}
    with pytest.raises(TroupeError) as refused:
        _perform(made, "release", inputs={"pr": "12"})
    assert refused.value.code == "environment.zone-unknown"
    assert refused.value.details == {"reason": "tz-not-a-zone", "tz": "Not/AZone"}
