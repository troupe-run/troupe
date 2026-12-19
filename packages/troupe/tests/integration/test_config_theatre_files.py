"""The theatre's settings end to end through the CLI: set, unset, refused, swept from a hand edit,
and merged across git branches (spec: config, "The theatre holds theatre-wide settings";
config-files, "The theatre's settings are projected to their own file", "Files in config
directories are known kinds"; questions design D8)."""

import io
import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from gitrepo import AUTHOR, Repo
from runtesting import ADA, theatre
from storetesting import git_service
from troupe.cli import main
from troupe.core.config import aggregate

ROLE = "theatre.questions.to"


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Repo:
    made = theatre(tmp_path)
    for name, value in {**made.env, **ADA}.items():
        monkeypatch.setenv(name, value)
    monkeypatch.chdir(made.path)
    return made


def cli(*argv: str) -> tuple[int, str, str]:
    stdout, stderr = io.StringIO(), io.StringIO()
    code = main(list(argv), stdout=stdout, stderr=stderr)
    return code, stdout.getvalue(), stderr.getvalue()


def _config() -> dict[str, Any]:
    code, out, err = cli("config", "get", "--json")
    assert code == 0, err
    got: dict[str, Any] = json.loads(out)
    return got


def _theatre() -> object:
    value = _config().get("value")  # absent when config is empty
    return value.get("theatre") if isinstance(value, dict) else None


def _file(repo: Repo) -> Path:
    return repo.path / ".troupe" / "theatre.yaml"


def _versions(repo: Repo) -> int:
    return len(git_service(repo).history(aggregate.STREAM))


def test_setting_the_role_records_it_and_writes_the_theatres_file(repo: Repo) -> None:
    code, _, err = cli("config", "set", f"{ROLE}=director")
    assert code == 0, err
    assert _theatre() == {"questions": {"to": "director"}}
    text = _file(repo).read_text(encoding="utf-8")
    assert text.count("config/theatre.schema.json") == 2
    assert "questions:\n  to: director\n" in text


def test_a_role_that_isnt_declared_is_refused_and_nothing_is_recorded(repo: Repo) -> None:
    before = _versions(repo)
    code, _, err = cli("config", "set", f"{ROLE}=reviewer")
    assert code != 0
    assert "theatre.questions.to" in err
    assert "director" in err
    assert _versions(repo) == before
    assert not _file(repo).exists()


def test_a_setting_the_theatre_doesnt_have_is_refused_naming_it(repo: Repo) -> None:
    before = _versions(repo)
    code, _, err = cli("config", "set", "theatre.colour=blue")
    assert code != 0
    assert "theatre.colour" in err
    assert _versions(repo) == before


def test_a_kind_that_doesnt_exist_is_refused_naming_every_kind(repo: Repo) -> None:
    code, _, err = cli("config", "set", "--json", 'services.openai.endpoint="https://x.example"')
    assert code != 0
    assert "actors, runtimes, flows, sources, roles, people, theatre" in err


def test_unsetting_the_only_setting_leaves_no_settings_and_removes_the_file(repo: Repo) -> None:
    assert cli("config", "set", f"{ROLE}=director")[0] == 0
    code, _, err = cli("config", "unset", ROLE)
    assert code == 0, err
    assert not _theatre()
    assert not _file(repo).exists()


def test_the_theatre_isnt_renamed(repo: Repo) -> None:
    assert cli("config", "set", f"{ROLE}=director")[0] == 0
    code, _, err = cli("config", "mv", "theatre.questions", "theatre.asks")
    assert code != 0
    assert "config.move-not-entity" in err or "renames a whole actor" in err
    assert _theatre() == {"questions": {"to": "director"}}


def test_a_hand_written_theatre_file_is_read_and_swept_with_an_unknown_actor(repo: Repo) -> None:
    _file(repo).write_text("questions:\n  to: director\n", encoding="utf-8")
    assert _theatre() == {"questions": {"to": "director"}}
    swept = git_service(repo).history(aggregate.STREAM)[-1].lineage or {}
    assert swept["actor"] == {"kind": "unknown"}
    assert swept["vcs"]["source"]["path"] == ".troupe/theatre.yaml"
    code, _, err = cli("sync")
    assert code == 0, err


def test_a_hand_edit_naming_a_role_that_isnt_declared_is_refused_and_config_kept(
    repo: Repo,
) -> None:
    assert cli("config", "set", f"{ROLE}=director")[0] == 0
    before = _versions(repo)
    path = _file(repo)
    path.write_text(path.read_text(encoding="utf-8").replace("director", "reviewer"), "utf-8")
    code, _, err = cli("config", "get", "--json")
    assert code != 0
    assert "config.file-invalid" in err or ".troupe/theatre.yaml" in err
    assert "director" in err
    assert "reviewer" not in err
    assert _versions(repo) == before


def test_deleting_the_theatres_file_unsets_its_settings(repo: Repo) -> None:
    assert cli("config", "set", f"{ROLE}=director")[0] == 0
    _file(repo).unlink()
    assert not _theatre()


def test_two_branches_setting_the_same_role_merge_with_no_conflict(repo: Repo) -> None:
    repo.commit_all("base")
    repo.git("switch", "-q", "-c", "feature")
    assert cli("config", "set", f"{ROLE}=director")[0] == 0
    repo.commit_all("feature")
    repo.git("switch", "-q", "main")
    assert cli("config", "set", f"{ROLE}=director")[0] == 0
    repo.commit_all("main")
    subprocess.run(
        ["git", "merge", "-q", "--no-edit", "feature"],  # noqa: S607 - git from the test's PATH
        cwd=repo.path,
        env={**repo.env, **AUTHOR},
        capture_output=True,
        check=False,
    )
    merged = _config()
    assert merged["conflicts"] == []
    assert merged["value"]["theatre"] == {"questions": {"to": "director"}}
    code, _, err = cli("sync")
    assert code == 0, err
    assert "to: director" in _file(repo).read_text(encoding="utf-8")
