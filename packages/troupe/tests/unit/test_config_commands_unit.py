"""config-set, config-get and sync behind the client protocol, in this process: over a theatre with
the files version control, opened by name as troupe opens git (spec: config, config-files,
config-hand-edits, runtimes; config-model design D9, D10; hand-edit-sweep design D1, D11).

The same commands against a git theatre are in integration/test_config_*.py; config-drop and
config-keep are in test_config_commands_drop_unit.py."""

import dataclasses
from pathlib import Path

import pytest

from config_commands_shared import (
    MD,
    TESTER_PATH,
    YAML,
    Theatre,
    files_by_name,
    operation,
    set_tester,
)
from configtesting import TESTER
from troupe.core.client import messages as m
from troupe.core.client.session import Session
from troupe.core.config import commands
from troupe.core.config.changes import UNSET, Rename
from troupe.core.config.projection import Action, Resolved
from troupe.core.config.syncing import Request, Synced, sync_config
from troupe.core.identity import Identity
from troupe.core.notices import Notice
from troupe.core.stores import open_event_store
from troupe_plugin_sdk.messages import Message

EXPECT = [*TESTER_PATH, "expect"]
CHARACTER = [*TESTER_PATH, "character"]
FOR_THIS = "for this change"


@pytest.fixture
def theatre(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Theatre:
    files_by_name(monkeypatch)
    return Theatre(tmp_path / "theatre")


def _hand_edit(theatre: Theatre) -> None:
    theatre.call(commands.config_set, set_tester())
    theatre.replace("out/hello.txt", "out/a.txt")


# The waiting notice


def test_the_waiting_notice_names_the_lock_and_how_long_it_has_waited(tmp_path: Path) -> None:
    sent: list[Message] = []
    commands._waiting(sent.append)(tmp_path / ".lock", 12.34567)
    assert sent == [
        m.NoticeUpdate(
            m.NoticeData.of(
                Notice(
                    "config.waiting",
                    problem="Another troupe command is writing config files; waiting for it "
                    "(12s so far).",
                    fix="Nothing to do: this command goes on once the other finishes.",
                    path=str(tmp_path / ".lock"),
                    details={"waitedSeconds": 12.346},
                )
            )
        )
    ]


def test_each_sync_waits_announcing_through_the_session(
    theatre: Theatre, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[Request] = []
    real = sync_config

    def sync(theatre_path: Path, store: object, request: Request) -> object:
        seen.append(request)
        return real(theatre_path, store, request)  # type: ignore[arg-type]

    monkeypatch.setattr(commands, "sync_config", sync)
    theatre.env |= {"TROUPE_MARK": "ignored"}
    theatre.call(commands.config_get, m.ConfigGetRequest())
    (request,) = seen
    assert request.query is True
    assert request.on_wait is not None
    request.on_wait(Path("x"), 1.0)
    assert theatre.notices() == ["config.waiting"]


# The files a command reports


def _action(path: str, action: str = "write", reason: str = "new") -> Action:
    return Action(path=path, action=action, reason=reason)


def test_a_staged_file_moved_into_place_is_reported_as_its_targets_write() -> None:
    staged = "actors/.tester.yaml.troupe~"
    reported = commands._files(
        (_action(staged, "finish", "staged"), _action(MD)),
        {YAML: "sha256:" + "a" * 64},
        Resolved(paths={}),
        finished=FOR_THIS,
    )
    assert reported == [
        m.FileAction(
            path=".troupe/actors/tester.yaml",
            action="write",
            reason=FOR_THIS,
            kept="sha256:" + "a" * 64,
        ),
        m.FileAction(path=".troupe/actors/tester.md", action="write", reason="new"),
    ]


def test_a_staged_files_finish_is_reported_as_it_is_without_a_finishing_reason() -> None:
    staged = "actors/.tester.yaml.troupe~"
    (reported,) = commands._files(
        (_action(staged, "finish", "staged"),), {YAML: "sha256:" + "b" * 64}, Resolved(paths={})
    )
    assert reported == m.FileAction(
        path=f".troupe/{staged}", action="finish", reason="staged", kept="sha256:" + "b" * 64
    )


def test_only_a_finish_is_reported_as_the_finished_write() -> None:
    (reported,) = commands._files(
        (_action(YAML, "remove", "gone"),), {}, Resolved(paths={}), finished=FOR_THIS
    )
    assert reported == m.FileAction(
        path=".troupe/actors/tester.yaml", action="remove", reason="gone"
    )


def test_a_file_git_left_unmerged_says_whether_it_is_marked_resolved() -> None:
    reported = commands._files(
        (_action(YAML), _action(MD), _action("actors/other.yaml")),
        {},
        Resolved(paths={YAML: None, MD: "failed"}),
    )
    assert [f.resolve for f in reported] == [True, False, None]


# config-set


def test_config_set_records_its_change_and_writes_its_files(theatre: Theatre) -> None:
    result = theatre.call(commands.config_set, set_tester())
    assert result.change == theatre.changes()[0]
    assert set(theatre.changes()) == {result.change}
    assert result.entries[-1] == {"path": [*TESTER_PATH, "runner"], "after": "scripted"}
    assert result.files == [
        m.FileAction(path=".troupe/actors/tester.md", action="write", reason=FOR_THIS),
        m.FileAction(path=".troupe/actors/tester.yaml", action="write", reason=FOR_THIS),
    ]
    assert result.notices == []
    assert "runner: scripted" in theatre.file().read_text("utf-8")
    assert theatre.events()[0].lineage["reason"] == "the tester"


def test_config_set_with_no_reason_records_none(theatre: Theatre) -> None:
    theatre.call(commands.config_set, set_tester(reason=None))
    assert "reason" not in theatre.events()[0].lineage


def test_a_rehearsed_config_set_reports_its_change_and_records_nothing(theatre: Theatre) -> None:
    request = m.ConfigSetRequest(operations=[operation(TESTER_PATH, TESTER)], rehearse=True)
    result = theatre.call(commands.config_set, request)
    assert result.change is None
    assert [e["path"][-1] for e in result.entries] == [
        "character",
        "write",
        "expect",
        "onCancel",
        "steps",
        "runner",
    ]
    assert result.files == [
        m.FileAction(path=".troupe/actors/tester.md", action="write", reason="new"),
        m.FileAction(path=".troupe/actors/tester.yaml", action="write", reason="new"),
    ]
    assert result.notices == []
    assert theatre.events() == []
    assert not theatre.file().exists()


def test_a_rehearsed_config_set_reports_the_hand_edits_it_would_sweep(theatre: Theatre) -> None:
    _hand_edit(theatre)
    before = theatre.events()
    request = m.ConfigSetRequest(operations=[operation(EXPECT, ["out/b.txt"])], rehearse=True)
    result = theatre.call(commands.config_set, request)
    assert [n.code for n in result.notices] == ["config.hand-edit-recorded"]
    assert theatre.events() == before


def test_a_config_set_reports_the_others_files_before_its_own(
    theatre: Theatre, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A file the sync wrote that isn't the command's own (a staged file another command left, say)
    comes first, with the sync's reason; the command's own after, as written for this change."""
    real = sync_config

    def sync(theatre_path: Path, store: object, request: Request) -> Synced:
        synced = real(theatre_path, store, request)  # type: ignore[arg-type]
        other = _action("actors/other.yaml", "write", "an older version troupe wrote")
        return dataclasses.replace(
            synced,
            actions=(*synced.actions, other),
            kept={"actors/other.yaml": "sha256:" + "c" * 64},
        )

    monkeypatch.setattr(commands, "sync_config", sync)
    result = theatre.call(commands.config_set, set_tester())
    assert result.files == [
        m.FileAction(
            path=".troupe/actors/other.yaml",
            action="write",
            reason="an older version troupe wrote",
            kept="sha256:" + "c" * 64,
        ),
        m.FileAction(path=".troupe/actors/tester.md", action="write", reason=FOR_THIS),
        m.FileAction(path=".troupe/actors/tester.yaml", action="write", reason=FOR_THIS),
    ]


def test_an_operation_unsets_its_path(theatre: Theatre) -> None:
    theatre.call(commands.config_set, set_tester())
    unset = m.ConfigSetRequest(operations=[m.ConfigOperation(path=CHARACTER, unset=True)])
    result = theatre.call(commands.config_set, unset)
    assert [e["path"] for e in result.entries] == [CHARACTER]
    assert "after" not in result.entries[0]
    assert not theatre.file(MD).exists()


def test_an_operation_renames_an_actor(theatre: Theatre) -> None:
    theatre.call(commands.config_set, set_tester())
    rename = m.ConfigSetRequest(
        operations=[m.ConfigOperation(path=["actors", "lead"], renamed_from=TESTER_PATH)]
    )
    theatre.call(commands.config_set, rename)
    assert theatre.file("actors/lead.yaml").is_file()
    assert not theatre.file().exists()


def test_a_requests_operations_are_as_changes_takes_them() -> None:
    assert commands._operation(m.ConfigOperation(path=["a"], value=1)) == (["a"], 1)
    assert commands._operation(m.ConfigOperation(path=["a"], unset=True)) == (["a"], UNSET)
    assert commands._operation(m.ConfigOperation(path=["a"], unset=False, value=2)) == (["a"], 2)
    renamed = commands._operation(m.ConfigOperation(path=["a"], renamed_from=["b", "c"]))
    assert renamed == (["a"], Rename(("b", "c")))


def test_record_change_records_as_the_actor_it_is_given(theatre: Theatre) -> None:
    store = open_event_store(Session(theatre=theatre.path, env=theatre.env))
    actor = store.identify()
    assert isinstance(actor, Identity)
    other = dataclasses.replace(actor, id="bea@example.com")
    commands.record_change(
        Session(theatre=theatre.path, env=theatre.env),
        store,
        [(TESTER_PATH, TESTER)],
        reason=None,
        send=theatre.sent.append,
        actor=other,
    )
    assert {e.lineage["actor"]["id"] for e in theatre.events()} == {"bea@example.com"}


# config-get


def test_config_get_with_no_path_is_the_whole_config(theatre: Theatre) -> None:
    theatre.call(commands.config_set, set_tester())
    result = theatre.call(commands.config_get, m.ConfigGetRequest())
    assert result.value == {"actors": {"tester": TESTER}}
    assert result.conflicts == []
    assert len(result.heads) == 1
    assert result.runtimes is None
    assert result.notices == []


def test_config_get_with_a_path_is_its_value(theatre: Theatre) -> None:
    theatre.call(commands.config_set, set_tester())
    result = theatre.call(commands.config_get, m.ConfigGetRequest(path=EXPECT))
    assert result.value == ["out/hello.txt"]


def test_config_get_of_nothing_is_none(theatre: Theatre) -> None:
    assert theatre.call(commands.config_get, m.ConfigGetRequest()).value is None
    theatre.call(commands.config_set, set_tester())
    missing = theatre.call(commands.config_get, m.ConfigGetRequest(path=["actors", "nobody"]))
    assert missing.value is None


def test_config_get_of_a_falsy_value_is_that_value(theatre: Theatre) -> None:
    theatre.call(commands.config_set, set_tester())
    theatre.call(commands.config_set, m.ConfigSetRequest(operations=[operation(EXPECT, [])]))
    assert theatre.call(commands.config_get, m.ConfigGetRequest(path=EXPECT)).value == []


def test_config_get_records_a_hand_edit_and_names_it(theatre: Theatre) -> None:
    _hand_edit(theatre)
    result = theatre.call(commands.config_get, m.ConfigGetRequest(path=EXPECT))
    assert result.value == ["out/a.txt"]
    assert [n.code for n in result.notices] == ["config.hand-edit-recorded"]


def test_config_get_resolved_with_no_path_shows_every_runtime(theatre: Theatre) -> None:
    result = theatre.call(commands.config_get, m.ConfigGetRequest(resolved=True))
    assert sorted(result.runtimes) == ["anthropic", "mistralrs", "ollama", "openai"]
    ollama = result.runtimes["ollama"]
    assert ollama.name == "ollama"
    assert result.value is None


def test_config_get_resolved_of_runtimes_shows_every_runtime(theatre: Theatre) -> None:
    result = theatre.call(commands.config_get, m.ConfigGetRequest(path=["runtimes"], resolved=True))
    assert sorted(result.runtimes) == ["anthropic", "mistralrs", "ollama", "openai"]


def test_config_get_resolved_of_one_runtime_shows_it_resolved_with_the_sessions_env(
    theatre: Theatre,
) -> None:
    theatre.env |= {"TROUPE_RUNTIME_OLLAMA_ENDPOINT": "http://127.0.0.1:1"}
    result = theatre.call(
        commands.config_get, m.ConfigGetRequest(path=["runtimes", "ollama"], resolved=True)
    )
    assert list(result.runtimes) == ["ollama"]
    endpoint = result.runtimes["ollama"].to_data()["endpoint"]
    assert endpoint["value"] == "http://127.0.0.1:1"
    assert endpoint["source"] == "env"


@pytest.mark.parametrize(
    "path", [["actors"], ["runtimes", "ollama", "endpoint"], ["actors", "runtimes"]]
)
def test_config_get_resolved_of_anything_but_runtimes_is_refused(
    theatre: Theatre, path: list[str]
) -> None:
    refused = theatre.refused(commands.config_get, m.ConfigGetRequest(path=path, resolved=True))
    assert refused.code == "config.not-resolvable"
    assert refused.details == {"path": path}
    where = ".".join(path)
    assert refused.problem == f"{where} has no resolved values: only runtimes do."
    assert refused.fix == (
        "Run troupe config get --resolved with no path, runtimes, or runtimes.<name>; "
        f"or troupe config get {where} without --resolved."
    )


def test_config_get_without_resolved_shows_no_runtimes(theatre: Theatre) -> None:
    result = theatre.call(commands.config_get, m.ConfigGetRequest(path=["runtimes"]))
    assert result.runtimes is None


# sync


def test_sync_with_nothing_to_do_reports_nothing(theatre: Theatre) -> None:
    result = theatre.call(commands.sync_files_method, m.SyncRequest())
    assert result == m.SyncResult(edits=[], files=[], notices=[])


def test_sync_records_a_hand_edit_and_names_its_change(theatre: Theatre) -> None:
    _hand_edit(theatre)
    result = theatre.call(commands.sync_files_method, m.SyncRequest())
    (edit,) = result.edits
    assert edit.path == ".troupe/actors/tester.yaml"
    assert edit.change == theatre.changes()[-1]
    assert [(e["path"], e["after"]) for e in edit.entries] == [(EXPECT, ["out/a.txt"])]
    assert [n.code for n in result.notices] == ["config.hand-edit-recorded"]


def test_a_rehearsed_sync_records_nothing_and_names_no_change(theatre: Theatre) -> None:
    _hand_edit(theatre)
    before = theatre.events()
    result = theatre.call(commands.sync_files_method, m.SyncRequest(rehearse=True))
    (edit,) = result.edits
    assert edit.change is None
    assert len(theatre.events()) == len(before)


def test_a_forced_sync_reports_the_file_it_kept(theatre: Theatre) -> None:
    theatre.call(commands.config_set, set_tester())
    theatre.replace("runner: scripted", "runner: scripted\nworkspace: nowhere")
    assert (
        theatre.refused(commands.sync_files_method, m.SyncRequest()).code == "config.file-invalid"
    )
    result = theatre.call(commands.sync_files_method, m.SyncRequest(force=True))
    (written,) = result.files
    assert (written.path, written.action) == (".troupe/actors/tester.yaml", "write")
    assert written.kept is not None
    assert written.kept.startswith("sha256:")
    assert "nowhere" not in theatre.file().read_text("utf-8")


def test_sync_records_a_removed_file_and_names_the_abandoned_edit(theatre: Theatre) -> None:
    theatre.call(commands.config_set, set_tester())
    theatre.file(MD).unlink()
    result = theatre.call(commands.sync_files_method, m.SyncRequest())
    assert [e.path for e in result.edits] == [".troupe/actors/tester.md"]
    assert [n.code for n in result.notices] == [
        "config.hand-edit-recorded",
        "config.edit-abandoned",
    ]


def test_a_rehearsed_sync_names_no_file_notices(theatre: Theatre) -> None:
    theatre.call(commands.config_set, set_tester())
    theatre.file(MD).unlink()
    result = theatre.call(commands.sync_files_method, m.SyncRequest(rehearse=True))
    assert [n.code for n in result.notices] == ["config.hand-edit-recorded"]


def test_sync_passes_force_rehearse_and_resolves_every_file(
    theatre: Theatre, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[Request] = []
    real = sync_config

    def sync(theatre_path: Path, store: object, request: Request) -> object:
        seen.append(request)
        return real(theatre_path, store, request)  # type: ignore[arg-type]

    monkeypatch.setattr(commands, "sync_config", sync)
    theatre.call(commands.sync_files_method, m.SyncRequest(force=True, rehearse=True))
    theatre.call(commands.sync_files_method, m.SyncRequest())
    assert [(r.force, r.rehearse, r.resolve_all) for r in seen] == [
        (True, True, True),
        (False, False, True),
    ]


def test_sync_files_sends_each_notice_and_runs_now(
    theatre: Theatre, monkeypatch: pytest.MonkeyPatch
) -> None:
    _hand_edit(theatre)
    seen: list[Request] = []
    real = sync_config

    def sync(theatre_path: Path, store: object, request: Request) -> object:
        seen.append(request)
        return real(theatre_path, store, request)  # type: ignore[arg-type]

    monkeypatch.setattr(commands, "sync_config", sync)
    session = Session(theatre=theatre.path, env=theatre.env)
    store = open_event_store(session)
    synced = commands.sync_files(session, store, theatre.sent.append)
    assert [(r.runs_now, r.rehearse) for r in seen] == [(True, False)]
    assert theatre.notices() == ["config.hand-edit-recorded"]
    assert synced.sweep_change == theatre.changes()[-1]


def test_a_rehearsed_sync_files_records_nothing(theatre: Theatre) -> None:
    _hand_edit(theatre)
    before = len(theatre.events())
    session = Session(theatre=theatre.path, env=theatre.env)
    commands.sync_files(session, open_event_store(session), lambda _: None, rehearse=True)
    assert len(theatre.events()) == before


# The client protocol


def test_config_offers_its_five_methods(theatre: Theatre) -> None:
    methods = commands.methods()
    assert {name: method.request for name, method in methods.items()} == {
        "config-set": m.ConfigSetRequest,
        "config-get": m.ConfigGetRequest,
        "sync": m.SyncRequest,
        "config-drop": m.ConfigDropRequest,
        "config-keep": m.ConfigKeepRequest,
    }
    theatre.call(methods["config-set"].handler, set_tester())
    got = theatre.call(methods["config-get"].handler, m.ConfigGetRequest(path=EXPECT))
    assert got.value == ["out/hello.txt"]
    assert theatre.call(methods["sync"].handler, m.SyncRequest()).edits == []
