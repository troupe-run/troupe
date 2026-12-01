"""Check that every file naming a Python version agrees with the supported range.

Spec: python-support.

The root pyproject.toml's requires-python is the one place the supported versions are decided
(python-version-bounds design D1), and it allows exactly two: the current CPython release and the
one before it (python-current-minus-one design D1). Every workspace member must declare the same
bound, CI's matrices must test exactly the versions it allows, .python-version, ruff's target,
mypy's version and the config models' generator must name the lowest of them, every
single-version pin in a workflow or the flake hunt's Dockerfile must name one of them, and the
README and the install page must say them (design D2, D3). Files that aren't troupe keep ruff's
3.12 target, from a list derived here (design D4). It runs as a test, inside scripts/check.py; each
problem names the file to fix. scripts/on.py reads the supported versions from here too.

Standard library only, like check.py.
"""

import ast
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
"""The pages that say which Pythons troupe needs, in the words `Python 3.X to 3.Y`."""
RULE = "contributing/releasing.md"
"""Where the current - 1 rule is written ("Supported Python versions")."""
WINDOW = 2
"""How many minor versions the bound allows: the current CPython release and the one before it."""
DELIVERY = ".github/guard-delivery.json"
"""The files troupe-run/infrastructure delivers: its Python targets 3.12, whatever troupe
supports."""
SCRIPTS = "scripts"
OLD_TARGET = "py312"
"""The target ruff keeps for Python that isn't troupe (design D4)."""

_MINOR = r"3\.(0|[1-9][0-9]*)"
_BOUND = re.compile(rf"\s*>=\s*{_MINOR}\s*,\s*<\s*{_MINOR}\s*")
"""The only form a bound may take (design D2): with no packaging library, nothing is guessed."""
_MATRIX = re.compile(r"^\s*python:\s*\[(.*)\]\s*$", re.MULTILINE)
_ENTRY = re.compile(rf"([\"']){_MINOR}\1")
_SINGLE = re.compile(r"^\s*-?\s*python(?:-version)?:\s*([^\s\[#][^#]*?)\s*(?:#.*)?$", re.MULTILINE)
"""A step's python-version, or a matrix include's python: one version, not the matrix's list."""
_RUNNER_PYTHON = re.compile(r"python3 \S*?([A-Za-z_][A-Za-z0-9_]*)\.py\b")
"""A workflow running a script with the runner's own python3, before uv is set up."""
_GENERATOR_TARGET = re.compile(r'"--target-python-version",\s*"([^"]*)"')
_DOCKER_ARG = re.compile(r"^ARG PY=(.*)$", re.MULTILINE)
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
    if len(versions) != WINDOW:
        found.append(
            f'{PYPROJECT} has requires-python = "{declared}", which allows {_listed(versions)}: '
            "troupe supports exactly two Python versions, the current CPython release and the one "
            f'before it ({RULE}, "Supported Python versions"). Add the new version and drop the '
            "oldest in the same change."
        )
    for workflow, job in MATRICES.items():
        found.extend(_ci_problems(root, workflow, job, declared, versions))
    found.extend(_single_problems(root, versions))
    found.extend(_doc_problems(root, declared, versions))
    found.extend(_pin_problems(root, lowest))
    found.extend(_tool_problems(_toml(root / PYPROJECT), lowest))
    found.extend(_generator_problems(root, lowest))
    found.extend(_old_target_problems(root))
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


def _doc_problems(root: Path, declared: str, versions: list[str]) -> list[str]:
    """The README and the install page say the versions, and the README the bound (design D2)."""
    needs = f"Python {versions[0]} to {versions[-1]}"
    found: list[str] = []
    for page in DOCS:
        text = (root / page).read_text(encoding="utf-8")
        if needs not in text:
            found.append(
                f"{page} doesn't say troupe needs {needs}, the versions the root "
                f"{PYPROJECT}'s requires-python allows: say it in those words."
            )
        if page == README and f'requires-python = "{declared}"' not in text:
            found.append(
                f'{page} doesn\'t give the bound as requires-python = "{declared}", as every '
                f"{PYPROJECT} says it: give it in those words."
            )
    return found


def old_target_files(root: Path) -> list[str]:
    """The Python files that stay 3.12-compatible (design D4): every delivered .py file, every
    script a workflow runs with python3, and the scripts' own modules they import, transitively."""
    delivered = json.loads((root / DELIVERY).read_text(encoding="utf-8"))["files"]
    pending = [name for name in delivered if name.endswith(".py")]
    for workflow in sorted((root / WORKFLOWS).glob("*.yml")):
        text = workflow.read_text(encoding="utf-8")
        pending.extend(f"{SCRIPTS}/{name}.py" for name in _RUNNER_PYTHON.findall(text))
    seen: set[str] = set()
    while pending:
        name = pending.pop()
        if name in seen or not (root / name).is_file():
            continue
        seen.add(name)
        pending.extend(_imported_scripts(root, name))
    return sorted(seen)


def _imported_scripts(root: Path, name: str) -> list[str]:
    tree = ast.parse((root / name).read_text(encoding="utf-8"))
    modules: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            modules.append(node.module)
    return [f"{SCRIPTS}/{module.split('.')[0]}.py" for module in modules]


def _old_target_problems(root: Path) -> list[str]:
    configured = _toml(root / PYPROJECT).get("tool", {}).get("ruff", {})
    targets = configured.get("per-file-target-version", {})
    needed = old_target_files(root)
    found = [
        f'{PYPROJECT} doesn\'t give {name} = "{OLD_TARGET}" under [tool.ruff.per-file-target-'
        "version]: it's delivered from troupe-run/infrastructure or run by CI's own python3, so "
        "it stays 3.12-compatible. Add it."
        for name in needed
        if targets.get(name) != OLD_TARGET
    ]
    found.extend(
        f"{PYPROJECT} gives {name} its own ruff target, but it's neither delivered nor run by "
        "CI's own python3: remove it."
        for name in sorted(targets)
        if name not in needed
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
