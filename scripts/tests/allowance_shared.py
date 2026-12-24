"""The shared allowance for the scripts' own tests (load-bound-flakes-sweep design D1): the same
reader as core's storetesting and each runner plugin's harness."""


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


ALLOWANCE = read_allowance()
"""Seconds a scripts test allows a step it doesn't control before failing."""
