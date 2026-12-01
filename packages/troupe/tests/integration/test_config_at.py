"""Config as at a recorded version: the config a waiting flow's later steps run with, whatever
changed since its performance started (spec: flows, "Approving a waiting flow carries it on";
actor-sequences design D7)."""

from pathlib import Path
from typing import Any

import pytest

from configtesting import TESTER, branched, config_of, merged_feature, on, set_config
from gitrepo import Repo, make_repo
from storetesting import git_service
from troupe.core.config.stream import config_at
from troupe.core.errors import TroupeError

CHARACTER = ["actors", "tester", "character"]
OPTIONS = ["actors", "tester", "options"]


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    repo = make_repo(tmp_path)
    branched(repo, [(["actors", "tester"], TESTER)])
    return repo


def _value(config: dict[str, Any], path: list[str]) -> object:
    node: Any = config
    for key in path:
        node = node[key]
    return node


def test_an_actors_options_read_at_an_earlier_version_are_as_they_were_then(repo: Repo) -> None:
    set_config(repo, [(OPTIONS, {"script": {"steps": [{"exit": 0}]}})])
    then = config_of(repo)
    set_config(repo, [(OPTIONS, {"script": {"steps": [{"exit": 1}]}})])
    assert _value(config_of(repo).config, OPTIONS) == {"script": {"steps": [{"exit": 1}]}}
    at = config_at(git_service(repo), then.heads)
    assert _value(at.config, OPTIONS) == {"script": {"steps": [{"exit": 0}]}}
    assert at.heads == then.heads
    assert at.config == then.config


def test_a_version_after_a_merge_holds_both_branches_and_not_what_came_later(repo: Repo) -> None:
    on(repo, "feature", [(CHARACTER, "From feature.")])
    on(repo, "main", [(OPTIONS, {"script": {"steps": [{"exit": 0}]}})])
    then = merged_feature(repo)
    assert len(then.heads) == 2
    set_config(repo, [(CHARACTER, "Later.")])
    at = config_at(git_service(repo), then.heads)
    assert at.heads == then.heads
    assert at.config == then.config
    assert _value(at.config, CHARACTER) == "From feature."


def test_a_version_the_stream_doesnt_hold_is_refused_naming_it(repo: Repo) -> None:
    gone = "sha256:" + "0" * 64
    known = config_of(repo).heads
    with pytest.raises(TroupeError) as refused:
        config_at(git_service(repo), (*known, gone))
    assert refused.value.code == "config.version-unknown"
    assert refused.value.details == {"heads": [*known, gone], "missing": [gone]}
