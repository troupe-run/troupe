"""The limits a run records when nothing sets any: every one troupe's default (spec: run-limits, "A
run records every limit's value and source when it starts"). Tests that build a run's start by hand
record these, as perform would."""

from typing import Any

from troupe.core.runners.limit_layers import as_resolved

DEFAULT_LIMITS: dict[str, Any] = as_resolved(None).to_data()
