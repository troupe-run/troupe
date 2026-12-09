"""What test_claude_code_capture.py and test_claude_code_capture_integration.py share."""

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

TOOLS = Path(__file__).resolve().parents[1] / "tools"
TOOL = TOOLS / "capture_claude.py"
PAUSING_TOOL = TOOLS / "capture_pausing.py"


def _load(name: str, path: Path) -> ModuleType:
    """A capture script, a script rather than a package module, loaded from its path."""
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _tool() -> ModuleType:
    """The capture tool, capture_claude.py."""
    return _load("capture_claude", TOOL)


def _pausing_tool() -> ModuleType:
    """The pausing fixtures' capture, capture_pausing.py. It imports capture_claude by name, as
    it does when run from the tools directory, so that's loaded first under that name."""
    sys.modules["capture_claude"] = _tool()
    return _load("capture_pausing", PAUSING_TOOL)
