## 1. Tests

- [x] 1.1 `pin_hook` replaces the delivered hook's `--python 3.X` pin; the three delivered-hook tests pass.
- [x] 1.2 `move_window` skips delivered files; the window-move test moves delivered pins first (infrastructure's
      step) and passes; `uv run pytest scripts/tests/workspace/unit/test_python_versions.py` passes.
- [x] 1.3 `uv run scripts/check.py` passes.
