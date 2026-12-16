"""Check that every file naming a Python version agrees with the supported range.

Spec: python-support.

The root pyproject.toml's requires-python is the one place the supported versions are decided
(python-version-bounds design D1), and it allows one version, or two while a new CPython release
comes in (python-3-15-only design D1). Every workspace member must declare the same bound, CI's
matrices must test exactly the versions it allows, .python-version, ruff's target, mypy's version
and the config models' generator must name the lowest of them, every single-version pin in a
workflow or the flake hunt's Dockerfile, and every --python pin in a workflow or a delivered file,
must name one of them, and the README and the install page must say them (python-current-minus-one
design D2, D3; delivered-py314 design D2; python-3-15-only design D2). troupe's own workflows run
nothing on the runner's python3. The Python files troupe-run/infrastructure delivers are linted and
formatted at their source: scripts/check.py excludes them from ruff, read from the delivery
manifest, and ruff's configuration lists none (delivered-py314 design D1; delivered-file-lists
design D1, D2). It runs as a test, inside scripts/check.py; each problem names the file to fix.
scripts/on.py reads the supported versions from here too.

Standard library only, like check.py.
"""

import json
import re
import tomllib
from pathlib import Path
from typing import Any

import release_config

PYPROJECT = "pyproject.toml"
CI = ".github/workflows/ci.yml"
RELEASE_CHECK = ".github/workflows/release-install-check.yml"
"""Installs each release on every supported Python too (install-from-tag design D5)."""
MATRICES = {CI: "the check job's", RELEASE_CHECK: "the install job's"}
"""Each workflow whose Python matrix must be the supported versions, and the job it's in."""
PIN = ".python-version"
WORKFLOWS = ".github/workflows"
DOCKERFILE = "scripts/flake_hunt.Dockerfile"
GENERATOR = "scripts/generate_models.py"
"""Generates config's models for a target Python, which must be the lowest supported version."""
README = "README.md"
DOCS = (README, "docs/opening-night/install.md")
"""The pages that say which Pythons troupe needs, in the words `Python 3.X`, or `Python 3.X to 3.Y`
during a transition."""
RULE = "contributing/releasing.md"
"""Where the supported version is written ("Supported Python versions"), linking the central rule
for bringing in the next one (troupe-run/infrastructure#589)."""
WINDOW = 2
"""The most minor versions the bound may allow: one, or two during a transition (python-3-15-only
design D1)."""
DELIVERY = ".github/guard-delivery.json"
"""The files troupe-run/infrastructure delivers, which it lints and formats itself."""
SCRIPTS = "scripts"

_MINOR = r"3\.(0|[1-9][0-9]*)"
_BOUND = re.compile(rf"\s*>=\s*{_MINOR}\s*,\s*<\s*{_MINOR}\s*")
"""The only form a bound may take (design D2): with no packaging library, nothing is guessed."""
_MATRIX = re.compile(r"^\s*python:\s*\[(.*)\]\s*$", re.MULTILINE)
_ENTRY = re.compile(rf"([\"']){_MINOR}\1")
_SINGLE = re.compile(r"^\s*-?\s*python(?:-version)?:\s*([^\s\[#][^#]*?)\s*(?:#.*)?$", re.MULTILINE)
"""A step's python-version, or a matrix include's python: one version, not the matrix's list."""
_PYTHON_PIN = re.compile(r"--python(?:=|[ \t]+)(\S+)")
"""A command's --python value: uv's, or a script's that passes it on (delivered-py314 design D2)."""
_PIN_VERSION = re.compile(rf"{_MINOR}")
_RUNNER_PYTHON = re.compile(r"(?<![\w.\-/])python3(?![\w.])")
"""The runner's own python3, as a command or a step's shell."""
_GENERATOR_TARGET = re.compile(r'"--target-python-version",\s*"([^"]*)"')
_DOCKER_ARG = re.compile(r"^ARG PY=(.*)$", re.MULTILINE)
_NEEDS = re.compile(rf"troupe needs (Python {_MINOR}(?: to {_MINOR})?)(?=$|[,)]|\.(?!\d))")
"""The docs' words for the versions troupe needs, read on a page with its whitespace collapsed, so
a line break anywhere in them doesn't matter. Only a comma, a full stop or a closing bracket may
end them, so `3.15 or later`, `3.15 - 3.16`, `3.15.0` or `3.15/3.16` isn't read as `3.15`. What a
sentence says after that isn't read (python-3-15-only design D2)."""
_MENTION = re.compile(r"troupe needs\b(?:[^.]|\.\d)*?\bPython\b", re.IGNORECASE)
"""Every sentence that says which Python troupe needs, in any wording or case: each must read as
the words, so a stale one (`Troupe needs at least Python 3.14.`) can't sit beside a correct one.
A full stop inside a version number doesn't end the sentence."""
_FORM = 'it must be ">=3.X,<3.Y" with X below Y, allowing 3.X up to but not including 3.Y.'


class BoundError(ValueError):
    """The root's requires-python isn't of the one accepted form."""


def parse_bound(bound: str) -> list[str]:
    """The minor versions a bound of the form >=3.X,<3.Y allows, lowest first."""
    match = _BOUND.fullmatch(bound)
    if match is None or int(match[1]) >= int(match[2]):
        raise BoundError(f'{PYPROJECT} has requires-python = "{bound}": {_FORM}')
    return [f"3.{minor}" for minor in range(int(match[1]), int(match[2]))]


def bound(root: Path) -> str:
    """The root's requires-python, exactly as written."""
    value = _requires_python(_toml(root / PYPROJECT))
    if value is None:
        raise BoundError(f"{PYPROJECT} has no requires-python: {_FORM}")
    return value


def supported(root: Path) -> list[str]:
    """The supported minor versions, lowest first, as the root's bound declares them."""
    return parse_bound(bound(root))


def problems(root: Path) -> list[str]:
    """Every way a file disagrees with the supported versions. A malformed root bound is the only
    problem reported, since nothing else can be checked against it."""
    try:
        declared = bound(root)
        versions = parse_bound(declared)
    except BoundError as error:
        return [str(error)]
    lowest = versions[0]
    found: list[str] = []
    for path in release_config.members(root):
        value = _requires_python(_toml(root / path / PYPROJECT))
        if value != declared:
            has = "no requires-python" if value is None else f'requires-python = "{value}"'
            found.append(
                f'{path}/{PYPROJECT} has {has}, not the root\'s "{declared}": set it to '
                f'"{declared}".'
            )
    if len(versions) > WINDOW:
        found.append(
            f'{PYPROJECT} has requires-python = "{declared}", which allows {_listed(versions)}: '
            "troupe supports one Python version, or two while a new CPython release comes in "
            f'({RULE}, "Supported Python versions"). Drop the oldest.'
        )
    for workflow, job in MATRICES.items():
        found.extend(_ci_problems(root, workflow, job, declared, versions))
    found.extend(_single_problems(root, versions))
    found.extend(_python_pin_problems(root, versions))
    found.extend(_runner_python_problems(root, lowest))
    found.extend(_doc_problems(root, declared, versions))
    found.extend(_pin_problems(root, lowest))
    found.extend(_tool_problems(_toml(root / PYPROJECT), lowest))
    found.extend(_generator_problems(root, lowest))
    found.extend(_ruff_problems(root, lowest))
    return found


def _toml(path: Path) -> dict[str, Any]:
    return tomllib.loads(path.read_text(encoding="utf-8"))


def _requires_python(pyproject: dict[str, Any]) -> str | None:
    value = pyproject.get("project", {}).get("requires-python")
    return value if isinstance(value, str) else None


def _ci_problems(
    root: Path, workflow: str, job: str, declared: str, versions: list[str]
) -> list[str]:
    lines = _MATRIX.findall((root / workflow).read_text(encoding="utf-8"))
    if len(lines) != 1:
        return [
            f"{workflow} has {len(lines)} 'python: [...]' lines: keep exactly one, in {job} "
            f"matrix, listing the supported versions as quoted strings, like {_matrix(versions)}."
        ]
    tested: list[str] = []
    found: list[str] = []
    for entry in (part.strip() for part in lines[0].split(",") if part.strip()):
        match = _ENTRY.fullmatch(entry)
        if match is None:
            found.append(
                f"{workflow} lists {entry} in its Python matrix: each entry must be a quoted minor "
                f'version, like "{versions[-1]}" (unquoted, YAML reads 3.10 as the number 3.1).'
            )
        else:
            tested.append(f"3.{match[2]}")
    if found:
        return found
    found.extend(
        f'{workflow} doesn\'t test {version}, which requires-python "{declared}" in {PYPROJECT} '
        "supports: add it to the matrix, or narrow the bound."
        for version in versions
        if version not in tested
    )
    found.extend(
        f'{workflow} tests {version}, which requires-python "{declared}" in {PYPROJECT} doesn\'t '
        "allow: widen the bound, or remove it from the matrix."
        for version in tested
        if version not in versions
    )
    return found


def _matrix(versions: list[str]) -> str:
    return "python: [" + ", ".join(f'"{version}"' for version in versions) + "]"


def _pin_problems(root: Path, lowest: str) -> list[str]:
    pin = root / PIN
    if not pin.is_file():
        return [f"{PIN} is missing: create it holding {lowest}, the lowest supported version."]
    value = pin.read_text(encoding="utf-8").strip()
    if value != lowest:
        return [
            f"{PIN} says {value}, not {lowest}, the lowest supported version: set it to {lowest}."
        ]
    return []


def _tool_problems(pyproject: dict[str, Any], lowest: str) -> list[str]:
    tool = pyproject.get("tool", {})
    found: list[str] = []
    target = "py" + lowest.replace(".", "")
    ruff = tool.get("ruff", {}).get("target-version")
    if ruff != target:
        found.append(
            f'{PYPROJECT} has [tool.ruff] target-version = "{ruff}", not "{target}" for {lowest}, '
            f'the lowest supported version: set it to "{target}".'
        )
    mypy = tool.get("mypy", {}).get("python_version")
    if mypy != lowest:
        found.append(
            f'{PYPROJECT} has [tool.mypy] python_version = "{mypy}", not "{lowest}", the lowest '
            f'supported version: set it to "{lowest}".'
        )
    return found


def _listed(versions: list[str]) -> str:
    """Versions as prose: 3.14, 3.15 and 3.16."""
    if len(versions) == 1:
        return versions[0]
    return f"{', '.join(versions[:-1])} and {versions[-1]}"


def _single_problems(root: Path, versions: list[str]) -> list[str]:
    """Every one-version pin, in a workflow step, a matrix's include or the hunt's Dockerfile, must
    name a supported version (design D3). An expression like ${{ matrix.python }} isn't a pin."""
    pins: list[tuple[str, str]] = [
        (path.relative_to(root).as_posix(), value.strip())
        for path in sorted((root / WORKFLOWS).glob("*.yml"))
        for value in _SINGLE.findall(path.read_text(encoding="utf-8"))
        if not value.startswith("${{")
    ]
    dockerfile = root / DOCKERFILE
    if dockerfile.is_file():
        pins.extend(
            (DOCKERFILE, f'"{value.strip()}"')
            for value in _DOCKER_ARG.findall(dockerfile.read_text(encoding="utf-8"))
        )
    found: list[str] = []
    for name, value in pins:
        match = _ENTRY.fullmatch(value)
        if match is None:
            found.append(
                f"{name} pins Python {value}: give a quoted minor version, like "
                f'"{versions[-1]}", or a ${{{{ ... }}}} expression.'
            )
        elif (version := f"3.{match[2]}") not in versions:
            found.append(
                f"{name} pins Python {version}, which isn't supported: name one of "
                f"{_listed(versions)}."
            )
    return found


def _python_pin_problems(root: Path, versions: list[str]) -> list[str]:
    """Every literal --python in a workflow or a delivered file names a supported version, not
    necessarily the lowest: infrastructure moves its pin first in a transition (delivered-py314
    design D2, D3). An expression isn't a pin; delivered Python only builds commands in strings."""
    names = [path.relative_to(root).as_posix() for path in sorted((root / WORKFLOWS).glob("*.yml"))]
    names.extend(name for name in delivered(root) if not name.endswith(".py") and name not in names)
    found: list[str] = []
    for name in names:
        path = root / name
        if not path.is_file():
            continue
        values = (raw.strip("\"'") for raw in _PYTHON_PIN.findall(path.read_text(encoding="utf-8")))
        for value in dict.fromkeys(values):  # each value once per file, in order
            if value.startswith("$"):
                continue
            if _PIN_VERSION.fullmatch(value) is None:
                found.append(
                    f"{name} pins --python {value}: give a minor version, like {versions[-1]}, or "
                    'an expression such as ${{ matrix.python }} or "$PYTHON".'
                )
            elif value not in versions:
                found.append(
                    f"{name} pins Python {value}, which isn't supported: name one of "
                    f"{_listed(versions)}."
                )
    return found


def _runner_python_problems(root: Path, lowest: str) -> list[str]:
    """troupe's own workflows run nothing on the runner's python3; delivered ones are checked at
    their source (delivered-py314 design D2)."""
    shipped = set(delivered(root))
    found: list[str] = []
    for path in sorted((root / WORKFLOWS).glob("*.yml")):
        name = path.relative_to(root).as_posix()
        if name in shipped:
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if _RUNNER_PYTHON.search(line):
                found.append(
                    f"{name}:{number} runs the runner's own python3: run it with uv on a "
                    f"supported Python, as uv run --no-config --no-project --python {lowest} "
                    "scripts/<name>.py."
                )
    return found


def _doc_problems(root: Path, declared: str, versions: list[str]) -> list[str]:
    """The README and the install page say the versions, and the README the bound: `Python 3.X`
    for one version, `Python 3.X to 3.Y` in a transition. Each `troupe needs Python ...` on a page
    is read whole, so one left at a range, or at one version, fails (python-current-minus-one
    design D2; python-3-15-only design D2)."""
    needs = docs_words(versions)
    found: list[str] = []
    for page in DOCS:
        text = (root / page).read_text(encoding="utf-8")
        collapsed = " ".join(text.split())
        said = [match[1] for match in _NEEDS.finditer(collapsed)]
        mentions = len(_MENTION.findall(collapsed))
        if not said or len(said) != mentions or any(words != needs for words in said):
            found.append(
                f"{page} doesn't say troupe needs {needs}, the versions the root "
                f"{PYPROJECT}'s requires-python allows: say it in those words, followed by a "
                "comma, a full stop or a closing bracket, in every sentence that says which "
                "Python troupe needs."
            )
        if page == README and f'requires-python = "{declared}"' not in text:
            found.append(
                f'{page} doesn\'t give the bound as requires-python = "{declared}", as every '
                f"{PYPROJECT} says it: give it in those words."
            )
    return found


def docs_words(versions: list[str]) -> str:
    """How the docs name the supported versions: Python 3.15, or Python 3.15 to 3.16."""
    if len(versions) == 1:
        return f"Python {versions[0]}"
    return f"Python {versions[0]} to {versions[-1]}"


def delivered(root: Path) -> list[str]:
    """Every file troupe-run/infrastructure delivers, as the manifest lists them."""
    files = json.loads((root / DELIVERY).read_text(encoding="utf-8"))["files"]
    return [str(name) for name in files]


def _ruff_problems(root: Path, lowest: str) -> list[str]:
    """ruff's configuration lists no Python file among its exclusions: scripts/check.py excludes
    the delivered ones, read from the manifest on every run, so no hand-kept list can fall behind
    a delivery (delivered-file-lists design D1, D2). Nothing troupe lints has a target of its own
    (delivered-py314 design D2)."""
    ruff = _toml(root / PYPROJECT).get("tool", {}).get("ruff", {})
    excluded = [str(entry) for entry in ruff.get("extend-exclude", [])]
    shipped = set(delivered(root))
    found = [
        f"{PYPROJECT} lists {name} in [tool.ruff] extend-exclude, but scripts/check.py excludes "
        f"each delivered file from {DELIVERY} on every run: remove it."
        if name in shipped
        else f"{PYPROJECT} lists {name} in [tool.ruff] extend-exclude, but it isn't delivered "
        f"({DELIVERY}): remove it, so troupe's lint and format check it."
        for name in excluded
        if name.endswith(".py")
    ]
    if ruff.get("force-exclude") is not True:
        found.append(
            f"{PYPROJECT} doesn't set force-exclude = true under [tool.ruff]: without it, ruff run "
            "on a delivered file by name lints and formats it anyway. Set it."
        )
    target = "py" + lowest.replace(".", "")
    found.extend(
        f"{PYPROJECT} gives {name} its own ruff target under [tool.ruff.per-file-target-version]: "
        f"every Python file troupe lints targets {target}, the lowest supported version. Remove it."
        for name in sorted(ruff.get("per-file-target-version", {}))
    )
    return found


def _generator_problems(root: Path, lowest: str) -> list[str]:
    targets = _GENERATOR_TARGET.findall((root / GENERATOR).read_text(encoding="utf-8"))
    if targets == [lowest]:
        return []
    has = (
        f"--target-python-version {', '.join(targets)}" if targets else "no --target-python-version"
    )
    return [
        f'{GENERATOR} has {has}, not "{lowest}", the lowest supported version: give it '
        f'"--target-python-version", "{lowest}" and regenerate the models.'
    ]
