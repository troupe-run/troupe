"""Questions: what a performance asks a role (spec: questions; questions design D1-D3, D7).

``protocol/schemas/question.schema.json`` is the published shape. Its rules are checked by the
SDK's checker, which ``shape`` names (mid-step-ask design D2), and this package records a question
and reads it back (``record``), so a flow's ``ask`` step and an agent's mid-step question share
one implementation. A question's ``to`` names a role the theatre declares (``troupe.core.roles``):
config checks it against the roles of the config being checked, and an agent's call against the
roles its run start's ``ask`` offers (questions-to-roles design D1).
"""

from troupe_plugin_sdk.questions import FIELDS, HEADLINE_MAX

__all__ = ["ASKED", "DEFAULT_ROLE", "FIELDS", "HEADLINE_MAX", "RECORDED", "SCHEMA"]

DEFAULT_ROLE = "director"
"""The built-in default of the layers a question's role is resolved through (#126 Q8 layers)."""

SCHEMA = "https://troupe.run/protocol/question.schema.json"
ASKED = f"{SCHEMA}#/$defs/asked"
RECORDED = f"{SCHEMA}#/$defs/recorded"
