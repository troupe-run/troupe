"""Table tests on the config decider alone (spec: commands, "Config's changes are decided over the
config stream"; config-decider design D1, D2, D4, D5, D6): states built from recorded fields and
sweeps given as data, with no theatre, no files and no git."""

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import pytest

from troupe.core.config import aggregate, deciding
from troupe.core.config.changes import UNSET, Rename, change
from troupe.core.config.deciding import ConfigState, Outcome
from troupe.core.config.sweep import Edit, Swept
from troupe.core.events.decider import Allowed, Refusal

TESTER: dict[str, Any] = {
    "runner": "scripted",
    "options": {"script": {"steps": [{"exit": 0}]}},
    "expect": [],
}
INSTALLED = frozenset({"scripted"})


@dataclass(frozen=True)
class Record:
    """A recorded event, as the store returns it."""

    id: str
    parents: tuple[str, ...]
    topic: str
    state: bytes
    version: int
    stream: str = str(aggregate.STREAM)
    path: Path = Path("segment.jsonl")
    line: int = 1
    lineage: dict[str, Any] | None = field(default=None)


def _id(seed: object) -> str:
    return "sha256:" + hashlib.sha256(repr(seed).encode()).hexdigest()


def _changed(
    n: int, parents: Sequence[str], entries: list[dict[str, Any]], version: int | None = None
) -> Record:
    """A recorded change seeded by ``n``, at ``version`` (``n`` when it's None)."""
    state = json.dumps({"changes": entries, "files": []}).encode()
    lineage = {"change": f"{n:026d}", "actor": {"kind": "unknown"}, "at": f"t{n}"}
    at = n if version is None else version
    return Record(_id(("change", n)), tuple(parents), aggregate.CHANGED, state, at, lineage=lineage)


def _base() -> list[Record]:
    return [_changed(1, [], change({}, [(("actors", "tester"), dict(TESTER))]))]


def clean() -> ConfigState:
    return deciding.fold(_base(), INSTALLED)


def forked() -> ConfigState:
    """Two branches each changed a different value: two heads at version 2, no conflict."""
    base = _base()
    config = deciding.fold(base, INSTALLED).merged.config
    left = _changed(2, [base[0].id], change(config, [(("actors", "tester", "character"), "A")]))
    right = _changed(
        3, [base[0].id], change(config, [(("actors", "tester", "workspace"), "theatre")]), 2
    )
    return deciding.fold([*base, left, right], INSTALLED)


def conflicting() -> ConfigState:
    """Two branches set the tester's character differently."""
    base = _base()
    config = deciding.fold(base, INSTALLED).merged.config
    left = _changed(2, [base[0].id], change(config, [(("actors", "tester", "character"), "A")]))
    right = _changed(3, [base[0].id], change(config, [(("actors", "tester", "character"), "B")]), 2)
    return deciding.fold([*base, left, right], INSTALLED)


CHARACTER = ("actors", "tester", "character")


def edit_of(state: ConfigState, path: Sequence[str], value: object, file: str) -> Edit:
    """A hand edit to ``file`` setting ``path`` to ``value``, as the sweep gives it."""
    entries = change(state.merged.config, [(tuple(path), value)])
    return Edit(
        path=file,
        entries=tuple(entries),
        before="sha256:before",
        after="sha256:after",
        files=({"path": file, "hash": "sha256:after"},),
    )


def allowed(decision: Allowed | Refusal) -> Allowed:
    assert isinstance(decision, Allowed), decision
    return decision


def refused(decision: Allowed | Refusal) -> Refusal:
    assert isinstance(decision, Refusal), decision
    return decision


def outcome(decision: Allowed) -> Outcome:
    assert isinstance(decision.result, Outcome)
    return decision.result


def test_a_change_on_a_clean_stream_records_one_change_by_the_command() -> None:
    decided = allowed(deciding.decide(clean(), deciding.Change(((CHARACTER, "Hi."),))))
    (emit,) = decided.emits
    assert (emit.method, emit.lineage, emit.stream) == ("change", "command", aggregate.STREAM)
    assert emit.arguments["entries"] == [{"path": list(CHARACTER), "after": "Hi."}]
    assert [f["path"] for f in emit.arguments["files"]] == ["actors/tester.md"]
    assert outcome(decided).recorded
    assert outcome(decided).config["actors"]["tester"]["character"] == "Hi."


def test_a_change_stages_its_files_before_checks_them_at_record_and_writes_after() -> None:
    decided = allowed(deciding.decide(clean(), deciding.Change(((CHARACTER, "Hi."),))))
    phases = [(effect.kind, effect.phase, effect.name) for effect in decided.effects]
    # The handler reads the write's and the mark's results by these names.
    assert phases == [
        ("stage", "before", None),
        ("still", "at-record", None),
        ("write", "after", "write"),
        ("mark", "after", "mark"),
    ]
    stage = decided.effects[0]
    assert stage.arguments["path"] == "actors/tester.md"
    assert stage.arguments["data"] == outcome(decided).files["actors/tester.md"]


def test_a_change_on_a_forked_stream_settles_it_first_with_the_commands_lineage() -> None:
    state = forked()
    decided = allowed(deciding.decide(state, deciding.Change(((CHARACTER, "Hi."),))))
    settle, own = decided.emits
    assert (settle.method, settle.lineage, settle.stream) == ("settle", "command", aggregate.STREAM)
    assert settle.arguments["config"] == state.merged.config
    assert (own.method, own.lineage) == ("change", "command")


def test_a_sync_of_hand_edits_on_a_forked_stream_settles_with_the_files_lineage() -> None:
    state = forked()
    edit = edit_of(state, CHARACTER, "Hand.", "actors/tester.md")
    decided = allowed(deciding.decide(state, deciding.Sync(Swept(edits=(edit,)))))
    settle, recorded = decided.emits
    assert (settle.method, settle.lineage) == ("settle", "file")
    assert (recorded.method, recorded.lineage) == ("change", "file")


def test_hand_edits_go_before_the_commands_change_each_with_its_file_as_source() -> None:
    state = clean()
    edit = edit_of(state, CHARACTER, "Hand.", "actors/tester.md")
    workspace = ("actors", "tester", "workspace")
    decided = allowed(
        deciding.decide(state, deciding.Change(((workspace, "theatre"),), Swept(edits=(edit,))))
    )
    hand, own = decided.emits
    assert (hand.lineage, hand.stream) == ("file", aggregate.STREAM)
    assert hand.source is not None
    assert (hand.source.path, hand.source.before, hand.source.after) == (
        ".troupe/actors/tester.md",
        "sha256:before",
        "sha256:after",
    )
    assert hand.arguments["entries"] == list(edit.entries)
    assert own.lineage == "command"
    assert own.source is None


def test_own_first_puts_the_commands_rename_before_the_hand_edits_and_settles_with_it() -> None:
    # Files already moved by hand: the rename first, the sweep worked out on the config it leaves
    # (design D4; config-mv design D5).
    state = forked()
    entries, after = deciding.own_change(state, [(("actors", "qa"), Rename(("actors", "tester")))])
    assert "qa" in after["actors"]
    edit = Edit(
        path="actors/qa.md",
        entries=tuple(change(after, [(("actors", "qa", "character"), "Hand.")])),
        before=None,
        after="sha256:after",
        files=({"path": "actors/qa.md", "hash": "sha256:after"},),
    )
    sweep = Swept(edits=(edit,), own_first=True)
    command = deciding.Change(((("actors", "qa"), Rename(("actors", "tester"))),), sweep)
    settle, own, hand = allowed(deciding.decide(state, command)).emits
    assert (settle.lineage, own.lineage, hand.lineage) == ("command", "command", "file")
    assert own.arguments["entries"] == entries


def test_a_change_that_resolves_every_conflict_is_allowed() -> None:
    decided = allowed(deciding.decide(conflicting(), deciding.Change(((CHARACTER, "Both."),))))
    assert [emit.method for emit in decided.emits] == ["settle", "change"]
    assert outcome(decided).resolve_merged


def test_a_change_that_leaves_a_conflict_is_refused_naming_it() -> None:
    workspace = ("actors", "tester", "workspace")
    decision = refused(deciding.decide(conflicting(), deciding.Change(((workspace, "theatre"),))))
    assert decision.code == "config.conflict"
    assert decision.details["conflicts"][0]["paths"] == [list(CHARACTER)]


def test_a_sync_with_nothing_to_record_records_nothing_and_still_writes_the_files() -> None:
    decided = allowed(deciding.decide(clean(), deciding.Sync()))
    assert decided.emits == ()
    assert [effect.kind for effect in decided.effects] == ["still", "write", "mark"]
    assert not outcome(decided).recorded


def test_a_sync_with_nothing_to_record_while_config_conflicts_is_refused() -> None:
    assert refused(deciding.decide(conflicting(), deciding.Sync())).code == "config.conflict"


def test_a_resolve_all_sync_may_rewrite_every_merged_file() -> None:
    decided = allowed(deciding.decide(clean(), deciding.Sync(resolve_all=True)))
    assert outcome(decided).resolve_merged
    assert not outcome(allowed(deciding.decide(clean(), deciding.Sync()))).resolve_merged


def test_config_get_records_nothing_without_hand_edits() -> None:
    state = conflicting()
    decided = allowed(deciding.decide(state, deciding.Get()))
    assert outcome(decided).config == state.merged.config
    assert decided.emits == ()
    assert decided.effects == ()
    assert not outcome(decided).unrecorded


def test_config_get_records_no_hand_edit_that_leaves_a_conflict_and_says_so() -> None:
    state = conflicting()
    edit = edit_of(state, ("actors", "tester", "workspace"), "theatre", "actors/tester.yaml")
    decided = allowed(deciding.decide(state, deciding.Get(Swept(edits=(edit,)))))
    assert decided.emits == ()
    assert outcome(decided).unrecorded
    assert outcome(decided).config == state.merged.config


def test_config_get_records_hand_edits_that_resolve_every_conflict_and_writes_nothing() -> None:
    state = conflicting()
    edit = edit_of(state, CHARACTER, "Hand.", "actors/tester.md")
    decided = allowed(deciding.decide(state, deciding.Get(Swept(edits=(edit,)))))
    assert [(e.method, e.lineage) for e in decided.emits] == [
        ("settle", "file"),
        ("change", "file"),
    ]
    assert decided.effects == ()
    assert not outcome(decided).writes


def test_a_change_that_breaks_a_rule_is_refused_config_invalid() -> None:
    runner = ("actors", "tester", "runner")
    decision = refused(deciding.decide(clean(), deciding.Change(((runner, "no such runner"),))))
    assert decision.code == "config.invalid"


def test_a_hand_edit_and_a_change_that_break_a_rule_together_are_refused_as_a_whole() -> None:
    state = clean()
    edit = edit_of(state, ("actors", "tester", "expect"), UNSET, "actors/tester.yaml")
    decision = deciding.decide(state, deciding.Change(((CHARACTER, "Hi."),), Swept(edits=(edit,))))
    assert refused(decision).code == "config.invalid"


def test_whether_a_runner_is_installed_comes_from_the_state() -> None:
    runner = ("actors", "tester", "runner")
    state = deciding.fold(_base(), frozenset())
    decision = refused(deciding.decide(state, deciding.Change(((runner, "claude-code"),))))
    assert decision.code == "runner.not-installed"
    assert decision.details["path"] == list(runner)


def test_a_rename_that_isnt_a_whole_entity_is_refused_as_refuse_move_does() -> None:
    rename = ((("actors", "tester", "character"), Rename(("actors", "tester", "expect"))),)
    assert refused(deciding.decide(clean(), deciding.Change(rename))).code == (
        "config.move-not-entity"
    )
    with pytest.raises(Exception, match="renames a whole actor"):
        deciding.own_change(clean(), rename)


def test_the_batch_plan_is_the_streams_next_version_on_no_chain() -> None:
    state = forked()
    # Both heads are at version 2, so the batch starts at 3.
    assert deciding.plan_for(state).entries == ((aggregate.STREAM, 3, None),)


def test_decisions_are_the_same_for_the_same_events() -> None:
    command = deciding.Change(((CHARACTER, "Hi."),))
    assert deciding.decide(forked(), command) == deciding.decide(forked(), command)


RUNNER = ("actors", "tester", "runner")


def test_hand_edits_are_checked_before_the_commands_change_in_the_order_theyre_recorded() -> None:
    # The hand edit names a runner that isn't installed; the command's change, after it, puts
    # scripted back. Checked in another order, the batch would leave claude-code.
    state = clean()
    edit = edit_of(state, RUNNER, "claude-code", "actors/tester.yaml")
    command = deciding.Change(((RUNNER, "scripted"),), Swept(edits=(edit,)))
    assert [emit.lineage for emit in allowed(deciding.decide(state, command)).emits] == [
        "file",
        "command",
    ]


def test_own_first_checks_the_commands_change_before_the_hand_edits() -> None:
    state = clean()
    _, after = deciding.own_change(state, [(RUNNER, "claude-code")])
    edit = Edit(
        path="actors/tester.yaml",
        entries=tuple(change(after, [(RUNNER, "scripted")])),
        before="sha256:before",
        after="sha256:after",
        files=({"path": "actors/tester.yaml", "hash": "sha256:after"},),
    )
    command = deciding.Change(((RUNNER, "claude-code"),), Swept(edits=(edit,), own_first=True))
    assert [emit.lineage for emit in allowed(deciding.decide(state, command)).emits] == [
        "command",
        "file",
    ]


def test_a_name_from_inside_a_value_the_person_typed_isnt_repeated() -> None:
    command = deciding.Change(((("actors",), {"tester": TESTER, "Bad": TESTER}),))
    decision = refused(deciding.decide(clean(), command))
    assert decision.code == "config.invalid"
    assert "whose name isn't one" in decision.problem
    assert "Bad" not in decision.problem


def test_an_actor_the_change_leaves_alone_isnt_refused_for_its_runner() -> None:
    other = {"runner": "claude-code", "expect": []}
    entries = change({}, [(("actors", "tester"), dict(TESTER)), (("actors", "other"), other)])
    state = deciding.fold([_changed(1, [], entries)], INSTALLED)
    allowed(deciding.decide(state, deciding.Change(((CHARACTER, "Hi."),))))
    touched = refused(
        deciding.decide(state, deciding.Change(((("actors", "other", "character"), "Hi."),)))
    )
    assert touched.code == "runner.not-installed"


def test_unsetting_every_actor_touches_none() -> None:
    allowed(deciding.decide(clean(), deciding.Change(((("actors",), UNSET),))))


def test_no_entries_resolve_a_conflict() -> None:
    assert not deciding.resolves(conflicting(), [])
    assert deciding.resolves(conflicting(), change(conflicting().merged.config, [(CHARACTER, "B")]))


YAML = "actors/tester.yaml"


def _rendered(state: ConfigState, path: str) -> bytes:
    from troupe.core.config.projection import render

    return render(state.merged.config)[path]


def test_a_file_the_sweep_read_may_hold_what_config_recorded_or_what_was_read() -> None:
    from troupe.core.config.projection import file_hash

    entries = change({}, [(("actors", "tester"), dict(TESTER))])
    recorded = _changed(1, [], entries)
    state_bytes = json.dumps({"changes": entries, "files": [{"path": YAML, "hash": "sha256:old"}]})
    state = deciding.fold([replace(recorded, state=state_bytes.encode())], INSTALLED)
    read = b"# read\n" + _rendered(state, YAML)
    sweep = Swept(seen={YAML: read}, read=frozenset({YAML}))
    decided = allowed(deciding.decide(state, deciding.Sync(sweep)))
    assert outcome(decided).vouched[YAML] == {"sha256:old", file_hash(read)}


def test_a_persons_file_is_written_back_from_what_was_read_and_only_changed_files_are_own() -> None:
    state = clean()
    mine = b"# mine\n" + _rendered(state, YAML)
    sweep = Swept(seen={YAML: mine}, read=frozenset({YAML}))
    decided = allowed(deciding.decide(state, deciding.Change(((CHARACTER, "Hi."),), sweep)))
    assert outcome(decided).files[YAML] == mine
    assert outcome(decided).own == {"actors/tester.md"}


def test_a_renamed_file_is_written_back_from_the_old_files_bytes() -> None:
    state = clean()
    mine = b"# mine\n" + _rendered(state, YAML)
    sweep = Swept(seen={YAML: mine, "actors/qa.yaml": None}, read=frozenset({YAML}))
    rename = ((("actors", "qa"), Rename(("actors", "tester"))),)
    decided = allowed(deciding.decide(state, deciding.Change(rename, sweep)))
    assert outcome(decided).files["actors/qa.yaml"].startswith(b"# mine\n")
    assert YAML not in outcome(decided).files


@dataclass
class FakeStore:
    """Takes what ``record`` hands the store."""

    calls: list[dict[str, Any]] = field(default_factory=list)

    def record_with_lineages(
        self,
        events: list[Any],
        lineages: list[Any],
        **kwargs: Any,  # noqa: ANN401
    ) -> list[Any]:
        self.calls.append({"events": events, "lineages": lineages, **kwargs})
        return events


class FakeCommand:
    def lineage(self, source: object = None) -> dict[str, Any]:
        return {"source": source}


def _record(state: ConfigState, decided: Allowed, checked: Any = None) -> dict[str, Any]:  # noqa: ANN401
    store = FakeStore()
    commands: dict[Any, Any] = {"command": FakeCommand(), "file": FakeCommand()}
    deciding.record(store, state, decided.emits, commands, checked=checked)  # type: ignore[arg-type]
    (call,) = store.calls
    return call


def test_a_batch_is_recorded_with_the_plan_checked_and_settles_with_every_head() -> None:
    state = forked()
    decided = allowed(deciding.decide(state, deciding.Change(((CHARACTER, "Hi."),))))
    plan = deciding.plan_for(state)
    call = _record(state, decided, plan)
    assert call["checked"] is plan
    assert call["settling_parents"] == list(state.merged.heads)
    assert [event.originator_version for event in call["events"]] == [3, 4]


def test_a_batch_with_no_settle_names_no_parents() -> None:
    decided = allowed(deciding.decide(clean(), deciding.Change(((CHARACTER, "Hi."),))))
    assert _record(clean(), decided)["settling_parents"] is None


def test_config_records_no_other_method() -> None:
    from troupe.core.events.decider import Emit

    bogus = Emit(aggregate.STREAM, "bogus", {})
    with pytest.raises(TypeError, match="config records no 'bogus'"):
        deciding.record(FakeStore(), clean(), [bogus], {})  # type: ignore[arg-type]
