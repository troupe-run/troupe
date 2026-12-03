"""pytest plugin: a test's stand-in server stays quiet about a client's reset, and fails the test on
any other error (spec: quality-check; quiet-fake-servers design D1-D4).

Load it from the repository's pytest configuration, with scripts/ on pytest's pythonpath:

    addopts = ["-p", "quiet_servers_pytest"]

socketserver's own `handle_error` prints "Exception occurred during processing of request" and a
traceback whenever a request handler raises, and does nothing else. A client resetting its
connection (common on Windows, and the runners' clients close streams early on purpose) then puts
a traceback in a passing run's log, which reads as a failure (#632). A handler that fails for a
real reason only prints too, and the test passes as if the stand-in had answered.

For the whole run, every socketserver server whose class doesn't define its own `handle_error`
(each `http.server` stand-in included) gets this one instead:

- A reset, an abort or a broken pipe from the client (`CLIENT_ERRORS`) is ignored, and nothing is
  printed.
- Any other error is kept, and fails the test at its teardown: the one running when it was raised,
  or, if it arrived after that test ended, the next test to finish. The failure names the server's
  class, the client's address, the test that was running, and the traceback. An error left after
  the last test fails the session; under xdist each worker hands its leftovers to the controller.

A server class with its own `handle_error` keeps it (the fake Ollama's, which raises from its own
`stop()`). Standard library and pytest only, and it reads no repository path, so mutation runs keep
it.
"""

from __future__ import annotations

import socket
import socketserver
import sys
import threading
import traceback
from collections.abc import Callable, Generator
from typing import Any, Protocol

import pytest

CLIENT_ERRORS: tuple[type[BaseException], ...] = (
    ConnectionResetError,
    ConnectionAbortedError,
    BrokenPipeError,
)
"""What a client does to a connection: reset it, abort it, or close it before a write."""

PREFIX = "quiet_servers"
LEFTOVERS_KEY = "quiet_servers_leftovers"
"""Where an xdist worker puts the errors no test of its own was left to fail."""

_lock = threading.Lock()
_pending: list[str] = []
"""Errors recorded and not yet reported, each described in full."""
_running: str | None = None
"""The node id of the test running now, if any."""
_from_workers: list[str] = []
"""On an xdist controller: the leftovers every worker handed over."""
_original: Callable[..., None] | None = None


class _Worker(Protocol):
    """What the plugin reads of an xdist worker node."""

    workeroutput: dict[str, Any]


def from_client(error: BaseException | None) -> bool:
    """Whether `error` is the client's doing, so a stand-in should say nothing about it."""
    return isinstance(error, CLIENT_ERRORS)


def _handle_error(
    server: socketserver.BaseServer,
    request: socket.socket | tuple[bytes, socket.socket],
    client_address: Any,  # noqa: ANN401
) -> None:
    """socketserver calls this from inside its `except`, so the error is the one being handled."""
    error = sys.exc_info()[1]
    if from_client(error):
        return
    described = (
        "".join(traceback.format_exception(error)) if error is not None else "(no exception)\n"
    )
    kind = type(server)
    with _lock:
        running = f"while {_running} ran" if _running is not None else "between tests"
        _pending.append(
            f"{kind.__module__}.{kind.__qualname__} failed handling a request from "
            f"{client_address!r} {running}:\n{described}"
        )


def _take() -> list[str]:
    with _lock:
        taken = list(_pending)
        _pending.clear()
    return taken


def pytest_configure(config: pytest.Config) -> None:
    global _original
    if _original is None:
        _original = socketserver.BaseServer.handle_error
        socketserver.BaseServer.handle_error = _handle_error  # type: ignore[method-assign,assignment]


def pytest_unconfigure(config: pytest.Config) -> None:
    global _original
    if _original is not None:
        socketserver.BaseServer.handle_error = _original  # type: ignore[method-assign]
        _original = None


@pytest.hookimpl(wrapper=True)
def pytest_runtest_protocol(
    item: pytest.Item, nextitem: pytest.Item | None
) -> Generator[None, object, object]:
    global _running
    with _lock:
        _running = item.nodeid
    try:
        return (yield)
    finally:
        with _lock:
            _running = None


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(
    item: pytest.Item, call: pytest.CallInfo[None]
) -> Generator[None, pytest.TestReport, pytest.TestReport]:
    report = yield
    if call.when != "teardown":
        return report
    errors = _take()
    if errors:
        described = "\n".join(f"{PREFIX}: {error}" for error in errors)
        if report.outcome == "failed":
            described = f"{report.longrepr}\n\n{described}"
        report.outcome = "failed"
        report.longrepr = described
    return report


@pytest.hookimpl(optionalhook=True)
def pytest_testnodedown(node: _Worker, error: object) -> None:
    """On an xdist controller: keep what a worker had left when it finished."""
    leftovers = getattr(node, "workeroutput", {}).get(LEFTOVERS_KEY, [])
    with _lock:
        _from_workers.extend(leftovers)


@pytest.hookimpl(trylast=True)
def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    leftovers = _take()
    workeroutput = getattr(session.config, "workeroutput", None)
    if workeroutput is not None:  # an xdist worker: the controller reports them
        workeroutput[LEFTOVERS_KEY] = leftovers
        return
    with _lock:
        leftovers = [*_from_workers, *leftovers]
        _from_workers.clear()
    if not leftovers:
        return
    reporter = session.config.pluginmanager.get_plugin("terminalreporter")
    for error in leftovers:
        line = f"{PREFIX}: a stand-in server failed after its test, no test left to fail: {error}"
        if reporter is not None:
            reporter.write_line(line, red=True)
        else:
            sys.stderr.write(line + "\n")
    if session.exitstatus == pytest.ExitCode.OK:
        session.exitstatus = pytest.ExitCode.TESTS_FAILED
