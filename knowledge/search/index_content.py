"""What the quantum-algorithms search index holds for each zoo entry.

The seeder writes these fields, the drift check compares them and the client queries them,
so all three take them from here. Stdlib only: the nightly drift check installs no model or
Cosmos client.
"""

from __future__ import annotations

import re


def document_id(algorithm: dict) -> str:
    name = algorithm["name"].lower().replace(" ", "_").replace("'", "").replace("/", "_")
    return re.sub(r"[^a-z0-9_]", "", name)


def document_content(algorithm: dict) -> str:
    """The whole entry, notes included: what the model and the display are given, and what
    the vector half of the search embeds."""
    return (f"{algorithm['name']}: {algorithm['category']}. "
            f"Speedup: {algorithm['speedup_class']}. {algorithm.get('notes', '')} "
            f"Classical: {algorithm['classical_best']}")


# A summary keeps the opening of the note up to this many characters, and always at least its
# first sentence. Most notes fit whole; a long one keeps its headline and leaves out the
# estimates and conditions that follow it.
SUMMARY_NOTE_CHARS = 250

# A sentence ends at ".", "!" or "?" before a capital or an opening bracket, but not at the
# "et al." of a citation.
_SENTENCE_BREAK = re.compile(r"(?<=[.!?])(?<!\bal\.)\s+(?=[A-Z(])")


def note_opening(notes: str, limit: int = SUMMARY_NOTE_CHARS) -> str:
    """The note's opening sentences that fit in `limit` characters, and at least the first."""
    kept = ""
    for sentence in _SENTENCE_BREAK.split(notes.strip()):
        longer = f"{kept} {sentence}".strip()
        if kept and len(longer) > limit:
            break
        kept = longer
    return kept


def document_summary(algorithm: dict) -> str:
    """What keyword search matches a question against: the name, the category and the
    opening of the note.

    The notes grew in #303 and #331 so that every estimate carries its conditions, and
    keyword search over whole notes let the longest rank first for unrelated questions
    (#332), because a longer note holds more of any question's words. The opening is the
    note's own words, cut at a sentence end, so the summary adds no claim. It is matched
    against and never shown: the model and the display get document_content.
    """
    opening = note_opening(algorithm.get("notes", ""))
    return f"{algorithm['name']}: {algorithm['category']}. {opening}".strip()


# Fields the index stores verbatim from the zoo file; the embedding is derived from content.
VERBATIM_FIELDS = ("name", "category", "speedup_class", "troyer_verdict",
                   "io_bottleneck", "naturally_quantum")

# Keyword search reads only this field. Vector search reads the embedding of the content, as
# it did before #332: that half was not crowded.
SUMMARY_FIELD = "summary"
