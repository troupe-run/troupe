"""The supported Python versions are one decision, checked in one place (spec: python-support).

Each property is broken in a copy of the real files, one at a time, to show the check catches it
and names the file. The last test runs the check on the real files."""

import json
import re
import shutil
import tomllib
from collections.abc import Callable
from pathlib import Path

import pytest
import yaml
from conftest import BOUND, HIGHEST, LOWEST, REPO, SUPPORTED, listed, minor_after
from hypothesis import assume, given
from hypothesis import strategies as st

import python_versions
import release_config
from python_versions import (
    CI,
    DELIVERY,
    DOCKERFILE,
    DOCS,
    GENERATOR,
    PIN,
    PYPROJECT,
    README,
    RELEASE_CHECK,
    RULE,
    SCRIPTS,
    WORKFLOWS,
    BoundError,
)

pytestmark = pytest.mark.docs  # reads the README and the install page (scripts/check-paths.toml)

NEXT = minor_after(HIGHEST)
"""The first version the bound doesn't allow."""
OLDER = minor_after(LOWEST, -1)
"""The version the bound last dropped."""


def needs(versions: list[str]) -> str:
    """What the README and the install page say troupe needs: one version, or a range during a
    transition (python-3-15-only design D2)."""
    return (
        f"Python {versions[0]}" if len(versions) == 1 else f"Python {versions[0]} to {versions[-1]}"
    )


NEEDS = needs(SUPPORTED)
"""What the README and the install page say troupe needs today."""
INSTALL_PAGE = DOCS[1]
COVERAGE_LEG = f'python: "{HIGHEST}"\n            gates: true'
REPORT = f"{WORKFLOWS}/dependency-report.yml"
"""A workflow whose job runs on one Python version."""
PY_LOWEST = "py" + LOWEST.replace(".", "")


def matrix(versions: list[str]) -> str:
    return "python: [" + ", ".join(f'"{version}"' for version in versions) + "]"


# The form a bound must take, written independently of the check's own pattern.
FORM = re.compile(r" *>= *3\.(0|[1-9][0-9]*) *, *< *3\.(0|[1-9][0-9]*) *")


def delivered(root: Path) -> list[str]:
    """The delivery manifest's files, read here rather than through the check."""
    manifest = json.loads((root / DELIVERY).read_text(encoding="utf-8"))
    return [str(name) for name in manifest["files"]]


@pytest.fixture
def copy(tmp_path: Path) -> Path:
    """The files the check reads, copied from the repository."""
    shutil.copytree(REPO / WORKFLOWS, tmp_path / WORKFLOWS)
    (tmp_path / SCRIPTS).mkdir()
    for script in (REPO / SCRIPTS).glob("*.py"):
        shutil.copy(script, tmp_path / SCRIPTS / script.name)
    for name in (PYPROJECT, PIN, DOCKERFILE, DELIVERY, *DOCS, *delivered(REPO)):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPO / name, tmp_path / name)
    for path in release_config.members(REPO):
        (tmp_path / path).mkdir(parents=True)
        shutil.copy(REPO / path / PYPROJECT, tmp_path / path / PYPROJECT)
    return tmp_path


def replace(root: Path, name: str, old: str, new: str) -> None:
    """Replace the one occurrence of old in a copied file, failing if there isn't exactly one."""
    path = root / name
    text = path.read_text(encoding="utf-8")
    assert text.count(old) == 1, f"{name} has {text.count(old)} copies of {old!r}"
    path.write_text(text.replace(old, new), encoding="utf-8")


def set_bound(root: Path, name: str, bound: str) -> None:
    replace(root, name, f'requires-python = "{BOUND}"', f'requires-python = "{bound}"')


def set_matrix(root: Path, entries: str, workflow: str = CI) -> None:
    replace(root, workflow, matrix(SUPPORTED), f"python: [{entries}]")


def test_the_copy_of_the_real_files_has_no_problems(copy: Path) -> None:
    assert python_versions.problems(copy) == []


def test_the_supported_versions_are_the_minors_the_root_bound_allows(copy: Path) -> None:
    match = FORM.fullmatch(BOUND)
    assert match is not None
    expected = [f"3.{minor}" for minor in range(int(match[1]), int(match[2]))]
    assert python_versions.supported(copy) == expected


def test_a_member_with_a_different_bound_is_named_with_the_roots_bound(copy: Path) -> None:
    member = "plugins/runner-scripted/pyproject.toml"
    set_bound(copy, member, ">=3.12")
    assert python_versions.problems(copy) == [
        f'{member} has requires-python = ">=3.12", not the root\'s "{BOUND}": set it to "{BOUND}".'
    ]


def test_a_member_with_no_bound_is_named(copy: Path) -> None:
    member = "packages/troupe-vcs-git/pyproject.toml"
    replace(copy, member, f'requires-python = "{BOUND}"\n', "")
    assert python_versions.problems(copy) == [
        f'{member} has no requires-python, not the root\'s "{BOUND}": set it to "{BOUND}".'
    ]


@pytest.mark.parametrize("bound", [">=3.12", "~=3.12", ">=3.12,<3.14,!=3.13", ">=3.14,<3.12"])
def test_a_root_bound_not_of_the_form_is_named_and_nothing_else_is_checked(
    copy: Path, bound: str
) -> None:
    set_bound(copy, PYPROJECT, bound)
    assert python_versions.problems(copy) == [
        f'{PYPROJECT} has requires-python = "{bound}": it must be ">=3.X,<3.Y" with X below Y, '
        "allowing 3.X up to but not including 3.Y."
    ]


def test_a_root_with_no_bound_is_named(copy: Path) -> None:
    replace(copy, PYPROJECT, f'requires-python = "{BOUND}"\n', "")
    assert python_versions.problems(copy) == [
        f'{PYPROJECT} has no requires-python: it must be ">=3.X,<3.Y" with X below Y, '
        "allowing 3.X up to but not including 3.Y."
    ]


def test_a_version_missing_from_the_ci_matrix_is_named(copy: Path) -> None:
    set_matrix(copy, ", ".join(f'"{version}"' for version in SUPPORTED[:-1]))
    assert python_versions.problems(copy) == [
        f'{CI} doesn\'t test {HIGHEST}, which requires-python "{BOUND}" in {PYPROJECT} supports: '
        "add it to the matrix, or narrow the bound."
    ]


def test_a_version_missing_from_the_release_install_checks_matrix_is_named(copy: Path) -> None:
    set_matrix(copy, ", ".join(f'"{version}"' for version in SUPPORTED[:-1]), RELEASE_CHECK)
    assert python_versions.problems(copy) == [
        f'{RELEASE_CHECK} doesn\'t test {HIGHEST}, which requires-python "{BOUND}" in '
        f"{PYPROJECT} supports: add it to the matrix, or narrow the bound."
    ]


def test_a_release_install_check_with_no_python_matrix_names_its_install_job(copy: Path) -> None:
    replace(copy, RELEASE_CHECK, matrix(SUPPORTED), "pythons: []")
    assert python_versions.problems(copy) == [
        f"{RELEASE_CHECK} has 0 'python: [...]' lines: keep exactly one, in the install job's "
        f"matrix, listing the supported versions as quoted strings, like {matrix(SUPPORTED)}."
    ]


def test_a_version_in_the_ci_matrix_outside_the_bound_is_named(copy: Path) -> None:
    set_matrix(copy, ", ".join(f'"{version}"' for version in [*SUPPORTED, NEXT]))
    assert python_versions.problems(copy) == [
        f'{CI} tests {NEXT}, which requires-python "{BOUND}" in {PYPROJECT} doesn\'t allow: widen '
        "the bound, or remove it from the matrix."
    ]


def test_a_ci_file_with_no_python_matrix_is_named(copy: Path) -> None:
    replace(copy, CI, matrix(SUPPORTED), "pythons: []")
    assert python_versions.problems(copy) == [
        f"{CI} has 0 'python: [...]' lines: keep exactly one, in the check job's matrix, listing "
        f"the supported versions as quoted strings, like {matrix(SUPPORTED)}."
    ]


def test_a_ci_file_with_two_python_matrices_is_named(copy: Path) -> None:
    replace(copy, CI, matrix(SUPPORTED), f"{matrix(SUPPORTED)}\n        python: []")
    assert python_versions.problems(copy) == [
        f"{CI} has 2 'python: [...]' lines: keep exactly one, in the check job's matrix, listing "
        f"the supported versions as quoted strings, like {matrix(SUPPORTED)}."
    ]


@pytest.mark.parametrize("entry", ["3.13", '"3.13.1"', '"pypy3.13"', '""'])
def test_a_ci_matrix_entry_that_isnt_a_quoted_minor_version_is_named(
    copy: Path, entry: str
) -> None:
    set_matrix(copy, f'"{LOWEST}", {entry}')
    assert python_versions.problems(copy) == [
        f"{CI} lists {entry} in its Python matrix: each entry must be a quoted minor version, "
        f'like "{HIGHEST}" (unquoted, YAML reads 3.10 as the number 3.1).'
    ]


def test_a_pin_above_the_lowest_supported_version_is_named(copy: Path) -> None:
    (copy / PIN).write_text(f"{NEXT}\n", encoding="utf-8")
    assert python_versions.problems(copy) == [
        f"{PIN} says {NEXT}, not {LOWEST}, the lowest supported version: set it to {LOWEST}."
    ]


def test_a_missing_pin_is_named(copy: Path) -> None:
    (copy / PIN).unlink()
    assert python_versions.problems(copy) == [
        f"{PIN} is missing: create it holding {LOWEST}, the lowest supported version."
    ]


def test_a_ruff_target_that_isnt_the_lowest_supported_version_is_named(copy: Path) -> None:
    replace(copy, PYPROJECT, f'target-version = "{PY_LOWEST}"', 'target-version = "py399"')
    assert python_versions.problems(copy) == [
        f'{PYPROJECT} has [tool.ruff] target-version = "py399", not "{PY_LOWEST}" for {LOWEST}, '
        f'the lowest supported version: set it to "{PY_LOWEST}".'
    ]


def test_a_mypy_version_that_isnt_the_lowest_supported_version_is_named(copy: Path) -> None:
    replace(copy, PYPROJECT, f'python_version = "{LOWEST}"', f'python_version = "{NEXT}"')
    assert python_versions.problems(copy) == [
        f'{PYPROJECT} has [tool.mypy] python_version = "{NEXT}", not "{LOWEST}", the lowest '
        f'supported version: set it to "{LOWEST}".'
    ]


DELIVERED_PIN = re.compile(r"--python 3\.\d+ ")
"""A delivered file's pin, as troupe-run/infrastructure writes it (infrastructure#456)."""


def pin_delivered(root: Path, version: str) -> None:
    """Infrastructure's half of the move: it pins every delivered file to a version both bounds
    allow, before troupe moves its own."""
    for name in delivered(root):
        path = root / name
        text = path.read_text(encoding="utf-8")
        path.write_text(DELIVERED_PIN.sub(f"--python {version} ", text), encoding="utf-8")


SINGLE_PIN = re.compile(r'(python(?:-version)?: )"3\.\d+"')
"""A one-version pin in a workflow: a step's python-version, or a matrix include's python."""


def set_versions(root: Path, versions: list[str]) -> str:
    """Move every place troupe owns that names the supported versions to versions, as one change
    does: the bounds, the matrices, the default, the targets, troupe's own --python pins and the
    docs. Delivered files are infrastructure's, so their --python pins are left alone. One-version
    pins move only if they'd name a dropped version. Returns the new bound."""
    old = python_versions.supported(root)
    old_bound = python_versions.bound(root)
    lowest = versions[0]
    bound = f">={lowest},<{minor_after(versions[-1])}"
    for path in ["", *(f"{member}/" for member in release_config.members(root))]:
        replace(
            root,
            f"{path}{PYPROJECT}",
            f'requires-python = "{old_bound}"',
            f'requires-python = "{bound}"',
        )
    for workflow in (CI, RELEASE_CHECK):
        replace(root, workflow, matrix(old), matrix(versions))
    (root / PIN).write_text(f"{lowest}\n", encoding="utf-8")
    old_py, py = "py" + old[0].replace(".", ""), "py" + lowest.replace(".", "")
    replace(root, PYPROJECT, f'target-version = "{old_py}"', f'target-version = "{py}"')
    replace(root, PYPROJECT, f'python_version = "{old[0]}"', f'python_version = "{lowest}"')
    replace(root, DOCKERFILE, f"ARG PY={old[0]}", f"ARG PY={lowest}")
    replace(root, GENERATOR, f'"{old[0]}",', f'"{lowest}",')
    shipped = delivered(root)
    for yml in sorted((root / WORKFLOWS).glob("*.yml")):
        text = yml.read_text(encoding="utf-8")
        text = SINGLE_PIN.sub(
            lambda pin: pin[0] if pin[0].split('"')[1] in versions else f'{pin[1]}"{versions[-1]}"',
            text,
        )
        if yml.relative_to(root).as_posix() not in shipped:
            text = text.replace(f"--python {old[0]} ", f"--python {lowest} ")
        yml.write_text(text, encoding="utf-8")
    for page in DOCS:
        text = (
            (root / page)
            .read_text(encoding="utf-8")
            .replace(f"troupe needs {needs(old)}", f"troupe needs {needs(versions)}")
        )
        (root / page).write_text(text.replace(old_bound, bound), encoding="utf-8")
    return bound


def test_a_transition_and_its_end_in_every_place_have_no_problems(copy: Path) -> None:
    """The way the next version comes in: troupe supports one version; infrastructure moves its
    delivered pins first, to one both bounds allow; then troupe adds the new version for the
    transition, and later drops the old one, once infrastructure's pins have moved on."""
    set_versions(copy, [HIGHEST])
    pin_delivered(copy, HIGHEST)
    assert python_versions.problems(copy) == []
    set_versions(copy, [HIGHEST, NEXT])
    assert python_versions.problems(copy) == []
    assert python_versions.supported(copy) == [HIGHEST, NEXT]
    pin_delivered(copy, NEXT)
    set_versions(copy, [NEXT])
    assert python_versions.problems(copy) == []
    assert python_versions.supported(copy) == [NEXT]


def test_a_bound_allowing_one_version_passes(copy: Path) -> None:
    pin_delivered(copy, HIGHEST)
    set_versions(copy, [HIGHEST])
    assert python_versions.problems(copy) == []


def test_a_bound_allowing_a_third_version_names_the_rule(copy: Path) -> None:
    pin_delivered(copy, HIGHEST)
    widened = [HIGHEST, NEXT, minor_after(NEXT)]
    bound = set_versions(copy, widened)
    assert python_versions.problems(copy) == [
        f'{PYPROJECT} has requires-python = "{bound}", which allows {listed(widened)}: troupe '
        "supports one Python version, or two while a new CPython release comes in "
        f'({RULE}, "Supported Python versions"). Drop the oldest.'
    ]


@pytest.mark.parametrize("page", DOCS)
def test_a_range_left_on_a_page_when_one_version_is_supported_is_named(
    copy: Path, page: str
) -> None:
    pin_delivered(copy, HIGHEST)
    set_versions(copy, [HIGHEST])
    replace(
        copy, page, f"troupe needs Python {HIGHEST}", f"troupe needs Python {HIGHEST} to {NEXT}"
    )
    assert python_versions.problems(copy) == [page_named(page, [HIGHEST])]


@pytest.mark.parametrize("page", DOCS)
def test_one_version_left_on_a_page_in_a_transition_is_named(copy: Path, page: str) -> None:
    pin_delivered(copy, HIGHEST)
    set_versions(copy, [HIGHEST, NEXT])
    replace(
        copy, page, f"troupe needs Python {HIGHEST} to {NEXT}", f"troupe needs Python {HIGHEST}"
    )
    assert python_versions.problems(copy) == [page_named(page, [HIGHEST, NEXT])]


def page_named(page: str, versions: list[str]) -> str:
    return (
        f"{page} doesn't say troupe needs {needs(versions)}, the versions the root {PYPROJECT}'s "
        "requires-python allows: say it in those words, followed by a comma, a full stop or a "
        "closing bracket, in every sentence that says which Python troupe needs."
    )


@pytest.mark.parametrize("page", DOCS)
def test_a_page_that_doesnt_say_troupe_needs_python_is_named(copy: Path, page: str) -> None:
    replace(copy, page, f"troupe needs {NEEDS}", f"troupe requires {NEEDS}")
    assert python_versions.problems(copy) == [page_named(page, SUPPORTED)]


@pytest.mark.parametrize("page", DOCS)
def test_a_second_stale_sentence_on_a_page_is_named(copy: Path, page: str) -> None:
    append(copy, page, f"Before, troupe needs Python {OLDER} to {HIGHEST}.")
    assert python_versions.problems(copy) == [page_named(page, SUPPORTED)]


@pytest.mark.parametrize("page", DOCS)
def test_a_range_wrapped_over_two_lines_is_read_whole(copy: Path, page: str) -> None:
    """The pages are hard-wrapped, so a range can break anywhere: it's still the range, so a
    page left at one during a transition passes, and one left at a range after it fails."""
    pin_delivered(copy, HIGHEST)
    set_versions(copy, [HIGHEST, NEXT])
    wrapped = f"troupe needs\nPython {HIGHEST} to\n{NEXT}"
    replace(copy, page, f"troupe needs Python {HIGHEST} to {NEXT}", wrapped)
    assert python_versions.problems(copy) == []
    set_versions(copy, [HIGHEST])  # leaves the wrapped range: it isn't the words it replaces
    assert python_versions.problems(copy) == [page_named(page, [HIGHEST])]


LONGER = [
    "{v} or {n}",
    "{v} and {n}",
    "{v} through {n}",
    "{v} TO {n}",
    "{v} - {n}",
    "{v}-{n}",
    "{v} \u2013 {n}",
    "{v}\u2013{n}",
    "{v}\u2014{n}",
    "{v}/{n}",
    "{v}+",
    "{v}.0 to {n}",
    "{v} or later",
    "{v} and up",
    "{v} (or {n})",
    "{v} through to {n}",
    "{v} \u2014 or {n}",
]
"""Ways of writing more than one version after `troupe needs Python 3.15`."""


def say(root: Path, page: str, words: str) -> None:
    """Make the page say troupe needs Python and other words, with one version supported."""
    pin_delivered(root, HIGHEST)
    set_versions(root, [HIGHEST])
    replace(root, page, f"troupe needs Python {HIGHEST}", f"troupe needs Python {words}")


@pytest.mark.parametrize("page", DOCS)
@pytest.mark.parametrize("longer", LONGER)
def test_a_longer_range_starting_with_the_supported_version_is_named(
    copy: Path, page: str, longer: str
) -> None:
    say(copy, page, longer.format(v=HIGHEST, n=NEXT))
    assert python_versions.problems(copy) == [page_named(page, [HIGHEST])]


@pytest.mark.parametrize("page", DOCS)
@pytest.mark.parametrize("after", [".", ",", ")", ".\n"])
def test_the_version_followed_by_a_comma_a_full_stop_or_a_bracket_passes(
    copy: Path, page: str, after: str
) -> None:
    say(copy, page, f"{HIGHEST}{after}")
    assert python_versions.problems(copy) == []


@pytest.mark.parametrize("page", DOCS)
@pytest.mark.parametrize(
    "stale",
    [
        "Troupe needs Python {o} to {v}.",
        "troupe needs Python {o}/{v}.",
        "troupe needs at least Python {o}.",
        "Troupe needs uv 0.13 and Python {o}.",
    ],
)
def test_a_stale_sentence_beside_a_correct_one_is_named(copy: Path, page: str, stale: str) -> None:
    """A capitalised one, and ones in words the check can't read, aren't skipped."""
    pin_delivered(copy, HIGHEST)
    set_versions(copy, [HIGHEST])
    append(copy, page, stale.format(o=OLDER, v=HIGHEST))
    assert python_versions.problems(copy) == [page_named(page, [HIGHEST])]


def test_a_delivered_file_left_on_the_version_just_dropped_is_named(copy: Path) -> None:
    pin_delivered(copy, HIGHEST)
    set_versions(copy, [HIGHEST, NEXT])
    pin_delivered(copy, HIGHEST)
    set_versions(copy, [NEXT])
    assert sorted(python_versions.problems(copy)) == sorted(
        [
            f"{name} pins Python {HIGHEST}, which isn't supported: name one of {NEXT}."
            for name in delivered(copy)
            if has_delivered_pin(name)
        ]
    )


def test_a_workflow_pinned_to_a_dropped_version_is_named(copy: Path) -> None:
    replace(copy, REPORT, f'python-version: "{HIGHEST}"', f'python-version: "{OLDER}"')
    assert python_versions.problems(copy) == [
        f"{REPORT} pins Python {OLDER}, which isn't supported: name one of {listed(SUPPORTED)}."
    ]


def test_the_coverage_leg_on_an_unsupported_version_is_named(copy: Path) -> None:
    replace(copy, CI, COVERAGE_LEG, COVERAGE_LEG.replace(HIGHEST, OLDER))
    assert python_versions.problems(copy) == [
        f"{CI} pins Python {OLDER}, which isn't supported: name one of {listed(SUPPORTED)}."
    ]


def test_the_hunts_dockerfile_on_an_unsupported_version_is_named(copy: Path) -> None:
    replace(copy, DOCKERFILE, f"ARG PY={LOWEST}", f"ARG PY={OLDER}")
    assert python_versions.problems(copy) == [
        f"{DOCKERFILE} pins Python {OLDER}, which isn't supported: name one of {listed(SUPPORTED)}."
    ]


@pytest.mark.parametrize("value", ["3.x", "'3.15", "latest", "3"])
def test_a_pin_that_isnt_a_quoted_minor_version_is_named(copy: Path, value: str) -> None:
    replace(copy, REPORT, f'python-version: "{HIGHEST}"', f"python-version: {value}")
    assert python_versions.problems(copy) == [
        f'{REPORT} pins Python {value}: give a quoted minor version, like "{HIGHEST}", or a '
        "${{ ... }} expression."
    ]


@pytest.mark.parametrize("page", DOCS)
def test_a_page_that_names_other_versions_is_named(copy: Path, page: str) -> None:
    replace(copy, page, f"troupe needs {NEEDS}", f"troupe needs Python {OLDER} to {HIGHEST}")
    assert python_versions.problems(copy) == [page_named(page, SUPPORTED)]


def test_a_readme_giving_another_bound_is_named(copy: Path) -> None:
    other = f">={OLDER},<{NEXT}"
    replace(copy, README, f'requires-python = "{BOUND}"', f'requires-python = "{other}"')
    assert python_versions.problems(copy) == [
        f'{README} doesn\'t give the bound as requires-python = "{BOUND}", as every '
        f"{PYPROJECT} says it: give it in those words."
    ]


def first_delivered(kind: str, matches: Callable[[str], bool]) -> str:
    """The first file in the real manifest that's an example of a kind, so a delivery that adds,
    renames or drops files needs no edit here (delivered-file-lists design D3)."""
    found = [name for name in delivered(REPO) if matches(name)]
    assert found, f"{DELIVERY} lists no {kind}, so the tests that need one check nothing"
    return found[0]


DELIVERED_SCRIPT = first_delivered("Python file", lambda name: name.endswith(".py"))
"""A Python file troupe-run/infrastructure delivers."""
OWN_SCRIPT = f"{SCRIPTS}/on.py"
"""A Python file of troupe's own."""
EXCLUSIONS = 'extend-exclude = ["openspec"]\n'
"""ruff's configured exclusions: a directory no gate reads, and no Python file."""


def test_ruffs_configuration_lists_no_python_file() -> None:
    ruff = tomllib.loads((REPO / PYPROJECT).read_text(encoding="utf-8"))["tool"]["ruff"]
    assert not [entry for entry in ruff["extend-exclude"] if entry.endswith(".py")]
    assert ruff["force-exclude"] is True
    assert "per-file-target-version" not in ruff


def test_a_delivered_file_in_the_exclusions_is_named(copy: Path) -> None:
    replace(copy, PYPROJECT, EXCLUSIONS, f'extend-exclude = ["openspec", "{DELIVERED_SCRIPT}"]\n')
    assert python_versions.problems(copy) == [
        f"{PYPROJECT} lists {DELIVERED_SCRIPT} in [tool.ruff] extend-exclude, but "
        f"scripts/check.py excludes each delivered file from {DELIVERY} on every run: remove it."
    ]


def test_a_newly_delivered_file_needs_no_edit_here(copy: Path) -> None:
    manifest = json.loads((copy / DELIVERY).read_text(encoding="utf-8"))
    manifest["files"].append(f"{SCRIPTS}/fresh.py")
    (copy / DELIVERY).write_text(json.dumps(manifest), encoding="utf-8")
    (copy / SCRIPTS / "fresh.py").write_text("x = 1\n", encoding="utf-8")
    assert python_versions.problems(copy) == []


def test_troupes_own_script_in_the_exclusions_is_named(copy: Path) -> None:
    replace(copy, PYPROJECT, EXCLUSIONS, f'extend-exclude = ["openspec", "{OWN_SCRIPT}"]\n')
    assert python_versions.problems(copy) == [
        f"{PYPROJECT} lists {OWN_SCRIPT} in [tool.ruff] extend-exclude, but it isn't delivered "
        f"({DELIVERY}): remove it, so troupe's lint and format check it."
    ]


def test_exclusions_without_force_exclude_are_named(copy: Path) -> None:
    replace(copy, PYPROJECT, "force-exclude = true\n", "")
    assert python_versions.problems(copy) == [
        f"{PYPROJECT} doesn't set force-exclude = true under [tool.ruff]: without it, ruff run on "
        "a delivered file by name lints and formats it anyway. Set it."
    ]


def test_a_per_file_target_is_named(copy: Path) -> None:
    replace(
        copy,
        PYPROJECT,
        "[tool.ruff.lint]\n",
        f'[tool.ruff.per-file-target-version]\n"{OWN_SCRIPT}" = "py312"\n\n[tool.ruff.lint]\n',
    )
    assert python_versions.problems(copy) == [
        f"{PYPROJECT} gives {OWN_SCRIPT} its own ruff target under "
        f"[tool.ruff.per-file-target-version]: every Python file troupe lints targets "
        f"{PY_LOWEST}, the lowest supported version. Remove it."
    ]


def has_delivered_pin(name: str) -> bool:
    return not name.endswith(".py") and bool(
        DELIVERED_PIN.search((REPO / name).read_text(encoding="utf-8"))
    )


HOOK = first_delivered("file with a --python 3.X pin", has_delivered_pin)
"""A delivered file that runs a script with a --python pin (infrastructure#456), such as a hook."""
DELIVERED_WORKFLOW = first_delivered(
    "workflow", lambda name: name.startswith(f"{WORKFLOWS}/") and name.endswith(".yml")
)
"""A workflow troupe-run/infrastructure delivers."""


def append(root: Path, name: str, line: str) -> int:
    """Append a line to a copied file, returning its line number."""
    path = root / name
    text = path.read_text(encoding="utf-8")
    path.write_text(f"{text}{line}\n", encoding="utf-8")
    return text.count("\n") + 1


def pin_hook(root: Path, version: str) -> None:
    """Pin every --python pin in the delivered file (infrastructure#456's form) to a version,
    however many it has."""
    path = root / HOOK
    text, count = DELIVERED_PIN.subn(f"--python {version} ", path.read_text(encoding="utf-8"))
    assert count, f"{HOOK} has no --python pins"
    path.write_text(text, encoding="utf-8")


@pytest.mark.parametrize("version", SUPPORTED)
def test_a_delivered_hook_pinned_to_a_supported_version_passes(copy: Path, version: str) -> None:
    pin_hook(copy, version)
    assert python_versions.problems(copy) == []


def test_a_delivered_hook_pinned_to_a_dropped_version_is_named(copy: Path) -> None:
    pin_hook(copy, OLDER)
    assert python_versions.problems(copy) == [
        f"{HOOK} pins Python {OLDER}, which isn't supported: name one of {listed(SUPPORTED)}."
    ]


@pytest.mark.parametrize("form", ["--python {}", "--python={}", '--python "{}"'])
def test_a_workflow_pin_on_a_dropped_version_is_named(copy: Path, form: str) -> None:
    append(copy, REPORT, f"        run: uv run --no-project {form.format(OLDER)} scripts/fresh.py")
    assert python_versions.problems(copy) == [
        f"{REPORT} pins Python {OLDER}, which isn't supported: name one of {listed(SUPPORTED)}."
    ]


def test_a_dropped_pin_repeated_in_a_file_is_named_once(copy: Path) -> None:
    for _ in range(3):
        append(copy, REPORT, f"        run: uv run --no-project --python {OLDER} scripts/fresh.py")
    assert python_versions.problems(copy) == [
        f"{REPORT} pins Python {OLDER}, which isn't supported: name one of {listed(SUPPORTED)}."
    ]


@pytest.mark.parametrize("value", ["3.x", "3", "latest", "python3.14"])
def test_a_malformed_python_pin_is_named(copy: Path, value: str) -> None:
    append(copy, REPORT, f"        run: uv run --no-project --python {value} scripts/fresh.py")
    assert python_versions.problems(copy) == [
        f"{REPORT} pins --python {value}: give a minor version, like {HIGHEST}, or an expression "
        'such as ${{ matrix.python }} or "$PYTHON".'
    ]


@pytest.mark.parametrize("value", ["${{ matrix.python }}", '"$PYTHON"', "$PYTHON"])
def test_an_expression_isnt_a_pin(copy: Path, value: str) -> None:
    append(copy, REPORT, f"        run: uv run --no-project --python {value} scripts/fresh.py")
    assert python_versions.problems(copy) == []


@pytest.mark.parametrize(
    "line", ["        run: python3 scripts/fresh.py", "        shell: python3 {0}"]
)
def test_python3_in_a_troupe_workflow_is_named_with_its_line(copy: Path, line: str) -> None:
    number = append(copy, REPORT, line)
    assert python_versions.problems(copy) == [
        f"{REPORT}:{number} runs the runner's own python3: run it with uv on a supported Python, "
        f"as uv run --no-config --no-project --python {LOWEST} scripts/<name>.py."
    ]


def test_python3_in_a_delivered_workflow_isnt_named(copy: Path) -> None:
    append(copy, DELIVERED_WORKFLOW, "        run: python3 scripts/fresh.py")
    assert python_versions.problems(copy) == []


def test_troupes_workflows_run_no_script_on_python3() -> None:
    own = [
        path
        for path in sorted((REPO / WORKFLOWS).glob("*.yml"))
        if path.relative_to(REPO).as_posix() not in delivered(REPO)
    ]
    assert own
    for path in own:
        assert not re.search(r"\bpython3\b", path.read_text(encoding="utf-8")), path.name


def test_every_troupe_job_that_runs_uv_sets_it_up_first() -> None:
    """A release or report job runs only on main or after a release, so a missing setup-uv would
    first fail there; this finds it on the pull request instead."""
    shipped = delivered(REPO)
    for path in sorted((REPO / WORKFLOWS).glob("*.yml")):
        if path.relative_to(REPO).as_posix() in shipped:
            continue
        for job_name, job in yaml.safe_load(path.read_text(encoding="utf-8"))["jobs"].items():
            set_up = False
            for step in job.get("steps", []):
                if str(step.get("uses", "")).startswith("astral-sh/setup-uv@"):
                    set_up = True
                if re.search(r"\buv run\b", str(step.get("run", ""))):
                    assert set_up, f"{path.name}'s {job_name} runs uv before setting it up"


PLACES = {
    "the root's bound": (
        PYPROJECT,
        f'requires-python = "{BOUND}"',
        f'requires-python = ">={OLDER},<{HIGHEST}"',
    ),
    "a member's bound": (
        f"packages/troupe/{PYPROJECT}",
        f'requires-python = "{BOUND}"',
        f'requires-python = ">={OLDER},<{HIGHEST}"',
    ),
    "CI's matrix": (CI, matrix(SUPPORTED), matrix([OLDER, *SUPPORTED[:-1]])),
    "the release check's matrix": (
        RELEASE_CHECK,
        matrix(SUPPORTED),
        matrix([OLDER, *SUPPORTED[:-1]]),
    ),
    "the coverage leg": (CI, COVERAGE_LEG, COVERAGE_LEG.replace(HIGHEST, OLDER)),
    "a workflow's pin": (REPORT, f'python-version: "{HIGHEST}"', f'python-version: "{OLDER}"'),
    "the hunt's Dockerfile": (DOCKERFILE, f"ARG PY={LOWEST}", f"ARG PY={OLDER}"),
    "the default": (PIN, LOWEST, OLDER),
    "ruff's target": (PYPROJECT, f'target-version = "{PY_LOWEST}"', 'target-version = "py399"'),
    "the models' generator": (
        GENERATOR,
        f'"--target-python-version",\n    "{LOWEST}"',
        f'"--target-python-version",\n    "{OLDER}"',
    ),
    "mypy's version": (PYPROJECT, f'python_version = "{LOWEST}"', f'python_version = "{OLDER}"'),
    "the README": (README, f"troupe needs {NEEDS}", f"troupe needs Python {OLDER} to {HIGHEST}"),
    "the install page": (
        INSTALL_PAGE,
        f"troupe needs {NEEDS}",
        f"troupe needs Python {OLDER} to {HIGHEST}",
    ),
}
"""Every place that names the supported versions, and an edit moving it alone (design D2)."""


@pytest.mark.parametrize("place", PLACES)
def test_each_place_moved_alone_is_named(copy: Path, place: str) -> None:
    name, old, new = PLACES[place]
    replace(copy, name, old, new)
    found = python_versions.problems(copy)
    assert found, f"moving {place} alone went unnoticed"
    # Starts with: every member's problem holds "pyproject.toml" too, so a substring can't tell
    # the root from a member.
    assert any(problem.startswith(f"{name} ") for problem in found), found


def test_the_real_repository_has_no_problems() -> None:
    assert python_versions.problems(REPO) == []


SPACE = st.text(alphabet=" ", max_size=2)


@given(
    st.integers(min_value=0, max_value=99),
    st.integers(min_value=1, max_value=20),
    st.lists(SPACE, min_size=6, max_size=6),
)
def test_any_bound_of_the_form_gives_exactly_the_minors_it_allows(
    low: int, width: int, spaces: list[str]
) -> None:
    a, b, c, d, e, f = spaces
    bound = f"{a}>={b}3.{low}{c},{d}<{e}3.{low + width}{f}"
    assert python_versions.parse_bound(bound) == [f"3.{m}" for m in range(low, low + width)]


@given(st.text(alphabet=" <>=,.0123456789~!3", max_size=20))
def test_any_other_bound_is_refused_naming_pyproject(bound: str) -> None:
    match = FORM.fullmatch(bound)
    assume(match is None or int(match[1]) >= int(match[2]))
    with pytest.raises(BoundError, match=re.escape(f'{PYPROJECT} has requires-python = "')):
        python_versions.parse_bound(bound)


def test_a_models_generator_not_on_the_lowest_supported_version_is_named(copy: Path) -> None:
    replace(
        copy,
        GENERATOR,
        f'"--target-python-version",\n    "{LOWEST}"',
        '"--target-python-version",\n    "3.10"',
    )
    assert python_versions.problems(copy) == [
        f'{GENERATOR} has --target-python-version 3.10, not "{LOWEST}", the lowest supported '
        f'version: give it "--target-python-version", "{LOWEST}" and regenerate the models.'
    ]
