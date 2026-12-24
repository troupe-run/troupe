"""The shared allowance for core's tests and the adapters' tests that import core's helpers
(load-bound-flakes-sweep design D1). Only the standard library, so a suite can take it without
taking ``storetesting``'s store and git adapters into its scope. ``storetesting.WITHIN`` is this."""


def read_allowance() -> float:
    """Seconds a test allows a step it doesn't control (a process starting, a thread being
    scheduled, a fake answering), and waits for an event before failing: TROUPE_TEST_ALLOWANCE, a
    positive, finite number, or 30 when it's unset. Any other value fails here, so at collection
    (load-bound-flakes-sweep design D1). Every copy of this function is the same, which
    scripts/tests/workspace/unit/test_test_allowance.py checks."""
    import math
    import os

    raw = os.environ.get("TROUPE_TEST_ALLOWANCE")
    if raw is None:
        return 30.0
    try:
        value = float(raw)
    except ValueError:
        value = math.nan
    if not math.isfinite(value) or value <= 0:
        raise ValueError(
            f"TROUPE_TEST_ALLOWANCE is {raw!r}, but it must be a positive, finite number of "
            "seconds: how long a test allows a step it doesn't control (30 when it's unset)."
        )
    return value


WITHIN = read_allowance()
"""Seconds a test waits for a condition before failing: far past what a loaded machine takes, and
bounded, since nothing else stops a test that waits (quiet-run-under-load design D3). The shared
allowance, 30 unless TROUPE_TEST_ALLOWANCE says otherwise."""
