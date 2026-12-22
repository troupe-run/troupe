"""The event-store service (spec: lineage, identity, event-store; design D8, D9; #1's rules on
abandoned edits).

Its tests that start a process, open a socket or use a git theatre are in
integration/test_event_service_integration.py."""

import hashlib
import importlib
import inspect
import json
import pkgutil
import subprocess
import typing
from collections.abc import Callable
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from eventsourcing.domain import Aggregate, decorated_funcs, event

import troupe.core
from event_schemas import is_valid
from event_service_shared import lineage_of, recorded_lines
from recorded_limits import DEFAULT_LIMITS
from runtesting import performance_store
from storetesting import ADA, Counter, files_service, snapshot
from troupe.core import strict_json
from troupe.core.errors import TroupeError
from troupe.core.events import (
    Allowance,
    CommandCause,
    EventStore,
    Lineage,
    Source,
    StageLineage,
    Unknown,
    VcsState,
    load_store,
)
from troupe.core.events.lineage import timestamp
from troupe.core.identity import Identity
from troupe.core.vcs import load_vcs
from troupe_identity_local import EnvSource, OsLoginSource, VcsSource

# Lineage on every recorded event.


def test_every_recorded_line_carries_lineage_that_the_schema_accepts(tmp_path: Path) -> None:
    service = files_service(tmp_path)
    service.command(via="cli").record(Counter(value=1).collect_events())
    [line] = recorded_lines(tmp_path)
    # Counter is a test aggregate, so its topic isn't one troupe defines and its line isn't an
    # event record troupe's schema accepts; troupe's own topics are checked from real runs in
    # integration/test_event_payloads_integration.py. Its lineage is checked here.
    assert is_valid(line["state"]["lineage"], "lineage.schema.json")


def test_an_invalid_lineage_names_the_field_and_writes_nothing(tmp_path: Path) -> None:
    service = files_service(tmp_path)
    command = service.command(via="cli")
    good = command.lineage()
    bad = Lineage(
        actor=good.actor,
        via="email",  # type: ignore[arg-type]
        at=good.at,
        reason=None,
        change=good.change,
        cause=good.cause,
        vcs=good.vcs,
    )
    with pytest.raises(TroupeError) as caught:
        service.record_with_lineage(Counter(value=1).collect_events(), bad)
    assert caught.value.code == "events.lineage-invalid"
    assert "via" in caught.value.problem
    assert snapshot(tmp_path) == {}


def test_one_batch_records_each_event_with_its_own_lineage(tmp_path: Path) -> None:
    service = files_service(tmp_path)
    edit = service.command(via="file", actor=Unknown())
    person = service.command(via="cli")
    source = Source(path=".troupe/actors/tester.yaml", before=None, after="sha256:" + "0" * 64)
    events = [*Counter(value=1).collect_events(), *Counter(value=2).collect_events()]
    recorded = service.record_with_lineages(events, [edit.lineage(source), person.lineage()])
    first, second = (lineage_of(tmp_path, r.event_id) for r in recorded)
    assert first["actor"] == {"kind": "unknown"}
    assert first["via"] == "file"
    assert first["vcs"]["source"]["path"] == ".troupe/actors/tester.yaml"
    assert second["actor"]["kind"] == "human"
    assert "source" not in second["vcs"]
    assert first["change"] != second["change"]


def test_a_batch_with_one_invalid_lineage_writes_nothing(tmp_path: Path) -> None:
    service = files_service(tmp_path)
    good = service.command(via="cli").lineage()
    bad = Lineage(
        actor=good.actor,
        via="email",  # type: ignore[arg-type]
        at=good.at,
        reason=None,
        change=good.change,
        cause=good.cause,
        vcs=good.vcs,
    )
    events = [e for n in (1, 2, 3) for e in Counter(value=n).collect_events()]
    with pytest.raises(TroupeError) as caught:
        service.record_with_lineages(events, [good, good, bad])
    assert caught.value.code == "events.lineage-invalid"
    assert snapshot(tmp_path) == {}


def test_a_command_run_by_a_person_records_a_human_actor_with_its_source(
    tmp_path: Path,
) -> None:
    service = files_service(tmp_path)
    [recorded] = service.command(via="cli").record(Counter(value=1).collect_events())
    actor = lineage_of(tmp_path, recorded.event_id)["actor"]
    assert actor == {"kind": "human", "id": "ada@example.com", "source": "env"}


def test_a_hand_edit_records_an_explicit_unknown_actor_with_the_files_hashes(
    tmp_path: Path,
) -> None:
    service = files_service(tmp_path)
    before = "sha256:" + hashlib.sha256(b"workers: 3\n").hexdigest()
    after = "sha256:" + hashlib.sha256(b"workers: 5\n").hexdigest()
    source = Source(path="actors/tester.yaml", before=before, after=after)
    [recorded] = service.command(via="file", actor=Unknown()).record(
        Counter(value=5).collect_events(), source=source
    )
    lineage = lineage_of(tmp_path, recorded.event_id)
    assert lineage["actor"] == {"kind": "unknown"}
    assert lineage["via"] == "file"
    assert lineage["vcs"]["source"] == {
        "path": "actors/tester.yaml",
        "before": before,
        "after": after,
    }
    assert is_valid(lineage, "lineage.schema.json")


def test_one_commands_events_share_its_change_id_and_another_commands_differ(
    tmp_path: Path,
) -> None:
    service = files_service(tmp_path)
    first = service.command(via="cli").record(
        [*Counter(value=1).collect_events(), *Counter(value=2).collect_events()]
    )
    [second] = service.command(via="cli").record(Counter(value=3).collect_events())
    changes = [lineage_of(tmp_path, r.event_id)["change"] for r in first]
    assert changes[0] == changes[1]
    assert lineage_of(tmp_path, second.event_id)["change"] != changes[0]


def test_lineage_time_is_utc_from_the_clock(tmp_path: Path) -> None:
    sydney = datetime(2026, 10, 12, 13, 4, 5, 678000, tzinfo=timezone(timedelta(hours=10)))
    service = files_service(tmp_path, clock=lambda: sydney)
    [recorded] = service.command(via="cli").record(Counter(value=1).collect_events())
    assert lineage_of(tmp_path, recorded.event_id)["at"] == "2026-10-12T03:04:05.678Z"


def test_a_theatre_without_version_control_records_no_branch_and_no_head(
    tmp_path: Path,
) -> None:
    [recorded] = files_service(tmp_path).command(via="cli").record(Counter().collect_events())
    vcs = lineage_of(tmp_path, recorded.event_id)["vcs"]
    assert vcs == {"adapter": "files"}


def test_recording_events_without_version_control_starts_no_process(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*args: object, **kwargs: object) -> typing.NoReturn:
        raise AssertionError(f"a process was started: {args}")

    service = files_service(tmp_path)
    # Every process troupe starts, asyncio's included, is a subprocess.Popen.
    monkeypatch.setattr(subprocess, "Popen", refuse)
    recorded = [
        service.command(via="cli").record(Counter(value=value).collect_events())[0]
        for value in range(20)
    ]
    for one in recorded:
        assert lineage_of(tmp_path, one.event_id)["vcs"] == {"adapter": "files"}


def test_with_no_identity_a_command_fails_before_anything_is_written(tmp_path: Path) -> None:
    def no_login() -> str:
        raise OSError("no login")

    vcs = files_service(tmp_path).vcs
    service = EventStore(
        tmp_path,
        vcs=vcs,
        recorder=files_service(tmp_path).recorder,
        env={},
        identity_sources=[
            ("env", EnvSource()),
            ("vcs", VcsSource()),
            ("os-login", OsLoginSource(lookup=no_login)),
        ],
    )
    with pytest.raises(TroupeError) as caught:
        service.command(via="cli")
    assert caught.value.code == "identity.unresolved"
    assert snapshot(tmp_path) == {}


def test_two_commands_changing_the_same_state_conflict_on_the_second(tmp_path: Path) -> None:
    service = files_service(tmp_path)
    counter = Counter(value=1)
    service.command(via="cli").record(counter.collect_events())
    first, second = service.load(counter.id), service.load(counter.id)
    assert isinstance(first, Counter)
    assert isinstance(second, Counter)
    first.set(2)
    second.set(3)
    service.command(via="cli").record(first.collect_events())
    with pytest.raises(TroupeError) as caught:
        service.command(via="cli").record(second.collect_events())
    assert caught.value.code == "events.version-conflict"


def test_an_agent_troupe_assigns_is_recorded_as_the_actor(tmp_path: Path) -> None:
    agent = Identity(kind="agent", id="tester", source="troupe")
    [recorded] = (
        files_service(tmp_path)
        .command(via="runner", actor=agent)
        .record(Counter().collect_events())
    )
    actor = lineage_of(tmp_path, recorded.event_id)["actor"]
    assert actor == {"kind": "agent", "id": "tester", "source": "troupe"}


# Abandoned edits (#1, 2026-10-12): recorded as a change and a change back; nothing classified.


def test_an_edit_and_its_revert_both_stay_recorded(tmp_path: Path) -> None:
    service = files_service(tmp_path)
    counter = Counter(value=3)
    service.command(via="cli").record(counter.collect_events())
    for value in (5, 3):
        loaded = service.load(counter.id)
        assert isinstance(loaded, Counter)
        loaded.set(value)
        service.command(via="file", actor=Unknown()).record(loaded.collect_events())
    values = [strict_json.loads(r.state)["value"] for r in service.history(counter.id)]  # type: ignore[index]
    assert values == [3, 5, 3]


# Correlation and cause (design D8).


def test_a_commands_own_events_name_the_command_as_their_cause(tmp_path: Path) -> None:
    service = files_service(tmp_path)
    [recorded] = service.command(via="cli").record(Counter().collect_events())
    lineage = lineage_of(tmp_path, recorded.event_id)
    assert lineage["cause"] == {"kind": "command", "id": lineage["change"]}


def test_reactions_to_an_event_carry_its_change_and_name_it_as_their_cause(
    tmp_path: Path,
) -> None:
    service = files_service(tmp_path)
    [e1] = service.command(via="cli").record(Counter(value=1).collect_events())
    reactions = [
        service.record_reaction(e1.event_id, Counter(value=n).collect_events(), via="cli")[0]
        for n in (2, 3, 4)
    ]
    change = lineage_of(tmp_path, e1.event_id)["change"]
    for reaction in reactions:
        lineage = lineage_of(tmp_path, reaction.event_id)
        assert lineage["change"] == change
        assert lineage["cause"] == {"kind": "event", "id": e1.event_id}


def test_a_reaction_to_a_reaction_keeps_the_original_change(tmp_path: Path) -> None:
    service = files_service(tmp_path)
    [e1] = service.command(via="cli").record(Counter(value=1).collect_events())
    [e2] = service.record_reaction(e1.event_id, Counter(value=2).collect_events(), via="cli")
    [e5] = service.record_reaction(e2.event_id, Counter(value=5).collect_events(), via="cli")
    lineage = lineage_of(tmp_path, e5.event_id)
    assert lineage["change"] == lineage_of(tmp_path, e1.event_id)["change"]
    assert lineage["cause"] == {"kind": "event", "id": e2.event_id}


def test_a_cause_that_names_no_event_is_refused_and_nothing_is_written(tmp_path: Path) -> None:
    service = files_service(tmp_path)
    missing = "sha256:" + "00" * 32
    with pytest.raises(TroupeError) as caught:
        service.record_reaction(missing, Counter().collect_events(), via="cli")
    assert caught.value.code == "events.cause-unknown"
    assert missing in caught.value.problem
    assert snapshot(tmp_path) == {}


def test_a_command_cause_that_disagrees_with_the_change_id_is_refused(tmp_path: Path) -> None:
    service = files_service(tmp_path)
    command = service.command(via="cli")
    other = service.command(via="cli")
    mismatched = Lineage(
        actor=command.actor,
        via="cli",
        at=timestamp(datetime.now(tz=UTC)),
        reason=None,
        change=command.change,
        cause=CommandCause(other.change),
        vcs=VcsState(adapter="files", branch=None, head=None),
    )
    with pytest.raises(TroupeError) as caught:
        service.record_with_lineage(Counter().collect_events(), mismatched)
    assert caught.value.code == "events.lineage-invalid"
    assert snapshot(tmp_path) == {}


def test_the_default_actor_comes_from_the_identity_chain(tmp_path: Path) -> None:
    service = files_service(tmp_path, env=ADA)
    assert service.command(via="cli").actor == Identity(
        kind="human", id="ada@example.com", source="env"
    )


# The stage a run ran on, and one command recording as several actors (perform-status-logs D7, D8).

LOCAL = StageLineage(
    name="local",
    effects="unenforced",
    allowed_by=Allowance(setting="allow_unenforced_local_stage", source="env"),
)
TESTER = Identity(kind="agent", id="tester", source="troupe")


def test_an_event_recorded_outside_a_stage_has_no_stage_and_no_reason(tmp_path: Path) -> None:
    service = files_service(tmp_path)
    [recorded] = service.command(via="cli").record(Counter(value=1).collect_events())
    recorded_lineage = lineage_of(tmp_path, recorded.event_id)
    assert "stage" not in recorded_lineage
    assert "reason" not in recorded_lineage


class _LineageWithANull(Lineage):
    """Lineage whose data holds a null at ``path``, as a buggy builder might write it."""

    path: tuple[str, ...] = ()

    def to_data(self) -> dict[str, Any]:
        data = super().to_data()
        node = data
        for key in self.path[:-1]:
            node = node.setdefault(key, {"path": "x.yaml"})
        node[self.path[-1]] = None
        return data


@pytest.mark.parametrize(
    "path",
    [
        ("reason",),
        ("stage",),
        ("vcs", "branch"),
        ("vcs", "head"),
        ("vcs", "source"),
        ("vcs", "source", "before"),
        ("vcs", "source", "after"),
    ],
    ids=".".join,
)
def test_a_null_in_lineage_is_refused_naming_the_field_and_writes_nothing(
    tmp_path: Path, path: tuple[str, ...]
) -> None:
    service = files_service(tmp_path)
    good = service.command(via="cli").lineage()
    bad = _LineageWithANull(
        actor=good.actor,
        via=good.via,
        at=good.at,
        reason=None,
        change=good.change,
        cause=good.cause,
        vcs=good.vcs,
    )
    object.__setattr__(bad, "path", path)
    with pytest.raises(TroupeError) as caught:
        service.record_with_lineage(Counter(value=1).collect_events(), bad)
    assert caught.value.code == "events.lineage-invalid"
    assert path[-1] in caught.value.problem
    assert snapshot(tmp_path) == {}


def test_a_commands_stage_is_recorded_in_the_lineage_of_every_event_it_records(
    tmp_path: Path,
) -> None:
    service = files_service(tmp_path)
    recorded = service.command(via="cli", stage=LOCAL).record(Counter(value=1).collect_events())
    assert recorded
    for each in recorded:
        assert lineage_of(tmp_path, each.event_id)["stage"] == {
            "name": "local",
            "effects": "unenforced",
            "allowedBy": {"setting": "allow_unenforced_local_stage", "source": "env"},
        }


def test_an_unenforced_stage_naming_no_allowance_is_refused_and_writes_nothing(
    tmp_path: Path,
) -> None:
    service = files_service(tmp_path)
    # StageLineage refuses to be built this way, so go around it: the service is the second check.
    unallowed = object.__new__(StageLineage)
    object.__setattr__(unallowed, "name", "local")
    object.__setattr__(unallowed, "effects", "unenforced")
    object.__setattr__(unallowed, "allowed_by", None)
    good = service.command(via="cli").lineage()
    bad = Lineage(
        actor=good.actor,
        via=good.via,
        at=good.at,
        reason=None,
        change=good.change,
        cause=good.cause,
        vcs=good.vcs,
        stage=unallowed,
    )
    with pytest.raises(TroupeError) as caught:
        service.record_with_lineage(Counter(value=1).collect_events(), bad)
    assert caught.value.code == "events.lineage-invalid"
    assert "stage" in caught.value.problem
    assert snapshot(tmp_path) == {}


def test_a_command_acting_as_another_actor_shares_its_change_id_cause_and_stage(
    tmp_path: Path,
) -> None:
    service = files_service(tmp_path)
    person = service.command(via="cli", stage=LOCAL)
    agent = person.acting_as(TESTER, via="runner")
    [first] = person.record(Counter(value=1).collect_events())
    [second] = agent.record(Counter(value=2).collect_events())
    by_person = lineage_of(tmp_path, first.event_id)
    by_agent = lineage_of(tmp_path, second.event_id)
    assert by_person["change"] == by_agent["change"] == person.change
    assert by_person["cause"] == by_agent["cause"] == {"kind": "command", "id": person.change}
    assert by_agent["stage"] == by_person["stage"] == LOCAL.to_data()
    assert by_person["actor"] == {"kind": "human", "id": "ada@example.com", "source": "env"}
    assert by_person["via"] == "cli"
    assert by_agent["actor"] == {"kind": "agent", "id": "tester", "source": "troupe"}
    assert by_agent["via"] == "runner"


def test_each_recorded_event_carries_the_time_its_lineage_records(tmp_path: Path) -> None:
    service = files_service(tmp_path)
    recorded = service.command(via="cli").record(Counter(value=1).collect_events())
    assert recorded
    for each in recorded:
        assert each.at == lineage_of(tmp_path, each.event_id)["at"]


def test_an_event_store_that_is_not_installed_is_refused_naming_the_installed_ones(
    tmp_path: Path,
) -> None:
    with pytest.raises(TroupeError) as caught:
        load_store("nope", tmp_path, load_vcs("files", tmp_path))
    assert caught.value.code == "events.unknown-store"
    assert caught.value.details["store"] == "nope"
    assert "text" in caught.value.details["installed"]


# An event field that is None is left out when stored (spec: protocol; omit-nulls design D4).


class Note(Aggregate):
    """A test aggregate with an optional event field."""

    @event("Written")
    def __init__(self, text: str | None = None) -> None:
        self.text = text


def _troupe_aggregates() -> list[type[Aggregate]]:
    for module in pkgutil.walk_packages(troupe.core.__path__, "troupe.core."):
        importlib.import_module(module.name)
    found: list[type[Aggregate]] = []
    pending = list(Aggregate.__subclasses__())
    while pending:
        cls = pending.pop()
        pending.extend(cls.__subclasses__())
        if cls.__module__.startswith("troupe."):
            found.append(cls)
    return found


def _event_methods(aggregate: type[Aggregate]) -> list[Callable[..., object]]:
    methods: list[Callable[..., object]] = [aggregate.__init__]
    for value in vars(aggregate).values():
        if isinstance(value, type) and value in decorated_funcs:
            methods.append(decorated_funcs[value])
    return methods


def _optional_without_a_default(method: Callable[..., object]) -> list[str]:
    hints = typing.get_type_hints(method)
    return [
        name
        for name, parameter in inspect.signature(method).parameters.items()
        if name in hints
        and type(None) in typing.get_args(hints[name])
        and parameter.default is not None
    ]


def test_every_optional_event_field_defaults_to_none_so_a_record_without_it_reads_back() -> None:
    aggregates = _troupe_aggregates()
    assert aggregates, "found no troupe aggregate to check"
    missing = {
        f"{aggregate.__name__}.{method.__name__}": names
        for aggregate in aggregates
        for method in _event_methods(aggregate)
        if (names := _optional_without_a_default(method))
    }
    assert missing == {}


def test_an_event_field_that_is_none_is_left_out_of_the_stored_state(tmp_path: Path) -> None:
    service = files_service(tmp_path)
    service.command(via="cli").record(Note(text=None).collect_events())
    [line] = recorded_lines(tmp_path)
    assert "text" not in line["state"]
    assert "null" not in json.dumps(line)


def test_an_event_stored_without_its_none_field_reads_back(tmp_path: Path) -> None:
    service = files_service(tmp_path)
    note = Note(text=None)
    service.command(via="cli").record(note.collect_events())
    loaded = service.load(note.id)
    assert isinstance(loaded, Note)
    assert loaded.text is None


PERFORMANCE = "1a2b3c4d-0000-4000-8000-000000000000"


def _run_started() -> list[Any]:
    """A run's start, as a run's stream holds it: its topic is a run's, so it belongs to a
    performance (spec: lineage, "Lineage names an event's performance")."""
    from troupe.core.runs.aggregate import Run

    run = Run(
        run_id="5e6f7a8b-0000-4000-8000-000000000000",
        actor="tester",
        runner_requested="scripted",
        stage=LOCAL.to_data(),
        effect_check={"kind": "none"},
        direction="sha256:" + "ab" * 32,
        config=["sha256:" + "cd" * 32],
        workspace={"kind": "theatre"},
        on_context_full={"value": "fail", "source": "default"},
        limits=DEFAULT_LIMITS,
        step="tester",
        seq=1,
    )
    return list(run.collect_events())


def test_a_run_event_without_a_performance_is_refused_naming_it_and_writes_nothing(
    tmp_path: Path,
) -> None:
    service = files_service(tmp_path)
    with pytest.raises(TroupeError) as caught:
        service.command(via="cli", stage=LOCAL).record(_run_started())
    assert caught.value.code == "events.lineage-invalid"
    assert "performance" in caught.value.problem
    assert snapshot(tmp_path) == {}


def test_an_event_outside_a_performance_that_names_one_is_refused_and_writes_nothing(
    tmp_path: Path,
) -> None:
    service = files_service(tmp_path)
    with pytest.raises(TroupeError) as caught:
        service.command(via="cli", performance=PERFORMANCE).record(
            Counter(value=1).collect_events()
        )
    assert caught.value.code == "events.lineage-invalid"
    assert "performance" in caught.value.problem
    assert snapshot(tmp_path) == {}


def test_an_event_outside_a_performance_records_no_performance(tmp_path: Path) -> None:
    service = files_service(tmp_path)
    [recorded] = service.command(via="cli").record(Counter(value=1).collect_events())
    assert "performance" not in lineage_of(tmp_path, recorded.event_id)


def test_a_commands_performance_is_in_what_it_records_and_carried_by_its_agent(
    tmp_path: Path,
) -> None:
    service = performance_store(tmp_path, PERFORMANCE)
    person = service.command(via="cli", stage=LOCAL, performance=PERFORMANCE)
    agent = person.acting_as(TESTER, via="runner")
    [started] = person.record(_run_started())
    assert lineage_of(tmp_path, started.event_id)["performance"] == PERFORMANCE
    assert agent.performance == PERFORMANCE
    assert agent.lineage().performance == PERFORMANCE
