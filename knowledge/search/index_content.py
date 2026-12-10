"""What the quantum-algorithms search index holds for each zoo entry.

The seeder writes these fields and the drift check compares them, so both build them here.
Stdlib only: the nightly drift check installs no model or Cosmos client.
"""

from __future__ import annotations

import re


def document_id(algorithm: dict) -> str:
    name = algorithm["name"].lower().replace(" ", "_").replace("'", "").replace("/", "_")
    return re.sub(r"[^a-z0-9_]", "", name)


def document_content(algorithm: dict) -> str:
    return (f"{algorithm['name']}: {algorithm['category']}. "
            f"Speedup: {algorithm['speedup_class']}. {algorithm.get('notes', '')} "
            f"Classical: {algorithm['classical_best']}")


# Fields the index stores verbatim from the zoo file; the embedding is derived from content.
VERBATIM_FIELDS = ("name", "category", "speedup_class", "troyer_verdict",
                   "io_bottleneck", "naturally_quantum")
