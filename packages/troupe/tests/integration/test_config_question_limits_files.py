"""A question's time limit through config's commands, files and merges: setting the theatre's limit,
and the check that a limit taking the recommendation has one, both ways, swept from a hand edit and
across a git merge (spec: question-limits, "A limit that takes a recommendation needs one"; config,
"The theatre sets a question's default time limit"; question-timeouts design D3)."""

import io
import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from flowmaps import as_map
from gitrepo import AUTHOR, Repo
from runtesting import ADA, theatre
from storetesting import git_service
from troupe.cli import main
from troupe.core.config import aggregate

ASK: dict[str, Any] = {
    "tool": "ask",
    "timeout": "1h",
    "with": {
        "headline": "Ship the writer's change to reviewers?",
        "synopsis": "writer changed the CLI's flags; see the diff.",
        "answer": {"type": "yes-no"},
    },
}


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


def _versions(repo: Repo) -> int:
    return len(git_service(repo).history(aggregate.STREAM))


def _set_flow(steps: list[dict[str, Any]]) -> tuple[int, str, str]:
    return cli("config", "set", f"flows.review={json.dumps(as_map(steps))}")


def test_setting_the_theatres_limit_records_it_and_writes_the_theatres_file(repo: Repo) -> None:
    code, _, err = cli("config", "set", "theatre.questions.timeout=2d")
    assert code == 0, err
    code, _, err = cli("config", "set", "theatre.questions.onTimeout=fail")
    assert code == 0, err
    assert _config()["value"]["theatre"] == {"questions": {"timeout": "2d", "onTimeout": "fail"}}
    text = (repo.path / ".troupe" / "theatre.yaml").read_text(encoding="utf-8")
    assert "timeout: 2d" in text
    assert "onTimeout: fail" in text


def test_a_theatre_timeout_of_zero_is_refused_naming_it_and_nothing_is_recorded(
    repo: Repo,
) -> None:
    before = _versions(repo)
    code, _, err = cli("config", "set", "theatre.questions.timeout=0s")
    assert code != 0
    assert "theatre.questions.timeout" in err
    assert "isn't longer than zero" in err
    assert _versions(repo) == before


def test_the_theatres_on_timeout_leaving_a_step_with_nothing_to_take_is_refused(
    repo: Repo,
) -> None:
    code, _, err = _set_flow([ASK])
    assert code == 0, err
    before = _versions(repo)
    code, _, err = cli("config", "set", "theatre.questions.onTimeout=recommendation")
    assert code != 0
    assert "flows.review.steps" in err
    assert "takes the recommendation" in err
    assert "theatre.questions.onTimeout" in err
    assert _versions(repo) == before
    assert "theatre" not in _config()["value"]


def test_a_flow_set_under_the_theatres_settings_is_refused_naming_both(repo: Repo) -> None:
    assert cli("config", "set", "theatre.questions.timeout=1h")[0] == 0
    assert cli("config", "set", "theatre.questions.onTimeout=recommendation")[0] == 0
    before = _versions(repo)
    bare = {key: value for key, value in ASK.items() if key != "timeout"}
    code, _, err = _set_flow([bare])
    assert code != 0
    assert "theatre.questions.timeout and theatre.questions.onTimeout" in err
    assert _versions(repo) == before


def test_a_hand_edit_of_the_theatres_file_leaving_such_a_step_is_refused_and_config_kept(
    repo: Repo,
) -> None:
    assert _set_flow([ASK])[0] == 0
    assert cli("config", "set", "theatre.questions.onTimeout=fail")[0] == 0
    before = _versions(repo)
    path = repo.path / ".troupe" / "theatre.yaml"
    path.write_text(
        path.read_text(encoding="utf-8").replace("onTimeout: fail", "onTimeout: recommendation"),
        encoding="utf-8",
    )
    code, _, err = cli("config", "get", "--json")
    assert code != 0
    assert "takes the recommendation" in err
    assert _versions(repo) == before


def test_one_branch_setting_the_theatre_and_another_the_flow_merge_into_a_conflict(
    repo: Repo,
) -> None:
    assert _set_flow([{**ASK, "timeout": "never"}])[0] == 0
    repo.commit_all("base")
    repo.git("switch", "-q", "-c", "feature")
    assert cli("config", "set", "theatre.questions.timeout=1h")[0] == 0
    assert cli("config", "set", "theatre.questions.onTimeout=recommendation")[0] == 0
    repo.commit_all("feature")
    repo.git("switch", "-q", "main")
    bare = {key: value for key, value in ASK.items() if key != "timeout"}
    code, _, err = _set_flow([bare])
    assert code == 0, err
    repo.commit_all("main")
    subprocess.run(
        ["git", "merge", "-q", "--no-edit", "feature"],  # noqa: S607 - git from the test's PATH
        cwd=repo.path,
        env={**repo.env, **AUTHOR},
        capture_output=True,
        check=False,
    )
    [conflict] = _config()["conflicts"]
    assert conflict["paths"] == [["flows", "review"]]
    assert "takes the recommendation" in conflict["rule"]
    assert "theatre.questions.timeout and theatre.questions.onTimeout" in conflict["rule"]
