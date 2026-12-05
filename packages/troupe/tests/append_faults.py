"""Make a durable append fail part-way, as a full disk would (spec: platform, "A failed append
leaves the file as it was"; troupe-run/troupe#588).

``fail_appends`` puts a stand-in for the ``os`` module into ``troupe.platform.files``. The stand-in
passes every call through to ``os``, except the faults it was armed with: the next append's write
puts in only its first ``keep`` bytes and then raises ``ENOSPC``, or the next fsync raises, or
the next fstat is interrupted, once each; and every truncate or remove raises, when asked, so a
rollback can't put the file back.
"""

import errno
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from troupe.platform import files

Keep = int | Callable[[bytes], int]


def _full() -> OSError:
    return OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))


class FailingOs:
    """The ``os`` module, with the faults it was armed with."""

    def __init__(
        self,
        *,
        keep: Keep | None,
        fail_fsync: bool,
        fail_rollback: bool,
        interrupt_fstat: bool,
        only: Path | None,
    ) -> None:
        self.keep = keep
        self.fail_fsync = fail_fsync
        self.fail_rollback = fail_rollback
        self.interrupt_fstat = interrupt_fstat
        self.only = only
        self.fired = False

    def __getattr__(self, name: str) -> Any:  # noqa: ANN401 - whatever os holds
        return getattr(os, name)

    def _aimed_at(self, fd: int) -> bool:
        if self.fired:
            return False
        if self.only is None:
            return True
        try:
            return os.path.samestat(os.fstat(fd), os.stat(self.only))
        except FileNotFoundError:
            return False

    def write(self, fd: int, data: bytes | memoryview) -> int:
        if self.keep is None or not self._aimed_at(fd):
            return os.write(fd, data)
        self.fired = True
        whole = bytes(data)
        keep = self.keep(whole) if callable(self.keep) else self.keep
        view = memoryview(whole[:keep])
        while view:
            view = view[os.write(fd, view) :]
        raise _full()

    def fstat(self, fd: int) -> os.stat_result:
        if self.interrupt_fstat and self._aimed_at(fd):
            self.fired = True
            raise KeyboardInterrupt
        return os.fstat(fd)

    def fsync(self, fd: int) -> None:
        if self.fail_fsync and self._aimed_at(fd):
            self.fired = True
            raise _full()
        os.fsync(fd)

    def ftruncate(self, fd: int, length: int) -> None:
        if self.fail_rollback:
            raise PermissionError(errno.EACCES, "truncating refused by the test")
        os.ftruncate(fd, length)

    def remove(self, path: str | os.PathLike[str]) -> None:
        if self.fail_rollback:
            raise PermissionError(errno.EACCES, "removing refused by the test")
        os.remove(path)


def fail_appends(
    monkeypatch: pytest.MonkeyPatch,
    *,
    keep: Keep | None = None,
    fail_fsync: bool = False,
    fail_rollback: bool = False,
    interrupt_fstat: bool = False,
    only: Path | None = None,
) -> FailingOs:
    """Arm the next append (to ``only``, when given) to fail: its write keeps ``keep`` bytes (or a
    count worked out from the data), or its fsync fails. With ``fail_rollback``, putting the file
    back fails too. With ``interrupt_fstat``, reading the file's size is interrupted (a
    ``KeyboardInterrupt``) before anything is written. Check ``fired`` to be sure the fault was
    reached."""
    failing = FailingOs(
        keep=keep,
        fail_fsync=fail_fsync,
        fail_rollback=fail_rollback,
        interrupt_fstat=interrupt_fstat,
        only=only,
    )
    monkeypatch.setattr(files, "os", failing)
    return failing


def first_line(data: bytes) -> int:
    """How many bytes the first whole line of ``data`` takes, its line feed included."""
    return data.index(b"\n") + 1
