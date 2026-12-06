"""The interim runner table (perform-status-logs design D4): a name is the only way to a runner.

Its tests that start a process, open a socket or use a git theatre are in
integration/test_interim_integration.py."""

import dataclasses
from collections.abc import Callable

import pytest

from troupe.core import interim, schemas
from troupe.core.errors import TroupeError
from troupe.core.interim import RUNNERS, Runner, runner_command


def test_an_unknown_runner_fails_naming_the_runners_troupe_knows() -> None:
    with pytest.raises(TroupeError) as caught:
        runner_command("claude")
    assert caught.value.code == "runner.unknown"
    assert "'claude'" in caught.value.problem
    assert caught.value.details == {"runner": "claude", "known": sorted(RUNNERS)}
    assert "scripted" in caught.value.fix


def test_claude_code_resolves_to_the_claude_code_runners_module() -> None:
    assert list(runner_command("claude-code"))[1:] == ["-m", "troupe_runner_claude_code"]


def test_ollama_resolves_to_the_ollama_runners_module_given_no_variables() -> None:
    assert list(runner_command("ollama"))[1:] == ["-m", "troupe_runner_ollama"]
    assert RUNNERS["ollama"].environment == ()


def test_an_unknown_runner_is_refused_naming_every_runner_troupe_ships() -> None:
    with pytest.raises(TroupeError) as caught:
        runner_command("codex")
    assert caught.value.details == {
        "runner": "codex",
        "known": [
            "anthropic",
            "claude-code",
            "mistralrs",
            "ollama",
            "openai",
            "scripted",
        ],
    }
    assert "anthropic, claude-code, mistralrs, ollama, openai, scripted" in caught.value.fix


def test_openai_resolves_to_its_module_requiring_a_runtime_and_naming_no_credential() -> None:
    assert list(runner_command("openai"))[1:] == ["-m", "troupe_runner_openai"]
    assert RUNNERS["openai"].runtime == "required"
    assert set(RUNNERS["openai"].environment) == {
        "HTTPS_PROXY",
        "HTTP_PROXY",
        "NO_PROXY",
        "https_proxy",
        "http_proxy",
        "no_proxy",
        "SSL_CERT_FILE",
        "SSL_CERT_DIR",
    }


def test_what_each_runner_takes_as_a_runtime() -> None:
    assert {name: runner.runtime for name, runner in RUNNERS.items()} == {
        "anthropic": "required",
        "claude-code": "none",
        "mistralrs": "required",
        "ollama": "required",
        "openai": "required",
        "scripted": "optional",
    }


# A runner troupe knows whose package isn't installed is refused, naming the extra that installs
# it (spec: runs, protocol; runner-extras design D5, D6).


def absent(*, in_extra: bool) -> Runner:
    """The scripted runner's entry, with a package that isn't installed anywhere."""
    return dataclasses.replace(
        RUNNERS["scripted"], package="troupe_runner_absent", in_extra=in_extra
    )


def test_only_the_anthropic_mistralrs_ollama_and_openai_runners_come_as_extras() -> None:
    """anthropic depends on the anthropic package, mistralrs on mistral.rs's package, ollama on
    httpx2 (#332) and openai on the openai package (#331), so each is troupe-run's extra of its
    name; every other shipped runner depends only on the SDK, now that the LM Studio runner is gone
    (#414, #415, #413)."""
    assert {name: entry.in_extra for name, entry in RUNNERS.items()} == {
        name: name in ("anthropic", "mistralrs", "ollama", "openai") for name in RUNNERS
    }


def test_perform_gives_the_openai_runner_no_openai_variable_from_its_environment() -> None:
    # The variables the openai package would read never reach the runner (openai-library D2).
    source = {
        "OPENAI_API_KEY": "sk-canary-0123456789",
        "OPENAI_BASE_URL": "https://elsewhere.example/v1",
        "OPENAI_CUSTOM_HEADERS": "X-Leak: yes",
        "OPENAI_LOG": "debug",
        "HTTPS_PROXY": "http://proxy.example:3128",
    }
    assert interim.runner_environment("openai", source) == {
        "HTTPS_PROXY": "http://proxy.example:3128"
    }


def test_perform_gives_the_anthropic_runner_no_anthropic_variable_from_its_environment() -> None:
    # Task 13.1: the variables the anthropic package would read never reach the runner.
    source = {
        "ANTHROPIC_API_KEY": "sk-ant-canary-0123456789",
        "ANTHROPIC_BASE_URL": "https://elsewhere.example",
        "ANTHROPIC_CUSTOM_HEADERS": "X-Leak: yes",
        "HTTPS_PROXY": "http://proxy.example:3128",
    }
    assert interim.runner_environment("anthropic", source) == {
        "HTTPS_PROXY": "http://proxy.example:3128"
    }


def test_anthropic_resolves_to_its_module_requiring_a_runtime_with_only_the_proxy_variables() -> (
    None
):
    """No ANTHROPIC_* variable reaches it: the anthropic package would read them (anthropic-runner
    design D3, D4)."""
    assert list(runner_command("anthropic"))[1:] == ["-m", "troupe_runner_anthropic"]
    assert RUNNERS["anthropic"].runtime == "required"
    assert RUNNERS["anthropic"].environment == RUNNERS["openai"].environment
    assert not any(name.startswith("ANTHROPIC_") for name in RUNNERS["anthropic"].environment)


def test_the_removed_lm_studio_runner_is_refused_as_unknown() -> None:
    # The runner table no longer has it (remove-lm-studio).
    with pytest.raises(TroupeError) as caught:
        runner_command("lm-studio")
    assert caught.value.code == "runner.unknown"
    assert caught.value.details["runner"] == "lm-studio"


def test_mistralrs_resolves_to_its_module_in_an_extra_requiring_the_in_process_runtime() -> None:
    assert list(runner_command("mistralrs"))[1:] == ["-m", "troupe_runner_mistralrs"]
    entry = RUNNERS["mistralrs"]
    assert entry.runtime == "required"
    assert entry.environment == ()
    assert entry.in_extra
    assert entry.fit == interim.RuntimeFit(credential=False, endpoint="none", built_in="mistralrs")


def test_mistralrs_not_installed_is_refused_naming_its_extra(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(RUNNERS, "mistralrs", absent(in_extra=True))
    with pytest.raises(TroupeError) as caught:
        interim.installed_runner("mistralrs")
    assert caught.value.code == "runner.not-installed"
    assert caught.value.details["extra"] == "mistralrs"
    assert "troupe-run[mistralrs]" in caught.value.fix


@pytest.mark.parametrize(
    "use",
    [runner_command, interim.options_schema, interim.options_validator, interim.installed_runner],
    ids=["runner_command", "options_schema", "options_validator", "installed_runner"],
)
def test_a_runner_in_an_extra_that_isnt_installed_is_refused_naming_the_extra(
    monkeypatch: pytest.MonkeyPatch, use: Callable[[str], object]
) -> None:
    monkeypatch.setitem(RUNNERS, "example", absent(in_extra=True))
    with pytest.raises(TroupeError) as caught:
        use("example")
    assert caught.value.code == "runner.not-installed"
    assert caught.value.details == {
        "runner": "example",
        "package": "troupe_runner_absent",
        "extra": "example",
    }
    assert "'example'" in caught.value.problem
    assert "troupe-run[example]" in caught.value.fix
    assert schemas.INSTALL_PAGE in caught.value.fix


def test_a_base_runner_that_isnt_installed_is_refused_with_no_extra() -> None:
    with pytest.MonkeyPatch.context() as patch:
        patch.setitem(RUNNERS, "scripted", absent(in_extra=False))
        with pytest.raises(TroupeError) as caught:
            runner_command("scripted")
    assert caught.value.code == "runner.not-installed"
    assert caught.value.details == {"runner": "scripted", "package": "troupe_runner_absent"}
    assert schemas.INSTALL_PAGE in caught.value.fix
    assert "uv sync" in caught.value.fix
    assert "troupe-run[" not in caught.value.fix
    assert "brings every runner" not in caught.value.fix


def test_an_installed_runner_is_found_without_importing_it() -> None:
    entry = interim.installed_runner("scripted")
    assert entry is RUNNERS["scripted"]


def test_an_unknown_source_is_refused_listing_every_known_source_in_its_exact_words(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A second known source, so the list's separator shows.
    monkeypatch.setitem(
        interim.SOURCES, "gitea", interim.SourcePlugin(command=("gitea",), package="gitea")
    )
    with pytest.raises(TroupeError) as caught:
        interim.source("gitlab")
    assert caught.value.code == "source.unknown"
    assert caught.value.problem == (
        "troupe doesn't know a source named 'gitlab' (it knows: gitea, github)."
    )
    assert caught.value.fix == (
        "Use one of: gitea, github. Until plugins are named in config (#38), these are the only "
        "sources troupe can start."
    )
    assert caught.value.details == {"source": "gitlab", "known": ["gitea", "github"]}
