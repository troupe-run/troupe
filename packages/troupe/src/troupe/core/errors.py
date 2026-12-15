"""Structured errors, mirroring protocol/schemas/error.schema.json.

Every failure troupe reports is a TroupeError. Surfaces render it in their own words; the code
identifies it. Each code is declared once, in troupe.core.error_codes.CODES, with the exit code the
CLI uses for it and its meaning.
"""

from dataclasses import dataclass, field
from typing import Any

# Re-exported: callers name the catalogue as troupe.core.errors.CODES.
from troupe.core.error_codes import CODES as CODES
from troupe.core.error_codes import ErrorCode as ErrorCode
from troupe.core.exit_codes import ExitCode

BUG_REPORT_URL = "https://github.com/troupe-run/troupe/issues"


@dataclass(eq=False)
class TroupeError(Exception):
    """A failure with a stable code, the problem, the fix, and optionally the path concerned."""

    code: str
    problem: str
    fix: str
    path: str | None = None
    details: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.code not in CODES:
            msg = f"undeclared error code {self.code!r}: add it to troupe.core.error_codes.CODES"
            raise ValueError(msg)
        super().__init__(self.problem)

    @property
    def exit_code(self) -> ExitCode:
        return CODES[self.code].exit

    def to_data(self) -> dict[str, Any]:
        """The error as protocol data (error.schema.json)."""
        data: dict[str, Any] = {"code": self.code, "problem": self.problem, "fix": self.fix}
        if self.path is not None:
            data["path"] = self.path
        if self.details:
            data["details"] = self.details
        return data
