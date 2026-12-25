"""The quiet-servers plugin in real pytest runs, each in a child process with only that plugin
loaded (spec: quality-check; quiet-fake-servers design D2-D4).

Each run is made with `-s`, so whatever a server prints reaches the run's output instead of being
captured and dropped with a passing test's output: a traceback the plugin let through would show.
"""

import textwrap
from pathlib import Path

import pytest
from allowance_shared import ALLOWANCE

import quiet_servers_pytest

pytest_plugins = ["pytester"]

SCRIPTS = Path(quiet_servers_pytest.__file__).resolve().parent

DEFAULTS_MESSAGE = "Exception occurred during processing of request"
"""What socketserver's own handle_error prints, before the traceback."""

SERVING = """
import contextlib
import http.client
import socket
import struct
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

READ_WITHIN = 10.0


@contextlib.contextmanager
def serving(handler, server_class=ThreadingHTTPServer):
    server = server_class(("127.0.0.1", 0), handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()


def get(server, path="/"):
    \"\"\"GET `path`, reading until the server closes the connection: the server calls
    handle_error before it closes, so the error has been handled by the time this returns.\"\"\"
    host, port = server.server_address[:2]
    with socket.create_connection((host, port), timeout=READ_WITHIN) as client:
        client.sendall(f"GET {path} HTTP/1.0\\r\\nHost: fake\\r\\n\\r\\n".encode())
        with contextlib.suppress(OSError):
            while client.recv(4096):
                pass


class Raising(BaseHTTPRequestHandler):
    error: BaseException = ValueError("planted")

    def do_GET(self):
        raise self.error

    def log_message(self, format, *args):
        pass
"""


def _serving() -> str:
    """serving.py, with its servers' read bound set to the shared allowance: the server thread
    answering is a step the test doesn't control (test-limits-allowance)."""
    source = textwrap.dedent(SERVING)
    assert source.count("READ_WITHIN = 10.0\n") == 1, "serving.py no longer sets READ_WITHIN"
    return source.replace("READ_WITHIN = 10.0\n", f"READ_WITHIN = {ALLOWANCE!r}\n")


@pytest.fixture(name="project")
def project_fixture(pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch) -> pytest.Pytester:
    """A project loading the quiet-servers plugin and nothing else of troupe's."""
    monkeypatch.setenv("PYTHONPATH", str(SCRIPTS))
    monkeypatch.delenv("PYTEST_ADDOPTS", raising=False)
    pytester.makeini(
        "[pytest]\npythonpath = .\naddopts = -p quiet_servers_pytest -p no:cacheprovider\n"
    )
    (pytester.path / "serving.py").write_text(_serving(), encoding="utf-8")
    return pytester


def write(pytester: pytest.Pytester, source: str, name: str = "test_a.py") -> None:
    (pytester.path / name).write_text(textwrap.dedent(source), encoding="utf-8")


def output(result: pytest.RunResult) -> str:
    return result.stdout.str() + "\n" + result.stderr.str()


RESET = """
import socket
import struct
import threading

from serving import READ_WITHIN, BaseHTTPRequestHandler, serving

reset = threading.Event()
handlers = []


class Reading(BaseHTTPRequestHandler):
    def handle(self):
        handlers.append(threading.current_thread())
        # Wherever the reset lands: in the body's read, or, on Windows, where a reset discards
        # what the server hadn't read yet, in the request line's.
        try:
            super().handle()
        except ConnectionResetError:
            reset.set()
            raise

    def do_POST(self):
        self.rfile.read(100)

    def log_message(self, format, *args):
        pass


def test_a_client_resets():
    with serving(Reading) as server:
        host, port = server.server_address[:2]
        client = socket.create_connection((host, port), timeout=READ_WITHIN)
        client.sendall(b"POST / HTTP/1.1\\r\\nHost: fake\\r\\nContent-Length: 100\\r\\n\\r\\n{")
        # Closing with a zero linger resets the connection while the handler reads the body.
        client.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
        client.close()
        assert reset.wait(READ_WITHIN), "the handler never saw the reset"
        # socketserver calls handle_error on the handler's thread after handle() re-raises. The
        # thread is a daemon, which the run's exit would stop mid-traceback (#680): wait for it.
        [handler] = handlers
        handler.join(READ_WITHIN)
        assert not handler.is_alive(), "the handler never finished handling the reset"
"""


def test_a_client_resetting_its_connection_passes_with_nothing_printed(
    project: pytest.Pytester,
) -> None:
    write(project, RESET)
    result = project.runpytest_subprocess("-s")
    result.assert_outcomes(passed=1)
    assert DEFAULTS_MESSAGE not in output(result)
    assert "Traceback" not in output(result)


SLOW_TRACEBACK = """
import time
import traceback

_print_exc = traceback.print_exc


def _slow_print_exc(*args, **kwargs):
    # As on a slow runner (#680): socketserver has printed its header, and the traceback comes
    # later.
    time.sleep(SLOW_BY)
    _print_exc(*args, **kwargs)


traceback.print_exc = _slow_print_exc
"""

SLOW_BY = 1.0
"""How late socketserver's traceback comes: far longer than the child takes to exit after its
test."""


@pytest.mark.parametrize("slow", [False, True], ids=["as it comes", "traceback slowed"])
def test_without_the_plugin_the_same_reset_prints_socketservers_traceback(
    project: pytest.Pytester, slow: bool
) -> None:
    """The reset example really reaches handle_error: without the plugin, the default prints, all of
    it, even when the traceback takes a while to print (#680)."""
    write(project, RESET)
    if slow:
        write(project, f"SLOW_BY = {SLOW_BY}\n{SLOW_TRACEBACK}", name="conftest.py")
    result = project.runpytest_subprocess("-s", "-p", "no:quiet_servers_pytest")
    result.assert_outcomes(passed=1)
    assert DEFAULTS_MESSAGE in output(result)
    assert "ConnectionResetError" in output(result)


@pytest.mark.parametrize("error", ["ConnectionAbortedError", "BrokenPipeError"])
def test_a_client_aborting_or_a_broken_pipe_passes_with_nothing_printed(
    project: pytest.Pytester, error: str
) -> None:
    write(
        project,
        f"""
        from serving import Raising, get, serving

        class Failing(Raising):
            error = {error}()

        def test_served():
            with serving(Failing) as server:
                get(server)
        """,
    )
    result = project.runpytest_subprocess("-s")
    result.assert_outcomes(passed=1)
    assert DEFAULTS_MESSAGE not in output(result)
    assert "Traceback" not in output(result)


PLANTED = """
from serving import Raising, get, serving


def test_served():
    with serving(Raising) as server:
        get(server)
"""


def test_any_other_handler_error_fails_the_passing_test_at_teardown_naming_it(
    project: pytest.Pytester,
) -> None:
    write(project, PLANTED)
    result = project.runpytest_subprocess("-s")
    result.assert_outcomes(passed=1, errors=1)
    text = output(result)
    assert "ERROR at teardown of test_served" in text
    assert "quiet_servers: http.server.ThreadingHTTPServer failed handling a request from" in text
    assert "('127.0.0.1', " in text
    assert "while test_a.py::test_served ran" in text
    assert "ValueError: planted" in text
    assert "in do_GET" in text
    assert DEFAULTS_MESSAGE not in text


def test_without_the_plugin_the_same_handler_error_only_prints(project: pytest.Pytester) -> None:
    """The planted error is one socketserver alone would let pass."""
    write(project, PLANTED)
    result = project.runpytest_subprocess("-s", "-p", "no:quiet_servers_pytest")
    result.assert_outcomes(passed=1)
    assert DEFAULTS_MESSAGE in output(result)
    assert "ValueError: planted" in output(result)


AFTER_THE_LAST_TEST = """
import pytest

from serving import Raising, get, serving


@pytest.hookimpl(trylast=True)
def pytest_runtest_logfinish(nodeid, location):
    # After the only test's reports: no test is left to fail.
    with serving(Raising) as server:
        get(server)
"""


@pytest.mark.parametrize("workers", [[], ["-n", "2"]], ids=["one process", "xdist"])
def test_an_error_after_the_last_test_fails_the_run_naming_it(
    project: pytest.Pytester, workers: list[str]
) -> None:
    write(project, AFTER_THE_LAST_TEST, name="conftest.py")
    write(project, "def test_nothing():\n    pass\n")
    result = project.runpytest_subprocess("-s", *workers)
    result.assert_outcomes(passed=1)
    assert result.ret == pytest.ExitCode.TESTS_FAILED
    text = output(result)
    assert "quiet_servers: a stand-in server failed after its test" in text
    assert "ThreadingHTTPServer failed handling a request from" in text
    assert "ValueError: planted" in text


def test_a_server_class_with_its_own_handle_error_keeps_it(project: pytest.Pytester) -> None:
    write(
        project,
        """
        import sys

        from serving import Raising, ThreadingHTTPServer, get, serving

        handled = []

        class Own(ThreadingHTTPServer):
            def handle_error(self, request, client_address):
                handled.append(sys.exc_info()[1])

        def test_served():
            with serving(Raising, Own) as server:
                get(server)
            assert [type(error) for error in handled] == [ValueError]
        """,
    )
    result = project.runpytest_subprocess("-s")
    result.assert_outcomes(passed=1)
    assert DEFAULTS_MESSAGE not in output(result)
