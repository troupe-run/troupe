"""The no-GitHub plugin (wait-for design D2): which endpoints are this machine's, and that a check
off this machine fails the test before any source is started."""

import asyncio

import pytest

import no_github_pytest
from troupe.core.errors import TroupeError
from troupe.core.sources import host
from troupe_plugin_sdk import source as s


@pytest.mark.parametrize(
    "endpoint",
    ["http://127.0.0.1:8765", "http://localhost:9", "http://[::1]:80/api", "https://LOCALHOST"],
)
def test_a_loopback_endpoint_is_this_machine(endpoint: str) -> None:
    assert no_github_pytest.is_local(endpoint)


@pytest.mark.parametrize(
    "endpoint",
    ["https://api.github.com", "https://github.example.com/api/v3", "http://10.0.0.1", "nonsense"],
)
def test_any_other_endpoint_isn_t(endpoint: str) -> None:
    assert not no_github_pytest.is_local(endpoint)


def test_a_check_against_github_fails_the_test_before_starting_anything() -> None:
    params = s.CheckParams(subject=s.Subject(number=12, repo="o/n"), transition="merged")
    command = host.SourceCommand(argv=("never-started",))
    with pytest.raises(pytest.fail.Exception, match=r"api\.github\.com, off this machine"):
        asyncio.run(
            host.check("github", "https://api.github.com", params, command=command, credential=None)
        )


def test_a_stand_in_source_under_another_name_isnt_stopped() -> None:
    """A stand-in source process reaches no network whatever endpoint it's handed, so only the
    sources troupe ships are held to this machine: the command never starts here, and the refusal
    is the host's own, not the guard's."""
    params = s.CheckParams(subject=s.Subject(number=12, repo="o/n"), transition="merged")
    command = host.SourceCommand(argv=("troupe-no-such-stand-in",))
    with pytest.raises(TroupeError) as refused:
        asyncio.run(
            host.check(
                "stand-in", "https://api.example.com", params, command=command, credential=None
            )
        )
    assert refused.value.code == "source.not-installed"
