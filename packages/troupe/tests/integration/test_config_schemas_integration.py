"""Config's generated models are what its schemas generate: a schema changed without its models
fails the check naming the fix, and regenerating writes models the check then accepts (spec:
config; config-model design D2, D6, D11).

Its tests that stay in their own process are in unit/test_config_schemas.py."""

import io
import json
import shutil
import tomllib
from contextlib import redirect_stderr
from pathlib import Path

import pytest

from config_schemas_shared import generator
from protocol_schemas import ROOT, SCHEMAS

# Requirement: Config's types are generated from its schemas


def test_the_models_are_what_the_schemas_generate() -> None:
    err = io.StringIO()
    with redirect_stderr(err):
        code = generator.main(["--check"])
    assert code == 0, err.getvalue()


def test_a_schema_changed_without_its_models_fails_the_check_naming_the_fix(
    tmp_path: Path,
) -> None:
    schemas = tmp_path / "schemas"
    shutil.copytree(SCHEMAS, schemas)
    actor = schemas / "config" / "actor.schema.json"
    schema = json.loads(actor.read_text(encoding="utf-8"))
    schema["properties"]["note"] = {"description": "A new field.", "type": "string"}
    actor.write_text(json.dumps(schema, indent=2), encoding="utf-8")
    err = io.StringIO()
    with redirect_stderr(err):
        code = generator.main(["--check"], schemas=schemas)
    assert code == 1
    message = err.getvalue()
    assert "packages/troupe/src/troupe/core/config/generated/actor.py isn't what" in message
    assert "uv run scripts/generate_models.py" in message


def _regenerated(root: Path) -> None:
    assert generator.main([], root=root) == 0


def test_regenerating_writes_the_models_the_check_then_accepts(tmp_path: Path) -> None:
    _regenerated(tmp_path)
    assert generator.main(["--check"], root=tmp_path) == 0
    files = generator.generate()
    assert {p.relative_to(tmp_path) for p in tmp_path.rglob("*.py")} == set(files)
    for path, text in files.items():
        assert (tmp_path / path).read_text(encoding="utf-8") == text


# Requirement: Config's generated types may span files, each type in one


@pytest.mark.parametrize("name", ["old.py", "actor.pyi", "sub/notes.txt"])
def test_a_file_in_the_package_the_schemas_dont_generate_fails_the_check_naming_it(
    tmp_path: Path, name: str
) -> None:
    _regenerated(tmp_path)
    extra = tmp_path / generator.PACKAGE / name
    extra.parent.mkdir(exist_ok=True)
    extra.write_text("", encoding="utf-8")
    (tmp_path / generator.PACKAGE / "__pycache__").mkdir()
    (tmp_path / generator.PACKAGE / "__pycache__" / "actor.cpython-314.pyc").write_bytes(b"")
    err = io.StringIO()
    with redirect_stderr(err):
        code = generator.main(["--check"], root=tmp_path)
    assert code == 1
    message = err.getvalue()
    assert f"packages/troupe/src/troupe/core/config/generated/{name} isn't generated" in message
    assert "__pycache__" not in message
    assert "uv run scripts/generate_models.py" in message


def test_regenerating_removes_a_file_the_schemas_dont_generate(tmp_path: Path) -> None:
    _regenerated(tmp_path)
    extra = tmp_path / generator.PACKAGE / "old.py"
    extra.write_text("", encoding="utf-8")
    _regenerated(tmp_path)
    assert not extra.exists()
    assert generator.main(["--check"], root=tmp_path) == 0


def test_a_missing_generated_file_fails_the_check_naming_it(tmp_path: Path) -> None:
    _regenerated(tmp_path)
    (tmp_path / generator.PACKAGE / "shared.py").unlink()
    err = io.StringIO()
    with redirect_stderr(err):
        code = generator.main(["--check"], root=tmp_path)
    assert code == 1
    assert "packages/troupe/src/troupe/core/config/generated/shared.py is missing" in err.getvalue()


def test_every_generated_file_is_under_the_size_gate() -> None:
    gates = tomllib.loads((ROOT / "quality-gates.toml").read_text(encoding="utf-8"))
    limit = gates["size"]["block_above"]
    for path, text in generator.generate().items():
        assert len(text.encode("utf-8")) <= limit, path
