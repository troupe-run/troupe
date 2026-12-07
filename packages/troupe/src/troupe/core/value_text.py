"""A recorded typed value as a person reads it: the plugin SDK's ``value_text``, which the step
tools show values with too, so a brief and ``Steps`` show a value alike (agent-step-tools design
D3). Kept here so the CLI's rendering imports it from core, as it always has."""

from troupe_plugin_sdk.value_text import duration_text, value_text

__all__ = ["duration_text", "value_text"]
