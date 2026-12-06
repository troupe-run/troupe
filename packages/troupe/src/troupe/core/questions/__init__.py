"""Questions: what a performance asks a role (spec: questions; questions design D1-D3, D7).

``protocol/schemas/question.schema.json`` is the published shape. This package is the one place
its rules are checked (``shape``) and a question is recorded and read back (``record``), so a
flow's ``ask`` step and, later, an agent's mid-step question share one implementation.
"""

ROLES = ("director",)
"""Every role a question can be for in this troupe (owner, #126 Q8): the question schema's, the
flow schema's and the theatre schema's role enums say the same, which a test checks."""

DEFAULT_ROLE = "director"
"""The built-in default of the layers a question's role is resolved through (#126 Q8 layers)."""

SCHEMA = "https://troupe.run/protocol/question.schema.json"
ASKED = f"{SCHEMA}#/$defs/asked"
RECORDED = f"{SCHEMA}#/$defs/recorded"

FIELDS = ("headline", "synopsis", "detail", "answer", "recommendation", "to")
"""What a question as asked holds, in the schema's order."""

HEADLINE_MAX = 120
"""The longest a headline may be, in characters (owner, #126 Q7 rule 1)."""
