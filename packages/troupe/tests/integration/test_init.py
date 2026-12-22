"""troupe init, and troupe init --audition, in the core (spec: init, auditions, client-protocol;
init-and-audition design D1, D2, D6, D8).

Its tests that stay in their own process are in unit/test_init_unit.py."""

import asyncio
import dataclasses
import hashlib
import sys
from pathlib import Path
from typing import Any

import pytest
from ruamel.yaml import YAML

from client_schemas import MESSAGES, is_valid
from gitrepo import Repo, isolated_environment, make_repo
from runtesting import ADA
from storetesting import git_service
from troupe.core import audition as auditions
from troupe.core import defaults, identity, init, interim
from troupe.core.client.dispatch import call
from troupe.core.client.session import Session
from troupe.core.config import aggregate
from troupe.core.config.stream import read
from troupe.core.errors import TroupeError
from troupe.core.policy import ALLOW_UNENFORCED_LOCAL_STAGE, env_name

ALLOW_VARIABLE = env_name(ALLOW_UNENFORCED_LOCAL_STAGE)


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return make_repo(tmp_path)


def _env(repo: Repo, **extra: str) -> dict[str, str]:
    return {**repo.env, **ADA, **extra}


def _init(directory: Path, env: dict[str, str], **params: Any) -> Any:  # noqa: ANN401
    result = asyncio.run(call("init", params, Session(theatre=directory, env=env)))
    assert is_valid(params, MESSAGES["init"]["request"])
    assert is_valid(result, MESSAGES["init"]["result"]), result
    return result


def _refused(directory: Path, env: dict[str, str], **params: Any) -> TroupeError:  # noqa: ANN401
    with pytest.raises(TroupeError) as caught:
        asyncio.run(call("init", params, Session(theatre=directory, env=env)))
    return caught.value


def _tree(root: Path) -> dict[str, bytes]:
    """Every file under ``root``, by relative path, with its bytes."""
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file() and ".git" not in path.relative_to(root).parts
    }


def _outside(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    directory = tmp_path / "plain"
    directory.mkdir()
    env = {
        **isolated_environment(tmp_path / "home"),
        **ADA,
        "GIT_CEILING_DIRECTORIES": str(tmp_path),
    }
    return directory, env


AUDITION_FILES = [
    ".troupe/actors/lead.md",
    ".troupe/actors/lead.yaml",
    ".troupe/actors/reviewer.md",
    ".troupe/actors/reviewer.yaml",
    ".troupe/flows/review.yaml",
]
"""The files a Claude Code audition writes after the git files, in the order it writes them."""
FLOW_STEPS = [
    {"step": "lead", "performer": "lead", "approvers": ["director"]},
    {"step": "reviewer", "performer": "reviewer", "approvers": ["director"]},
]
"""The audition's flow steps as init's result names them (spec: client-protocol)."""


# Requirement: Init makes a theatre in the current directory


def test_plain_init_makes_only_the_theatres_git_files_and_records_nothing(repo: Repo) -> None:
    result = _init(repo.path, _env(repo))
    troupe = repo.path / ".troupe"
    assert sorted(p.name for p in troupe.iterdir()) == [".gitattributes", ".gitignore"]
    ignore = (troupe / ".gitignore").read_text(encoding="utf-8").splitlines()
    attributes = (troupe / ".gitattributes").read_text(encoding="utf-8").splitlines()
    assert {"local/", ".*.troupe~"} <= set(ignore)
    assert {"events/** -text", "actors/** -text"} <= set(attributes)
    assert [f["path"] for f in result["files"]] == [".troupe/.gitignore", ".troupe/.gitattributes"]
    assert result["rehearsed"] is False
    assert result["entries"] == []
    assert result["steps"] == []
    assert "change" not in result
    assert "actors" not in result
    assert "flow" not in result


def test_init_in_a_subdirectory_makes_the_theatre_there(repo: Repo) -> None:
    app = repo.path / "app"
    app.mkdir()
    _init(app, _env(repo))
    assert (app / ".troupe").is_dir()
    assert not (repo.path / ".troupe").exists()


def test_plain_init_needs_no_identity(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(identity, "load_sources", lambda chain: [])
    _init(repo.path, repo.env)
    assert (repo.path / ".troupe").is_dir()


# Requirement: Init refuses where a theatre already exists


def test_a_theatre_here_is_refused_and_left_as_it_was(repo: Repo) -> None:
    _init(repo.path, _env(repo))
    before = _tree(repo.path)
    error = _refused(repo.path, _env(repo))
    assert error.code == "theatre.exists"
    assert error.path == str(repo.path.absolute())
    assert error.details == {"theatre": str(repo.path.absolute()), "directory": True}
    assert _tree(repo.path) == before


def test_a_theatre_above_is_refused_naming_its_root_and_nothing_is_made_below(
    repo: Repo,
) -> None:
    _init(repo.path, _env(repo))
    src = repo.path / "src"
    src.mkdir()
    error = _refused(src, _env(repo), audition={})
    assert error.code == "theatre.exists"
    assert error.details["theatre"] == str(repo.path.absolute())
    assert not (src / ".troupe").exists()


def test_a_file_named_troupe_in_the_way_is_refused_and_left_alone(repo: Repo) -> None:
    (repo.path / ".troupe").write_bytes(b"notes\n")
    error = _refused(repo.path, _env(repo))
    assert error.code == "theatre.exists"
    assert error.details == {"theatre": str(repo.path.absolute()), "directory": False}
    assert "isn't a directory" in error.problem
    assert (repo.path / ".troupe").read_bytes() == b"notes\n"


# Requirement: Init refuses outside a repository


def test_outside_a_repository_init_is_refused_naming_git_init_and_makes_nothing(
    tmp_path: Path,
) -> None:
    directory, env = _outside(tmp_path)
    error = _refused(directory, env, audition={"runner": "scripted"})
    assert error.code == "vcs.not-a-repository"
    assert error.path == str(directory.absolute())
    assert "git init" in error.fix
    assert list(directory.iterdir()) == []


def test_inside_a_repositorys_git_directory_init_is_refused(repo: Repo) -> None:
    error = _refused(repo.path / ".git", _env(repo))
    assert error.code == "vcs.not-a-repository"
    assert not (repo.path / ".git" / ".troupe").exists()


# Requirement: An audition defines working example actors and a flow (spec: init)
# Requirement: An audition records one change, like any other (spec: auditions)


def test_an_audition_records_one_change_for_both_actors_and_the_flow_with_a_command_cause(
    repo: Repo,
) -> None:
    result = _init(repo.path, _env(repo), audition={})
    [event] = git_service(repo).history(aggregate.STREAM)
    assert event.lineage is not None
    assert event.lineage["via"] == "cli"
    assert event.lineage["actor"] == {"kind": "human", "id": "ada@example.com", "source": "env"}
    assert event.lineage["cause"] == {"kind": "command", "id": event.lineage["change"]}
    assert result["change"] == event.lineage["change"]
    assert result["actors"] == [
        {"name": "lead", "runner": "claude-code"},
        {"name": "reviewer", "runner": "claude-code"},
    ]
    assert result["flow"] == {"name": "review", "start": "lead", "steps": FLOW_STEPS}
    paths = {tuple(entry["path"]) for entry in result["entries"]}
    for actor in ("lead", "reviewer"):
        for value in ("runner", "expect", "character", "approvers"):
            assert ("actors", actor, value) in paths
        assert any(path[:3] == ("actors", actor, "options") for path in paths)
        assert any(path[:3] == ("actors", actor, "effects") for path in paths)
    # The flow's start, and each step's values each its own entry (flow-steps-map design D10).
    assert ("flows", "review", "start") in paths
    for step, values in {
        "lead": ("performer", "next"),
        "reviewer": ("performer", "direction"),
    }.items():
        for value in values:
            assert ("flows", "review", "steps", step, value) in paths


def test_plain_init_records_no_config_event(repo: Repo) -> None:
    _init(repo.path, _env(repo))
    assert git_service(repo).history(aggregate.STREAM) == []


def test_the_claude_code_audition_writes_its_files_as_config_set_would(repo: Repo) -> None:
    result = _init(repo.path, _env(repo), audition={})
    actors = repo.path / ".troupe" / "actors"
    assert (actors / "lead.md").read_text(encoding="utf-8") == auditions.CHARACTER
    assert (actors / "reviewer.md").read_text(encoding="utf-8") == auditions.REVIEWER_CHARACTER
    assert [f["path"] for f in result["files"]] == [
        ".troupe/.gitignore",
        ".troupe/.gitattributes",
        *AUDITION_FILES,
    ]
    lead = YAML(typ="safe").load((actors / "lead.yaml").read_text(encoding="utf-8"))
    reviewer = YAML(typ="safe").load((actors / "reviewer.yaml").read_text(encoding="utf-8"))
    assert lead == reviewer  # all but the character, which is in its own file (design D2)
    assert all(f["action"] == "write" for f in result["files"])


# Requirement: The Ollama audition can edit files with a small local model (spec: auditions;
# local-model-runner design D13, ollama-uses-runtime design D6)


def test_the_ollama_actor_has_its_runtime_a_model_write_effects_no_expect_and_the_character(
    repo: Repo,
) -> None:
    _init(repo.path, _env(repo), audition={"runner": "ollama"})
    lead = read(git_service(repo)).config["actors"]["lead"]
    assert lead == {
        "runner": "ollama",
        "runtime": "ollama",
        "model": auditions.OLLAMA_AUDITION_MODEL,
        "effects": {"write": ["**"]},
        "expect": [],
        "approvers": ["director"],
        "character": auditions.CHARACTER,
    }
    assert "workspace" not in lead
    assert (repo.path / ".troupe" / "actors" / "lead.md").read_text(encoding="utf-8").strip()


# Requirement: The OpenAI audition can edit files on a small budget (spec: auditions;
# openai-style-runner design D14)


def test_the_openai_actor_names_its_runtime_and_model_with_small_limits_and_write_effects(
    repo: Repo,
) -> None:
    _init(repo.path, _env(repo), audition={"runner": "openai"})
    lead = read(git_service(repo)).config["actors"]["lead"]
    assert lead == {
        "runner": "openai",
        "runtime": "openai",
        "model": auditions.OPENAI_AUDITION_MODEL,
        "options": {"maxTurns": 10, "maxTotalTokens": 100_000},
        "effects": {"write": ["**"]},
        "expect": [],
        "approvers": ["director"],
        "character": auditions.CHARACTER,
    }
    assert "workspace" not in lead
    assert (repo.path / ".troupe" / "actors" / "lead.md").read_text(encoding="utf-8").strip()


# Requirement: The Anthropic audition can edit files on a small budget (spec: auditions;
# anthropic-runner design D15)


def test_the_anthropic_actor_names_its_runtime_and_model_with_small_limits_and_write_effects(
    repo: Repo,
) -> None:
    _init(repo.path, _env(repo), audition={"runner": "anthropic"})
    lead = read(git_service(repo)).config["actors"]["lead"]
    assert lead == {
        "runner": "anthropic",
        "runtime": "anthropic",
        "model": auditions.ANTHROPIC_AUDITION_MODEL,
        "options": {"maxTurns": 10, "maxTotalTokens": 100_000},
        "effects": {"write": ["**"]},
        "expect": [],
        "approvers": ["director"],
        "character": auditions.CHARACTER,
    }
    assert "workspace" not in lead
    assert (repo.path / ".troupe" / "actors" / "lead.md").read_text(encoding="utf-8").strip()


def test_the_mistralrs_actor_names_the_in_process_runtime_and_no_model(repo: Repo) -> None:
    # Spec: auditions, "The mistralrs audition can edit files with a model on this machine", "The
    # mistralrs actor's file" (in-process-runner design D10): the model is the person's own file,
    # from TROUPE_RUNTIME_MISTRALRS_MODEL, so the audition sets none.
    _init(repo.path, _env(repo), audition={"runner": "mistralrs"})
    lead = read(git_service(repo)).config["actors"]["lead"]
    assert lead == {
        "runner": "mistralrs",
        "runtime": "mistralrs",
        "options": {"maxTurns": 10},
        "effects": {"write": ["**"]},
        "expect": [],
        "approvers": ["director"],
        "character": auditions.CHARACTER,
    }


# Requirement: Init with an audition warms its runner's engine (spec: init; in-process-runner D4)


def _warming(monkeypatch: pytest.MonkeyPatch, answer: dict[str, object]) -> None:
    script = f"import json; print(json.dumps({answer!r}))"
    entry = dataclasses.replace(
        interim.RUNNERS["mistralrs"], command=(sys.executable, "-c", script), warm_up=("go",)
    )
    monkeypatch.setitem(interim.RUNNERS, "mistralrs", entry)


def _init_watching(repo: Repo, **params: Any) -> tuple[dict[str, Any], list[dict[str, Any]]]:  # noqa: ANN401
    """init's result, and the updates it sent as it went."""
    updates: list[dict[str, Any]] = []
    result = asyncio.run(
        call("init", params, Session(theatre=repo.path, env=_env(repo)), updates.append)
    )
    assert is_valid(result, MESSAGES["init"]["result"]), result
    return result, updates


def test_an_audition_says_it_warms_its_runners_engine_then_how_it_went(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    _warming(monkeypatch, {"warmedUp": True, "seconds": 16.4})
    result, updates = _init_watching(repo, audition={"runner": "mistralrs"})
    started = [u["notice"] for u in updates if u.get("kind") == "notice"]
    assert [n["code"] for n in started] == ["runner.warming-up"]
    assert started[0]["details"] == {"runner": "mistralrs"}
    warmed = [n for n in result["notices"] if n["code"] == "runner.warmed-up"]
    assert [n["details"] for n in warmed] == [{"runner": "mistralrs", "seconds": 16.4}]


def test_a_warm_up_that_fails_leaves_init_succeeding_with_the_runners_problem_and_fix(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Spec: init, "Init with an audition warms its runner's engine", "A runner that can't run here".
    error = {
        "code": "mistralrs.unsupported-python",
        "problem": "mistral.rs can't compile its Metal kernels under this Python.",
        "fix": "Install troupe on a uv-managed Python.",
    }
    _warming(monkeypatch, {"error": error})
    result, _ = _init_watching(repo, audition={"runner": "mistralrs"})
    assert [actor["runner"] for actor in result["actors"]] == ["mistralrs", "mistralrs"]
    (failed,) = [n for n in result["notices"] if n["code"] == "runner.warm-up-failed"]
    assert error["problem"] in failed["problem"]
    assert failed["fix"] == error["fix"]


def test_a_warm_up_past_its_limit_leaves_init_succeeding_and_says_the_first_run_finishes_it(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Spec: init, "Init with an audition warms its runner's engine", "A warm-up past its limit".
    entry = dataclasses.replace(
        interim.RUNNERS["mistralrs"],
        command=(sys.executable, "-c", "import time; time.sleep(60)"),
        warm_up=("go",),
    )
    monkeypatch.setitem(interim.RUNNERS, "mistralrs", entry)
    monkeypatch.setattr(defaults, "RUNNER_WARM_UP_TIMEOUT_SECONDS", 0.5)
    result, _ = _init_watching(repo, audition={"runner": "mistralrs"})
    (cut,) = [n for n in result["notices"] if n["code"] == "runner.warm-up-cut-off"]
    assert "first run" in cut["fix"]


def test_a_rehearsed_audition_warms_nothing(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    _warming(monkeypatch, {"warmedUp": True, "seconds": 16.4})
    result = _init(repo.path, _env(repo), audition={"runner": "mistralrs"}, rehearse=True)
    assert result["notices"] == []


def test_a_runner_with_nothing_to_warm_adds_no_notice(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    _warming(monkeypatch, {"warmedUp": False})
    result = _init(repo.path, _env(repo), audition={"runner": "mistralrs"})
    assert not [n for n in result["notices"] if n["code"].startswith("runner.warm")]


# Requirement: The Claude Code audition can edit files on a small budget (spec: auditions)


def test_the_claude_code_actor_has_a_small_budget_read_tools_write_effects_and_no_expect(
    repo: Repo,
) -> None:
    _init(repo.path, _env(repo), audition={"runner": "claude-code"})
    lead = read(git_service(repo)).config["actors"]["lead"]
    assert lead == {
        "runner": "claude-code",
        "options": {"maxBudgetUsd": 1, "allowedTools": ["Read", "Glob", "Grep"]},
        "effects": {"write": ["**"]},
        "expect": [],
        "approvers": ["director"],
        "character": auditions.CHARACTER,
    }
    assert "workspace" not in lead
    assert "permissionMode" not in lead["options"]
    assert lead["character"].strip()


# Requirement: The scripted audition runs offline and checks its effect (spec: auditions)


def test_the_scripted_actor_writes_one_file_checks_it_and_has_no_character(repo: Repo) -> None:
    _init(repo.path, _env(repo), audition={"runner": "scripted"})
    lead = read(git_service(repo)).config["actors"]["lead"]
    assert lead["runner"] == "scripted"
    assert lead["expect"] == [auditions.FILE]
    assert lead["effects"] == {"write": [auditions.FILE]}
    steps = lead["options"]["script"]["steps"]
    assert [next(iter(step)) for step in steps] == ["event", "writeFile", "event"]
    assert steps[1]["writeFile"]["path"] == auditions.FILE
    assert steps[2]["event"]["status"] == "ok"
    assert "character" not in lead
    assert "workspace" not in lead
    assert not (repo.path / ".troupe" / "actors" / "lead.md").exists()


# Requirement: Init's audition runner is named with --runner


def test_an_unknown_runner_is_refused_naming_the_known_ones_and_nothing_is_made(
    repo: Repo,
) -> None:
    error = _refused(repo.path, _env(repo), audition={"runner": "gemini"})
    assert error.code == "runner.unknown"
    assert "gemini" in error.problem
    assert error.details["known"] == [
        "anthropic",
        "claude-code",
        "mistralrs",
        "ollama",
        "openai",
        "scripted",
    ]
    assert not (repo.path / ".troupe").exists()


@pytest.mark.parametrize("rehearse", [False, True], ids=["init", "rehearse"])
def test_a_runner_that_isnt_installed_is_refused_naming_its_extra_and_nothing_is_made(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, rehearse: bool
) -> None:
    """init: "A runner that isn't installed" (runner-extras design D8)."""
    absent = dataclasses.replace(
        interim.RUNNERS["scripted"], package="troupe_runner_not_installed", in_extra=True
    )
    monkeypatch.setitem(interim.RUNNERS, "example", absent)
    asked = {"audition": {"runner": "example"}} | ({"rehearse": True} if rehearse else {})
    error = _refused(repo.path, _env(repo), **asked)
    assert error.code == "runner.not-installed"
    assert error.details["extra"] == "example"
    assert "troupe-run[example]" in error.fix
    assert not (repo.path / ".troupe").exists()


def test_the_anthropic_runner_when_it_isnt_installed_is_refused_naming_its_extra(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    """init: "The Anthropic runner when it isn't installed"."""
    absent = dataclasses.replace(
        interim.RUNNERS["anthropic"], package="troupe_runner_not_installed"
    )
    monkeypatch.setitem(interim.RUNNERS, "anthropic", absent)
    error = _refused(repo.path, _env(repo), audition={"runner": "anthropic"})
    assert error.code == "runner.not-installed"
    assert error.details["extra"] == "anthropic"
    assert "troupe-run[anthropic]" in error.fix
    assert not (repo.path / ".troupe").exists()


@pytest.mark.parametrize("rehearse", [False, True], ids=["init", "rehearse"])
def test_the_ollama_runner_when_it_isnt_installed_is_refused_naming_its_extra(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, rehearse: bool
) -> None:
    """init: "The Ollama runner when it isn't installed" (ollama-library design D9)."""
    absent = dataclasses.replace(interim.RUNNERS["ollama"], package="troupe_runner_not_installed")
    monkeypatch.setitem(interim.RUNNERS, "ollama", absent)
    asked = {"audition": {"runner": "ollama"}} | ({"rehearse": True} if rehearse else {})
    error = _refused(repo.path, _env(repo), **asked)
    assert error.code == "runner.not-installed"
    assert error.details["extra"] == "ollama"
    assert "troupe-run[ollama]" in error.fix
    assert not (repo.path / ".troupe").exists()


def test_the_openai_runner_when_it_isnt_installed_is_refused_naming_its_extra(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    """init: "The OpenAI runner when it isn't installed"."""
    absent = dataclasses.replace(interim.RUNNERS["openai"], package="troupe_runner_not_installed")
    monkeypatch.setitem(interim.RUNNERS, "openai", absent)
    error = _refused(repo.path, _env(repo), audition={"runner": "openai"})
    assert error.code == "runner.not-installed"
    assert error.details["extra"] == "openai"
    assert "troupe-run[openai]" in error.fix
    assert not (repo.path / ".troupe").exists()


# Requirement: An audition needs an identity before it makes anything (spec: auditions)


def test_an_audition_with_no_identity_is_refused_and_makes_nothing(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(identity, "load_sources", lambda chain: [])
    error = _refused(repo.path, repo.env, audition={})
    assert error.code == "identity.unresolved"
    assert not (repo.path / ".troupe").exists()


def test_an_identity_override_that_isnt_valid_is_refused_and_makes_nothing(repo: Repo) -> None:
    error = _refused(repo.path, {**repo.env, "TROUPE_ACTOR": "ada"}, audition={})
    assert error.code == "identity.invalid-override"
    assert not (repo.path / ".troupe").exists()


# Requirement: Init's result carries its next steps as data (spec: client-protocol)


def test_the_steps_are_commit_allow_the_local_stage_then_perform(repo: Repo) -> None:
    result = _init(repo.path, _env(repo), audition={})
    assert result["steps"] == [
        {"kind": "commit", "paths": [".troupe"]},
        {"kind": "allow-local-stage", "variable": ALLOW_VARIABLE, "value": "true"},
        {
            "kind": "perform",
            "name": "review",
            "runner": "claude-code",
            "direction": auditions.DIRECTION,
        },
    ]


def test_the_perform_step_names_the_extra_of_a_runner_in_one(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    """client-protocol: "A runner in an extra" (runner-extras design D8)."""
    entry = dataclasses.replace(interim.RUNNERS["scripted"], in_extra=True)
    monkeypatch.setitem(interim.RUNNERS, "example", entry)
    monkeypatch.setitem(
        auditions.AUDITIONS,
        "example",
        lambda: {**auditions.AUDITIONS["scripted"](), "runner": "example"},
    )
    result = _init(repo.path, _env(repo), audition={"runner": "example"})
    [perform] = [step for step in result["steps"] if step["kind"] == "perform"]
    assert perform["extra"] == "example"


def test_the_perform_step_of_a_base_runner_has_no_extra(repo: Repo) -> None:
    result = _init(repo.path, _env(repo), audition={"runner": "scripted"})
    [perform] = [step for step in result["steps"] if step["kind"] == "perform"]
    assert "extra" not in perform


def test_no_local_stage_step_when_policy_already_allows_it(repo: Repo) -> None:
    result = _init(repo.path, _env(repo, **{ALLOW_VARIABLE: "true"}), audition={})
    assert [step["kind"] for step in result["steps"]] == ["commit", "perform"]


def test_a_malformed_policy_value_refuses_the_audition_and_makes_nothing(repo: Repo) -> None:
    error = _refused(repo.path, _env(repo, **{ALLOW_VARIABLE: "yes"}), audition={})
    assert error.code == "policy.invalid-value"
    assert not (repo.path / ".troupe").exists()


def test_a_malformed_compaction_policy_which_init_doesnt_read_doesnt_refuse_it(repo: Repo) -> None:
    result = _init(repo.path, _env(repo, TROUPE_POLICY_COMPACTION="sometimes"), audition={})
    assert [step["kind"] for step in result["steps"]] == ["commit", "allow-local-stage", "perform"]


def test_plain_init_has_no_perform_step(repo: Repo) -> None:
    result = _init(repo.path, _env(repo))
    assert all(step["kind"] != "perform" for step in result["steps"])


# Requirement: Init can be rehearsed


def test_a_rehearsed_audition_reports_its_files_and_entries_and_makes_nothing(
    repo: Repo,
) -> None:
    before = _tree(repo.path)
    result = _init(repo.path, _env(repo), audition={}, rehearse=True)
    assert result["rehearsed"] is True
    assert [f["path"] for f in result["files"]] == [
        ".troupe/.gitignore",
        ".troupe/.gitattributes",
        *AUDITION_FILES,
    ]
    assert {tuple(e["path"])[:2] for e in result["entries"]} == {
        ("actors", "lead"),
        ("actors", "reviewer"),
        ("flows", "review"),
    }
    assert result["flow"] == {"name": "review", "start": "lead", "steps": FLOW_STEPS}
    assert "change" not in result
    assert not (repo.path / ".troupe").exists()
    assert _tree(repo.path) == before


def test_rehearsing_where_a_theatre_exists_is_refused_with_theatre_exists(repo: Repo) -> None:
    _init(repo.path, _env(repo))
    error = _refused(repo.path, _env(repo), rehearse=True)
    assert error.code == "theatre.exists"


# A failure part-way leaves nothing that blocks trying again (design D2)


def test_a_failed_record_removes_the_theatre_it_made_so_init_can_run_again(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    def failing(*args: object, **kwargs: object) -> None:
        raise OSError("simulated: the disk is full")

    monkeypatch.setattr(init, "record_change", failing)
    with pytest.raises(OSError, match="simulated"):
        asyncio.run(call("init", {"audition": {}}, Session(theatre=repo.path, env=_env(repo))))
    assert not (repo.path / ".troupe").exists()
    monkeypatch.undo()
    _init(repo.path, _env(repo), audition={})
    assert (repo.path / ".troupe" / "actors" / "lead.yaml").is_file()


def test_the_character_file_is_the_characters_text_byte_for_byte(repo: Repo) -> None:
    _init(repo.path, _env(repo), audition={})
    written = (repo.path / ".troupe" / "actors" / "lead.md").read_bytes()
    assert hashlib.sha256(written).digest() == hashlib.sha256(auditions.CHARACTER.encode()).digest()


# Requirement: Init is a protocol command (spec: client-protocol)


def test_an_init_request_that_names_a_path_is_refused_naming_the_field(repo: Repo) -> None:
    error = _refused(repo.path, _env(repo), path="/elsewhere")
    assert error.code == "client.invalid-request"
    assert "path" in error.problem
    assert not (repo.path / ".troupe").exists()


# Requirement: Every audition's actor waits for a person (spec: auditions; manual-gates decision 8)


def test_the_auditions_actor_file_holds_its_approvers(repo: Repo) -> None:
    _init(repo.path, _env(repo), audition={"runner": "scripted"})
    text = (repo.path / ".troupe" / "actors" / "lead.yaml").read_text(encoding="utf-8")
    assert "approvers:\n  - director\n" in text
    assert read(git_service(repo)).config["actors"]["lead"]["approvers"] == ["director"]
