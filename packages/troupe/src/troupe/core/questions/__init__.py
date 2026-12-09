"""Questions: what a performance asks a role (spec: questions; questions design D1-D3, D7).

``protocol/schemas/question.schema.json`` is the published shape. Its rules are checked by the
SDK's checker, which ``shape`` names (mid-step-ask design D2), and this package records a question
and reads it back (``record``), so a flow's ``ask`` step and an agent's mid-step question share
one implementation. ``ROLES``: every role a question can be for (owner, #126 Q8), which the
question, flow, theatre and actor schemas' role enums say too, as a test checks.
"""

from troupe_plugin_sdk.questions import FIELDS, HEADLINE_MAX, ROLES

__all__ = ["ASKED", "DEFAULT_ROLE", "FIELDS", "HEADLINE_MAX", "RECORDED", "ROLES", "SCHEMA"]

DEFAULT_ROLE = "director"
"""The built-in default of the layers a question's role is resolved through (#126 Q8 layers)."""

SCHEMA = "https://troupe.run/protocol/question.schema.json"
ASKED = f"{SCHEMA}#/$defs/asked"
RECORDED = f"{SCHEMA}#/$defs/recorded"
