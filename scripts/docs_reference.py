"""Regenerate the user docs' generated regions from their sources (spec: user-docs; user-docs
design D3).

    uv run scripts/docs_reference.py            rewrite every stale region
    uv run scripts/docs_reference.py --check    change nothing; exit 1 naming each stale region

A region sits between two HTML comments, which Markdown doesn't render:

    <!-- generated: cli (from ...; regenerate with `uv run scripts/docs_reference.py`) -->
    ...
    <!-- end generated: cli -->

Only the text between the markers is rewritten, so the prose around a region is never touched. A
region's text is built from the code and the schemas, never from argparse's own help formatting,
which changes between Python versions.
"""

import argparse
import ast
import json
import re
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from troupe.cli import COMMANDS
from troupe.cli.parser import Command, _global_options
from troupe.core import interim, tools
from troupe.core.errors import CODES as ERROR_CODES
from troupe.core.errors import ErrorCode
from troupe.core.notices import CODES as NOTICE_CODES

ROOT = Path(__file__).resolve().parents[1]
DOCS = "docs"
PROTOCOL = "protocol/schemas"
EXIT_CODES = "packages/troupe/src/troupe/core/exit_codes.py"
COMMAND = "uv run scripts/docs_reference.py"
ISSUES = "https://github.com/troupe-run/troupe/issues"
BLOB = "https://github.com/troupe-run/troupe/blob/main"

MARKED = re.compile(
    r"<!-- generated: (?P<name>[a-z-]+) [^\n]*-->\n(?P<body>.*?)<!-- end generated: (?P=name) -->",
    re.DOTALL,
)
START = re.compile(r"<!-- generated: (?P<name>[a-z-]+)[ \n]")
DESIGN_REFERENCE = re.compile(
    r"\b(?:[a-z][a-z0-9]*(?:-[a-z0-9]+)+(?: design)?|[a-z][a-z0-9-]* design) D\d+(?:, D\d+)*\b"
)
"""A change's design decision, such as ``wait-for design D5``, ``bundle design D2`` or
``pause-and-resume D13``: a docs reader can't follow it (spec: user-docs, "Generated reference
cites no internal design decisions"). A plain word before ``D<n>``, as in "vitamin D3", isn't one:
a change's name has a hyphen, or "design" follows it."""


class ReferenceError(Exception):
    """A page or a source isn't as the generator needs it. The message names it and the fix."""


@dataclass(frozen=True)
class Sources:
    """Where each region is generated from. Tests replace them to show a region going stale."""

    root: Path = ROOT
    commands: Sequence[Command] = COMMANDS
    protocol: Path = field(default_factory=lambda: ROOT / PROTOCOL)
    errors: Mapping[str, ErrorCode] = field(default_factory=lambda: ERROR_CODES)
    notices: Mapping[str, str] = field(default_factory=lambda: NOTICE_CODES)
    tools: Sequence[tools.Declaration] = field(
        default_factory=lambda: tuple(tools.declaration(name) for name in tools.available())
    )
    runners: Mapping[str, Sequence[str]] = field(
        default_factory=lambda: {name: r.environment for name, r in interim.RUNNERS.items()}
    )


@dataclass(frozen=True)
class Region:
    name: str
    page: str  # its path under docs/
    source: str  # what it's generated from, as its start marker says
    render: Callable[[Sources], str]


def _cell(text: str) -> str:
    """Text for one Markdown table cell: whitespace collapsed, pipes escaped."""
    return " ".join(text.split()).replace("|", "\\|")


def _sentence(text: str) -> str:
    text = " ".join(text.split())
    return text[:1].upper() + text[1:] if text else text


# The CLI.


def _metavar(action: argparse.Action) -> str:
    name = action.metavar if isinstance(action.metavar, str) else action.dest
    return f"<{name.lower().replace('_', '-')}>"


def _takes_value(action: argparse.Action) -> bool:
    return action.nargs != 0


def _spelling(action: argparse.Action) -> str:
    """How an argument is written: ``<run>``, ``--limit <limit>`` or ``--json``."""
    if not action.option_strings:
        return _metavar(action)
    value = f" {_metavar(action)}" if _takes_value(action) else ""
    return ", ".join(f"`{name}{value}`" for name in action.option_strings)


def _usage_part(action: argparse.Action) -> str:
    if not action.option_strings:
        return _metavar(action)
    longest = max(action.option_strings, key=len)
    return f"{longest} {_metavar(action)}" if _takes_value(action) else longest


def _parser(command: Command) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog=f"troupe {command.name}", add_help=False)
    command.configure(parser)
    return parser


def _groups(parser: argparse.ArgumentParser) -> list[argparse._MutuallyExclusiveGroup]:
    return list(parser._mutually_exclusive_groups)


def _usage(command: Command) -> str:
    parser = _parser(command)
    grouped = {id(action): group for group in _groups(parser) for action in group._group_actions}
    parts: list[str] = []
    done: set[int] = set()
    for action in parser._actions:
        group = grouped.get(id(action))
        if group is not None:
            if id(group) in done:
                continue
            done.add(id(group))
            joined = " | ".join(_usage_part(each) for each in group._group_actions)
            parts.append(f"({joined})" if group.required else f"[{joined}]")
        elif (action.option_strings and not action.required) or (
            not action.option_strings and action.nargs == "?"
        ):
            parts.append(f"[{_usage_part(action)}]")
        else:
            parts.append(_usage_part(action))
    return " ".join([f"troupe {command.name}", *parts])


def _needed(action: argparse.Action, groups: list[argparse._MutuallyExclusiveGroup]) -> str:
    for group in groups:
        if action in group._group_actions:
            names = ", ".join(f"`{each.option_strings[-1]}`" for each in group._group_actions)
            return f"One of {names}" if group.required else f"At most one of {names}"
    if action.option_strings:
        return "Yes" if action.required else "No"
    return "No" if action.nargs in ("?", "*") else "Yes"


def _help(action: argparse.Action) -> str:
    text = _sentence(action.help or "")
    if isinstance(action, argparse._AppendAction):
        text = re.sub(r"\s*\(repeatable\)", "", text).rstrip(".") + ". Repeatable"
    return _cell(text.rstrip("."))


def render_cli(sources: Sources) -> str:
    out = []
    for command in sources.commands:
        parser = _parser(command)
        groups = _groups(parser)
        out += [
            f"### `troupe {command.name}`",
            "",
            _plain(_sentence(command.help), f"troupe {command.name}"),
            "",
            "```text",
            _usage(command),
            "```",
            "",
            "| Argument | Required | What it is |",
            "|---|---|---|",
        ]
        out += [
            f"| {_spelling(action) if action.option_strings else f'`{_spelling(action)}`'} "
            f"| {_needed(action, groups)} "
            f"| {_plain(_help(action), f'troupe {command.name} {_spelling(action)}')} |"
            for action in parser._actions
        ]
        out.append("")
    out += ["### Global flags", "", "| Flag | What it does |", "|---|---|"]
    out += [
        f"| {_spelling(action)} | {_plain(_help(action), f'the global flag {_spelling(action)}')} |"
        for action in _global_options()._actions
    ]
    return "\n".join(out) + "\n"


# The exit codes.


def render_exit_codes(sources: Sources) -> str:
    path = sources.root / EXIT_CODES
    tree = ast.parse(path.read_text(encoding="utf-8"))
    enum = next(
        node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "ExitCode"
    )
    rows = ["| Code | Name | Meaning |", "|---|---|---|"]
    body = enum.body
    for index, node in enumerate(body):
        if not (
            isinstance(node, ast.Assign)
            and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, int)
        ):
            continue
        name = node.targets[0].id if isinstance(node.targets[0], ast.Name) else "?"
        after = body[index + 1] if index + 1 < len(body) else None
        if not (
            isinstance(after, ast.Expr)
            and isinstance(after.value, ast.Constant)
            and isinstance(after.value.value, str)
        ):
            raise ReferenceError(
                f"{EXIT_CODES}: ExitCode.{name} has no docstring. Give it one: the docs' exit-code "
                "table is generated from them."
            )
        meaning = _plain(_cell(after.value.value), f"{EXIT_CODES}: ExitCode.{name}")
        rows.append(f"| {node.value.value} | `{name}` | {meaning} |")
    return "\n".join(rows) + "\n"


# The schemas: events and config.


class _Schemas:
    """The protocol's schemas, with ``$ref`` followed across files."""

    def __init__(self, protocol: Path) -> None:
        self.protocol = protocol
        self.loaded: dict[Path, Any] = {}
        # What a property holds, as a link, when the page has a table for it (the config page's
        # nested objects); None leaves kinds as plain text.
        self.link: Callable[[Any, Path], str | None] | None = None

    def load(self, path: Path) -> Any:  # noqa: ANN401
        path = path.resolve()
        if path not in self.loaded:
            self.loaded[path] = json.loads(path.read_text(encoding="utf-8"))
        return self.loaded[path]

    def resolve(self, node: Any, base: Path) -> tuple[Any, Path]:  # noqa: ANN401
        """``node``, with each ``$ref`` followed, and the file the result came from."""
        while isinstance(node, dict) and "$ref" in node:
            target, _, pointer = node["$ref"].partition("#")
            path = (base.parent / target).resolve() if target else base
            found = self.load(path)
            for part in [part for part in pointer.split("/") if part]:
                found = found[part.replace("~1", "/").replace("~0", "~")]
            node, base = found, path
        return node, base

    def describe(self, node: Any, base: Path) -> str:  # noqa: ANN401
        """A property's description: its own, or the one where its reference leads."""
        while isinstance(node, dict):
            if "description" in node:
                return str(node["description"])
            if "$ref" not in node:
                return ""
            target, _, pointer = node["$ref"].partition("#")
            path = (base.parent / target).resolve() if target else base
            found = self.load(path)
            for part in [part for part in pointer.split("/") if part]:
                found = found[part]
            node, base = found, path
        return ""

    def kind(self, node: Any, base: Path) -> str:  # noqa: ANN401
        """A short name for what a property holds."""
        linked = self.link(node, base) if self.link is not None else None
        if linked is not None:
            return linked
        resolved, where = self.resolve(node, base)
        if not isinstance(resolved, dict):
            return "any"
        if "$dynamicRef" in resolved:
            return "object (an extension point, filled by the runner's options schema)"
        if "const" in resolved:
            return f"`{json.dumps(resolved['const'])}`"
        if "enum" in resolved:
            return "one of " + ", ".join(f"`{json.dumps(value)}`" for value in resolved["enum"])
        if "allOf" in resolved and "type" not in resolved:
            # A reference narrowed by a rule beside it (lineage that must or mustn't name a
            # performance) holds what the reference holds.
            referenced = [each for each in resolved["allOf"] if "$ref" in each]
            if referenced:
                return self.kind(referenced[0], where)
        for combinator in ("oneOf", "anyOf"):
            # Alternatives of a typed node are rules on it (a step names an actor or a tool), not
            # other kinds: it holds its own type.
            if combinator in resolved and "type" not in resolved:
                kinds = dict.fromkeys(self.kind(each, where) for each in resolved[combinator])
                return " or ".join(kinds)
        kind = resolved.get("type")
        if kind == "array":
            return f"list of {self.kind(resolved.get('items', {}), where)}"
        if kind == "object" and "title" in resolved:
            return f"object ({resolved['title']})"
        if isinstance(kind, list):
            return " or ".join(str(each) for each in kind)
        return str(kind or resolved.get("title", "any"))

    def where(self, base: Path) -> str:
        """A schema file, as an error names it."""
        return base.relative_to(self.protocol.parent).as_posix()

    def fields(self, schema: Any, base: Path) -> list[str]:  # noqa: ANN401
        required = set(schema.get("required", []))
        rows = ["| Field | Holds | Always there | What it is |", "|---|---|---|---|"]
        for name, node in schema.get("properties", {}).items():
            always = "Yes" if name in required else "No"
            what = _cell(self.describe(node, base))
            if not what:
                raise ReferenceError(
                    f"{self.where(base)}: the field `{name}` has no description. Give it one in "
                    "the schema (or where its $ref leads): the docs' field tables are generated "
                    "from them."
                )
            _plain(what, f"{self.where(base)}: the field `{name}`")
            rows.append(f"| `{name}` | {_cell(self.kind(node, base))} | {always} | {what} |")
        return rows


def _plain(text: str, what: str) -> str:
    """``text``, refused when it cites a design decision a docs reader can't follow."""
    found = DESIGN_REFERENCE.search(text)
    if found:
        raise ReferenceError(
            f"{what}'s description cites {found.group(0)!r}, a design decision a docs reader can't "
            "follow. Drop it from the description: the docs are generated from it."
        )
    return text


def _schema_section(schemas: _Schemas, path: Path, heading: str) -> list[str]:
    schema = schemas.load(path)
    title = schema.get("title", path.name)
    return [
        f"{heading} {title}",
        "",
        _plain(_cell(schema.get("description", "")), schemas.where(path)),
        "",
        *schemas.fields(schema, path),
        "",
    ]


def render_events(sources: Sources) -> str:
    schemas = _Schemas(sources.protocol)
    out: list[str] = []
    for path in sorted((sources.protocol / "events").glob("*.schema.json")):
        out += _schema_section(schemas, path, "###")
    out += _schema_section(schemas, sources.protocol / "lineage.schema.json", "###")
    return "\n".join(out).rstrip("\n") + "\n"


def render_config(sources: Sources) -> str:
    directory = sources.protocol / "config"
    found = sorted(directory.glob("*.schema.json")) if directory.is_dir() else []
    if not found:
        return (
            "There is no config schema yet: config arrives with "
            f"[#60]({ISSUES}/60), and this section is generated from its schemas when it does.\n"
        )
    return _ConfigPage(_Schemas(sources.protocol), found).render()


# Where a config field holds something the value-types page lists, by the value schema's
# definition it refers to.
VALUE_LINKS = {"declaration": "the-types", "output": "output-declaration"}


@dataclass
class _Nested:
    """An object a config field holds that has fields, or names, of its own: its table."""

    schema: dict[str, Any]
    base: Path
    owner: str  # the title of what holds it: its config file, or the object it's a field of
    heading: str = ""


class _ConfigPage:
    """The config schema page: each file's table, then a table for each object a field holds
    (generated-code-references design D5), each object once, linked from every field holding it."""

    def __init__(self, schemas: _Schemas, files: list[Path]) -> None:
        self.schemas = schemas
        self.files = files
        self.nested: dict[int, _Nested] = {}  # by the object's identity in the loaded schemas
        self.by_file: dict[Path, list[_Nested]] = {path: [] for path in files}
        for path in files:
            schema = schemas.load(path)
            for node in self._children(schema, path):
                self._find(node[0], node[1], path, schema.get("title", path.name))
        self._name()
        schemas.link = self._link

    def _value_schema(self, node: Any, base: Path) -> str | None:  # noqa: ANN401
        """The value schema's definition a node refers to, when it refers to one."""
        ref = node.get("$ref") if isinstance(node, dict) else None
        if not isinstance(ref, str):
            return None
        target, _, pointer = ref.partition("#")
        path = (base.parent / target).resolve() if target else base.resolve()
        if path != (self.schemas.protocol / VALUE).resolve():
            return None
        return pointer.removeprefix("/$defs/")

    def _children(self, node: Any, base: Path) -> list[tuple[Any, Path]]:  # noqa: ANN401
        """The nodes a node's fields hold: its properties' and a map's values."""
        node, base = self.schemas.resolve(node, base)
        found = [(each, base) for each in node.get("properties", {}).values()]
        if isinstance(node.get("additionalProperties"), dict):
            found.append((node["additionalProperties"], base))
        return found

    def _find(self, node: Any, base: Path, file: Path, owner: str) -> None:  # noqa: ANN401
        if self._value_schema(node, base) is not None:
            return
        resolved, where = self.schemas.resolve(node, base)
        if not isinstance(resolved, dict) or "$dynamicRef" in resolved:
            return
        if "type" not in resolved:
            # Alternatives of an untyped node are other things it can hold (a flow's step kinds);
            # a reference narrowed by a rule in allOf holds what the reference holds.
            for each in [
                *resolved.get("oneOf", []),
                *resolved.get("anyOf", []),
                *(each for each in resolved.get("allOf", []) if "$ref" in each),
            ]:
                self._find(each, where, file, owner)
        if resolved.get("type") == "array":
            self._find(resolved.get("items", {}), where, file, owner)
        has_fields = "properties" in resolved or isinstance(
            resolved.get("additionalProperties"), dict
        )
        if not has_fields or "title" not in resolved or id(resolved) in self.nested:
            return
        entry = _Nested(resolved, where, owner)
        self.nested[id(resolved)] = entry
        self.by_file[file].append(entry)
        for child, child_base in self._children(resolved, where):
            self._find(child, child_base, file, resolved["title"])

    def _name(self) -> None:
        """Each table's heading: its title, or, when two different objects share a title, with the
        title of what holds it ("Actor's questions"), so no anchor is repeated."""
        files = {self.schemas.load(path).get("title", path.name) for path in self.files}
        titles = [entry.schema["title"] for entry in self.nested.values()]
        for entry in self.nested.values():
            title = entry.schema["title"]
            if titles.count(title) > 1 or title in files:
                entry.heading = f"{entry.owner}'s {title[:1].lower()}{title[1:]}"
            else:
                entry.heading = title
        headings = [*files, *(entry.heading for entry in self.nested.values())]
        repeated = sorted({heading for heading in headings if headings.count(heading) > 1})
        if repeated:
            raise ReferenceError(
                f"{PROTOCOL}/config/: the config page would repeat the heading(s) {repeated}. "
                "Give the objects distinct titles in their schemas."
            )

    def _link(self, node: Any, base: Path) -> str | None:  # noqa: ANN401
        value = self._value_schema(node, base)
        if value is not None:
            anchor = VALUE_LINKS.get(value, "the-types")
            name = "output declaration" if value == "output" else "type declaration"
            return f"[{name}](value-types.md#{anchor})"
        resolved, _ = self.schemas.resolve(node, base)
        entry = self.nested.get(id(resolved)) if isinstance(resolved, dict) else None
        if entry is None:
            return None
        return f"object ([{entry.heading}](#{slug(entry.heading)}))"

    def _table(self, entry: _Nested) -> list[str]:
        schema = entry.schema
        out = [f"#### {entry.heading}", "", _cell(schema.get("description", "")), ""]
        if "properties" in schema:
            out += [*self.schemas.fields(schema, entry.base), ""]
        names = schema.get("additionalProperties")
        if isinstance(names, dict):
            out += [f"Under each name you give: {self.schemas.kind(names, entry.base)}.", ""]
        return out

    def render(self) -> str:
        out: list[str] = []
        for path in self.files:
            out += _schema_section(self.schemas, path, "###")
            for entry in self.by_file[path]:
                out += self._table(entry)
        return "\n".join(out).rstrip("\n") + "\n"


def slug(text: str) -> str:
    """A heading's anchor as the site makes it (github-slugger), for headings this generator emits:
    lowercase, punctuation dropped, spaces to hyphens. The generator never repeats a heading on a
    page, so no anchor needs the slugger's numbering."""
    kept = "".join(char for char in text.lower() if char.isalnum() or char in "-_ ")
    return kept.replace(" ", "-")


# The value types.

VALUE = "value.schema.json"


@dataclass(frozen=True)
class _ValueSchema:
    """value.schema.json's definitions, with the forms its declarations and values refer to."""

    defs: Mapping[str, Any]
    forms: tuple[str, ...]  # definitions a field refers to that aren't a declaration or a value

    @classmethod
    def load(cls, protocol: Path) -> _ValueSchema:
        defs = json.loads((protocol / VALUE).read_text(encoding="utf-8"))["$defs"]
        found: set[str] = set()

        def walk(node: object) -> None:
            if isinstance(node, dict):
                ref = node.get("$ref")
                if isinstance(ref, str) and ref.startswith("#/$defs/"):
                    name = ref.removeprefix("#/$defs/")
                    if not name.startswith(("declaration", "value")) and name not in found:
                        found.add(name)
                        walk(defs[name])
                for value in node.values():
                    walk(value)
            elif isinstance(node, list):
                for value in node:
                    walk(value)

        walk([defs[name] for name in defs if name.startswith(("declaration", "value", "output"))])
        return cls(defs, tuple(name for name in defs if name in found))

    @staticmethod
    def target(ref: str) -> str:
        return ref.removeprefix("#/$defs/")

    def form_heading(self, name: str) -> str:
        return f"{self.defs[name]['title']} form"

    def kind(self, node: Any) -> str:  # noqa: ANN401
        """What a field holds, naming each form by a link to it."""
        if "$ref" in node:
            name = self.target(node["$ref"])
            if name in self.forms:
                return f"[{self.defs[name]['title']}](#{slug(self.form_heading(name))})"
            node = self.defs[name]
        if "anyOf" in node:
            return " or ".join(self.kind(each) for each in node["anyOf"])
        if "const" in node:
            return f"`{json.dumps(node['const'])}`"
        if "enum" in node:
            return "one of " + ", ".join(f"`{json.dumps(each)}`" for each in node["enum"])
        if node.get("type") == "array":
            return f"list of {self.kind(node['items'])}"
        if node.get("type") == "object" and "properties" in node:
            inner = ", ".join(
                f"`{name}` ({self.kind(each)})" for name, each in node["properties"].items()
            )
            return f"object of {inner}"
        return str(node.get("type", "any"))

    def describe(self, name: str, node: Any) -> str:  # noqa: ANN401
        if "description" in node:
            return str(node["description"])
        if "const" in node:
            return f"Always `{node['const']}`."
        if "$ref" in node:
            return str(self.defs[self.target(node["$ref"])].get("description", ""))
        items = node.get("items", {})
        if node.get("type") == "array" and "$ref" in items:
            each = self.defs[self.target(items["$ref"])].get("description", "")
            if each:
                least = f" of at least {node['minItems']}" if "minItems" in node else ""
                return f"A list{least}. Each: {each}"
        raise ReferenceError(
            f"{PROTOCOL}/{VALUE}: the field `{name}` has no description. Give it one in the "
            "schema: the docs' value-types page is generated from them."
        )

    def table(self, schema: Mapping[str, Any]) -> list[str]:
        required = set(schema.get("required", []))
        rows = ["| Field | Holds | Required | What it is |", "|---|---|---|---|"]
        for name, node in schema.get("properties", {}).items():
            needed = "Yes" if name in required else "No"
            what = _cell(self.describe(name, node))
            rows.append(f"| `{name}` | {_cell(self.kind(node))} | {needed} | {what} |")
        return rows


def _value_type(values: _ValueSchema, ref: str) -> list[str]:
    declaration = values.defs[values.target(ref)]
    fields = values.defs[values.target(declaration["$ref"])]
    name = fields["properties"]["type"]["const"]
    recorded = next(
        each
        for key, each in values.defs.items()
        if key.startswith("value")
        and each.get("properties", {}).get("type", {}).get("const") == name
    )
    return [
        f"### `{name}`",
        "",
        _cell(declaration["description"]),
        "",
        *values.table(fields),
        "",
        f"**Recorded:** {_cell(recorded['description'])}",
        "",
        *values.table(recorded),
        "",
    ]


def render_value_types(sources: Sources) -> str:
    values = _ValueSchema.load(sources.protocol)
    declaration = values.defs["declaration"]
    output = values.defs["output"]
    out = [_cell(declaration["description"]), ""]
    for each in declaration["oneOf"]:
        out += _value_type(values, each["$ref"])
    out += [f"### {output['title']}", "", _cell(output["description"]), ""]
    out += [*values.table(output), ""]
    out += ["### Forms", ""]
    for name in values.forms:
        form = values.defs[name]
        out += [f"#### {values.form_heading(name)}", "", _cell(form["description"]), ""]
        if "properties" in form:
            out += [*values.table(form), ""]
    return "\n".join(out).rstrip("\n") + "\n"


# The error and notice codes.


def _branches(schemas: _Schemas, node: Any, base: Path) -> dict[str, tuple[Any, Path]]:  # noqa: ANN401
    """Each code a catalogue's oneOf lists, with its details schema and the file it's in."""
    found: dict[str, tuple[Any, Path]] = {}
    if not isinstance(node, dict):
        return found
    if "oneOf" not in node and "properties" not in node:
        # A reference to a family's branches. A node with its own oneOf keeps it: the catalogue's
        # $ref beside its oneOf names the fields every error has, not more codes.
        node, base = schemas.resolve(node, base)
    code = node.get("properties", {}).get("code", {}).get("const")
    if isinstance(code, str):
        found[code] = (node["properties"].get("details", False), base)
    for each in node.get("oneOf", []):
        found.update(_branches(schemas, each, base))
    return found


def _details(schemas: _Schemas, node: Any, base: Path) -> str:  # noqa: ANN401
    """What a code's details hold: each field's name and kind, marked when it's optional."""
    if node is False:
        return "None"
    node, base = schemas.resolve(node, base)
    if "oneOf" in node and "properties" not in node:
        return " Or: ".join(_details(schemas, each, base) for each in node["oneOf"])
    required = set(node.get("required", []))
    parts = []
    for name, field_node in node.get("properties", {}).items():
        optional = "" if name in required else ", optional"
        parts.append(f"`{name}` ({schemas.kind(field_node, base)}{optional})")
    # Each field's description stays in the schema each family links: with them, the error page
    # passed the size gate (generated-code-references design D3).
    return _cell("; ".join(parts) or "An object")


def _meaning(code: str, meaning: str, where: str) -> str:
    if not meaning.strip() or "\n" in meaning:
        raise ReferenceError(
            f"the code `{code}` has no one-line meaning. Give it one in {where}: the docs' code "
            "reference is generated from them."
        )
    return _cell(meaning)


def render_error_codes(sources: Sources) -> str:
    schemas = _Schemas(sources.protocol)
    path = sources.protocol / "error.schema.json"
    details = _branches(schemas, schemas.load(path), path)
    out: list[str] = []
    for family in sorted({code.split(".")[0] for code in sources.errors}):
        schema = f"{PROTOCOL}/error/{family}.schema.json"
        if not (sources.protocol / "error" / f"{family}.schema.json").is_file():
            raise ReferenceError(
                f"{schema} doesn't exist, so the error page can't link the {family} family's "
                "details: each family's codes have a schema of their own."
            )
        out += [
            f"### {family}",
            "",
            f"Details schema: [`error/{family}.schema.json`]({BLOB}/{schema}).",
            "",
            "| Code | Exit code | Meaning | Details |",
            "|---|---|---|---|",
        ]
        for code in sorted(each for each in sources.errors if each.split(".")[0] == family):
            entry = sources.errors[code]
            meaning = _meaning(code, entry.meaning, "troupe.core.error_codes.CODES")
            node, base = details.get(code, (False, path))
            exit_code = f"{int(entry.exit)} (`{entry.exit.name}`)"
            out.append(f"| `{code}` | {exit_code} | {meaning} | {_details(schemas, node, base)} |")
        out.append("")
    return "\n".join(out).rstrip("\n") + "\n"


def render_notice_codes(sources: Sources) -> str:
    schemas = _Schemas(sources.protocol)
    path = sources.protocol / "notice.schema.json"
    details = _branches(schemas, schemas.load(path), path)
    rows = ["| Code | Meaning | Details |", "|---|---|---|"]
    for code in sorted(sources.notices):
        meaning = _meaning(code, sources.notices[code], "troupe.core.notices.CODES")
        node, base = details.get(code, (False, path))
        rows.append(f"| `{code}` | {meaning} | {_details(schemas, node, base)} |")
    return "\n".join(rows) + "\n"


# The tools: what a tool step takes and hands on, and what an agent gives one mid-step.


def _value_kind(value: dict[str, Any]) -> str:
    """A tool field's value type, as a reader writes one: its type, and a choice's labels."""
    kind = str(value["type"])
    if kind == "number" and value.get("precision") == 0:
        kind = "whole number"
    if "min" in value and "max" in value:
        kind += f" from {value['min']} to {value['max']}"
    elif "min" in value:
        kind += f", at least {value['min']}"
    elif "max" in value:
        kind += f", at most {value['max']}"
    if kind == "choice":
        labels = ", ".join(f"`{option['label']}`" for option in value["options"])
        kind = f"{'one or more' if value.get('several') else 'one'} of {labels}"
    return kind


def _field_kind(spec: tools.Field) -> str:
    if spec.shape is not None:
        # A shaped field's JSON fits a schema's definition, such as the question schema's headline.
        schema, _, pointer = spec.shape.partition("#")
        name = schema.rsplit("/", 1)[-1].removesuffix(".schema.json")
        return f"JSON: the {name} schema's `{pointer.rsplit('/', 1)[-1]}`"
    return " or ".join(_value_kind(each.to_data()) for each in spec.value)


def _tool_fields(name: str, fields: Mapping[str, tools.Field]) -> list[str]:
    rows = ["| Name | Holds | Required | What it is |", "|---|---|---|---|"]
    for key, spec in fields.items():
        what = _plain(_cell(spec.description), f"the tool {name}'s `{key}`")
        needed = "Yes" if spec.required else "No"
        rows.append(f"| `{key}` | {_cell(_field_kind(spec))} | {needed} | {what} |")
    return rows


def render_tools(sources: Sources) -> str:
    out: list[str] = []
    for tool in sources.tools:
        out += [
            f"### `{tool.name}`",
            "",
            _plain(_cell(tool.description), f"the tool {tool.name}"),
            "",
            "Its inputs, in a tool step's `with`:",
            "",
            *_tool_fields(tool.name, tool.inputs),
            "",
            "Its outputs, which a later step can [name](#inputs-and-references):",
            "",
            *_tool_fields(tool.name, tool.outputs),
            "",
        ]
        if tool.mid_step is not None:
            out += [
                "What an agent gives it when it calls it mid-step:",
                "",
                *_tool_fields(tool.name, tool.mid_step),
                "",
            ]
    return "\n".join(out).rstrip("\n") + "\n"


def render_runner_environment(sources: Sources) -> str:
    out = [
        "| Runner | The variables it gets from your environment, each only when it's set |",
        "|---|---|",
    ]
    for name in sorted(sources.runners):
        names = sources.runners[name]
        got = ", ".join(f"`{n}`" for n in names) if names else "None"
        out.append(f"| `{name}` | {got} |")
    return "\n".join(out) + "\n"


REGIONS = (
    Region("cli", "prompt-book/cli.md", "troupe.cli.COMMANDS and the global options", render_cli),
    Region(
        "exit-codes", "prompt-book/cli.md", "troupe.core.exit_codes.ExitCode", render_exit_codes
    ),
    Region(
        "events", "prompt-book/events.md", "protocol/schemas/events/ and lineage", render_events
    ),
    Region("config", "prompt-book/config-schema.md", "protocol/schemas/config/", render_config),
    Region(
        "value-types",
        "prompt-book/value-types.md",
        "protocol/schemas/value.schema.json",
        render_value_types,
    ),
    Region(
        "error-codes",
        "prompt-book/error-codes.md",
        "troupe.core.error_codes.CODES and protocol/schemas/error/",
        render_error_codes,
    ),
    Region(
        "notice-codes",
        "prompt-book/notice-codes.md",
        "troupe.core.notices.CODES and protocol/schemas/notice.schema.json",
        render_notice_codes,
    ),
    Region("tools", "stagecraft/build-a-flow.md", "the tools' declarations", render_tools),
    Region(
        "runner-environment",
        "the-company/performances-and-runs.md",
        "troupe.core.interim.RUNNERS",
        render_runner_environment,
    ),
)


def start_marker(region: Region) -> str:
    return f"<!-- generated: {region.name} (from {region.source}; regenerate with `{COMMAND}`) -->"


def regenerate(text: str, page: str, sources: Sources) -> tuple[str, list[str]]:
    """``text`` with every region of ``page`` regenerated, and the names of those that changed.

    Line endings are kept as the page has them. A page missing a region it must hold, or holding
    one this page doesn't, is refused.
    """
    newline = "\r\n" if "\r\n" in text else "\n"
    text = text.replace("\r\n", "\n")
    expected = {region.name: region for region in REGIONS if region.page == page}
    starts = [match.group("name") for match in START.finditer(text)]
    marked = {match.group("name"): match for match in MARKED.finditer(text)}
    for name in starts:
        if name not in expected:
            raise ReferenceError(
                f"{page} has a generated region `{name}` that isn't {page}'s to hold."
            )
        if name not in marked:
            raise ReferenceError(
                f"{page}'s generated region `{name}` has no `<!-- end generated: {name} -->` line."
            )
    for name in expected:
        if name not in marked:
            raise ReferenceError(
                f"{page} has no generated region `{name}`. Add the two marker lines where it goes:"
                f" {start_marker(expected[name])} and <!-- end generated: {name} -->, then run "
                f"`{COMMAND}`."
            )
    stale = []

    def fresh(match: re.Match[str]) -> str:
        region = expected[match.group("name")]
        body = region.render(sources)
        whole = f"{start_marker(region)}\n{body}<!-- end generated: {region.name} -->"
        if whole != match.group(0):
            stale.append(region.name)
        return whole

    result = MARKED.sub(fresh, text)
    return result.replace("\n", newline), stale


def run(check: bool, sources: Sources) -> list[str]:
    """Regenerate (or, with ``check``, only compare) every page that holds a region. Returns each
    stale region as ``page: name``."""
    stale = []
    for page in dict.fromkeys(region.page for region in REGIONS):
        path = sources.root / DOCS / page
        if not path.is_file():
            raise ReferenceError(f"{DOCS}/{page} doesn't exist; it holds generated regions.")
        text = path.read_bytes().decode("utf-8")
        result, changed = regenerate(text, page, sources)
        stale += [f"{DOCS}/{page}: {name}" for name in changed]
        if changed and not check:
            path.write_bytes(result.encode("utf-8"))
    return stale


def main(argv: Sequence[str] | None = None, sources: Sources | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="docs_reference.py", description="Regenerate the user docs' generated regions."
    )
    parser.add_argument("--check", action="store_true", help="change nothing; report stale regions")
    args = parser.parse_args(argv)
    try:
        stale = run(args.check, sources or Sources())
    except ReferenceError as error:
        print(f"docs_reference: {error}", file=sys.stderr)
        return 2
    if args.check and stale:
        for each in stale:
            print(f"docs_reference: {each} is stale", file=sys.stderr)
        print(
            f"  fix: run `{COMMAND}`. To change what a region says, change its source (the CLI's "
            "definitions, ExitCode's docstrings, the code catalogues' meanings or the schema), "
            "never the region.",
            file=sys.stderr,
        )
        return 1
    for each in stale:
        print(f"docs_reference: regenerated {each}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
