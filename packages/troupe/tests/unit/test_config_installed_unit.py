"""The config rules given the runners installed here, as a config decision is (config-decider
design D6): they don't look for a runner's package to tell whether it's installed, and refuse or
leave options unchecked as the set says. An installed runner's options schema is still loaded from
its package: the rules are code, not state."""

import pytest

from troupe.core import interim
from troupe.core.config import kinds
from troupe.core.errors import TroupeError

ACTOR = {
    "runner": "claude-code",
    "options": {"not-an-option": 1},
    "expect": ["out/hello.txt"],
    "effects": {"write": ["out/**"]},
}
CONFIG = {"actors": {"tester": ACTOR}}


@pytest.fixture
def no_metadata(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(name: str) -> bool:
        raise AssertionError(f"read package metadata for {name}")

    monkeypatch.setattr(interim, "installed", fail)


@pytest.mark.usefixtures("no_metadata")
def test_a_touched_actor_whose_runner_isnt_in_the_set_is_refused_not_installed() -> None:
    with pytest.raises(TroupeError) as caught:
        kinds.check(CONFIG, {"tester"}, installed=frozenset())
    assert caught.value.code == "runner.not-installed"
    assert caught.value.details["path"] == ["actors", "tester", "runner"]
    assert caught.value.problem.startswith("actors.tester.runner: ")


@pytest.mark.usefixtures("no_metadata")
def test_an_untouched_actor_whose_runner_isnt_in_the_set_has_its_options_left_unchecked() -> None:
    kinds.check(CONFIG, (), installed=frozenset())


def test_an_actor_whose_runner_is_in_the_set_has_its_options_checked() -> None:
    with pytest.raises(TroupeError) as caught:
        kinds.check(CONFIG, (), installed=frozenset({"claude-code"}))
    assert caught.value.code == "config.invalid"
    assert caught.value.details["path"][:3] == ["actors", "tester", "options"]


def test_the_error_names_the_extra_that_installs_the_runner() -> None:
    error = interim.not_installed("claude-code")
    assert error.code == "runner.not-installed"
    assert error.details["runner"] == "claude-code"
    assert error.details["package"] == interim.RUNNERS["claude-code"].package
