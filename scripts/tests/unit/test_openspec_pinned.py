"""The openspec strict gate validates with exactly guard.yml's pin, or refuses naming the pin and
the fix (spec: openspec-gate; check-pinned-openspec design D1-D6). Stand-in `which` and `run` keep
every test in its process; the real OpenSpec is exercised by hand (tasks 3.2)."""

import io
import json
import subprocess
from collections.abc import Sequence
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

import guard
import openspec_pinned

PIN = "2.0.0"
LOCAL = "/bin/openspec"
NPX = "/bin/npx"
NPX_COMMAND = (NPX, "--yes", "--prefer-offline", f"@fission-ai/openspec@{PIN}")


def guard_yml(root: Path, *pin_lines: str) -> None:
    workflows = root / ".github" / "workflows"
    workflows.mkdir(parents=True, exist_ok=True)
    body = "\n".join(["name: guard", "jobs:", "  guard:", "    env:", *pin_lines, ""])
    (workflows / "guard.yml").write_text(body, encoding="utf-8")


def report(*items: tuple[str, str, bool, list[dict[str, str]]]) -> str:
    entries = [
        {"id": name, "type": kind, "valid": valid, "issues": issues}
        for kind, name, valid, issues in items
    ]
    return json.dumps({"items": entries})


VALID = report(("spec", "runs", True, []), ("change", "a-change", True, []))
TOO_LONG = report(
    ("spec", "runs", True, []),
    (
        "change",
        "a-change",
        False,
        [
            {
                "level": "ERROR",
                "path": "runs/spec.md",
                "message": "Requirement text is too long (max 500 characters)",
            }
        ],
    ),
)


class Stand:
    """Stand-in executables: what's on PATH, and what each command prints."""

    def __init__(self, on_path: dict[str, str], answers: dict[tuple[str, ...], object]) -> None:
        self.on_path = on_path
        self.answers = answers
        self.calls: list[tuple[tuple[str, ...], float]] = []

    def which(self, name: str) -> str | None:
        return self.on_path.get(name)

    def run(
        self, command: Sequence[str], cwd: Path, timeout: float
    ) -> subprocess.CompletedProcess[str]:
        key = tuple(command)
        self.calls.append((key, timeout))
        answer = self.answers[key]
        if isinstance(answer, BaseException):
            raise answer
        assert isinstance(answer, tuple)
        status, stdout, stderr = answer
        return subprocess.CompletedProcess(list(command), status, stdout, stderr)

    def validated(self) -> bool:
        return any(key[-5:] == openspec_pinned.VALIDATE for key, _ in self.calls)


@pytest.fixture
def root(tmp_path: Path) -> Path:
    guard_yml(tmp_path, f"      OPENSPEC_VERSION: {PIN}")
    (tmp_path / "openspec").mkdir()
    return tmp_path


def gate(root: Path, stand: Stand, env: dict[str, str] | None = None) -> tuple[int, str]:
    out = io.StringIO()
    code = openspec_pinned.main(root, env or {}, stand.which, stand.run, out)
    return code, out.getvalue()


def guards(root: Path, stand: Stand) -> tuple[guard.Decision, list[str]]:
    """What the delivered guard decides and notes for the same inputs, run with a twin of the
    test's stand-ins, so the expected output is built by the guard rather than copied from it
    (delivered-wording design D2)."""
    twin = Stand(stand.on_path, stand.answers)
    notes: list[str] = []
    decision = guard.openspec_strict(
        root,
        guard.OpenSpecScope(everything=True),
        run=openspec_pinned.pinned_runner(PIN, twin.which, twin.run),
        notes=notes,
    )
    return decision, notes


# --- reading the pin (design D3) ---------------------------------------------------------------


@pytest.mark.parametrize(
    "line",
    [
        "      OPENSPEC_VERSION: 2.0.0",
        '      OPENSPEC_VERSION: "2.0.0"',
        "      OPENSPEC_VERSION: '2.0.0'",
        "      OPENSPEC_VERSION: 2.0.0 # moved by pull request",
    ],
    ids=["plain", "double-quoted", "single-quoted", "commented"],
)
def test_the_pin_is_read_from_guard_yml(tmp_path: Path, line: str) -> None:
    guard_yml(tmp_path, line)
    assert openspec_pinned.read_pin(tmp_path) == "2.0.0"


def test_the_pin_file_is_the_guards_own_constant() -> None:
    assert guard.OPENSPEC_PIN == ".github/workflows/guard.yml"


def test_a_missing_guard_yml_is_refused_naming_the_file_and_its_source(tmp_path: Path) -> None:
    with pytest.raises(openspec_pinned.PinError) as refused:
        openspec_pinned.read_pin(tmp_path)
    assert ".github/workflows/guard.yml doesn't exist" in str(refused.value)
    assert "troupe-run/infrastructure" in str(refused.value)


@pytest.mark.parametrize(
    ("lines", "said"),
    [
        ((), "sets it 0 times (none)"),
        (
            ("      OPENSPEC_VERSION: 2.0.0", "      OPENSPEC_VERSION: 2.1.0"),
            "sets it 2 times ('2.0.0', '2.1.0')",
        ),
        (("      OPENSPEC_VERSION: ^2.0.0",), "'^2.0.0', which isn't an exact version"),
        (("      OPENSPEC_VERSION: latest",), "'latest', which isn't an exact version"),
        (("      OPENSPEC_VERSION:",), "'', which isn't an exact version"),
        (("      OPENSPEC_VERSION: 2.0",), "'2.0', which isn't an exact version"),
    ],
    ids=["none", "two", "range", "tag", "empty", "partial"],
)
def test_a_malformed_pin_is_refused_naming_what_was_found(
    tmp_path: Path, lines: tuple[str, ...], said: str
) -> None:
    guard_yml(tmp_path, *lines)
    with pytest.raises(openspec_pinned.PinError) as refused:
        openspec_pinned.read_pin(tmp_path)
    assert ".github/workflows/guard.yml" in str(refused.value)
    assert said in str(refused.value)
    assert "troupe-run/infrastructure" in str(refused.value)


@given(st.from_regex(r"\A\d{1,3}\.\d{1,3}\.\d{1,3}\Z"))
def test_any_exact_version_is_read_back_as_written(version: str) -> None:
    text = f"    env:\n      OPENSPEC_VERSION: {version}\n"
    values = [
        openspec_pinned._pin_value(m.group(1))
        for line in text.splitlines()
        if (m := openspec_pinned.PIN_LINE.match(line))
    ]
    assert values == [version]


def test_a_malformed_pin_fails_the_gate_without_running_anything(tmp_path: Path) -> None:
    guard_yml(tmp_path, "      OPENSPEC_VERSION: ^2.0.0")
    stand = Stand({"npx": NPX}, {})
    code, out = gate(tmp_path, stand)
    assert code == 1
    assert out.startswith("openspec strict: ")
    assert "'^2.0.0'" in out
    assert stand.calls == []


# --- finding the pinned version (design D4, D5) -------------------------------------------------


def test_an_openspec_on_path_at_the_pin_runs_the_validation(root: Path) -> None:
    stand = Stand(
        {"openspec": LOCAL, "npx": NPX},
        {
            (LOCAL, "--version"): (0, f"{PIN}\n", ""),
            (LOCAL, *openspec_pinned.VALIDATE): (0, VALID, ""),
        },
    )
    code, out = gate(root, stand)
    assert code == 0
    decision, notes = guards(root, stand)
    assert not decision.refused
    assert notes
    assert all(note in out for note in notes)
    assert PIN in out
    assert all(key[0] == LOCAL for key, _ in stand.calls)
    assert {limit for _, limit in stand.calls} == {guard.OPENSPEC_TIMEOUT_SECONDS}


def test_an_openspec_on_path_at_another_version_gives_way_to_npx_at_the_pin(root: Path) -> None:
    stand = Stand(
        {"openspec": LOCAL, "npx": NPX},
        {
            (LOCAL, "--version"): (0, "2.4.0\n", ""),
            (*NPX_COMMAND, "--version"): (0, f"{PIN}\n", ""),
            (*NPX_COMMAND, *openspec_pinned.VALIDATE): (0, VALID, ""),
        },
    )
    code, _ = gate(root, stand)
    assert code == 0
    validate = [key for key, _ in stand.calls if key[-5:] == openspec_pinned.VALIDATE]
    assert validate == [(*NPX_COMMAND, *openspec_pinned.VALIDATE)]
    npx_limits = {limit for key, limit in stand.calls if key[0] == NPX}
    assert npx_limits == {openspec_pinned.NPX_TIMEOUT_SECONDS}


def test_the_pin_too_long_for_a_later_version_fails_the_gate_naming_the_requirement(
    root: Path,
) -> None:
    stand = Stand(
        {"openspec": LOCAL, "npx": NPX},
        {
            (LOCAL, "--version"): (0, "2.3.0\n", ""),
            (*NPX_COMMAND, "--version"): (0, f"{PIN}\n", ""),
            (*NPX_COMMAND, *openspec_pinned.VALIDATE): (1, TOO_LONG, ""),
        },
    )
    code, out = gate(root, stand)
    assert code == 1
    decision, notes = guards(root, stand)
    assert decision.rule == guard.OPENSPEC_RULE
    assert decision.refused
    assert all(note in out for note in notes)
    assert decision.text() in out
    assert "a-change" in out
    assert "too long (max 500 characters)" in out  # OpenSpec's own message, passed through
    assert PIN in out


def test_no_npx_and_no_openspec_at_the_pin_is_refused_naming_both_fixes(root: Path) -> None:
    stand = Stand({"openspec": LOCAL}, {(LOCAL, "--version"): (0, "2.4.0\n", "")})
    code, out = gate(root, stand)
    assert code == 1
    assert "OpenSpec 2.0.0, the version .github/workflows/guard.yml pins, isn't on PATH" in out
    assert "(the OpenSpec on PATH reports 2.4.0), and npx isn't either" in out
    assert "Install Node" in out
    assert "npm install --global @fission-ai/openspec@2.0.0" in out
    assert not stand.validated()


def test_nothing_on_path_is_refused_the_same_way(root: Path) -> None:
    code, out = gate(root, Stand({}, {}))
    assert code == 1
    assert "isn't on PATH, and npx isn't either" in out


def test_npx_offline_without_the_pin_cached_is_refused_with_its_error_and_the_fix(
    root: Path,
) -> None:
    npm_error = "npm error code ENOTCACHED\n" + "x" * 600 + "\nno cached response is available."
    stand = Stand({"npx": NPX}, {(*NPX_COMMAND, "--version"): (1, "", npm_error)})
    code, out = gate(root, stand)
    assert code == 1
    assert "npx couldn't run OpenSpec 2.0.0" in out
    assert "it exited 1" in out
    assert "no cached response is available." in out
    assert "ENOTCACHED" not in out  # only the error's last 500 characters
    assert "run the check once online so npm caches the pin" in out
    assert "npm install --global @fission-ai/openspec@2.0.0" in out
    assert not stand.validated()


def test_npx_that_reports_another_version_is_refused_naming_both(root: Path) -> None:
    stand = Stand({"npx": NPX}, {(*NPX_COMMAND, "--version"): (0, "2.4.0\n", "")})
    code, out = gate(root, stand)
    assert code == 1
    assert "asked for OpenSpec 2.0.0" in out
    assert "what ran reports 2.4.0" in out
    assert not stand.validated()


def test_a_broken_openspec_on_path_gives_way_to_npx(root: Path) -> None:
    stand = Stand(
        {"openspec": LOCAL, "npx": NPX},
        {
            (LOCAL, "--version"): (1, "", "boom"),
            (*NPX_COMMAND, "--version"): (0, f"{PIN}\n", ""),
            (*NPX_COMMAND, *openspec_pinned.VALIDATE): (0, VALID, ""),
        },
    )
    assert gate(root, stand)[0] == 0


def test_a_validation_that_runs_too_long_fails_naming_the_limit(root: Path) -> None:
    stand = Stand(
        {"npx": NPX},
        {
            (*NPX_COMMAND, "--version"): (0, f"{PIN}\n", ""),
            (*NPX_COMMAND, *openspec_pinned.VALIDATE): subprocess.TimeoutExpired("npx", 180.0),
        },
    )
    code, out = gate(root, stand)
    assert code == 1
    assert "ran for more than 180 seconds" in out


def test_an_unreadable_report_fails_rather_than_passes(root: Path) -> None:
    stand = Stand(
        {"openspec": LOCAL},
        {
            (LOCAL, "--version"): (0, f"{PIN}\n", ""),
            (LOCAL, *openspec_pinned.VALIDATE): (0, "not json", "oops"),
        },
    )
    code, out = gate(root, stand)
    assert code == 1
    decision, _ = guards(root, stand)
    assert decision.rule == guard.OPENSPEC_RULE
    assert decision.refused
    assert decision.text() in out
    assert PIN in out


def test_openspec_runs_with_telemetry_off_and_no_token() -> None:
    env = openspec_pinned.quiet_env({"PATH": "/bin", "GITHUB_TOKEN": "secret"})
    assert env == {"PATH": "/bin", "OPENSPEC_TELEMETRY": "0", "DO_NOT_TRACK": "1"}


# --- on CI (design D6) ----------------------------------------------------------------------------


def test_on_github_actions_the_gate_says_the_guard_job_validates_and_runs_nothing(
    tmp_path: Path,
) -> None:
    stand = Stand({}, {})
    code, out = gate(tmp_path, stand, {"GITHUB_ACTIONS": "true"})
    assert code == 0
    assert out.strip() == openspec_pinned.CI_NOTE
    assert "the guard job validates OpenSpec at the same pin" in out
    assert stand.calls == []
