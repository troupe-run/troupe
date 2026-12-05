"""Which repository a check is about, and the GraphQL URL (spec: github-source, "The repository is
named or taken from the remote" and "The source talks to the endpoint's GraphQL API and nowhere
else"; signal-sources design D9, D10)."""

import pytest

from troupe_plugin_sdk import source as s
from troupe_source_github.repository import Repository, graphql_url, repository, web_host

GITHUB = "https://api.github.com"
GHE = "https://ghe.example.com/api/v3"


def _by_remote(remote: str, endpoint: str = GITHUB) -> Repository:
    return repository(s.Subject(number=1, remote=remote), endpoint)


def test_a_named_repository_is_used_as_it_is() -> None:
    assert repository(s.Subject(number=1, repo="troupe-run/troupe"), GITHUB) == Repository(
        "troupe-run", "troupe"
    )


@pytest.mark.parametrize("repo", ["troupe", "a/b/c", "-owner/repo", "owner/re@po", "/repo"])
def test_a_repo_not_in_owner_name_form_is_invalid_params(repo: str) -> None:
    with pytest.raises(s.SourceError) as error:
        repository(s.Subject(number=1, repo=repo), GITHUB)
    assert error.value.code == s.INVALID_PARAMS


@pytest.mark.parametrize(
    "remote",
    [
        "git@github.com:troupe-run/troupe.git",
        "git@github.com:troupe-run/troupe",
        "https://github.com/troupe-run/troupe.git",
        "https://github.com/troupe-run/troupe",
        "https://github.com/troupe-run/troupe/",
        "ssh://git@github.com/troupe-run/troupe.git",
        "ssh://git@github.com:22/troupe-run/troupe.git",
        "https://GitHub.com/troupe-run/troupe.git",
    ],
)
def test_a_remote_on_githubs_web_host_names_the_repository(remote: str) -> None:
    assert _by_remote(remote) == Repository("troupe-run", "troupe")


def test_an_enterprise_remote_is_on_the_endpoints_own_host() -> None:
    assert _by_remote("git@ghe.example.com:team/app.git", GHE) == Repository("team", "app")


@pytest.mark.parametrize(
    "remote",
    [
        "https://gitlab.com/troupe-run/troupe.git",
        "git@gitlab.com:troupe-run/troupe.git",
        "https://github.com/troupe-run",
        "https://github.com/troupe-run/troupe/tree/main",
        "file:///srv/git/troupe.git",
        "/srv/git/troupe.git",
        "https://github.com/troupe-run/troupe.git?x=1",
    ],
)
def test_a_remote_thats_not_a_repository_on_the_endpoints_host_is_repo_unknown(
    remote: str,
) -> None:
    with pytest.raises(s.SourceError) as error:
        _by_remote(remote)
    assert error.value.code == s.REPO_UNKNOWN


def test_a_github_com_remote_is_unknown_to_an_enterprise_endpoint() -> None:
    with pytest.raises(s.SourceError) as error:
        _by_remote("git@github.com:troupe-run/troupe.git", GHE)
    assert error.value.code == s.REPO_UNKNOWN


@pytest.mark.parametrize(
    ("endpoint", "url"),
    [
        (GITHUB, "https://api.github.com/graphql"),
        ("https://api.github.com/", "https://api.github.com/graphql"),
        (GHE, "https://ghe.example.com/api/graphql"),
        ("https://ghe.example.com/api/v3/", "https://ghe.example.com/api/graphql"),
        ("http://127.0.0.1:8080", "http://127.0.0.1:8080/graphql"),
    ],
)
def test_the_graphql_url(endpoint: str, url: str) -> None:
    assert graphql_url(endpoint) == url


def test_githubs_api_host_browses_at_github_com() -> None:
    assert web_host(GITHUB) == "github.com"
    assert web_host(GHE) == "ghe.example.com"
