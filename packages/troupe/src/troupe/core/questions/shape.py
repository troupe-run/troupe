"""Checking a question as asked (spec: questions, "An ask step is checked when the flow is set or
swept"; questions design D3; mid-step-ask design D2).

The checker is the SDK's (``troupe_plugin_sdk.questions``), so a runner checks an agent's ``ask``
call with the same code that config checks a flow's ``ask`` step with. This module is where core
reaches it, by the names it always has.
"""

from troupe_plugin_sdk.questions import Problem, first_line, given, problems

__all__ = ["Problem", "first_line", "given", "problems"]
