"""OpenSpec's strict validation, run locally with exactly the version the guard pins on GitHub.

Usage: uv run scripts/openspec_pinned.py

The guard's openspec-strict rule runs on GitHub with the OpenSpec that `.github/workflows/guard.yml`
pins as OPENSPEC_VERSION. A contributor's own OpenSpec may be another version that judges
differently (2.3.0 accepts a requirement over 500 characters that 2.0.0 refuses), so this reads the
pin from guard.yml on every run and validates every main spec and active change with that version,
judging the report with the guard's own reading and refusal (spec: quality-check;
check-pinned-openspec design D1-D4). scripts/check.py runs it as its `openspec strict` gate.

The version comes from an `openspec` on PATH that reports the pin, otherwise from npx at the pin,
offline first. Anything else is a refusal naming the pin and the fix: never a pass, a skip, or a
run with another version. On GitHub Actions it runs nothing and says so: the guard job validates
OpenSpec at the same pin (design D6).
"""

import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import TextIO

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import guard  # noqa: E402  (scripts/guard.py holds openspec-strict's reading and refusal)

PACKAGE = "@fission-ai/openspec"
"""The npm package guard.yml installs at the pin."""

VALIDATE = ("validate", "--all", "--strict", "--json", "--no-interactive")
"""The validation the guard runs (guard-strict-openspec design D1, D2)."""

NPX_TIMEOUT_SECONDS = 180.0
"""How long an npx call may run: longer than the guard's limit, since the first run after a pin
moves downloads the package (design D5). An `openspec` on PATH gets the guard's own limit."""

ERROR_TAIL = 500
"""How much of a failed command's error output a refusal quotes, as the guard does."""

PIN_LINE = re.compile(r"^\s*OPENSPEC_VERSION:(.*)$")
EXACT_VERSION = re.compile(r"\d+\.\d+\.\d+")
CI_NOTE = "openspec strict: not run on CI; the guard job validates OpenSpec at the same pin."

Which = Callable[[str], str | None]
Call = Callable[[Sequence[str], Path, float], subprocess.CompletedProcess[str]]


class PinError(Exception):
    """guard.yml doesn't hold exactly one exact OPENSPEC_VERSION (design D3)."""


def _pin_value(raw: str) -> str:
    value = re.sub(r"\s+#.*$", "", raw).strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        value = value[1:-1]
    return value


def read_pin(root: Path) -> str:
    """The exact OpenSpec version guard.yml pins; PinError naming the file and what it found."""
    path = guard.OPENSPEC_PIN
    delivered = "It's delivered from troupe-run/infrastructure: fix it there, never by hand."
    try:
        text = (root / path).read_text(encoding="utf-8")
    except FileNotFoundError:
        raise PinError(f"{path} doesn't exist, so there's no OpenSpec pin. {delivered}") from None
    except (OSError, UnicodeDecodeError) as error:
        raise PinError(f"couldn't read {path}: {error}. {delivered}") from None
    values = [
        _pin_value(match.group(1))
        for line in text.splitlines()
        if (match := PIN_LINE.match(line)) is not None
    ]
    if len(values) != 1:
        found = "none" if not values else ", ".join(repr(v) for v in values)
        raise PinError(
            f"{path} must set OPENSPEC_VERSION exactly once; it sets it {len(values)} times "
            f"({found}). {delivered}"
        )
    if EXACT_VERSION.fullmatch(values[0]) is None:
        raise PinError(
            f"{path} sets OPENSPEC_VERSION to {values[0]!r}, which isn't an exact version "
            f"(<major>.<minor>.<patch>). {delivered}"
        )
    return values[0]


def quiet_env(env: Mapping[str, str]) -> dict[str, str]:
    """The environment OpenSpec runs in: telemetry off, and no token, as in the guard."""
    kept = {k: v for k, v in env.items() if k != "GITHUB_TOKEN"}
    return kept | {"OPENSPEC_TELEMETRY": "0", "DO_NOT_TRACK": "1"}


def call(command: Sequence[str], cwd: Path, timeout: float) -> subprocess.CompletedProcess[str]:
    """Run one OpenSpec command, capturing its output; TimeoutExpired past ``timeout``."""
    return subprocess.run(
        list(command),
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        env=quiet_env(os.environ),
        timeout=timeout,
    )


def _install_pin(pin: str) -> str:
    return f"Or install the pin: `npm install --global {PACKAGE}@{pin}`."


def _fixes(pin: str) -> str:
    return (
        f"Install Node (https://nodejs.org), which brings npx, so the check runs OpenSpec {pin} "
        f"through it. {_install_pin(pin)}"
    )


def _tail(result: subprocess.CompletedProcess[str]) -> str:
    return (result.stderr.strip() or result.stdout.strip())[-ERROR_TAIL:] or "(empty)"


def _run(
    run: Call, command: Sequence[str], root: Path, timeout: float
) -> subprocess.CompletedProcess[str]:
    """``run`` the command, turning a timeout into the refusal the guard gives for one."""
    try:
        return run(command, root, timeout)
    except subprocess.TimeoutExpired:
        raise guard.OpenSpecUnavailableError(
            f"`{' '.join(command)}` ran for more than {timeout:g} seconds.",
            "Re-run the check. If it times out again, run that command yourself to see why.",
        ) from None


def pinned_command(pin: str, root: Path, which: Which, run: Call) -> tuple[list[str], float]:
    """The command that runs OpenSpec at exactly ``pin``, and its time limit (design D4)."""
    local = which("openspec")
    found = ""
    if local is not None:
        limit = guard.OPENSPEC_TIMEOUT_SECONDS
        version = _run(run, [local, "--version"], root, limit)
        shown = version.stdout.strip() if version.returncode == 0 else "(no version)"
        if shown == pin:
            return [local], limit
        found = f" (the OpenSpec on PATH reports {shown})"
    npx = which("npx")
    where = f"OpenSpec {pin}, the version {guard.OPENSPEC_PIN} pins"
    if npx is None:
        raise guard.OpenSpecUnavailableError(
            f"{where}, isn't on PATH{found}, and npx isn't either.", _fixes(pin)
        )
    command = [npx, "--yes", "--prefer-offline", f"{PACKAGE}@{pin}"]
    version = _run(run, [*command, "--version"], root, NPX_TIMEOUT_SECONDS)
    if version.returncode != 0:
        raise guard.OpenSpecUnavailableError(
            f"npx couldn't run {where}{found}: it exited {version.returncode}, and its error "
            f"output ends: {_tail(version)}",
            f"Offline, run the check once online so npm caches the pin. {_install_pin(pin)}",
        )
    shown = version.stdout.strip()
    if shown != pin:
        raise guard.OpenSpecUnavailableError(
            f"npx was asked for {where}, but what ran reports {shown or '(no version)'}.",
            f"Run `npx --yes {PACKAGE}@{pin} --version` to see what npm resolves. "
            f"{_install_pin(pin)}",
        )
    return command, NPX_TIMEOUT_SECONDS


def pinned_runner(
    pin: str, which: Which = shutil.which, run: Call = call
) -> Callable[[Path], guard.OpenSpecRun]:
    """A runner for guard.openspec_strict that validates with exactly ``pin``, or raises
    guard.OpenSpecUnavailableError before validating anything."""

    def validate(root: Path) -> guard.OpenSpecRun:
        command, limit = pinned_command(pin, root, which, run)
        result = _run(run, [*command, *VALIDATE], root, limit)
        return guard.OpenSpecRun(result.returncode, result.stdout, result.stderr, pin)

    return validate


def main(
    root: Path = ROOT,
    env: Mapping[str, str] = os.environ,
    which: Which = shutil.which,
    run: Call = call,
    out: TextIO = sys.stdout,
) -> int:
    if env.get("GITHUB_ACTIONS") == "true":
        print(CI_NOTE, file=out)
        return 0
    try:
        pin = read_pin(root)
    except PinError as error:
        print(f"openspec strict: {error}", file=out)
        return 1
    notes: list[str] = []
    decision = guard.openspec_strict(
        root, guard.OpenSpecScope(everything=True), pinned_runner(pin, which, run), notes
    )
    for note in notes:
        print(note, file=out)
    if decision.refused:
        print(decision.text(), file=out)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
