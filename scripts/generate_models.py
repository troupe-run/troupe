"""Generate config's pydantic models from its JSON Schemas (spec: config; config-model design D11).

    uv run scripts/generate_models.py            rewrite the models
    uv run scripts/generate_models.py --check    change nothing; exit 1 if they're stale

The schemas in protocol/schemas/ are the source of truth (decision #7), and
packages/troupe/src/troupe/core/config/models.py is generated from them, never edited by hand. A
test runs ``--check``, so a schema can't change without its models.

The generator is given one bundled schema, not the files themselves, for two reasons. A config
schema refers to a few definitions in other files (a theatre path, a hash), and the generator
would otherwise follow each file's every reference, through schemas config doesn't use. And the
runner's options are an extension point (``$dynamicRef``), which only a runner's own options
schema fills, so the model types them as a JSON object, and troupe checks them against the
runner's schema separately (design D6). A flow input's type declaration is typed as a JSON
object the same way: the SDK reads a declaration whole (spec: value-types), and config's check
uses it (step-references design D1), so the models don't copy in its eight alternatives. An ask
step's question is typed the same way, and checked by the question checker (questions design D3).
Each source schema becomes a top-level definition named by ``SOURCES``, its own definitions are
prefixed with that name, and each reference to another file is replaced by a copy of what it
refers to, unless it's to another source's own definition, which the bundle already holds: that
becomes a reference to it, so a definition two schemas share is one model, not a copy each.

The generator writes one module, which is then split by its syntax tree into a module per source
under ``troupe.core.config.generated``, and ``shared`` for copies more than one source uses, so
no file outgrows the size gate (split-config-models design D1, D2). Each model is in one module,
and models.py re-exports them all.
"""

import argparse
import ast
import json
import re
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SCHEMAS = ROOT / "protocol" / "schemas"
OUTPUT = Path("packages/troupe/src/troupe/core/config/models.py")
"""The module config's models are read from, relative to the repository's root."""
PACKAGE = OUTPUT.parent / "generated"
"""The package the models are generated into, relative to the repository's root."""
IMPORT_ROOT = "troupe.core.config.generated"
SHARED = "shared"
"""The module of a copied-in definition models of more than one source use."""
COMMAND = "uv run scripts/generate_models.py"

SOURCES: dict[str, str] = {
    "Actor": "config/actor.schema.json",
    "Runtime": "config/runtime.schema.json",
    "Flow": "config/flow.schema.json",
    "Source": "config/source.schema.json",
    "Role": "config/role.schema.json",
    "Person": "config/person.schema.json",
    "Theatre": "config/theatre.schema.json",
    "ConfigChanged": "events/config-changed.schema.json",
}
"""Each schema the models are generated from, by the name of its model. The first is the bundle's
root; the others are its definitions."""

RECORDED_BY_THE_STORE = ("lineage", "timestamp")
"""Payload fields the event store adds to every event, which config's models leave out: config
builds a change, and the store records it with its lineage (spec: lineage)."""

RUNNER_OPTIONS = "#runnerOptions"
"""The extension point a runner's published options schema fills (spec: runner-protocol)."""

CHECKED_ELSEWHERE = (
    "value.schema.json#/$defs/declaration",
    "value.schema.json#/$defs/output",
    "question.schema.json#/$defs/asked",
)
"""References the models type as a JSON object, because troupe reads what they hold with code of
its own: a type declaration and an actor's output declaration, which the SDK reads whole (spec:
value-types; agent-step-tools design D1), and an ask step's question, checked whole by the question
checker in its own words (questions design D3). Copied in,
the question's answer types would more than double the models."""

HEADER = f'''"""Config's models, generated from protocol/schemas/ by scripts/generate_models.py.

Don't edit this file: change the schemas, then run `{COMMAND}`.
Validate with ``parse``, which is strict (config-model design D11). Each model is defined in its
schema's module in troupe.core.config.generated, and re-exported here.
"""
'''


def _header(what: str) -> str:
    return f'''"""{what}, generated from protocol/schemas/ by scripts/generate_models.py.

Don't edit this file: change the schemas, then run `{COMMAND}`.
Import the models from troupe.core.config.models, which re-exports every one.
"""
'''


GENERATOR_ARGS = [
    "--input-file-type",
    "jsonschema",
    "--output-model-type",
    "pydantic_v2.BaseModel",
    "--base-class",
    "troupe.core.config.base.StrictModel",
    "--target-python-version",
    "3.15",
    "--use-annotated",
    "--field-constraints",
    "--enum-field-as-literal",
    "all",
    "--use-double-quotes",
    "--use-schema-description",
    "--use-field-description",
    "--disable-timestamp",
    "--formatters",
    "builtin",
]


class BundleError(Exception):
    """A schema the bundle can't be made from. The message names it and what's wrong."""


class SplitError(Exception):
    """The generated module can't be split into a module per source. The message says why."""


def _load(path: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


def _pointer(document: dict[str, Any], fragment: str, where: str) -> Any:  # noqa: ANN401 - JSON
    node: Any = document
    for part in [p for p in fragment.lstrip("/").split("/") if p]:
        key = part.replace("~1", "/").replace("~0", "~")
        if not isinstance(node, dict) or key not in node:
            msg = f"{where}: the reference #{fragment} doesn't resolve"
            raise BundleError(msg)
        node = node[key]
    return node


def _inline(
    node: Any,  # noqa: ANN401 - JSON
    path: Path,
    prefix: str,
    seen: tuple[str, ...],
    sources: dict[Path, str] | None = None,
) -> Any:  # noqa: ANN401 - JSON
    """``node`` from the schema at ``path``, with references to other files copied in, and its own
    definitions' references renamed with ``prefix``. ``prefix`` is None inside a copy from another
    file, where every reference is copied in. A reference to one of ``sources``' own definitions,
    each source's path with its name, is to the bundle's copy of it instead."""
    sources = sources or {}
    if isinstance(node, list):
        return [_inline(item, path, prefix, seen, sources) for item in node]
    if not isinstance(node, dict):
        return node
    if node.get("$dynamicRef") == RUNNER_OPTIONS:
        rest = {k: v for k, v in node.items() if k != "$dynamicRef"}
        return {**rest, "type": "object"}
    ref = node.get("$ref")
    if isinstance(ref, str) and ref.endswith(CHECKED_ELSEWHERE):
        rest = {k: v for k, v in node.items() if k != "$ref"}
        return {**rest, "type": "object"}
    if isinstance(ref, str):
        target, _, fragment = ref.partition("#")
        rest = {k: _inline(v, path, prefix, seen, sources) for k, v in node.items() if k != "$ref"}
        if not target and prefix:
            name = fragment.removeprefix("/$defs/")
            return {**rest, "$ref": f"#/$defs/{prefix}{name[0].upper()}{name[1:]}"}
        source = (path.parent / target).resolve() if target else path
        shared = fragment.removeprefix("/$defs/")
        if target and source in sources and fragment == f"/$defs/{shared}" and "/" not in shared:
            owner = sources[source]
            return {**rest, "$ref": f"#/$defs/{owner}{shared[0].upper()}{shared[1:]}"}
        key = f"{source.as_posix()}#{fragment}"
        if key in seen:
            msg = f"{key}: a reference cycle in another file can't be copied in"
            raise BundleError(msg)
        copied = _inline(_pointer(_load(source), fragment, key), source, "", (*seen, key))
        return {**copied, **rest}
    return {k: _inline(v, path, prefix, seen, sources) for k, v in node.items()}


def _leave_out_store_fields(schema: dict[str, Any]) -> None:
    properties = schema.get("properties", {})
    for key in RECORDED_BY_THE_STORE:
        properties.pop(key, None)
    if "required" in schema:
        schema["required"] = [k for k in schema["required"] if k not in RECORDED_BY_THE_STORE]


def _defined(name: str, key: str) -> str:
    """The bundle's name for the definition ``key`` of the source ``name``."""
    return f"{name}{key[0].upper()}{key[1:]}"


def owners(schemas: Path = SCHEMAS) -> dict[str, str]:
    """Each source's name, and the bundle's name for each of its own definitions, by the source
    that owns it: a model of that name goes in the source's module (design D2.1)."""
    owned: dict[str, str] = {}
    for name, relative in SOURCES.items():
        owned[name] = name
        own = _load(schemas / relative).get("$defs", {})
        for key in own:
            if key != RUNNER_OPTIONS.removeprefix("#"):
                owned[_defined(name, key)] = name
    return owned


def bundle(schemas: Path = SCHEMAS) -> dict[str, Any]:
    """One schema holding every source, as the generator is given it: the first source at its
    root, and every other source, and every source's own definitions, in its ``$defs``."""
    root: dict[str, Any] = {}
    definitions: dict[str, Any] = {}
    paths = {(schemas / relative).resolve(): name for name, relative in SOURCES.items()}
    for index, (name, relative) in enumerate(SOURCES.items()):
        path = (schemas / relative).resolve()
        schema = _load(path)
        own = schema.pop("$defs", {})
        own.pop(RUNNER_OPTIONS.removeprefix("#"), None)
        for key in ("$schema", "$id"):
            schema.pop(key, None)
        _leave_out_store_fields(schema)
        if index == 0:
            root = _inline(schema, path, name, (), paths)
        else:
            definitions[name] = _inline(schema, path, name, (), paths)
        for key, value in own.items():
            definitions[_defined(name, key)] = _inline(value, path, name, (), paths)
    return {"$schema": "https://json-schema.org/draft/2020-12/schema", **root, "$defs": definitions}


def _ruff(*args: str) -> list[str]:
    return [str(Path(sys.executable).parent / "ruff"), *args]


def module_name(source: str) -> str:
    """The module a source's models are generated into: its name in snake case. A source whose
    module would be ``models`` or ``SHARED`` is refused, since those names are taken."""
    module = re.sub(r"(?<!^)(?=[A-Z])", "_", source).lower()
    if module in ("models", SHARED):
        msg = f"generate_models: the source {source}'s module, {module}, is a name the split uses"
        raise SplitError(msg)
    return module


def _single(schemas: Path) -> str:
    """The one module the generator writes for the bundle, before it's split or formatted."""
    with tempfile.TemporaryDirectory() as directory:
        source = Path(directory) / "config.schema.json"
        target = Path(directory) / "models.py"
        source.write_text(json.dumps(bundle(schemas), indent=2), encoding="utf-8")
        generator = Path(sys.executable).parent / "datamodel-codegen"
        subprocess.run(
            [
                str(generator),
                *("--input", str(source), "--output", str(target)),
                *("--class-name", next(iter(SOURCES))),
                *GENERATOR_ARGS,
            ],
            check=True,
            capture_output=True,
        )
        return target.read_text(encoding="utf-8").split("\n\n", 1)[1]


def _forward(node: ast.AST) -> set[str]:
    """The strings in a type, as forward references, leaving out a call's (``Field(title=...)``)
    and a ``Literal``'s values."""
    match node:
        case ast.Constant(str(value)):
            return {value}
        case ast.Call() | ast.Subscript(ast.Name("Literal")):
            return set()
    return set().union(*(_forward(child) for child in ast.iter_child_nodes(node)))


def _uses(node: ast.ClassDef, classes: set[str]) -> set[str]:
    """The classes ``node`` refers to, by name in its bases, fields' types and values, or by a
    forward reference in its bases or its fields' types. A field's own name isn't a use."""
    types = [*node.bases, *(s.annotation for s in node.body if isinstance(s, ast.AnnAssign))]
    parts: list[ast.AST] = list(types)
    for statement in node.body:
        if isinstance(statement, ast.AnnAssign | ast.Assign):
            parts += [statement.value] if statement.value is not None else []
        else:
            parts.append(statement)
    used = {n.id for part in parts for n in ast.walk(part) if isinstance(n, ast.Name)}
    for annotation in types:
        used |= _forward(annotation)
    return used & classes


def _rebuilt(statement: ast.stmt) -> str | None:
    """The class a top-level ``X.model_rebuild()`` rebuilds, or None for any other statement."""
    match statement:
        case ast.Expr(ast.Call(ast.Attribute(ast.Name(name), "model_rebuild"), [], [])):
            return name
    return None


def place(uses: dict[str, set[str]], owned: dict[str, str]) -> dict[str, str]:
    """Each class's module (design D2): an owned class's source's, any other class's the one module
    whose classes use it, or ``SHARED`` when classes of more than one module do. ``uses`` is each
    class's classes, in the generator's order."""
    placed = {c: module_name(owned[c]) for c in uses if c in owned}
    users = {c: {d for d, used in uses.items() if c in used and d != c} for c in uses}
    while len(placed) < len(uses):
        ready = [c for c in uses if c not in placed and users[c] <= placed.keys()]
        if not ready:
            waiting = ", ".join(c for c in uses if c not in placed)
            msg = (
                f"generate_models: can't place {waiting}: copies that use each other, directly "
                "or through others, aren't placed"
            )
            raise SplitError(msg)
        for c in ready:
            modules = {placed[d] for d in users[c]}
            placed[c] = modules.pop() if len(modules) == 1 else SHARED
    return placed


def _refuse_cycles(imports: dict[str, set[str]]) -> None:
    """Refuse modules that import each other, naming them (design D2.5)."""
    done: set[str] = set()

    def visit(module: str, path: tuple[str, ...]) -> None:
        if module in path:
            cycle = " -> ".join((*path[path.index(module) :], module))
            msg = f"generate_models: the generated modules would import each other: {cycle}"
            raise SplitError(msg)
        if module not in done:
            for other in sorted(imports.get(module, ())):
                visit(other, (*path, module))
            done.add(module)

    for module in sorted(imports):
        visit(module, ())


def _segment(text: str, node: ast.stmt) -> str:
    return ast.get_source_segment(text, node) or ""


def _statements(text: str) -> tuple[list[ast.ImportFrom], list[ast.ClassDef], list[ast.stmt]]:
    """The generator's module's imports, classes and rebuilds, refusing anything else."""
    imports: list[ast.ImportFrom] = []
    classes: list[ast.ClassDef] = []
    rebuilds: list[ast.stmt] = []
    for statement in ast.parse(text).body:
        if isinstance(statement, ast.ImportFrom):
            imports.append(statement)
        elif isinstance(statement, ast.ClassDef):
            classes.append(statement)
        elif _rebuilt(statement) is not None:
            rebuilds.append(statement)
        else:
            line = statement.lineno
            msg = f"generate_models: line {line} of the generated module can't be placed"
            raise SplitError(msg)
    names = {node.name for node in classes}
    for statement in rebuilds:
        if _rebuilt(statement) not in names:
            line = statement.lineno
            msg = f"generate_models: line {line} of the generated module rebuilds no class of it"
            raise SplitError(msg)
    return imports, classes, rebuilds


def split(text: str, owned: dict[str, str]) -> dict[str, str]:
    """The generator's one module ``text``, as a module per source and ``SHARED``, by name, each
    with the imports it might need (ruff removes the rest), and ``models``, which re-exports
    every class. Every class's text is the generator's, in its order (design D1, D2)."""
    imports, classes, rebuilds = _statements(text)
    names = {node.name for node in classes}
    if missing := sorted(set(owned) - names):
        msg = (
            f"generate_models: the generator made no class named {', '.join(missing)}, a source's "
            "own definition (renamed on a clash?), so it can't be placed in its source's module"
        )
        raise SplitError(msg)
    uses = {node.name: _uses(node, names) - {node.name} for node in classes}
    placed = place(uses, owned)
    needs: dict[str, dict[str, set[str]]] = {}
    bodies: dict[str, list[str]] = {}
    for node in classes:
        module = placed[node.name]
        bodies.setdefault(module, []).append(_segment(text, node))
        for name in uses[node.name]:
            if placed[name] != module:
                needs.setdefault(module, {}).setdefault(placed[name], set()).add(name)
    _refuse_cycles({module: set(other) for module, other in needs.items()})
    for statement in rebuilds:
        bodies[placed[_rebuilt(statement) or ""]].append(_segment(text, statement))
    sources = {module_name(source): source for source in SOURCES}
    modules: dict[str, str] = {}
    for module, body in bodies.items():
        lines = [_header(f"Config's {sources.get(module, 'shared')} models")]
        lines += [_segment(text, node) for node in imports]
        for other, used in sorted(needs.get(module, {}).items()):
            lines.append(f"from {IMPORT_ROOT}.{other} import {', '.join(sorted(used))}")
        modules[module] = "\n".join(lines) + "\n\n\n" + "\n\n\n".join(body) + "\n"
    reexports = []
    for module in sorted(bodies):
        exported = ", ".join(sorted(name for name in names if placed[name] == module))
        reexports.append(f"from {IMPORT_ROOT}.{module} import {exported}")
    every = ", ".join(f'"{name}"' for name in sorted(names))
    modules["models"] = HEADER + "\n" + "\n".join(reexports) + f"\n\n__all__ = [{every}]\n"
    return modules


def _path(module: str) -> Path:
    return OUTPUT if module == "models" else PACKAGE / f"{module}.py"


FIRST_PARTY = ("--config", "lint.isort.known-first-party = ['troupe']")
"""ruff tells first-party imports by the modules it finds on disk, so a generated module that
isn't written yet would sort as third-party, and the output would depend on what's there."""


def _format(text: str, path: Path) -> str:
    # Read through stdin as the output's own path, so the project's ruff settings apply.
    for args in (("check", "--fix", "--exit-zero", "--quiet"), ("format",)):
        command = _ruff(*args, *FIRST_PARTY, "--stdin-filename", path.as_posix(), "-")
        text = subprocess.run(
            command, input=text, check=True, capture_output=True, text=True, cwd=ROOT
        ).stdout
    return text


def generate(schemas: Path = SCHEMAS) -> dict[Path, str]:
    """Every generated file's text, by its path relative to the repository's root."""
    modules = split(_format(_single(schemas), OUTPUT), owners(schemas))
    files = {_path(module): _format(text, _path(module)) for module, text in modules.items()}
    package = _header("Config's models, a module per schema").replace(
        "Import the models", "Import them"
    )
    files[PACKAGE / "__init__.py"] = _format(package, PACKAGE / "__init__.py")
    return dict(sorted(files.items()))


def _on_disk(root: Path) -> set[Path]:
    """Every generated file there is under ``root``: models.py and every file in the package, but
    Python's bytecode caches."""
    found = {OUTPUT} if (root / OUTPUT).exists() else set()
    if (root / PACKAGE).is_dir():
        for path in (root / PACKAGE).rglob("*"):
            if path.is_file() and "__pycache__" not in path.relative_to(root / PACKAGE).parts:
                found.add(path.relative_to(root))
    return found


def main(argv: Sequence[str] | None = None, schemas: Path = SCHEMAS, root: Path = ROOT) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="change nothing; fail if stale")
    args = parser.parse_args(argv)
    files = generate(schemas)
    extra = sorted(_on_disk(root) - set(files))
    missing = [p for p in files if not (root / p).exists()]
    stale = [p for p, text in files.items() if p in missing or _read(root / p) != text]
    if args.check:
        problems = [
            *(f"{p.as_posix()} is missing" for p in missing),
            *(f"{p.as_posix()} isn't what the schemas generate" for p in stale if p not in missing),
            *(f"{p.as_posix()} isn't generated by the schemas" for p in extra),
        ]
        if problems:
            print(
                f"generate_models: {'; '.join(problems)}. Fix: run `{COMMAND}`, then commit it.",
                file=sys.stderr,
            )
            return 1
        return 0
    for path in stale:
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(files[path], encoding="utf-8")
    for path in extra:
        (root / path).unlink()
    return 0


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
