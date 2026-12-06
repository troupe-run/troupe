"""Resolving a source, finding its credential, and the default repository (spec: sources;
signal-sources design D7 to D9). ``gh`` is faked: each test passes the callable troupe would run."""

from collections.abc import Mapping
from typing import Any

import pytest

from troupe.core import defaults, interim, sources
from troupe.core.errors import TroupeError
from troupe.platform.errors import ProcessTimeoutError

TOKEN = "ghp_0123456789abcdefTOKEN"  # noqa: S105 - a stand-in, not a secret
GHE = "https://ghe.example.com/api/v3"


class FakeGh:
    """Stands in for ``gh auth token``: records each host it's asked about, and prints ``printed``
    (None: not installed, or not logged in)."""

    def __init__(self, printed: str | None = None, *, times_out: bool = False) -> None:
        self.printed = printed
        self.times_out = times_out
        self.asked: list[str] = []

    def __call__(self, host: str, env: Mapping[str, str]) -> str | None:
        self.asked.append(host)
        if self.times_out:
            raise ProcessTimeoutError("gh auth token", 10.0, b"", b"")
        return self.printed


def _resolve(config: dict[str, Any] | None = None, **env: str) -> sources.Resolved:
    return sources.resolve("github", config or {}, env)


def _refusal(error: pytest.ExceptionInfo[TroupeError]) -> str:
    return f"{error.value.problem} {error.value.fix} {error.value.details}"


# Requirement: troupe has a built-in GitHub source


def test_a_theatre_with_no_sources_config_has_the_built_in_github_source() -> None:
    resolved = _resolve()
    assert resolved.endpoint == sources.Sourced("https://api.github.com", "default")
    assert resolved.credential_env == sources.Sourced("GITHUB_TOKEN", "default")
    assert resolved.credential_login == sources.Sourced("gh", "default")


# Requirement: Theatre config overrides the built-in field by field


def test_the_theatre_overrides_only_the_endpoint_it_sets() -> None:
    resolved = _resolve({"sources": {"github": {"endpoint": GHE}}})
    assert resolved.endpoint == sources.Sourced(GHE, "theatre")
    assert resolved.credential_env == sources.Sourced("GITHUB_TOKEN", "default")
    assert resolved.credential_login == sources.Sourced("gh", "default")


def test_the_theatre_overrides_the_credential_variable_on_its_own() -> None:
    resolved = _resolve({"sources": {"github": {"credential": {"env": "GHE_TOKEN"}}}})
    assert resolved.credential_env == sources.Sourced("GHE_TOKEN", "theatre")
    assert resolved.credential_login == sources.Sourced("gh", "default")


# Requirement: The person's environment overrides a source's values


def test_the_environment_overrides_the_theatres_endpoint() -> None:
    resolved = _resolve(
        {"sources": {"github": {"endpoint": GHE}}},
        TROUPE_SOURCE_GITHUB_ENDPOINT="https://ghe.example/api/v3",
    )
    assert resolved.endpoint == sources.Sourced("https://ghe.example/api/v3", "env")


def test_the_environment_overrides_each_credential_field() -> None:
    resolved = _resolve(
        TROUPE_SOURCE_GITHUB_CREDENTIAL_ENV="MY_TOKEN", TROUPE_SOURCE_GITHUB_CREDENTIAL_LOGIN="gh"
    )
    assert resolved.credential_env == sources.Sourced("MY_TOKEN", "env")
    assert resolved.credential_login == sources.Sourced("gh", "env")


def test_an_empty_variable_counts_as_unset() -> None:
    resolved = _resolve(TROUPE_SOURCE_GITHUB_ENDPOINT="")
    assert resolved.endpoint == sources.Sourced("https://api.github.com", "default")


def test_the_variables_name_puts_the_source_in_capitals_with_underscores() -> None:
    assert sources.env_name("ghe-east", "endpoint") == "TROUPE_SOURCE_GHE_EAST_ENDPOINT"


# Requirement: A malformed source variable is an error


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("ENDPOINT", "ghe.example.com"),
        ("ENDPOINT", "https://user:pw@ghe.example.com"),
        ("CREDENTIAL_ENV", "TROUPE_SECRET"),
        ("CREDENTIAL_ENV", "1TOKEN"),
        ("CREDENTIAL_LOGIN", "glab"),
    ],
)
def test_a_malformed_variable_is_refused_naming_it_and_never_its_value(
    field: str, value: str
) -> None:
    variable = f"TROUPE_SOURCE_GITHUB_{field}"
    with pytest.raises(TroupeError) as error:
        sources.resolve("github", {}, {variable: value})
    assert error.value.code == "source.invalid-value"
    assert variable in error.value.problem
    assert value not in _refusal(error)


# Requirement: A source troupe doesn't know is refused


def test_resolving_a_source_troupe_doesnt_know_is_refused_naming_github() -> None:
    with pytest.raises(TroupeError) as error:
        sources.resolve("gitlab", {}, {})
    assert error.value.code == "source.unknown"
    assert "github" in error.value.problem


def test_an_unknown_source_is_refused_before_its_variables_are_read() -> None:
    with pytest.raises(TroupeError) as error:
        sources.resolve("gitlab", {}, {"TROUPE_SOURCE_GITLAB_ENDPOINT": "not a url"})
    assert error.value.code == "source.unknown"


# Requirement: A source's credential is read from its reference when it's used


def test_the_variable_is_used_and_gh_isnt_asked() -> None:
    gh = FakeGh(TOKEN + "-from-gh\n")
    assert sources.credential(_resolve(), {"GITHUB_TOKEN": TOKEN}, gh) == TOKEN
    assert gh.asked == []


def test_only_gh_is_logged_in_so_its_token_is_used_for_github_com() -> None:
    gh = FakeGh(TOKEN + "\n")
    assert sources.credential(_resolve(), {}, gh) == TOKEN
    assert gh.asked == ["github.com"]


def test_an_empty_variable_falls_through_to_gh() -> None:
    gh = FakeGh(TOKEN + "\n")
    assert sources.credential(_resolve(), {"GITHUB_TOKEN": ""}, gh) == TOKEN


def test_gh_is_asked_for_the_enterprise_endpoints_own_host() -> None:
    gh = FakeGh(TOKEN + "\r\n")
    resolved = _resolve({"sources": {"github": {"endpoint": GHE}}})
    assert sources.credential(resolved, {}, gh) == TOKEN
    assert gh.asked == ["ghe.example.com"]


def test_nothing_is_found_so_the_source_is_checked_with_no_credential() -> None:
    assert sources.credential(_resolve(), {}, FakeGh(None)) is None


def test_gh_that_prints_nothing_is_no_credential() -> None:
    assert sources.credential(_resolve(), {}, FakeGh("\n")) is None


def test_with_no_login_tool_gh_isnt_asked() -> None:
    gh = FakeGh(TOKEN + "\n")
    resolved = _resolve({"sources": {"github": {"credential": {"env": "GHE_TOKEN"}}}})
    resolved = sources.Resolved(resolved.name, resolved.endpoint, resolved.credential_env, None)
    assert sources.credential(resolved, {}, gh) is None
    assert gh.asked == []


def test_gh_that_times_out_is_refused_naming_the_step_and_the_limit() -> None:
    with pytest.raises(TroupeError) as error:
        sources.credential(_resolve(), {}, FakeGh(times_out=True))
    assert error.value.code == "source.timeout"
    assert error.value.details is not None
    assert error.value.details["step"] == "gh"


# Requirement: A malformed credential is refused, never skipped


def test_a_token_with_a_line_ending_is_refused_naming_the_variable_and_gh_isnt_asked() -> None:
    gh = FakeGh(TOKEN + "\n")
    with pytest.raises(TroupeError) as error:
        sources.credential(_resolve(), {"GITHUB_TOKEN": TOKEN + "\n"}, gh)
    assert error.value.code == "source.credential-invalid"
    assert "GITHUB_TOKEN" in error.value.problem
    assert TOKEN not in _refusal(error)
    assert gh.asked == []


def test_a_token_too_short_to_be_one_is_refused() -> None:
    with pytest.raises(TroupeError) as error:
        sources.credential(_resolve(), {"GITHUB_TOKEN": "abc"}, FakeGh())
    assert error.value.code == "source.credential-invalid"


@pytest.mark.parametrize("printed", [f"{TOKEN} extra\n", f"{TOKEN}\n\n", sources.MALFORMED])
def test_a_gh_token_that_isnt_one_is_refused_naming_gh(printed: str) -> None:
    with pytest.raises(TroupeError) as error:
        sources.credential(_resolve(), {}, FakeGh(printed))
    assert error.value.code == "source.credential-invalid"
    assert "gh login for github.com" in error.value.problem
    assert TOKEN not in _refusal(error)


# Requirement: A source's credential never crosses the network unencrypted


def test_plain_http_to_another_machine_with_a_credential_is_refused() -> None:
    resolved = _resolve(TROUPE_SOURCE_GITHUB_ENDPOINT="http://ghe.example.com/api/v3")
    with pytest.raises(TroupeError) as error:
        sources.credential(resolved, {"GITHUB_TOKEN": TOKEN}, FakeGh())
    assert error.value.code == "source.insecure-endpoint"
    assert TOKEN not in _refusal(error)


@pytest.mark.parametrize("host", ["localhost", "127.0.0.1", "[::1]"])
def test_plain_http_to_this_machine_is_allowed(host: str) -> None:
    resolved = _resolve(TROUPE_SOURCE_GITHUB_ENDPOINT=f"http://{host}:8080")
    assert sources.credential(resolved, {"GITHUB_TOKEN": TOKEN}, FakeGh()) == TOKEN


def test_plain_http_with_no_credential_is_allowed() -> None:
    resolved = _resolve(TROUPE_SOURCE_GITHUB_ENDPOINT="http://ghe.example.com/api/v3")
    assert sources.credential(resolved, {}, FakeGh(None)) is None


# Requirement: The default repository is the theatre's origin remote


def test_a_remote_with_a_token_in_it_is_sent_without_it() -> None:
    def remote_url(name: str) -> str | None:
        assert name == "origin"
        return "https://x:secret@github.com/troupe-run/troupe.git"

    assert sources.default_remote(remote_url) == "https://github.com/troupe-run/troupe.git"


@pytest.mark.parametrize(
    "url",
    [
        "https://github.com/troupe-run/troupe.git",
        "git@github.com:troupe-run/troupe.git",
        "ssh://github.com/troupe-run/troupe.git",
    ],
)
def test_a_remote_with_no_secret_is_sent_as_it_is(url: str) -> None:
    assert sources.default_remote(lambda _: url) == url


def test_an_ssh_remotes_user_is_removed_with_the_rest_of_its_user_info() -> None:
    url = "ssh://git@github.com/troupe-run/troupe.git"
    assert sources.without_user_info(url) == "ssh://github.com/troupe-run/troupe.git"


def test_no_origin_is_refused() -> None:
    with pytest.raises(TroupeError) as error:
        sources.default_remote(lambda _: None)
    assert error.value.code == "source.no-remote"


# The exact words and edges of each rule above


class EnvRecordingGh(FakeGh):
    """A FakeGh that also records the environment it's given."""

    def __init__(self, printed: str | None = None) -> None:
        super().__init__(printed)
        self.envs: list[Mapping[str, str] | None] = []

    def __call__(self, host: str, env: Mapping[str, str]) -> str | None:
        self.envs.append(env)
        return super().__call__(host, env)


def _known_without_a_built_in(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    """Make troupe know a source ``name`` that has no built-in values."""
    monkeypatch.setitem(interim.SOURCES, name, interim.SourcePlugin(command=(name,), package=name))


def test_sources_config_that_isnt_a_mapping_holds_no_sources() -> None:
    assert sources.configured({"sources": ["github"]}) == {}


def test_a_known_source_with_no_built_in_takes_its_values_from_the_theatre(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _known_without_a_built_in(monkeypatch, "gitea")
    resolved = sources.resolve("gitea", {"sources": {"gitea": {"endpoint": GHE}}}, {})
    assert resolved.endpoint == sources.Sourced(GHE, "theatre")
    assert resolved.credential_env is None
    assert resolved.credential_login is None


def test_a_known_source_with_no_endpoint_anywhere_is_a_runtime_error_naming_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _known_without_a_built_in(monkeypatch, "gitea")
    with pytest.raises(RuntimeError) as error:
        sources.resolve("gitea", {}, {})
    assert str(error.value) == "the source 'gitea' has no endpoint"


def test_an_endpoint_with_no_host_has_an_empty_gh_host() -> None:
    assert sources.gh_host("not-a-url") == ""


def test_with_no_credential_reference_at_all_there_is_no_credential() -> None:
    resolved = sources.Resolved("github", sources.Sourced(GHE, "theatre"), None, None)
    assert sources.credential(resolved, {}, FakeGh(TOKEN + "\n")) is None


def test_with_no_credential_variable_gh_is_asked() -> None:
    gh = FakeGh(TOKEN + "\n")
    resolved = sources.Resolved(
        "github", sources.Sourced(GHE, "theatre"), None, sources.Sourced("gh", "default")
    )
    assert sources.credential(resolved, {}, gh) == TOKEN
    assert gh.asked == ["ghe.example.com"]


def test_gh_is_given_the_sessions_environment() -> None:
    gh = EnvRecordingGh(TOKEN + "\n")
    env = {"GH_CONFIG_DIR": "/home/someone/.config/gh"}
    assert sources.credential(_resolve(), env, gh) == TOKEN
    assert gh.envs == [env]


def test_a_token_of_exactly_the_minimum_length_is_accepted() -> None:
    token = "a" * defaults.CREDENTIAL_MIN_BYTES
    assert sources.credential(_resolve(), {"GITHUB_TOKEN": token}, FakeGh()) == token


def test_a_token_one_byte_short_of_the_minimum_is_refused() -> None:
    token = "a" * (defaults.CREDENTIAL_MIN_BYTES - 1)
    with pytest.raises(TroupeError) as error:
        sources.credential(_resolve(), {"GITHUB_TOKEN": token}, FakeGh())
    assert error.value.code == "source.credential-invalid"


def test_a_malformed_variable_credential_is_refused_in_exact_words_telling_to_reset_it() -> None:
    with pytest.raises(TroupeError) as error:
        sources.credential(_resolve(), {"GITHUB_TOKEN": TOKEN + " x"}, FakeGh())
    assert error.value.problem == (
        "The github source's credential from GITHUB_TOKEN can't be sent: it must be at least "
        f"{defaults.CREDENTIAL_MIN_BYTES} bytes of visible ASCII, with no space or line "
        "end (its value isn't shown)."
    )
    assert error.value.fix == (
        "Check the token in GITHUB_TOKEN, and set it again without spaces or a line ending."
    )
    assert error.value.details == {"source": "github", "from": "GITHUB_TOKEN"}
    assert TOKEN not in _refusal(error)


def test_a_malformed_gh_credential_is_refused_in_exact_words_telling_to_log_in_again() -> None:
    with pytest.raises(TroupeError) as error:
        sources.credential(_resolve(), {}, FakeGh(TOKEN + " x\n"))
    assert error.value.problem == (
        "The github source's credential from the gh login for github.com can't be sent: it must "
        f"be at least {defaults.CREDENTIAL_MIN_BYTES} bytes of visible ASCII, with no "
        "space or line end (its value isn't shown)."
    )
    assert error.value.fix == (
        "Run gh auth login again, or set the source's credential variable instead."
    )
    assert error.value.details == {"source": "github", "from": "gh"}
    assert TOKEN not in _refusal(error)


def test_plain_http_to_another_machine_is_refused_in_exact_words() -> None:
    resolved = _resolve(TROUPE_SOURCE_GITHUB_ENDPOINT="http://ghe.example.com/api/v3")
    with pytest.raises(TroupeError) as error:
        sources.credential(resolved, {"GITHUB_TOKEN": TOKEN}, FakeGh())
    assert error.value.problem == (
        "The github source's endpoint is plain http on another machine, so its credential would "
        "cross the network unencrypted."
    )
    assert error.value.fix == (
        "Use an https endpoint for the github source, or a loopback address "
        "(localhost, 127.0.0.1, [::1])."
    )


def test_gh_that_times_out_is_refused_with_the_exact_fix_naming_the_host() -> None:
    with pytest.raises(TroupeError) as error:
        sources.credential(_resolve(), {}, FakeGh(times_out=True))
    assert error.value.fix == (
        "Check that gh auth token --hostname github.com answers, or set the source's credential "
        "variable instead."
    )


def test_user_info_holding_an_at_sign_is_removed_up_to_the_last_one() -> None:
    url = "https://a@b:c@github.com/troupe-run/troupe.git"
    assert sources.without_user_info(url) == "https://github.com/troupe-run/troupe.git"


def test_no_origin_is_refused_in_exact_words() -> None:
    with pytest.raises(TroupeError) as error:
        sources.default_remote(lambda _: None)
    assert error.value.problem == (
        "The check names no repository, and this theatre's repository has no origin remote to "
        "take it from."
    )
    assert error.value.fix == (
        "Name the repository (repo: owner/name), or add an origin remote with git remote add "
        "origin <url>."
    )
    assert error.value.details == {"remote": "origin"}
