"""What a rehearsed tool step shows it would resolve as it starts, in-process: an ask's role and
time limit, a wait-for's time limit, source, endpoint, credential and repository, and the notice a
wait-for would fail or pause with, never asking the source or gh (spec: questions, "A rehearsed ask
shows its role and time limit"; spec: wait-for, "A rehearsed wait-for shows what it would ask, and
asks nothing", "A rehearsed wait-for shows the notice its start would carry"; rehearse-every-cue
design D1-D3, D5)."""

from pathlib import Path
from typing import Any

import pytest

from resumetesting import QUESTION, Theatre, files_theatre
from runtesting import INIT, OK, script
from troupe.core import sources
from troupe.core.client import messages as m
from troupe.core.runs.perform import perform
from troupe_vcs_files import FilesAdapter

REMOTE = "https://github.com/troupe-run/troupe.git"
PR_12: dict[str, Any] = {
    "tool": "wait-for",
    "with": {"source": "github", "pr": 12, "transition": "merged"},
}


@pytest.fixture
def theatre(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Theatre:
    def no_gh(host: str, env: object) -> str | None:
        raise AssertionError(f"gh was asked for {host}'s token")

    monkeypatch.setattr(sources, "run_gh", no_gh)
    return files_theatre(tmp_path, monkeypatch)


@pytest.fixture
def origin(monkeypatch: pytest.MonkeyPatch) -> None:
    """The theatre's origin remote, with user info troupe takes out."""

    def remote_url(self: FilesAdapter, name: str) -> str | None:
        return "https://ada:secret@github.com/troupe-run/troupe.git" if name == "origin" else None

    monkeypatch.setattr(FilesAdapter, "remote_url", remote_url)


def _steps(theatre: Theatre, steps: list[dict[str, Any]], **asked: Any) -> list[dict[str, Any]]:  # noqa: ANN401
    """Each step of the flow ``steps`` as its rehearsal shows it."""
    theatre.flow("cues", steps)
    request = m.PerformRequest.from_data({"actor": "cues", "rehearse": True, **asked})
    result = theatre.call(perform, request)
    assert isinstance(result, m.PerformResult)
    assert result.rehearsal is not None
    return [step.to_data() for step in result.rehearsal.steps or []]


def _one(theatre: Theatre, step: dict[str, Any], **asked: Any) -> dict[str, Any]:  # noqa: ANN401
    [shown] = _steps(theatre, [step], **asked)
    return shown


def test_an_ask_with_no_to_and_no_limit_goes_to_director_by_default(theatre: Theatre) -> None:
    shown = _one(theatre, {"tool": "ask", "with": QUESTION})
    assert shown["to"] == {"role": "director", "source": "default"}
    assert "timeout" not in shown
    assert "source" not in shown


def test_an_asks_own_to_is_the_steps(theatre: Theatre) -> None:
    shown = _one(theatre, {"tool": "ask", "with": {**QUESTION, "to": "director"}})
    assert shown["to"] == {"role": "director", "source": "step"}


def test_an_ask_takes_the_theatres_to_and_limit(theatre: Theatre) -> None:
    theatre.configure(
        ["theatre", "questions"],
        {"to": "director", "timeout": "10m", "onTimeout": "recommendation"},
    )
    shown = _one(theatre, {"tool": "ask", "with": QUESTION})
    assert shown["to"] == {"role": "director", "source": "theatre"}
    assert shown["timeout"] == {
        "timeout": 600,
        "timeoutSource": "theatre",
        "onTimeout": "recommendation",
        "onTimeoutSource": "theatre",
    }


def test_an_asks_own_timeout_fails_the_step_by_default(theatre: Theatre) -> None:
    shown = _one(theatre, {"tool": "ask", "timeout": "2h", "with": QUESTION})
    assert shown["timeout"] == {
        "timeout": 7200,
        "timeoutSource": "step",
        "onTimeout": "fail",
        "onTimeoutSource": "default",
    }


@pytest.mark.usefixtures("origin")
def test_a_wait_for_shows_its_source_endpoint_credential_and_the_origin_remote(
    theatre: Theatre,
) -> None:
    shown = _one(theatre, PR_12)
    assert shown["source"] == {
        "name": "github",
        "endpoint": {"value": "https://api.github.com", "source": "default"},
        "credential": {
            "env": {"value": "GITHUB_TOKEN", "source": "default"},
            "set": False,
            "login": {"value": "gh", "source": "default"},
        },
        "repository": {"value": REMOTE, "source": "remote"},
    }
    assert "to" not in shown
    assert "timeout" not in shown


def test_a_wait_for_naming_its_repo_needs_no_remote(theatre: Theatre) -> None:
    step = {**PR_12, "with": {**PR_12["with"], "repo": "troupe-run/website"}}
    shown = _one(theatre, step)
    assert shown["source"]["repository"] == {"value": "troupe-run/website", "source": "step"}
    assert "notice" not in shown["source"]


@pytest.mark.usefixtures("origin")
def test_a_wait_fors_limit_comes_from_its_step_or_the_theatre(theatre: Theatre) -> None:
    theatre.configure(["theatre", "waitFor"], {"timeout": "1h"})
    [own, theatres] = _steps(theatre, [{**PR_12, "timeout": "2d"}, PR_12])
    assert own["timeout"] == {
        "timeout": 172800,
        "timeoutSource": "step",
        "onTimeout": "fail",
        "onTimeoutSource": "default",
    }
    assert theatres["timeout"]["timeoutSource"] == "theatre"


def test_a_wait_for_with_no_repository_to_ask_about_would_fail(theatre: Theatre) -> None:
    source = _one(theatre, PR_12)["source"]
    assert "repository" not in source
    notice = source["notice"]
    assert notice["would"] == "fail"
    assert notice["notice"]["code"] == "wait-for.no-such-pr"
    assert notice["notice"]["details"] == {
        "source": "github",
        "pr": 12,
        "error": "source.no-remote",
    }
    assert "origin remote" in notice["notice"]["problem"]


@pytest.mark.usefixtures("origin")
def test_a_malformed_endpoint_variable_would_pause_the_step_unchecked(theatre: Theatre) -> None:
    theatre.env["TROUPE_SOURCE_GITHUB_ENDPOINT"] = "not a url"
    source = _one(theatre, PR_12)["source"]
    assert source["notice"]["would"] == "pause"
    assert source["notice"]["notice"]["code"] == "wait-for.not-checked"
    assert source["notice"]["notice"]["details"]["error"] == "source.invalid-value"
    assert "not a url" not in str(source)
    assert set(source) == {"name", "notice"}


@pytest.mark.usefixtures("origin")
def test_a_malformed_credential_would_pause_the_step_and_is_never_shown(theatre: Theatre) -> None:
    theatre.env["GITHUB_TOKEN"] = "has a space in it"  # noqa: S105 - a malformed stand-in
    source = _one(theatre, PR_12)["source"]
    assert source["credential"]["set"] is True
    assert source["notice"]["would"] == "pause"
    assert source["notice"]["notice"]["details"]["error"] == "source.credential-invalid"
    assert "has a space" not in str(source)


@pytest.mark.usefixtures("origin")
def test_a_well_formed_credential_is_shown_set_and_never_its_value(theatre: Theatre) -> None:
    token = "ghp_" + "t" * 36
    theatre.env["GITHUB_TOKEN"] = token
    source = _one(theatre, PR_12)["source"]
    assert source["credential"]["set"] is True
    assert "notice" not in source
    assert token not in str(source)


@pytest.mark.usefixtures("origin")
def test_a_credential_variable_the_environment_names_is_shown_by_what_named_it(
    theatre: Theatre,
) -> None:
    theatre.env["TROUPE_SOURCE_GITHUB_CREDENTIAL_ENV"] = "MY_TOKEN"
    source = _one(theatre, PR_12)["source"]
    assert source["credential"]["env"] == {
        "namedBy": "TROUPE_SOURCE_GITHUB_CREDENTIAL_ENV",
        "source": "env",
    }
    assert "MY_TOKEN" not in str(source)


def test_a_wait_for_whose_pr_an_earlier_step_gives_shows_no_notice_it_cant_make(
    theatre: Theatre,
) -> None:
    """The pull request's number is resolved only when the step starts, so with no origin remote
    the notice the step would carry can't be made yet: the rest is shown, and the reference."""
    theatre.configure(
        ["actors", "opener"],
        {
            "runner": "scripted",
            "options": script(INIT, OK),
            "workspace": "worktree",
            "effects": {"write": ["**"]},
            "expect": [],
            "outputs": {"pr": {"type": "number", "precision": 0, "min": 1}},
        },
    )
    step = {**PR_12, "with": {**PR_12["with"], "pr": {"step": "open", "output": "pr"}}}
    [_, shown] = _steps(theatre, [{"id": "open", "actor": "opener"}, step])
    assert shown["references"] == {"pr": {"step": "open", "output": "pr"}}
    assert set(shown["source"]) == {"name", "endpoint", "credential"}


def test_a_tool_steps_id_is_shown(theatre: Theatre) -> None:
    shown = _one(theatre, {"id": "pause", "tool": "wait", "with": {"for": "1m"}})
    assert shown["step"] == "pause"
    assert set(shown) == {"tool", "step", "exits"}
    ends = {"ends": "failed"}
    assert shown["exits"] == {"done": {"lands": True}, "failed": ends, "timeout": ends}


def test_an_ask_with_the_theatres_to_and_its_own_timeout_shows_each_source(
    theatre: Theatre,
) -> None:
    theatre.configure(["theatre", "questions"], {"to": "director"})
    shown = _one(theatre, {"tool": "ask", "timeout": "2h", "with": QUESTION})
    assert shown["to"] == {"role": "director", "source": "theatre"}
    assert shown["timeout"] == {
        "timeout": 7200,
        "timeoutSource": "step",
        "onTimeout": "fail",
        "onTimeoutSource": "default",
    }


def test_a_wait_shows_no_time_limit_even_where_the_theatre_sets_one_for_questions(
    theatre: Theatre,
) -> None:
    theatre.configure(["theatre", "questions"], {"timeout": "10m"})
    theatre.configure(["theatre", "waitFor"], {"timeout": "1h"})
    shown = _one(theatre, {"tool": "wait", "with": {"for": "1m"}})
    assert set(shown) == {"tool", "step", "exits"}


def test_a_repo_an_earlier_step_gives_isnt_taken_from_the_origin_remote(theatre: Theatre) -> None:
    """With no origin remote, a wait-for that names no repo would fail: one whose repo an earlier
    step gives isn't such a step, so it shows no repository and no notice."""
    theatre.configure(
        ["actors", "opener"],
        {
            "runner": "scripted",
            "options": script(INIT, OK),
            "workspace": "worktree",
            "effects": {"write": ["**"]},
            "expect": [],
            "outputs": {"repo": {"type": "text"}},
        },
    )
    step = {**PR_12, "with": {**PR_12["with"], "repo": {"step": "open", "output": "repo"}}}
    [_, shown] = _steps(theatre, [{"id": "open", "actor": "opener"}, step])
    assert shown["references"] == {"repo": {"step": "open", "output": "repo"}}
    assert set(shown["source"]) == {"name", "endpoint", "credential"}
