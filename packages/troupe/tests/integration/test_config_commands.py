"""config-set, config-get and flush through the dispatcher, against a real git theatre (spec:
config, config-files, client-protocol; config-model design D9, D10)."""

import asyncio
from pathlib import Path
from typing import Any

import pytest

from client_schemas import MESSAGES, is_valid
from configtesting import TESTER, held_config_lock
from gitrepo import Repo
from protocol_schemas import check_error
from runtesting import ADA, theatre
from storetesting import git_service
from troupe.core.client.dispatch import call
from troupe.core.client.session import Session
from troupe.core.config import aggregate, projection
from troupe.core.config.kinds import staged_name
from troupe.core.errors import TroupeError

TESTER_PATH = ["actors", "tester"]


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return theatre(tmp_path)


def _call(repo: Repo, method: str, params: dict[str, Any], updates: list[Any] | None = None) -> Any:  # noqa: ANN401
    session = Session(theatre=repo.path, env=dict(ADA))
    collected = updates if updates is not None else []
    result = asyncio.run(call(method, params, session, collected.append))
    assert is_valid(params, MESSAGES[method]["request"])
    assert is_valid(result, MESSAGES[method]["result"]), result
    for update in collected:
        assert is_valid(update, MESSAGES[method]["update"]), update
    return result


def _set(repo: Repo, *operations: tuple[list[str], Any], **extra: Any) -> Any:  # noqa: ANN401
    ops = [
        {"path": path, "unset": True} if value is ... else {"path": path, "value": value}
        for path, value in operations
    ]
    return _call(repo, "config-set", {"operations": ops, **extra})


def _get(repo: Repo, path: list[str]) -> Any:  # noqa: ANN401
    return _call(repo, "config-get", {"path": path})


def _events(repo: Repo) -> list[Any]:
    return git_service(repo).history(aggregate.STREAM)


def _actor_file(repo: Repo) -> Path:
    return repo.path / ".troupe" / "actors" / "tester.yaml"


# config-set


def test_setting_an_actor_records_one_change_and_writes_its_files(repo: Repo) -> None:
    result = _set(repo, (TESTER_PATH, TESTER), reason="the first actor")
    [event] = _events(repo)
    assert event.lineage is not None
    assert event.lineage["change"] == result["change"]
    assert event.lineage["reason"] == "the first actor"
    assert {f["path"] for f in result["files"]} == {
        ".troupe/actors/tester.yaml",
        ".troupe/actors/tester.md",
    }
    assert (
        _actor_file(repo).read_bytes()
        == projection.render({"actors": {"tester": TESTER}})["actors/tester.yaml"]
    )
    assert (repo.path / ".troupe" / "actors" / "tester.md").read_text("utf-8") == TESTER[
        "character"
    ]
    assert not list((repo.path / ".troupe" / "actors").glob(".*.troupe~"))


def test_the_files_a_change_writes_are_recorded_with_their_hashes(repo: Repo) -> None:
    _set(repo, (TESTER_PATH, TESTER))
    [event] = _events(repo)
    import json

    files = json.loads(event.state)["files"]
    assert {f["path"]: f["hash"] for f in files} == {
        path: projection.file_hash(data)
        for path, data in projection.render({"actors": {"tester": TESTER}}).items()
    }


def test_setting_a_value_to_what_it_is_records_nothing(repo: Repo) -> None:
    _set(repo, (TESTER_PATH, TESTER))
    result = _set(repo, (["actors", "tester", "runner"], "scripted"))
    assert "change" not in result
    assert result["entries"] == []
    assert len(_events(repo)) == 1


def test_unsetting_an_actor_removes_its_files(repo: Repo) -> None:
    _set(repo, (TESTER_PATH, TESTER))
    _set(repo, (TESTER_PATH, ...))
    assert not (repo.path / ".troupe" / "actors").exists()
    assert len(_events(repo)) == 2


@pytest.mark.parametrize(
    "operations",
    [
        pytest.param([(TESTER_PATH, {**TESTER, "runnr": "x"})], id="a misspelt field"),
        pytest.param(
            [(TESTER_PATH, {**TESTER, "options": {**TESTER["options"], "speed": 2}})],
            id="an option the runner doesn't define",
        ),
        pytest.param(
            [(TESTER_PATH, {k: v for k, v in TESTER.items() if k != "expect"})],
            id="no effect check",
        ),
        pytest.param([(TESTER_PATH, {**TESTER, "expect": ["../x"]})], id="a path outside"),
        pytest.param([(["actors", "Tester"], TESTER)], id="a bad actor name"),
    ],
)
def test_a_refused_change_records_nothing_and_writes_no_file(
    repo: Repo, operations: list[tuple[list[str], Any]]
) -> None:
    with pytest.raises(TroupeError) as caught:
        _set(repo, *operations)
    assert caught.value.code == "config.invalid"
    check_error(caught.value.to_data())
    assert _events(repo) == []
    assert not (repo.path / ".troupe" / "actors").exists()


def test_a_change_over_a_hand_edited_file_records_the_edit_first_then_the_change(
    repo: Repo,
) -> None:
    _set(repo, (TESTER_PATH, TESTER))
    _actor_file(repo).write_text(
        "# mine\n" + _actor_file(repo).read_text("utf-8") + "workspace: theatre\n", encoding="utf-8"
    )
    result = _set(repo, (["actors", "tester", "onContextFull"], "compact"))
    _, edit, change = _events(repo)
    assert edit.lineage is not None
    assert edit.lineage["actor"] == {"kind": "unknown"}
    assert change.lineage is not None
    assert change.lineage["change"] == result["change"]
    text = _actor_file(repo).read_text("utf-8")
    assert text.startswith("# mine\n")  # the person's comment is kept
    assert "workspace: theatre" in text
    assert "onContextFull: compact" in text
    assert "config.hand-edit-recorded" in [n["code"] for n in result["notices"]]


def test_a_change_over_an_invalid_hand_edit_is_refused_and_records_nothing(repo: Repo) -> None:
    _set(repo, (TESTER_PATH, TESTER))
    _actor_file(repo).write_text("# mine\n", encoding="utf-8")  # no values: maybe mid-save
    with pytest.raises(TroupeError) as caught:
        _set(repo, (["actors", "tester", "expect"], []))
    assert caught.value.code == "config.file-invalid"
    assert len(_events(repo)) == 1
    assert _actor_file(repo).read_text("utf-8") == "# mine\n"


def test_rehearsing_a_change_shows_it_and_records_and_writes_nothing(repo: Repo) -> None:
    result = _set(repo, (TESTER_PATH, TESTER), rehearse=True)
    assert "change" not in result
    assert result["entries"]
    assert {f["action"] for f in result["files"]} == {"write"}
    assert _events(repo) == []
    assert not (repo.path / ".troupe" / "actors").exists()


def test_a_crash_after_recording_is_finished_by_the_next_sync(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    from troupe.core.config import syncing

    calls: list[object] = []
    real = projection.execute

    def crash(*args: Any) -> dict[str, str]:  # noqa: ANN401
        calls.append(args)
        if len(calls) == 1:  # the write after the change is recorded moves its files
            raise KeyboardInterrupt  # troupe stopped between recording and moving the files
        return real(*args)

    monkeypatch.setattr(syncing, "execute", crash)
    with pytest.raises(KeyboardInterrupt):
        _set(repo, (TESTER_PATH, TESTER))
    monkeypatch.undo()
    assert len(_events(repo)) == 1
    assert (repo.path / ".troupe" / staged_name("actors/tester.yaml")).exists()
    assert not _actor_file(repo).exists()
    result = _call(repo, "sync", {})
    assert {(f["path"], f["action"]) for f in result["files"]} >= {
        (".troupe/actors/.tester.yaml.troupe~", "finish")
    }
    assert _actor_file(repo).exists()
    assert not (repo.path / ".troupe" / staged_name("actors/tester.yaml")).exists()


def test_a_wait_for_another_command_writing_config_is_announced(repo: Repo) -> None:
    """The other command holds the lock until ``config set`` announces its wait, then lets it go, so
    a slow load of the session and config before the lock can't find it free. Before, the holder
    let go after a fixed 2.5 s (#888 row 8)."""
    with held_config_lock(repo.path / ".troupe") as holder:

        class Releasing(list[Any]):
            """The command's updates, letting the lock go once one announces the wait."""

            def append(self, update: Any) -> None:  # noqa: ANN401 - a client update
                super().append(update)
                if update.get("notice", {}).get("code") == "config.waiting":
                    holder.release()

        updates = Releasing()
        _call(repo, "config-set", {"operations": [{"path": TESTER_PATH, "value": TESTER}]}, updates)
    assert [u["notice"]["code"] for u in updates if "notice" in u].count("config.waiting") == 1
    assert holder.released


# config-get


def test_config_get_shows_the_whole_config_or_the_value_at_a_path(repo: Repo) -> None:
    _set(repo, (TESTER_PATH, TESTER))
    whole = _call(repo, "config-get", {})
    assert whole["value"] == {"actors": {"tester": TESTER}}
    assert len(whole["heads"]) == 1
    runner = _call(repo, "config-get", {"path": ["actors", "tester", "runner"]})
    assert runner["value"] == "scripted"
    nothing = _call(repo, "config-get", {"path": ["actors", "nobody"]})
    assert "value" not in nothing


def test_config_get_in_a_theatre_with_no_config_has_no_value_and_no_heads(repo: Repo) -> None:
    result = _call(repo, "config-get", {})
    assert "value" not in result
    assert result["heads"] == []


# sync


def test_a_file_deleted_after_a_sync_removes_what_it_held(repo: Repo) -> None:
    _set(repo, (TESTER_PATH, TESTER))
    (repo.path / ".troupe" / "actors" / "tester.md").unlink()
    result = _call(repo, "sync", {})
    assert [e["path"] for e in result["edits"]] == [".troupe/actors/tester.md"]
    assert "character" not in _get(repo, ["actors", "tester"])["value"]
    assert not (repo.path / ".troupe" / "actors" / "tester.md").exists()


def test_a_file_a_merge_deleted_is_recorded_as_a_removal_saying_it_went_missing(
    repo: Repo,
) -> None:
    _set(repo, (TESTER_PATH, TESTER))
    repo.commit_all("tester")
    repo.git("switch", "-q", "-c", "elsewhere")
    repo.git("rm", "-q", ".troupe/actors/tester.md")  # deleted on another branch, no events
    repo.git("commit", "-q", "-m", "drop the character")
    repo.git("switch", "-q", "main")
    repo.git("merge", "-q", "--no-edit", "elsewhere")
    updates: list[Any] = []
    result = _call(repo, "sync", {}, updates)
    assert [e["path"] for e in result["edits"]] == [".troupe/actors/tester.md"]
    [recorded] = [n for n in result["notices"] if n["code"] == "config.hand-edit-recorded"]
    assert recorded["details"]["removed"] is True
    assert "going missing" in recorded["problem"]


def test_a_file_this_clone_never_had_is_written_again_with_a_notice(repo: Repo) -> None:
    _set(repo, (TESTER_PATH, TESTER))
    (repo.path / ".troupe" / "local" / "config" / "present.json").unlink()  # as a fresh clone
    _actor_file(repo).unlink()
    result = _call(repo, "sync", {})
    assert result["edits"] == []
    assert _actor_file(repo).exists()
    assert [n["code"] for n in result["notices"]] == ["config.file-rewritten"]


def test_sync_rehearsed_reports_and_writes_nothing(repo: Repo) -> None:
    _set(repo, (TESTER_PATH, TESTER))
    (repo.path / ".troupe" / "local" / "config" / "present.json").unlink()
    _actor_file(repo).unlink()
    result = _call(repo, "sync", {"rehearse": True})
    assert [f["action"] for f in result["files"]] == ["write"]
    assert not _actor_file(repo).exists()


def test_sync_rehearsed_shows_a_hand_edit_and_records_nothing(repo: Repo) -> None:
    _set(repo, (TESTER_PATH, TESTER))
    _actor_file(repo).write_text(
        _actor_file(repo).read_text("utf-8") + "workspace: theatre\n", encoding="utf-8"
    )
    result = _call(repo, "sync", {"rehearse": True})
    [edit] = result["edits"]
    assert edit["path"] == ".troupe/actors/tester.yaml"
    assert "change" not in edit
    assert len(_events(repo)) == 1


def test_sync_forced_past_a_hand_edit_names_where_the_edit_was_kept(repo: Repo) -> None:
    _set(repo, (TESTER_PATH, TESTER))
    _actor_file(repo).write_bytes(b"# mine\n")  # these bytes exactly, on Windows too
    result = _call(repo, "sync", {"force": True})
    [forced] = [f for f in result["files"] if "kept" in f]
    assert forced["kept"] == projection.file_hash(b"# mine\n")
