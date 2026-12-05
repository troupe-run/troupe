"""troupe's GitHub source: reports pull request transitions over the source contract (spec:
github-source; signal-sources design D4, D5, D9, D10).

It speaks the source contract (protocol/schemas/source/) over standard input and output, builds on
the plugin SDK and imports nothing else of troupe's. Run it as ``python -m troupe_source_github``.
"""

NAME = "github"
