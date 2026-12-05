"""Atomic file replacement (spec: platform; design D5).

Write the new bytes to a temporary file in the same directory, fsync it, give it the original's
permission bits, then rename it over the target. A reader sees the old file or the new one, never
part of either. On any failure the original is untouched and the temporary file is removed.

Platform differences, handled here so callers see one behaviour:
- POSIX: the directory is fsynced after the rename, so the rename itself is durable.
- Windows: a directory can't be fsynced (NTFS journals the rename). A target that another process
  has open can't be replaced; the replace retries with backoff, announces the wait, and gives up
  with FileInUseError. A read-only target is replaced and stays read-only, as it would on POSIX.
- Windows: while a replace completes, opening the file can briefly fail with a sharing violation.
  read_bytes retries that refusal the same bounded, announced way, so a reader still gets one
  complete version.
"""

import contextlib
import os
import shutil
import stat
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

from troupe.platform.errors import FileInUseError

WaitCallback = Callable[[Path, float], None]
"""Called once when a wait has lasted ``announce_after`` seconds, with the path and time waited."""

_WINDOWS = sys.platform == "win32"


def replace_bytes(
    path: str | os.PathLike[str],
    data: bytes,
    *,
    timeout: float,
    announce_after: float,
    on_wait: WaitCallback | None = None,
) -> None:
    """Atomically replace the contents of ``path`` with ``data``, keeping its permission bits."""
    target = Path(path)
    mode = stat.S_IMODE(target.stat().st_mode) if target.exists() else None
    fd, temp_name = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.", suffix=".tmp")
    temp = Path(temp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        if mode is not None:
            os.chmod(temp, mode)
        _replace(
            temp, target, mode, timeout=timeout, announce_after=announce_after, on_wait=on_wait
        )
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            temp.unlink()
        raise
    _fsync_directory(target.parent)


def commit_file(
    temp: str | os.PathLike[str],
    target: str | os.PathLike[str],
    *,
    timeout: float,
    announce_after: float,
    on_wait: WaitCallback | None = None,
) -> bool:
    """Move a finished, fsynced temporary file into place, unless ``target`` already exists.

    For content-addressed files, whose name is a hash of their bytes: an existing target already
    holds the same bytes, so the temporary file is deleted and False is returned. Otherwise the
    temporary file is renamed to ``target`` (retrying, bounded and announced, while Windows refuses)
    and True is returned. The temporary file must be in the same directory tree and file system.
    """
    source = Path(temp)
    destination = Path(target)
    try:
        if destination.exists():
            source.unlink()
            return False
        _replace(
            source,
            destination,
            None,
            timeout=timeout,
            announce_after=announce_after,
            on_wait=on_wait,
        )
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            source.unlink()
        raise
    _fsync_directory(destination.parent)
    return True


def _replace(
    temp: Path,
    target: Path,
    mode: int | None,
    *,
    timeout: float,
    announce_after: float,
    on_wait: WaitCallback | None,
) -> None:
    read_only = _WINDOWS and mode is not None and not mode & stat.S_IWRITE
    started = time.monotonic()
    delay = 0.02
    announced = False
    while True:
        try:
            if read_only:
                # Windows refuses to replace a read-only file. Lift the flag for the rename only;
                # the new file already carries the read-only mode copied from the original.
                os.chmod(target, stat.S_IWRITE | stat.S_IREAD)
            os.replace(temp, target)
            return
        except PermissionError:
            if not _WINDOWS:
                raise
            if read_only:
                with contextlib.suppress(OSError):
                    os.chmod(target, stat.S_IREAD)
        # Windows: the target is open in another process (sharing violation). Wait, bounded,
        # and announced before any timeout, so a stall past both never ends a wait silently.
        waited = time.monotonic() - started
        if not announced and (waited >= announce_after or waited >= timeout):
            announced = True
            if on_wait is not None:
                on_wait(target, waited)
        if waited >= timeout:
            raise FileInUseError(target, waited)
        time.sleep(min(delay, max(timeout - waited, 0.0)))
        delay = min(delay * 2, 0.25)


def read_bytes(
    path: str | os.PathLike[str],
    *,
    timeout: float,
    announce_after: float,
    on_wait: WaitCallback | None = None,
) -> bytes:
    """Read the whole of ``path``: one complete version, even while it is being replaced."""
    target = Path(path)
    started = time.monotonic()
    delay = 0.02
    announced = False
    while True:
        try:
            return target.read_bytes()
        except PermissionError:
            if not _WINDOWS:
                raise
        # Windows: the file is mid-replace or held without read sharing. Wait, bounded, and
        # announced before any timeout, so a stall past both never ends a wait silently.
        waited = time.monotonic() - started
        if not announced and (waited >= announce_after or waited >= timeout):
            announced = True
            if on_wait is not None:
                on_wait(target, waited)
        if waited >= timeout:
            raise FileInUseError(target, waited)
        time.sleep(min(delay, max(timeout - waited, 0.0)))
        delay = min(delay * 2, 0.25)


FileStamp = tuple[int, int, int, int]
"""A file's size, modification time in nanoseconds, device and file id: what changes when the
file is written or replaced."""


def file_stamp(path: str | os.PathLike[str]) -> FileStamp | None:
    """``path``'s stamp, or None when there's no file. On Windows the file id is the NTFS file
    index, which ``os.stat`` reports as ``st_ino``."""
    try:
        found = os.stat(path)
    except FileNotFoundError:
        return None
    return (found.st_size, found.st_mtime_ns, found.st_dev, found.st_ino)


def _fsync_directory(directory: Path) -> None:
    if _WINDOWS:
        return
    fd = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def append_bytes(path: str | os.PathLike[str], data: bytes) -> int:
    """Append ``data`` to ``path`` durably, creating the file if it is missing, and return the
    file's size before the append.

    All of ``data`` goes in through one handle opened for appending, in binary mode (on Windows a
    text-mode handle would turn line feeds into CRLF), and is fsynced before this returns. When the
    file is new, its directory is fsynced too (POSIX), so the new name survives a crash. A crash
    part-way leaves at most a prefix of ``data`` at the end of the file, never a gap or an overlap:
    readers detect that by the record framing (event-store design D4).

    An append that raises puts the file back as it was before re-raising: the bytes it wrote are
    cut off, and a file it created is removed (failed-append-segment design D1). When that fails
    too, the original exception carries a note saying why, and the file is left as it is. The
    caller must hold its writer's lock, so that no one else's append can follow this one's bytes.
    """
    target = Path(path)
    flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_BINARY", 0)
    created = not target.exists()
    fd = os.open(target, flags, 0o644)
    before: int | None = None  # not known yet: nothing to cut back to, and nothing written
    try:
        before = os.fstat(fd).st_size
        view = memoryview(data)
        while view:
            written = os.write(fd, view)
            view = view[written:]
        os.fsync(fd)
        if created:
            _fsync_directory(target.parent)
    except BaseException as error:
        _put_back(target, fd, before, created=created, error=error)
        raise
    os.close(fd)
    return before


def _put_back(
    target: Path, fd: int, before: int | None, *, created: bool, error: BaseException
) -> None:
    """Undo a failed append to ``target`` and close ``fd``: remove the file it created, or cut the
    file back to ``before`` bytes (None: it failed before reading the size, so before writing
    anything, and is left as it is). A failure doing so becomes a note on ``error``."""
    try:
        if not created and before is not None:
            os.ftruncate(fd, before)
            os.fsync(fd)
    except OSError as undo:
        error.add_note(f"{target} couldn't be cut back to its {before} bytes: {undo}")
    finally:
        os.close(fd)
    if created:  # removed after closing: Windows can't remove a file that's open
        try:
            os.remove(target)
        except FileNotFoundError:
            pass
        except OSError as undo:
            error.add_note(f"{target}, created by the failed append, couldn't be removed: {undo}")


def cut_torn_line(path: str | os.PathLike[str]) -> None:
    """Cut ``path`` back to just after its last line feed, durably, when it ends part-way through a
    line: an append that was interrupted and never took effect. Nothing when there's no file or it
    ends with a line feed. The caller must hold the writer's lock, as for ``append_bytes``."""
    try:
        fd = os.open(path, os.O_RDWR | getattr(os, "O_BINARY", 0))
    except FileNotFoundError:
        return
    try:
        size = os.fstat(fd).st_size
        end = size
        chunk = 4096
        while end > 0:
            start = max(end - chunk, 0)
            os.lseek(fd, start, os.SEEK_SET)
            found = os.read(fd, end - start).rfind(b"\n")
            if found >= 0:
                end = start + found + 1
                break
            end = start
        if end < size:
            os.ftruncate(fd, end)
            os.fsync(fd)
    finally:
        os.close(fd)


def remove_tree(path: str | os.PathLike[str]) -> None:
    """Remove the directory ``path`` and everything in it; nothing when it doesn't exist.

    A symbolic link inside is removed, never followed. A read-only file is made writable first,
    because Windows refuses to delete one (POSIX only needs the directory to be writable).
    """

    def writable_then_retry(
        function: Callable[[str], object], name: str, error: BaseException
    ) -> None:
        if not isinstance(error, PermissionError):
            raise error
        os.chmod(name, stat.S_IWRITE | stat.S_IREAD)
        function(name)

    with contextlib.suppress(FileNotFoundError):
        shutil.rmtree(path, onexc=writable_then_retry)


def remove_file(path: str | os.PathLike[str]) -> None:
    """Remove the file ``path``; nothing when it doesn't exist.

    A read-only file is made writable first, because Windows refuses to delete one (POSIX only
    needs the directory to be writable).
    """
    try:
        os.remove(path)
    except FileNotFoundError:
        return
    except PermissionError:
        if not _WINDOWS:
            raise
        os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
        os.remove(path)


def temporary_directory() -> Path:
    """The platform's directory for temporary files, resolved: ``TMPDIR`` on POSIX, ``TEMP`` on
    Windows, as ``tempfile`` finds them."""
    return Path(tempfile.gettempdir()).resolve()
