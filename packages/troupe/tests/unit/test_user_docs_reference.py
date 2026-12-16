"""The user docs' generated regions match their sources, and regenerating them touches nothing else
(spec: user-docs; user-docs design D3)."""

import argparse
import importlib.util
import io
import json
import re
import shutil
from contextlib import redirect_stderr
from dataclasses import replace
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from troupe.cli import COMMANDS
from troupe.cli.parser import Command
from troupe.core import interim, tools
from troupe.core.errors import ErrorCode
from troupe.core.exit_codes import ExitCode

TESTS_ROOT = next(p for p in Path(__file__).resolve().parents if p.name == "tests")
"""This suite's tests directory, found by name so the file can sit at any depth under it."""

pytestmark = pytest.mark.docs  # reads docs/ (scripts/check-paths.toml)

ROOT = TESTS_ROOT.parents[2]
PAGES = (
    "cli.md",
    "events.md",
    "config-schema.md",
    "value-types.md",
    "error-codes.md",
    "notice-codes.md",
)
EXIT_CODES = "packages/troupe/src/troupe/core/exit_codes.py"
FLOW_PAGE = "stagecraft/build-a-flow.md"
RUNS_PAGE = "the-company/performances-and-runs.md"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "docs_reference", ROOT / "scripts" / "docs_reference.py"
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


reference = _load()


@pytest.fixture
def copy(tmp_path: Path) -> Path:
    """A root with copies of the pages that hold regions, the exit codes and the schemas."""
    (tmp_path / "docs" / "prompt-book").mkdir(parents=True)
    for page in PAGES:
        shutil.copy(ROOT / "docs" / "prompt-book" / page, tmp_path / "docs" / "prompt-book" / page)
    (tmp_path / "docs" / "stagecraft").mkdir()
    shutil.copy(ROOT / "docs" / FLOW_PAGE, tmp_path / "docs" / FLOW_PAGE)
    (tmp_path / "docs" / "the-company").mkdir()
    shutil.copy(ROOT / "docs" / RUNS_PAGE, tmp_path / "docs" / RUNS_PAGE)
    (tmp_path / EXIT_CODES).parent.mkdir(parents=True)
    shutil.copy(ROOT / EXIT_CODES, tmp_path / EXIT_CODES)
    shutil.copytree(ROOT / "protocol" / "schemas", tmp_path / "protocol" / "schemas")
    return tmp_path


def sources(root: Path, **changes: object) -> Any:  # noqa: ANN401
    return replace(reference.Sources(root=root, protocol=root / "protocol" / "schemas"), **changes)


def check(root: Path, **changes: object) -> tuple[int, str]:
    err = io.StringIO()
    with redirect_stderr(err):
        code = reference.main(["--check"], sources=sources(root, **changes))
    return code, err.getvalue()


# The docs as they are.


def test_every_generated_region_matches_its_source() -> None:
    stale = reference.run(True, reference.Sources())
    assert stale == [], "Run `uv run scripts/docs_reference.py`, then commit the regenerated pages."


def test_the_events_page_lists_every_event_schema_with_every_field() -> None:
    page = (ROOT / "docs" / "prompt-book" / "events.md").read_text(encoding="utf-8")
    for path in sorted((ROOT / "protocol" / "schemas" / "events").glob("*.schema.json")):
        schema = json.loads(path.read_text(encoding="utf-8"))
        assert f"### {schema['title']}" in page
        for name in schema["properties"]:
            assert f"| `{name}` |" in page


def test_a_reference_narrowed_by_a_rule_beside_it_holds_what_the_reference_holds() -> None:
    # Every event's lineage is lineage.schema.json with a rule on `performance` beside it, in
    # allOf: the table says it's lineage, never `any` (performances design D5).
    page = (ROOT / "docs" / "prompt-book" / "events.md").read_text(encoding="utf-8")
    rows = [line for line in page.splitlines() if line.startswith("| `lineage` |")]
    assert rows
    assert all(row.startswith("| `lineage` | object (Lineage) |") for row in rows)


def test_the_cli_page_lists_every_command_and_option() -> None:
    page = (ROOT / "docs" / "prompt-book" / "cli.md").read_text(encoding="utf-8")
    for command in COMMANDS:
        parser = argparse.ArgumentParser(add_help=False)
        command.configure(parser)
        assert f"### `troupe {command.name}`" in page
        for action in parser._actions:
            for name in action.option_strings:
                assert f"`{name}" in page


# Each spec scenario.


def _with_since(parser: argparse.ArgumentParser) -> None:
    next(command for command in COMMANDS if command.name == "status").configure(parser)
    parser.add_argument("--since", help="only runs started since this time")


def test_a_new_cli_option_fails_the_check_naming_the_page_region_and_command(copy: Path) -> None:
    commands = tuple(
        replace(command, configure=_with_since) if command.name == "status" else command
        for command in COMMANDS
    )
    code, err = check(copy, commands=commands)
    assert code == 1
    assert "docs_reference: docs/prompt-book/cli.md: cli is stale" in err
    assert "run `uv run scripts/docs_reference.py`" in err


def test_an_edit_inside_a_region_fails_until_regenerated_and_says_to_change_the_source(
    copy: Path,
) -> None:
    page = copy / "docs" / "prompt-book" / "events.md"
    page.write_text(
        page.read_text(encoding="utf-8").replace("Why, in the actor's words.", "Why, as told."),
        encoding="utf-8",
    )
    code, err = check(copy)
    assert code == 1
    assert "docs/prompt-book/events.md: events is stale" in err
    assert "change its source" in err
    assert "never the region" in err
    assert reference.main([], sources=sources(copy)) == 0
    assert check(copy) == (0, "")


def test_with_no_config_schema_the_region_says_so_and_a_new_schema_makes_it_stale(
    copy: Path,
) -> None:
    # Only the config page's region is regenerated here: other regions (the codes page's error
    # details) refer to the config schemas this removes.
    page = "prompt-book/config-schema.md"
    text = (copy / "docs" / page).read_text(encoding="utf-8")
    config = copy / "protocol" / "schemas" / "config"
    shutil.rmtree(config)
    text, _ = reference.regenerate(text, page, sources(copy))
    assert "There is no config schema yet" in text
    assert reference.regenerate(text, page, sources(copy)) == (text, [])
    config.mkdir()
    (config / "actor.schema.json").write_text(
        json.dumps(
            {
                "title": "Actor",
                "description": "An actor's config.",
                "type": "object",
                "additionalProperties": False,
                "required": ["runner"],
                "properties": {"runner": {"description": "The runner, by name.", "type": "string"}},
            }
        ),
        encoding="utf-8",
    )
    text, stale = reference.regenerate(text, page, sources(copy))
    assert stale == ["config"]
    assert "### Actor" in text
    assert "| `runner` | string | Yes | The runner, by name. |" in text
    assert "There is no config schema yet" not in text


# Regenerating touches only the regions.

PROSE_BEFORE = "---\ntitle: Config schema\n---\n\nIntro, with `code` and a | pipe.\n\n"
PROSE_AFTER = "\n\nClosing prose.\n"


def _stale_page() -> str:
    return (
        PROSE_BEFORE
        + "<!-- generated: config -->\nwhatever was here\n<!-- end generated: config -->"
        + PROSE_AFTER
    )


@pytest.mark.parametrize("newline", ["\n", "\r\n"], ids=["lf", "crlf"])
def test_regenerating_keeps_the_prose_around_a_region_byte_for_byte(
    copy: Path, newline: str
) -> None:
    text = _stale_page().replace("\n", newline)
    result, stale = reference.regenerate(text, "prompt-book/config-schema.md", sources(copy))
    assert stale == ["config"]
    assert result.startswith(PROSE_BEFORE.replace("\n", newline))
    assert result.endswith(PROSE_AFTER.replace("\n", newline))
    assert "whatever was here" not in result
    if newline == "\r\n":
        assert "\n" not in result.replace("\r\n", "")


def test_lf_and_crlf_pages_regenerate_to_the_same_text(copy: Path) -> None:
    page = "prompt-book/config-schema.md"
    lf, _ = reference.regenerate(_stale_page(), page, sources(copy))
    crlf, _ = reference.regenerate(_stale_page().replace("\n", "\r\n"), page, sources(copy))
    assert crlf.replace("\r\n", "\n") == lf


def test_a_second_run_changes_nothing(copy: Path) -> None:
    page = copy / "docs" / "prompt-book" / "cli.md"
    page.write_text(
        page.read_text(encoding="utf-8").replace("Show the version", "x"), encoding="utf-8"
    )
    assert reference.run(False, sources(copy)) == ["docs/prompt-book/cli.md: cli"]
    before = page.read_bytes()
    assert reference.run(False, sources(copy)) == []
    assert page.read_bytes() == before


# What the generator refuses.


def test_a_page_missing_its_region_is_refused_naming_the_markers_to_add(copy: Path) -> None:
    page = copy / "docs" / "prompt-book" / "events.md"
    text = page.read_text(encoding="utf-8")
    start = text.index("<!-- generated: events")
    end = text.index("<!-- end generated: events -->") + len("<!-- end generated: events -->")
    page.write_text(text[:start] + text[end:], encoding="utf-8")
    code, err = check(copy)
    assert code == 2
    assert "prompt-book/events.md has no generated region `events`" in err
    assert "<!-- end generated: events -->" in err


def test_a_region_on_the_wrong_page_is_refused(copy: Path) -> None:
    page = copy / "docs" / "prompt-book" / "events.md"
    page.write_text(
        page.read_text(encoding="utf-8")
        + "\n<!-- generated: cli -->\n<!-- end generated: cli -->\n",
        encoding="utf-8",
    )
    code, err = check(copy)
    assert code == 2
    assert "has a generated region `cli` that isn't prompt-book/events.md's to hold" in err


def test_a_field_without_a_description_is_refused_naming_the_schema_and_field(copy: Path) -> None:
    path = copy / "protocol" / "schemas" / "events" / "run-reported.schema.json"
    schema = json.loads(path.read_text(encoding="utf-8"))
    del schema["properties"]["seq"]["description"]
    path.write_text(json.dumps(schema), encoding="utf-8")
    code, err = check(copy)
    assert code == 2
    assert "schemas/events/run-reported.schema.json: the field `seq` has no description" in err


def test_a_field_citing_a_design_decision_is_refused_naming_the_schema_field_and_reference(
    copy: Path,
) -> None:
    path = copy / "protocol" / "schemas" / "events" / "run-reported.schema.json"
    schema = json.loads(path.read_text(encoding="utf-8"))
    schema["properties"]["seq"]["description"] += " (runner-resume design D10)"
    path.write_text(json.dumps(schema), encoding="utf-8")
    code, err = check(copy)
    assert code == 2
    assert "schemas/events/run-reported.schema.json: the field `seq`'s description cites" in err
    assert "'runner-resume design D10'" in err


def test_cli_help_citing_a_design_decision_is_refused(copy: Path) -> None:
    def cited(parser: argparse.ArgumentParser) -> None:
        parser.add_argument("--since", help="only newer runs (perform-status-logs design D13)")

    commands = [replace(COMMANDS[0], configure=cited)]
    code, err = check(copy, commands=commands)
    assert code == 2
    assert "'perform-status-logs design D13'" in err


def test_a_schema_citing_a_design_decision_is_refused(copy: Path) -> None:
    path = copy / "protocol" / "schemas" / "events" / "run-reported.schema.json"
    schema = json.loads(path.read_text(encoding="utf-8"))
    schema["description"] += " Status reads it (watch-event-segments D6)."
    path.write_text(json.dumps(schema), encoding="utf-8")
    code, err = check(copy)
    assert code == 2
    assert "schemas/events/run-reported.schema.json's description cites" in err
    assert "'watch-event-segments D6'" in err


@pytest.mark.parametrize(
    "text",
    [
        "A run's lineage, as recorded.",
        "Its D-Bus address, version 2, as the runner gave it.",
        "Bounded by policy, such as a 2D grid.",
        "Rich in vitamin D3, like the sample.",
        "Seat row D4, as booked.",
    ],
)
def test_plain_text_isnt_taken_for_a_design_reference(text: str) -> None:
    assert reference.DESIGN_REFERENCE.search(text) is None


@pytest.mark.parametrize(
    "text",
    [
        "As decided (wait-for design D5).",
        "See runner-resume design D8, D10.",
        "The bundle design D2 says so.",
        "Kept from pause-and-resume D13.",
    ],
)
def test_a_design_reference_is_found(text: str) -> None:
    assert reference.DESIGN_REFERENCE.search(text) is not None


def test_the_tools_region_lists_wait_untils_outputs() -> None:
    page = (ROOT / "docs" / FLOW_PAGE).read_text(encoding="utf-8")
    region = page[page.index("### `wait-until`") : page.index("### `ask`")]
    outputs = region[region.index("Its outputs") : region.index("What an agent gives it")]
    for name in ("until", "due", "resumed", "early"):
        assert f"| `{name}` |" in outputs


def test_the_tools_region_has_every_tool_and_its_mid_step_form() -> None:
    page = (ROOT / "docs" / FLOW_PAGE).read_text(encoding="utf-8")
    for name in tools.available():
        assert f"### `{name}`" in page
    for name in tools.mid_step():
        start = page.index(f"### `{name}`")
        end = page.find("\n### ", start + 1)
        assert "What an agent gives it" in page[start : end if end != -1 else None], name
    region = page[page.index("### `wait-until`") : page.index("### `ask`")]
    mid_step = region[region.index("What an agent gives it") :]
    assert "| `until` | datetime | Yes |" in mid_step
    assert "`zone`" not in mid_step


def test_a_new_tool_output_fails_the_check_naming_the_page_and_region(copy: Path) -> None:
    wait = tools.declaration("wait")
    extra = tools.Field(description="How late it carried on.", required=False, shape=None)
    grown = replace(
        wait,
        outputs={**wait.outputs, "late": replace(extra, value=wait.outputs["for"].value)},
    )
    others = tuple(tools.declaration(name) for name in tools.available() if name != "wait")
    code, err = check(copy, tools=(grown, *others))
    assert code == 1
    assert f"docs/{FLOW_PAGE}: tools is stale" in err
    assert "run `uv run scripts/docs_reference.py`" in err


def test_a_tool_description_citing_a_design_decision_is_refused(copy: Path) -> None:
    wait = tools.declaration("wait")
    cited = replace(wait, description=wait.description + " (runner-resume design D2)")
    code, err = check(copy, tools=(cited,))
    assert code == 2
    assert "the tool wait's description cites 'runner-resume design D2'" in err


def test_an_exit_code_without_a_docstring_is_refused(copy: Path) -> None:
    path = copy / EXIT_CODES
    path.write_text(
        path.read_text(encoding="utf-8").replace('    """The command completed."""\n', ""),
        encoding="utf-8",
    )
    code, err = check(copy)
    assert code == 2
    assert "ExitCode.OK has no docstring" in err


def test_the_usage_line_shows_required_groups_and_optional_values() -> None:
    def configure(parser: argparse.ArgumentParser) -> None:
        parser.add_argument("actor")
        parser.add_argument("--runner", required=True)
        parser.add_argument("--note")
        check = parser.add_mutually_exclusive_group(required=True)
        check.add_argument("--expect", metavar="PATH")
        check.add_argument("--no-effect-check", action="store_true")

    command = Command("demo", "do a demo.", configure, lambda arguments, out, err: ExitCode.OK)
    assert reference._usage(command) == (
        "troupe demo <actor> --runner <runner> [--note <note>] "
        "(--expect <path> | --no-effect-check)"
    )


def test_perform_s_usage_line_names_the_actor_and_its_options() -> None:
    perform = next(command for command in COMMANDS if command.name == "perform")
    assert reference._usage(perform) == (
        "troupe perform <actor> [--direction <direction>] [--timeout <duration>]"
        " [--input <name=value>] [--rehearse]"
    )


def test_a_command_is_rendered_from_its_definition_alone() -> None:
    def configure(parser: argparse.ArgumentParser) -> None:
        parser.add_argument("thing", help="the thing")
        parser.add_argument("--many", action="append", metavar="X", help="one of many (repeatable)")

    command = Command("demo", "do a demo.", configure, lambda arguments, out, err: ExitCode.OK)
    text = reference.render_cli(reference.Sources(commands=(command,)))
    assert "### `troupe demo`\n\nDo a demo.\n" in text
    assert "troupe demo <thing> [--many <x>]" in text
    assert "| `<thing>` | Yes | The thing |" in text
    assert "| `--many <x>` | No | One of many. Repeatable |" in text


# The error and notice pages (generated-code-references design D3).

ERRORS = reference.ERROR_CODES
NOTICES = reference.NOTICE_CODES


def _page(name: str) -> str:
    return (ROOT / "docs" / "prompt-book" / name).read_text(encoding="utf-8")


def _row(page: str, code: str) -> str:
    return next(line for line in page.splitlines() if line.startswith(f"| `{code}` |"))


def test_the_error_page_lists_every_error_code_with_its_exit_code_and_meaning() -> None:
    page = _page("error-codes.md")
    for code, entry in ERRORS.items():
        row = f"| `{code}` | {int(entry.exit)} (`{entry.exit.name}`) | {entry.meaning} |"
        assert row in page, code


def test_the_notice_page_lists_every_notice_code_with_its_meaning() -> None:
    page = _page("notice-codes.md")
    for code, meaning in NOTICES.items():
        assert f"| `{code}` | {meaning} |" in page, code


def test_a_code_s_details_name_each_field_and_mark_what_s_optional() -> None:
    errors = _page("error-codes.md")
    assert _row(errors, "lock.timeout").endswith("| `waitedSeconds` (number) |")
    assert _row(errors, "lock.already-held").endswith("| None |")
    retrying = _row(_page("notice-codes.md"), "run.retrying")
    assert "`attempt` (integer); `maxAttempts` (integer, optional);" in retrying


def test_each_error_family_links_its_details_schema() -> None:
    page = _page("error-codes.md")
    for family in sorted({code.split(".")[0] for code in ERRORS}):
        assert (ROOT / "protocol" / "schemas" / "error" / f"{family}.schema.json").is_file()
        link = (
            f"Details schema: [`error/{family}.schema.json`]({reference.BLOB}/protocol/schemas/"
            f"error/{family}.schema.json)."
        )
        assert _section(page, f"### {family}").count(link) == 1, family


def test_a_new_error_code_makes_the_error_page_stale(copy: Path) -> None:
    errors = {**ERRORS, "lock.made-up": ErrorCode(ExitCode.FAILURE, "A made-up code.")}
    code, err = check(copy, errors=errors)
    assert code == 1
    assert "docs_reference: docs/prompt-book/error-codes.md: error-codes is stale" in err


def test_a_changed_notice_meaning_makes_the_notice_page_stale(copy: Path) -> None:
    notices = {**NOTICES, "run.silent": "A run went quiet."}
    code, err = check(copy, notices=notices)
    assert code == 1
    assert "docs_reference: docs/prompt-book/notice-codes.md: notice-codes is stale" in err


@pytest.mark.parametrize("meaning", ["", "One line.\nAnother."], ids=["empty", "two-lines"])
def test_a_notice_without_a_one_line_meaning_is_refused_naming_the_code(
    copy: Path, meaning: str
) -> None:
    code, err = check(copy, notices={**NOTICES, "run.silent": meaning})
    assert code == 2
    assert "the code `run.silent` has no one-line meaning" in err
    assert "troupe.core.notices.CODES" in err


# The value-types page (generated-code-references design D4).

# The fields #747 asks the page to list, by type.
DECLARATION_FIELDS = {
    "number": ["precision", "min", "max", "unit"],
    "duration": ["min", "max"],
    "date": ["min", "max"],
    "time": ["zone", "min", "max"],
    "datetime": ["min", "max", "offset"],
    "yes-no": ["consequences"],
    "choice": ["options", "several", "other"],
}


def _section(page: str, heading: str) -> str:
    start = page.index(f"\n{heading}\n")
    end = page.find("\n### ", start + 1)
    return page[start : end if end >= 0 else len(page)]


def test_the_value_types_page_has_a_section_for_every_type_with_every_declaration_field() -> None:
    page = (ROOT / "docs" / "prompt-book" / "value-types.md").read_text(encoding="utf-8")
    defs = json.loads((ROOT / "protocol" / "schemas" / "value.schema.json").read_text())["$defs"]
    for branch in defs["declaration"]["oneOf"]:
        fields = defs[defs[branch["$ref"].rsplit("/", 1)[1]]["$ref"].rsplit("/", 1)[1]]
        section = _section(page, f"### `{fields['properties']['type']['const']}`")
        for name in fields["properties"]:
            assert f"| `{name}` |" in section
    for kind, names in DECLARATION_FIELDS.items():
        section = _section(page, f"### `{kind}`")
        assert all(f"| `{name}` |" in section for name in names), kind


def test_a_form_a_field_holds_links_to_its_section() -> None:
    page = (ROOT / "docs" / "prompt-book" / "value-types.md").read_text(encoding="utf-8")
    assert "| `min` | [Duration](#duration-form) | No |" in _section(page, "### `duration`")
    assert "\n#### Duration form\n" in page


def test_a_value_schema_description_edit_makes_the_value_types_page_stale(copy: Path) -> None:
    path = copy / "protocol" / "schemas" / "value.schema.json"
    schema = json.loads(path.read_text(encoding="utf-8"))
    schema["$defs"]["declarationNumberFields"]["properties"]["unit"]["description"] = "A unit."
    path.write_text(json.dumps(schema), encoding="utf-8")
    code, err = check(copy)
    assert code == 1
    assert "docs_reference: docs/prompt-book/value-types.md: value-types is stale" in err


def test_a_value_schema_field_without_a_description_is_refused(copy: Path) -> None:
    path = copy / "protocol" / "schemas" / "value.schema.json"
    schema = json.loads(path.read_text(encoding="utf-8"))
    del schema["$defs"]["declarationNumberFields"]["properties"]["unit"]["description"]
    path.write_text(json.dumps(schema), encoding="utf-8")
    code, err = check(copy)
    assert code == 2
    assert "value.schema.json: the field `unit` has no description" in err


def test_a_list_without_a_description_reads_its_items_description(copy: Path) -> None:
    path = copy / "protocol" / "schemas" / "value.schema.json"
    schema = json.loads(path.read_text(encoding="utf-8"))
    schema["$defs"]["option"]["description"] = "A made-up option."
    path.write_text(json.dumps(schema), encoding="utf-8")
    page = "prompt-book/value-types.md"
    text, _ = reference.regenerate(
        (copy / "docs" / page).read_text(encoding="utf-8"), page, sources(copy)
    )
    assert "| `options` |" in text
    assert "A list of at least 2. Each: A made-up option." in text


def test_an_error_code_declared_with_an_empty_meaning_is_refused_naming_the_code(
    copy: Path,
) -> None:
    errors = {**ERRORS, "lock.made-up": ErrorCode(ExitCode.FAILURE, "")}
    code, err = check(copy, errors=errors)
    assert code == 2
    assert "the code `lock.made-up` has no one-line meaning" in err
    assert "troupe.core.error_codes.CODES" in err


# The config page's nested objects (generated-code-references design D5).


def _config_page() -> str:
    return (ROOT / "docs" / "prompt-book" / "config-schema.md").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "heading",
    [
        "Outputs",
        "Actor's questions",
        "Theatre's questions",
        "Runtime's credential",
        "Source's credential",
        "Prices",
        "Price",
        "Inputs",
        "Actor step",
        "Ask step",
        "Wait-for step",
        "Tool step",
        "Run limits",
    ],
)
def test_each_nested_config_object_has_one_table_of_its_own(heading: str) -> None:
    assert _config_page().count(f"\n#### {heading}\n") == 1


def test_a_field_holding_a_nested_object_links_its_table() -> None:
    page = _config_page()
    assert "| `outputs` | object ([Outputs](#outputs)) | No |" in page
    assert "| `questions` | object ([Actor's questions](#actors-questions)) | No |" in page
    assert "| `questions` | object ([Theatre's questions](#theatres-questions)) | No |" in page
    # The actor's runs and the theatre's runs hold the same Run limits: both link its one table.
    assert page.count("| `runs` | object ([Run limits](#run-limits)) | No |") >= 2


def test_a_map_says_what_each_name_holds_and_links_the_value_types_page() -> None:
    outputs = _section(_config_page(), "#### Outputs")
    assert "Under each name you give: [output declaration](value-types.md#output-declaration)." in (
        outputs
    )


def test_two_different_objects_that_would_share_a_heading_are_refused(copy: Path) -> None:
    path = copy / "protocol" / "schemas" / "config" / "actor.schema.json"
    schema = json.loads(path.read_text(encoding="utf-8"))
    thing = {"title": "Thing", "description": "A thing.", "type": "object", "properties": {}}
    schema["properties"]["first"] = {
        **thing,
        "properties": {"a": {"type": "string", "description": "A."}},
    }
    schema["properties"]["second"] = {
        **thing,
        "properties": {"b": {"type": "string", "description": "B."}},
    }
    path.write_text(json.dumps(schema), encoding="utf-8")
    code, err = check(copy)
    assert code == 2
    assert 'would repeat the heading(s) ["Actor\'s thing"]' in err


def _runner_rows(page: str) -> dict[str, str]:
    start = page.index("<!-- generated: runner-environment ")
    region = page[start : page.index("<!-- end generated: runner-environment -->")]
    rows = re.findall(r"^\| `([a-z-]+)` \| (.*) \|$", region, re.MULTILINE)
    return dict(rows)


def test_the_runner_environment_region_lists_what_each_runner_gets() -> None:
    rows = _runner_rows((ROOT / "docs" / RUNS_PAGE).read_text(encoding="utf-8"))
    assert sorted(rows) == sorted(interim.RUNNERS)
    for name, runner in interim.RUNNERS.items():
        listed = re.findall(r"`([A-Za-z_]+)`", rows[name])
        assert listed == list(runner.environment), name
        assert (rows[name] == "None") == (not runner.environment), name


def test_a_runner_getting_a_new_variable_fails_the_check_naming_the_page_and_region(
    copy: Path,
) -> None:
    runners = {name: r.environment for name, r in interim.RUNNERS.items()}
    runners["ollama"] = ("OLLAMA_HOST",)
    code, err = check(copy, runners=runners)
    assert code == 1
    assert f"docs/{RUNS_PAGE}: runner-environment is stale" in err
    assert "run `uv run scripts/docs_reference.py`" in err
