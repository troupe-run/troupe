"""The config handler, ``syncing._Run``, method by method: what each passes on to the sweep, the
files plan, the write and the marking, and what each does with no files plan (config-handler-tests
design D1).

Each test sets the run's inputs on a ``_Run`` over a theatre with no version control, and replaces
the files functions in ``syncing``'s namespace with ones that record their calls. The handler's
results through ``sync_config`` are in test_config_syncing_unit.py."""

from pathlib import Path
from typing import Any

import pytest

from storetesting import files_service
from troupe.core.config import aggregate, deciding, syncing
from troupe.core.config.deciding import ConfigState, Outcome
from troupe.core.config.projection import Action, Plan, Resolved, file_hash
from troupe.core.config.sweep import Swept
from troupe.core.config.syncing import Request, _outcome, _Run
from troupe.core.errors import TroupeError
from troupe.core.events.decider import Allowed, Effect, Emit
from troupe.core.settings import OFF, Marking
from troupe.core.vcs import MergeSides

YAML = "actors/tester.yaml"
MD = "actors/tester.md"
MERGE = MergeSides("conflicted", (b"ours", b"theirs"))
PLANNED = Plan((Action(YAML, "write", "new", b"runner: scripted\n"),))
ON = Marking(True)


def _run(tmp_path: Path, **request: Any) -> _Run:  # noqa: ANN401
    theatre = tmp_path / "theatre"
    (theatre / ".troupe").mkdir(parents=True)
    return _Run(theatre / ".troupe", files_service(theatre), Request(**request))


def _state() -> ConfigState:
    return deciding.fold((), ())


class _Calls:
    """Stands in for one function, recording each call's arguments and answering ``answer``."""

    def __init__(self, answer: object = None) -> None:
        self.answer = answer
        self.calls: list[tuple[tuple[Any, ...], dict[str, Any]]] = []

    def __call__(self, *args: Any, **kwargs: Any) -> Any:  # noqa: ANN401
        self.calls.append((args, kwargs))
        if isinstance(self.answer, BaseException):
            raise self.answer
        return self.answer

    @property
    def only(self) -> tuple[tuple[Any, ...], dict[str, Any]]:
        (call,) = self.calls
        return call


def _replace(monkeypatch: pytest.MonkeyPatch, name: str, answer: object = None) -> _Calls:
    calls = _Calls(answer)
    monkeypatch.setattr(syncing, name, calls)
    return calls


# What a run starts with


def test_a_decision_that_answers_no_outcome_is_a_type_error_naming_what_it_answered() -> None:
    with pytest.raises(TypeError) as caught:
        _outcome(Allowed(result="not one"))
    assert str(caught.value) == "a config decision answers an Outcome, not 'not one'"


def test_a_new_run_has_found_planned_staged_and_recorded_nothing(tmp_path: Path) -> None:
    run = _run(tmp_path)
    assert run.found == {}
    assert run.swept == Swept()
    assert run.first is None
    assert run.resolve == frozenset()
    assert run.done is None
    assert run.outcome is None
    assert run.staged == []
    assert run.after == []
    assert run.change is None
    assert run.recorded == 0


# The sweep, and the command it decides


def test_a_rename_already_moved_by_hand_sweeps_the_renamed_config_given_the_old_one_and_force(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = _run(tmp_path, force=True)
    run.found = {YAML: MERGE}
    moves = [(("actors", "qa"), ("actors", "tester"))]
    monkeypatch.setattr(syncing, "renames", lambda operations: moves)
    monkeypatch.setattr(syncing, "already_moved", lambda troupe_dir, path, source: True)
    after_own: dict[str, Any] = {"actors": {"qa": {}}}
    monkeypatch.setattr(deciding, "own_change", lambda state, operations: ([], after_own))
    swept = _replace(monkeypatch, "sweep", Swept(read=frozenset({YAML})))
    state = _state()
    found = run._sweep(state)
    args, kwargs = swept.only
    assert args == (run.troupe_dir, after_own, state.merged.files, {YAML: MERGE})
    assert kwargs == {"force": True, "config_before": state.merged.config}
    assert found == Swept(read=frozenset({YAML}), own_first=True)


def test_a_sync_decides_troupe_sync_with_its_resolve_all_and_force(tmp_path: Path) -> None:
    run = _run(tmp_path, resolve_all=True, force=True)
    run.swept = Swept(read=frozenset({YAML}))
    assert run.command() == deciding.Sync(run.swept, resolve_all=True, force=True)


# The files plan check


def _checked(run: _Run, monkeypatch: pytest.MonkeyPatch, outcome: Outcome) -> _Calls:
    planned = _replace(monkeypatch, "plan", PLANNED)
    refused = _replace(monkeypatch, "refuse")
    run.check_files(_state(), Allowed(result=outcome))
    assert refused.only == ((PLANNED,), {})
    assert run.first is PLANNED
    return planned


def test_a_change_may_rewrite_only_the_merged_files_its_own_change_writes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = _run(tmp_path, force=True)
    run.found = {YAML: MERGE, "runtimes/r.yaml": MERGE}
    files = {YAML: b"a", MD: b"b"}
    vouched = {YAML: frozenset({"h"})}
    outcome = Outcome({}, files=files, vouched=vouched, own=frozenset({YAML, MD}), writes=True)
    planned = _checked(run, monkeypatch, outcome)
    assert run.resolve == frozenset({YAML})
    args, kwargs = planned.only
    assert args == (run.troupe_dir, files, vouched)
    assert kwargs == {"force": True, "merged": run.found, "resolve": frozenset({YAML})}


def test_a_change_that_resolves_merges_may_rewrite_every_merged_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = _run(tmp_path)
    run.found = {YAML: MERGE, "runtimes/r.yaml": MERGE}
    outcome = Outcome({}, own=frozenset({MD}), resolve_merged=True, writes=True)
    planned = _checked(run, monkeypatch, outcome)
    assert run.resolve == frozenset({YAML, "runtimes/r.yaml"})
    assert planned.only[1]["resolve"] == run.resolve


# The store's check of the batch


def test_a_batch_with_nothing_to_record_asks_the_store_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = _run(tmp_path)
    checked = _Calls()
    monkeypatch.setattr(run.store, "check_record", checked)
    assert run.ready(_state(), Allowed(), {}) is None
    assert checked.calls == []


def test_a_batch_to_record_is_checked_by_the_store_with_each_commands_lineage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = _run(tmp_path)
    checked = _Calls()
    monkeypatch.setattr(run.store, "check_record", checked)
    state = _state()
    command = run.store.command(via="cli", reason=None)
    emit = Emit(aggregate.STREAM, "change", {"entries": [], "files": []})
    found = run.ready(state, Allowed(emits=(emit,)), {"command": command})
    assert found == deciding.plan_for(state)
    (plan, (lineage,)), kwargs = checked.only
    assert (plan, kwargs) == (found, {})
    assert (lineage.change, lineage.via) == (command.change, "cli")


# What a write checks the files still hold


@pytest.mark.parametrize(
    ("force", "expected"),
    [(False, {YAML: b"a", MD: b"b"}), (True, {YAML: b"a"})],
)
def test_a_write_expects_what_the_sweep_read_except_files_forced_past(
    tmp_path: Path, force: bool, expected: dict[str, bytes]
) -> None:
    run = _run(tmp_path, force=force)
    run.swept = Swept(seen={YAML: b"a", MD: b"b"}, refused=frozenset({MD}))
    assert run._expect() == expected


# The effects


def test_a_still_effect_with_no_files_plan_checks_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = _run(tmp_path)
    still = _replace(monkeypatch, "still")
    assert run._do(Effect("still", phase="at-record")) is None
    assert still.calls == []


def test_a_still_effect_checks_the_files_plan_against_what_the_sweep_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = _run(tmp_path)
    run.first = PLANNED
    run.swept = Swept(seen={YAML: b"a"})
    still = _replace(monkeypatch, "still")
    assert run._do(Effect("still", phase="at-record")) is None
    assert still.only == ((run.troupe_dir, PLANNED, {YAML: b"a"}), {})


def test_a_mark_effect_before_any_write_marks_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = _run(tmp_path)
    marked = _replace(monkeypatch, "mark_resolved")
    assert run._do(Effect("mark", phase="after", name="mark")) == Resolved({})
    assert marked.calls == []


@pytest.mark.parametrize(("marking", "passed"), [(None, OFF), (ON, ON)])
def test_a_mark_effect_marks_the_written_plans_merged_files_as_the_marking_says(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, marking: Marking | None, passed: Marking
) -> None:
    run = _run(tmp_path, marking=marking)
    run.done = PLANNED
    run.found = {YAML: MERGE}
    answer = Resolved({YAML: None})
    marked = _replace(monkeypatch, "mark_resolved", answer)
    assert run._do(Effect("mark", phase="after", name="mark")) is answer
    assert marked.only == ((run.store.vcs, PLANNED, {YAML: MERGE}, passed), {})


def test_an_effect_config_has_no_handler_for_is_a_type_error_naming_it(tmp_path: Path) -> None:
    with pytest.raises(TypeError) as caught:
        _run(tmp_path)._do(Effect("launch"))
    assert str(caught.value) == "config has no effect 'launch'"


# The write


def test_a_write_with_no_files_plan_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = _run(tmp_path)
    run.outcome = Outcome({}, writes=True)
    planned = _replace(monkeypatch, "plan", PLANNED)
    assert run._write() == {}
    assert planned.calls == []
    assert run.done is None


def test_a_write_plans_again_vouching_for_its_own_files_and_moves_them_checking_each(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = _run(tmp_path, force=True)
    run.first = PLANNED
    run.found = {YAML: MERGE}
    run.resolve = frozenset({YAML})
    run.swept = Swept(seen={YAML: b"before"})
    run.outcome = Outcome(
        {},
        files={YAML: b"after", MD: b"md"},
        vouched={YAML: frozenset({"earlier"})},
        own=frozenset({YAML, "actors/gone.yaml"}),
        writes=True,
    )
    again = Plan((Action(YAML, "write", "an older version troupe wrote", b"after"),))
    planned = _replace(monkeypatch, "plan", again)
    refused = _replace(monkeypatch, "refuse")
    executed = _replace(monkeypatch, "execute", {YAML: "kept"})
    remembered = _replace(monkeypatch, "remember_present")
    assert run._write() == {YAML: "kept"}
    args, kwargs = planned.only
    assert args == (
        run.troupe_dir,
        {YAML: b"after", MD: b"md"},
        {YAML: frozenset({"earlier", file_hash(b"after")})},
    )
    assert kwargs == {"force": True, "merged": {YAML: MERGE}, "resolve": frozenset({YAML})}
    assert refused.only == ((again,), {})
    assert executed.only == ((run.troupe_dir, again, {YAML: b"before"}), {})
    assert remembered.only == ((run.troupe_dir,), {})
    assert run.done is again


# A rehearsal


def _rehearsed(run: _Run, monkeypatch: pytest.MonkeyPatch, marks: Resolved) -> tuple[Any, _Calls]:
    marked = _replace(monkeypatch, "mark_resolved", marks)
    monkeypatch.setattr(run.store, "check_record", _Calls())
    outcome = Outcome({"actors": {}}, own=frozenset({YAML}), writes=True)
    return run.rehearse(_state(), Allowed(result=outcome)), marked


@pytest.mark.parametrize(("marking", "passed"), [(None, OFF), (ON, ON)])
def test_a_rehearsal_says_what_marking_the_planned_files_would_do_and_marks_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, marking: Marking | None, passed: Marking
) -> None:
    run = _run(tmp_path, marking=marking)
    run.first = PLANNED
    run.found = {YAML: MERGE}
    marks = Resolved({YAML: None})
    synced, marked = _rehearsed(run, monkeypatch, marks)
    assert marked.only == (
        (run.store.vcs, PLANNED, {YAML: MERGE}, passed),
        {"rehearse": True},
    )
    assert synced.resolved is marks
    assert synced.actions == PLANNED.changes
    assert synced.own == frozenset({YAML})


def test_a_rehearsal_with_no_files_plan_plans_no_action(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = _run(tmp_path)
    synced, marked = _rehearsed(run, monkeypatch, Resolved({}))
    assert marked.only[0][1] == Plan(())
    assert synced.actions == ()


def test_a_rehearsed_config_get_that_records_nothing_names_no_edit_it_would_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from troupe.core.config.sweep import Edit
    from troupe.core.notices import Notice

    run = _run(tmp_path)
    told = Notice("config.present-unreadable", problem="p", fix="f", path="local")
    run.swept = Swept(edits=(Edit(YAML, ({"path": ["actors"]},), None, None, ()),), notices=(told,))
    monkeypatch.setattr(run.store, "check_record", _Calls())
    state = _state()
    synced = run.rehearse(state, Allowed(result=Outcome(state.merged.config)))
    assert synced.merged == state.merged
    assert synced.edits == ()
    assert synced.notices == [told]


# An after effect that fails: a notice, the change standing (config-decider design D5)


def test_a_file_changing_after_the_record_is_a_notice_to_finish_saving_and_sync(
    tmp_path: Path,
) -> None:
    from troupe.core.config.reading import changing

    run = _run(tmp_path)
    run.change, run.recorded = "c1", 2
    error = changing(run.troupe_dir, YAML)
    run._notice(Effect("write", phase="after", name="write"), error)
    (notice,) = run.after
    assert notice.code == "config.write-unfinished"
    assert notice.problem == (
        "troupe recorded the change c1, but didn't finish writing config files: "
        ".troupe/actors/tester.yaml changed after troupe read it, so troupe left it as it is."
    )
    assert notice.fix == (
        "Finish saving the file, then run troupe sync: it reads your edit back and finishes "
        "writing the files."
    )
    assert notice.path == error.path
    assert notice.details == {
        "cause": "config.file-changing",
        "file": ".troupe/actors/tester.yaml",
        "change": "c1",
    }


def test_another_failure_naming_a_file_is_a_notice_with_its_own_problem_and_fix(
    tmp_path: Path,
) -> None:
    from troupe.core.config.writeback import write_back_failed

    run = _run(tmp_path)
    run.recorded = 1
    error = write_back_failed(YAML)
    run._notice(Effect("write", phase="after", name="write"), error)
    (notice,) = run.after
    assert notice.problem == (
        "troupe recorded the hand edits, but didn't finish writing config files: "
        f"{error.problem.removesuffix('.')}."
    )
    assert notice.fix == error.fix
    assert notice.details == {
        "cause": "config.write-back-failed",
        "file": ".troupe/actors/tester.yaml",
    }


def test_a_failures_problem_loses_only_its_full_stop(tmp_path: Path) -> None:
    run = _run(tmp_path)
    run.recorded = 1
    error = TroupeError(
        "config.unknown-file",
        problem="troupe can't name .troupe/X.",
        fix="f",
        details={"paths": [".troupe/X"]},
    )
    run._notice(Effect("write", phase="after", name="write"), error)
    assert run.after[0].problem.endswith(": troupe can't name .troupe/X.")
