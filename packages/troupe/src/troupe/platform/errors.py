"""Failures the platform seam reports.

troupe.core turns each into a TroupeError with a code, the problem and the fix.
"""

from pathlib import Path


class PlatformError(Exception):
    """Base class: an OS-level operation could not be completed."""


class LockTimeoutError(PlatformError):
    def __init__(self, lock_path: Path, waited: float) -> None:
        super().__init__(f"timed out after {waited:.1f}s waiting for {lock_path}")
        self.lock_path = lock_path
        self.waited = waited


class LockAlreadyHeldError(PlatformError):
    def __init__(self, lock_path: Path) -> None:
        super().__init__(f"this process already holds {lock_path}")
        self.lock_path = lock_path


class FileInUseError(PlatformError):
    def __init__(self, path: Path, waited: float) -> None:
        super().__init__(f"{path} is held open by another process (waited {waited:.1f}s)")
        self.path = path
        self.waited = waited


class CommandNotFoundError(PlatformError):
    def __init__(self, command: str) -> None:
        super().__init__(f"command not found: {command!r}")
        self.command = command


class LineTooLongError(PlatformError):
    def __init__(self, limit: int) -> None:
        super().__init__(f"a line of output was longer than the limit of {limit} bytes")
        self.limit = limit


class EnvironmentPolicyError(PlatformError):
    def __init__(self, name: str, reason: str) -> None:
        super().__init__(f"environment variable {name!r}: {reason}")
        self.name = name
        self.reason = reason


class ProcessTimeoutError(PlatformError):
    def __init__(self, command: str, timeout: float, stdout: bytes, stderr: bytes) -> None:
        super().__init__(f"{command} was still running after {timeout:g}s and was stopped")
        self.command = command
        self.timeout = timeout
        self.stdout = stdout
        self.stderr = stderr


class OutputTooLargeError(PlatformError):
    def __init__(self, command: str, limit: int) -> None:
        super().__init__(f"{command} wrote more than the limit of {limit} bytes and was stopped")
        self.command = command
        self.limit = limit


class WatchDirectoryMissingError(PlatformError):
    def __init__(self, directory: Path) -> None:
        super().__init__(f"{directory} can't be watched: it doesn't exist")
        self.directory = directory


class WatchUnavailableError(PlatformError):
    def __init__(self, directory: Path, reason: str) -> None:
        super().__init__(f"{directory} can't be watched: {reason}")
        self.directory = directory
        self.reason = reason


class ProcessStateUnknownError(PlatformError):
    """The OS couldn't say whether a process has ended, so no answer is guessed."""

    def __init__(self, pid: int, code: int | None, text: str) -> None:
        error = "no error code" if code is None else f"error {code}"
        super().__init__(f"can't tell whether process {pid} has ended: {text} ({error})")
        self.pid = pid
        self.code = code
        self.text = text


class CloneDestinationExistsError(PlatformError):
    """A clone was asked to write over a file that exists; nothing was changed."""

    def __init__(self, destination: Path) -> None:
        super().__init__(f"can't clone to {destination}: it already exists")
        self.destination = destination


class CloneFailedError(PlatformError):
    def __init__(self, source: Path, destination: Path, reason: str) -> None:
        super().__init__(f"can't clone {source} to {destination}: {reason}")
        self.source = source
        self.destination = destination
        self.reason = reason


class ZoneUnknownError(PlatformError):
    """The machine's zone couldn't be named as an IANA zone: ``TZ`` is set but isn't one
    (``tz-not-a-zone``), or neither ``TZ`` nor the OS names one (``not-found``)."""

    def __init__(self, reason: str, *, tz: str | None = None) -> None:
        super().__init__(f"the machine's zone can't be named: {reason}")
        self.reason = reason
        self.tz = tz
