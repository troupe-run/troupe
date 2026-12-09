"""What a run offered no pausing tools must keep doing, recorded from main's runner before the
claude-code-resume change (design, "What must stay the same", S1, S3, S4, S5, S8).

``uv run python plugins/runner-claude-code/tests/claude_code_golden.py`` writes
``golden/unchanged.json`` from the code as it is. It was run once, on main's code, and that file
was committed before any runner code changed, so the test that reads it
(unit/test_claude_code_unchanged.py) holds the change to main's behaviour. Don't regenerate it to
make a test pass: a difference is either a regression or a deliberate change the design names.

The launches are kept as SHA-256 digests, so the file stays small enough to review: each case
(regenerated from the fixed seed, its digest checking the generator hasn't drifted) and main's
launch for it. To see main's launch in full, run this file on main's code
(``git worktree add`` a checkout of the change's base) and read the case's entry.
"""

import hashlib
import io
import json
import random
import sys
from collections.abc import Iterator
from pathlib import Path, PurePath, PurePosixPath
from typing import Any

from troupe_plugin_sdk import values
from troupe_plugin_sdk.declaration import Declaration
from troupe_plugin_sdk.effects import Effects
from troupe_plugin_sdk.outputs import Output
from troupe_runner_claude_code.command import build
from troupe_runner_claude_code.effects_server import Server, write_config
from troupe_runner_claude_code.options import parse_options
from troupe_runner_claude_code.permissions import ClaudeCodePermissions

HERE = Path(__file__).resolve().parent
GOLDEN = HERE / "golden" / "unchanged.json"
PLUGIN = HERE.parent
FIXTURES = PLUGIN / "fixtures" / "claude-code"
ERRORS_SCHEMA = PLUGIN / "src" / "troupe_runner_claude_code" / "schemas" / "errors.schema.json"

CLAUDE = Path("/opt/claude/bin/claude")
WORKSPACE = PurePosixPath("/w/t")
SCRATCH = PurePosixPath("/s/run")
SERVER = ["/py/python", "-m", "troupe_runner_claude_code.effects_server", "/p/effects.json"]
PRIVATE = "<private>"
SEED = 655
CASES = 80

_MODELS = [None, "claude-sonnet-5-5", "claude-haiku-5-5"]
_BUDGETS = [None, 0.1, 2, 12.5]
_MODES = [None, "dontAsk", "plan"]
_ALLOWED = [[], ["Read"], ["Bash(git status)", "Read"], ["Grep", "Glob(**/*.md)"]]
_DISALLOWED = [[], ["WebFetch"], ["Bash(rm *)"]]
_SOURCES = [None, [], ["project"], ["user", "project", "local"]]
_WRITE = [(), ("out/**",), ("src/*.py", "docs/**")]
_DELETE = [(), ("drafts/**",)]
_MOVE = [(), ("drafts/**",)]
_CHARACTERS = [None, "You review code.", 'say "hi"\nthen stop', "Grüße, 世界"]
_DIRECTIONS = ["say hi", "Fix the build.\nThen stop.", 'quote "this" and $HOME']
_ENVIRONMENTS: list[dict[str, str]] = [
    {},
    {"PATH": "/usr/bin", "HOME": "/home/p"},
    {"PATH": "/usr/bin", "DISABLE_AUTO_COMPACT": "1"},
]


def cases() -> Iterator[dict[str, Any]]:
    """The generated run starts, the same every time (a fixed seed), each a plain JSON object."""
    rng = random.Random(SEED)  # noqa: S311 - repeatable test inputs, not secrets
    for _ in range(CASES):
        options: dict[str, Any] = {}
        for key, choices in (
            ("model", _MODELS),
            ("maxBudgetUsd", _BUDGETS),
            ("permissionMode", _MODES),
            ("settingSources", _SOURCES),
        ):
            value = rng.choice(choices)
            if value is not None:
                options[key] = value
        for key, lists in (("allowedTools", _ALLOWED), ("disallowedTools", _DISALLOWED)):
            value = rng.choice(lists)
            if value:
                options[key] = value
        yield {
            "options": options,
            "write": list(rng.choice(_WRITE)),
            "delete": list(rng.choice(_DELETE)),
            "move": list(rng.choice(_MOVE)),
            "character": rng.choice(_CHARACTERS),
            "direction": rng.choice(_DIRECTIONS),
            "env": rng.choice(_ENVIRONMENTS),
            "compact": rng.random() < 0.5,
            "scratch": rng.random() < 0.8,
            "stepTools": rng.random() < 0.6,
            "outputs": rng.random() < 0.3,
        }


def digest(value: object) -> str:
    """The SHA-256 of ``value`` as canonical JSON (sorted keys, UTF-8): how the golden file keeps
    each case and launch."""
    text = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _declaration(case: dict[str, Any]) -> Declaration:
    outputs = {"pr": Output(values.Number())} if case["outputs"] else {}
    return Declaration(
        Effects(write=tuple(case["write"]), delete=tuple(case["delete"]), move=tuple(case["move"])),
        WORKSPACE,
        SCRATCH if case["scratch"] else None,
        outputs,
        "Australia/Sydney" if outputs else None,
    )


def _text(path: Path) -> str | None:
    return path.read_text(encoding="utf-8") if path.exists() else None


def launch(case: dict[str, Any], private: Path) -> dict[str, Any]:
    """What ``case`` launches: argv, stdin, environment and the private files' text, with the
    private directory's path written as ``<private>``."""
    options = parse_options(case["options"])
    rules = ClaudeCodePermissions(options).translate(
        _declaration(case), step_tools=case["stepTools"]
    )
    launched = build(
        CLAUDE,
        options,
        case["direction"],
        case["character"],
        private,
        dict(case["env"]),
        rules,
        SERVER,
        compact=case["compact"],
    )

    files = {name: _text(private / name) for name in ("settings.json", "mcp.json", "character.md")}
    hidden: dict[str, Any] = hide(
        {
            "argv": launched.argv,
            "stdin": launched.stdin.decode("utf-8"),
            "env": launched.env,
            "overridden": list(launched.overridden),
            "files": files,
        },
        private,
    )
    return hidden


def hide(value: Any, private: Path) -> Any:  # noqa: ANN401 - a JSON value
    """``value`` with this machine's native paths as placeholders, so the golden file reads the
    same on every platform: a value that is exactly the scratch directory or claude, and the
    private directory where a path starts with it (its rest written with ``/``), raw or inside a
    file's JSON."""
    if isinstance(value, str):
        exact = {str(PurePath(SCRATCH)): "<scratch>", str(CLAUDE): "<claude>"}
        if value in exact:
            return exact[value]
        root = str(private)
        if value.startswith(root):
            return PRIVATE + value[len(root) :].replace("\\", "/")
        escaped = json.dumps(root)[1:-1]
        return value.replace(escaped, PRIVATE)
    if isinstance(value, list):
        return [hide(item, private) for item in value]
    if isinstance(value, dict):
        return {key: hide(item, private) for key, item in value.items()}
    return value


SERVER_CONFIGS: list[dict[str, Any]] = [
    {"tools": ["Delete"], "delete": ["drafts/**"], "move": [], "outputs": False},
    {"tools": ["Move"], "delete": [], "move": ["drafts/**"], "outputs": False},
    {"tools": ["Delete", "Move", "Steps"], "delete": ["a/**"], "move": ["b/**"], "outputs": False},
    {"tools": ["Steps"], "delete": [], "move": [], "outputs": False},
    {"tools": ["Steps", "Output"], "delete": [], "move": [], "outputs": True},
]


def tools_list(config: dict[str, Any], directory: Path) -> object:
    """The server's ``tools/list`` answer for ``config``, run without pausing."""
    workspace = directory / "w"
    workspace.mkdir(parents=True, exist_ok=True)
    outputs = {"pr": Output(values.Number())} if config["outputs"] else {}
    declaration = Declaration(
        Effects(delete=tuple(config["delete"]), move=tuple(config["move"])),
        workspace,
        None,
        outputs,
        "Australia/Sydney" if outputs else None,
    )
    path = directory / "effects.json"
    write_config(
        path,
        run_id="0f8fad5b-d9cb-469f-a165-70867728950e",
        declaration=declaration,
        tools=tuple(config["tools"]),
        event_max_bytes=65536,
        outputs_file=directory / "outputs.json",
    )
    server = Server(json.loads(path.read_bytes()), stderr=io.BytesIO())
    answer = server.answer({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    if answer is None:
        raise AssertionError("tools/list got no answer")
    return answer["result"]


def fixture_hashes() -> dict[str, str]:
    """The sha256 of each committed fixture file, by its path under the fixtures directory."""
    return {
        path.relative_to(FIXTURES).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(FIXTURES.rglob("*"))
        if path.is_file()
    }


def error_codes() -> list[str]:
    schema = json.loads(ERRORS_SCHEMA.read_text(encoding="utf-8"))
    return sorted(_codes(schema))


def _codes(node: object) -> set[str]:
    """Every ``code`` const the errors schema names."""
    found: set[str] = set()
    if isinstance(node, dict):
        code = node.get("code")
        if isinstance(code, dict) and isinstance(code.get("const"), str):
            found.add(code["const"])
        for value in node.values():
            found |= _codes(value)
    elif isinstance(node, list):
        for value in node:
            found |= _codes(value)
    return found


def record(scratch: Path) -> dict[str, Any]:
    """Everything the golden file holds, from the code as it is."""
    launches = []
    for index, case in enumerate(cases()):
        private = scratch / f"private-{index}"
        private.mkdir()
        launches.append({"caseSha256": digest(case), "launchSha256": digest(launch(case, private))})
    lists = []
    for index, config in enumerate(SERVER_CONFIGS):
        lists.append({"config": config, "tools": tools_list(config, scratch / f"server-{index}")})
    return {
        "launches": launches,
        "toolsLists": lists,
        "fixtures": fixture_hashes(),
        "errorCodes": error_codes(),
    }


def main() -> None:
    import tempfile

    with tempfile.TemporaryDirectory() as scratch:
        data = record(Path(scratch))
    GOLDEN.parent.mkdir(exist_ok=True)
    GOLDEN.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(f"wrote {GOLDEN}\n")


if __name__ == "__main__":
    main()
