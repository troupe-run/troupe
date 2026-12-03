"""Which request errors the quiet-servers plugin counts as the client's (spec: quality-check;
quiet-fake-servers design D3). Its behaviour in real runs is in
integration/test_quiet_servers_pytest_runs.py."""

import pytest

from quiet_servers_pytest import from_client


@pytest.mark.parametrize(
    "error", [ConnectionResetError(), ConnectionAbortedError(), BrokenPipeError()]
)
def test_a_reset_an_abort_and_a_broken_pipe_are_the_clients(error: BaseException) -> None:
    assert from_client(error)


@pytest.mark.parametrize(
    "error",
    [ConnectionRefusedError(), TimeoutError(), OSError(), ValueError(), None],
    ids=["refused", "timeout", "oserror", "valueerror", "none"],
)
def test_any_other_error_or_none_isnt_the_clients(error: BaseException | None) -> None:
    assert not from_client(error)


def test_a_subclass_of_a_clients_error_is_the_clients() -> None:
    class OwnResetError(ConnectionResetError):
        pass

    assert from_client(OwnResetError())
