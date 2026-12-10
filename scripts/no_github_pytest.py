"""pytest plugin: no test reaches GitHub through a signal source (wait-for design D2; task 2.2).

Load it from the repository's pytest configuration, with scripts/ on pytest's pythonpath:

    addopts = ["-p", "no_github_pytest"]

A wait-for step asks its source through the session's checker, whose default starts the real
GitHub source against the endpoint config resolves, ``https://api.github.com`` unless something
overrides it. A test that forgot to pin a fake source or a stand-in's endpoint would then call
GitHub for real, passing or failing by the network. For every test, troupe's ``sources.host.check``
refuses to start a source troupe ships (``defaults.SOURCES``: github) against an endpoint on a host
that isn't this machine, failing the test and naming the endpoint. A stand-in server on a loopback
address is allowed, and so is a stand-in source process under another name, which reaches no
network whatever endpoint it's handed. When troupe isn't installed (a scripts-only run), nothing
is patched.
"""

from __future__ import annotations

import ipaddress
from typing import Any
from urllib.parse import urlsplit

import pytest

_LOCAL_NAMES = frozenset({"localhost"})


def is_local(endpoint: str) -> bool:
    """Whether ``endpoint``'s host is this machine: ``localhost`` or a loopback address."""
    host = (urlsplit(endpoint).hostname or "").lower()
    if host in _LOCAL_NAMES:
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def pytest_configure(config: pytest.Config) -> None:
    """Hold troupe's own sources to this machine for the whole run. Done once, here, rather than
    in a fixture around each test: importing troupe inside a test would count as that test reading
    troupe's files, which the reach guard then asks it to be tagged for."""
    del config
    try:
        from troupe.core import defaults
        from troupe.core.sources import host
    except ImportError:
        return
    real = host.check
    if getattr(real, "held_to_this_machine", False):
        return

    async def check(name: str, endpoint: str, *args: Any, **kwargs: Any) -> Any:  # noqa: ANN401
        if name in defaults.SOURCES and not is_local(endpoint):
            pytest.fail(
                f"a test asked the {name} source to check {endpoint}, off this machine: pin a "
                "fake source on the session (sourcetesting.FakeSource) or point the source at a "
                "stand-in on a loopback address"
            )
        return await real(name, endpoint, *args, **kwargs)

    check.held_to_this_machine = True  # type: ignore[attr-defined]
    host.check = check
