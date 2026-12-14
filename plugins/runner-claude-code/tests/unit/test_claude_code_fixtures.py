"""The Claude Code fixtures hold no secrets and record their provenance (spec:
claude-code-runner, claude-code-events)."""

import json
import re
from pathlib import Path

import pytest

TESTS_ROOT = next(p for p in Path(__file__).resolve().parents if p.name == "tests")
"""This suite's tests directory, found by name so the file can sit at any depth under it."""

FIXTURES = TESTS_ROOT.parent / "fixtures" / "claude-code"
PAUSING = TESTS_ROOT.parent / "fixtures" / "claude-code-pausing"
"""The pausing fixtures, kept apart: each replays only with its run's pausing context, which its
expected.json gives (claude-code-resume task 9.1)."""
DIRECTORIES = {
    path.name: path for root in (FIXTURES, PAUSING) for path in root.iterdir() if path.is_dir()
}
NAMES = sorted(DIRECTORIES)

SECRET_PATTERNS = {
    "Anthropic API key": re.compile(r"sk-ant-"),
    "OAuth token": re.compile(r"sk-ant-oat|oat01"),
    "bearer credential": re.compile(r"Bearer\s+\S"),
    "macOS home directory": re.compile(r"/Users/[^/\"\s]+"),
    "Linux home directory": re.compile(r"/home/[^/\"\s]+"),
    "Windows home directory": re.compile(r"[A-Za-z]:\\\\+Users\\\\+"),
    # A pattern to find temporary host paths, not a use of one.
    "host temporary path": re.compile(r"/tmp/|/private/var/|/var/folders/|\\\\Temp\\\\"),  # noqa: S108
    # In a recording the native line is a JSON string, so its quotes are escaped.
    "account usage": re.compile(r'utilization\\?":\s*(?!0\.5\b)[0-9.]+'),
}


def scan(directory: Path, home: str = str(Path.home())) -> list[str]:
    """Each line of each file in ``directory`` matching a secret pattern, as file:line: what."""
    found: list[str] = []
    for path in sorted(directory.rglob("*")):
        if not path.is_file():
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            hits = [name for name, pattern in SECRET_PATTERNS.items() if pattern.search(line)]
            if home in line:
                hits.append("the capturing user's home directory")
            found.extend(f"{path.name}:{number}: {hit}" for hit in hits)
    return found


def test_there_are_fixtures_for_each_failure_shape() -> None:
    assert {
        "is-error-success-subtype",
        "auth-retries",
        "terminated-no-result",
        "server-retries",
        "rate-limit-retries",
        "network-retries",
        "success-with-tools",
        "context-limit-refused",
        "context-limit-blocked",
        "compaction-proactive",
        "compaction-reactive",
        "pause-on-wait",
        "resume-after-wait",
    } <= set(NAMES)


@pytest.mark.parametrize("name", NAMES)
def test_a_committed_fixture_holds_no_secret_or_home_path(name: str) -> None:
    assert scan(DIRECTORIES[name]) == []


@pytest.mark.parametrize(
    ("planted", "what"),
    [
        ('{"transcript": "key sk-ant-api03-abc"}', "Anthropic API key"),
        ('{"transcript": "Authorization: Bearer abc"}', "bearer credential"),
        ('{"transcript": "cwd /Users/someone/project"}', "macOS home directory"),
        ('{"transcript": "cwd /home/someone/project"}', "Linux home directory"),
        ('{"transcript": "cwd C:\\\\Users\\\\someone"}', "Windows home directory"),
        ('{"transcript": "socket /tmp/cc-socks/1.sock"}', "host temporary path"),
        ('{"transcript": "{\\"utilization\\":0.08}"}', "account usage"),
    ],
)
def test_the_scan_names_the_fixture_and_line_of_a_planted_secret(
    tmp_path: Path, planted: str, what: str
) -> None:
    (tmp_path / "recording.jsonl").write_text(
        '{"transcript": "fine"}\n' + planted + "\n", encoding="utf-8"
    )
    assert f"recording.jsonl:2: {what}" in scan(tmp_path)


def test_the_scan_finds_the_capturing_users_home(tmp_path: Path) -> None:
    (tmp_path / "recording.jsonl").write_text(
        '{"transcript": "/srv/capturer/x"}\n', encoding="utf-8"
    )
    assert scan(tmp_path, home="/srv/capturer") == [
        "recording.jsonl:1: the capturing user's home directory"
    ]


@pytest.mark.parametrize("name", NAMES)
def test_every_fixture_records_its_version_date_command_and_scrubbing(name: str) -> None:
    provenance = json.loads((DIRECTORIES[name] / "provenance.json").read_text(encoding="utf-8"))
    assert re.fullmatch(r"\d+\.\d+\.\d+", provenance["claudeCodeVersion"])
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", provenance["date"])
    assert provenance["command"][:2] == ["claude", "-p"]
    assert provenance["scrubbing"]
    assert "credential" in provenance


@pytest.mark.parametrize("name", NAMES)
def test_every_fixture_pairs_each_native_line_with_events_and_states_its_outcome(name: str) -> None:
    lines = [
        json.loads(line)
        for line in (DIRECTORIES[name] / "recording.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert lines[0].keys() >= {"transcript"}
    assert any("event" in line for line in lines)
    expected = json.loads((DIRECTORIES[name] / "expected.json").read_text(encoding="utf-8"))
    assert {"outcome", "errorCode", "exitCode", "withoutFailFast"} <= expected.keys()


USAGE_COUNTERS = {
    "input_tokens": "inputTokens",
    "output_tokens": "outputTokens",
    "cache_read_input_tokens": "cacheReadTokens",
    "cache_creation_input_tokens": "cacheWriteTokens",
}
"""The contract's usage mapping (contributing/runners.md, "Mapping an engine: Claude Code")."""


@pytest.mark.parametrize("name", NAMES)
def test_each_result_events_usage_has_every_counter_its_native_result_record_has(
    name: str,
) -> None:
    lines = [
        json.loads(line)
        for line in (DIRECTORIES[name] / "recording.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    native = [json.loads(line["transcript"]) for line in lines if "transcript" in line]
    native_results = [record for record in native if record.get("type") == "result"]
    events = [line["event"] for line in lines if line.get("event", {}).get("type") == "result"]
    assert len(native_results) == len(events)
    for record, event in zip(native_results, events, strict=True):
        expected = {
            ours: record["usage"][theirs]
            for theirs, ours in USAGE_COUNTERS.items()
            if isinstance(record.get("usage", {}).get(theirs), int)
        }
        assert event.get("usage", {}) == expected


# Requirement: Claude Code's compaction is a context event (compaction-opt-in)


@pytest.mark.parametrize("name", ["compaction-proactive", "compaction-reactive"])
def test_a_compaction_fixture_has_one_context_event_before_the_turn_after_it(name: str) -> None:
    events = [
        json.loads(line)["event"]
        for line in (DIRECTORIES[name] / "recording.jsonl").read_text(encoding="utf-8").splitlines()
        if "event" in json.loads(line)
    ]
    (context,) = [e for e in events if e["type"] == "context"]
    assert (context["kind"], context["by"]) == ("compacted", "engine")
    assert context["tokensBefore"] > context["tokensAfter"] > 0
    after = events[events.index(context) + 1 :]
    assert [e["type"] for e in after] == ["turn", "result"]
    assert after[-1]["status"] == "ok"
