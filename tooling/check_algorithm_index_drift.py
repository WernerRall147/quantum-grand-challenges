"""Fail when the deployed algorithm index and its source file disagree.

The verdict every evaluation publishes comes from the quantum-algorithms search
index, which is seeded from knowledge/data/algorithm_zoo_index.json. Nothing kept
the two in step. On 2026-08-24 the index held 48 documents against 47 in the file:
an id-scheme change had left `lattice_gauge_theory_real-time` orphaned alongside
`lattice_gauge_theory_realtime`, and the duplicate was taking two of the three
evidence slots the router sees whenever that algorithm ranked. It had been there
for months without anything noticing.

Comparing name sets alone would not have caught it, because both documents carried
the same name. So this compares the count, the set of names, the number of documents
per name, and each document's content, summary and routing fields against what the
seeder would write from the file today.

    python tooling/check_algorithm_index_drift.py [--index <name>]

Exit 0 only when the index matches the file. Read-only: it only queries.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from pathlib import Path

from azure.core.credentials import AzureKeyCredential
from azure.core.exceptions import HttpResponseError
from azure.identity import DefaultAzureCredential
from azure.search.documents import SearchClient

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from knowledge.search.index_content import (  # noqa: E402
    SUMMARY_FIELD, VERBATIM_FIELDS, document_content, document_summary,
)

ZOO_PATH = REPO / "knowledge" / "data" / "algorithm_zoo_index.json"
SEARCH_ENDPOINT = "https://qgcsearcheval.search.windows.net"
INDEX_NAME = "quantum-algorithms"


def find_drift(
    file_names: list[str],
    declared: object,
    index_docs: list[dict],
    reported_count: int,
    expected: dict[str, dict] | None = None,
) -> list[str]:
    """Return every disagreement between the file and the index. Pure, so it is tested.

    `expected` maps each name to the fields the seeder would write for it. Without it only
    the count and names are compared, which is how four documents stayed stale for seven
    weeks after their zoo entries were corrected in #303 while this check passed nightly.
    """
    problems: list[str] = []

    # The file is the source of truth, so check it is self-consistent first.
    # A wrong total_algorithms would otherwise be reported as index drift.
    if declared != len(file_names):
        problems.append(
            f"{ZOO_PATH.name} says total_algorithms={declared} but lists {len(file_names)}"
        )
    file_dupes = [n for n, c in Counter(file_names).items() if c > 1]
    if file_dupes:
        problems.append(f"{ZOO_PATH.name} has duplicate names: {file_dupes}")

    index_names = [d["name"] for d in index_docs]

    if reported_count != len(index_docs):
        problems.append(
            f"index reports {reported_count} documents but the query returned "
            f"{len(index_docs)}; raise the page size in this script"
        )
    if len(index_docs) != len(file_names):
        problems.append(f"index has {len(index_docs)} documents, file has {len(file_names)}")

    # Name-set comparison alone misses same-name duplicates, which is the drift that
    # actually occurred, so count documents per name too.
    for name, count in Counter(index_names).items():
        if count > 1:
            ids = sorted(d["id"] for d in index_docs if d["name"] == name)
            problems.append(f"index has {count} documents named {name!r}: {ids}")

    missing = sorted(set(file_names) - set(index_names))
    extra = sorted(set(index_names) - set(file_names))
    if missing:
        problems.append(f"in the file but not indexed: {missing}")
    if extra:
        problems.append(f"indexed but not in the file: {extra}")

    for doc in index_docs:
        want = (expected or {}).get(doc["name"])
        if want is None:
            continue
        # A field the index never received is drift too: before #332 a field missing from
        # the document was skipped here, so a reseed that dropped one would have passed.
        stale = sorted(field for field, value in want.items() if doc.get(field) != value)
        if stale:
            problems.append(f"{doc['name']} is stale in the index; these fields differ "
                            f"from the file: {', '.join(stale)}")

    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--index", default=INDEX_NAME,
                        help=f"index to compare against the file (default {INDEX_NAME})")
    args = parser.parse_args(argv)

    zoo = json.loads(ZOO_PATH.read_text(encoding="utf-8"))
    file_names = [a["name"] for a in zoo["algorithms"]]
    expected = {
        a["name"]: {**{f: a[f] for f in VERBATIM_FIELDS},
                    "content": document_content(a), SUMMARY_FIELD: document_summary(a)}
        for a in zoo["algorithms"]
    }

    key = os.environ.get("SEARCH_ADMIN_KEY")
    credential = AzureKeyCredential(key) if key else DefaultAzureCredential()
    client = SearchClient(SEARCH_ENDPOINT, args.index, credential)

    fields = ["id", "content", SUMMARY_FIELD, *VERBATIM_FIELDS]
    try:
        docs = list(client.search(search_text="*", top=1000, select=fields))
    except HttpResponseError as exc:
        # An index seeded before #332 has no summary field, and selecting it is a 400.
        print(f"FAIL: could not read {fields} from {args.index}: {exc.message}\n"
              "If a field is missing, the index predates the seeder's schema: reseed it.")
        return 1
    if not docs:
        # Retrieving nothing is a failure, not a clean run. A check that silently
        # compares an empty index against the file would pass forever.
        print(f"FAIL: {args.index} returned no documents. Cannot verify anything.")
        return 1

    problems = find_drift(file_names, zoo.get("total_algorithms"), docs,
                          client.get_document_count(), expected)

    print(f"file : {len(file_names)} algorithms ({len(set(file_names))} distinct names)")
    print(f"index: {len(docs)} documents ({len({d['name'] for d in docs})} distinct names) "
          f"in {args.index}")

    if problems:
        print("\nDRIFT:")
        for problem in problems:
            print(f"  - {problem}")
        print(
            "\nThe verdicts rest on this index. Reconcile it against the file before "
            "trusting an evaluation."
        )
        return 1

    print("\nindex matches the file")
    return 0


if __name__ == "__main__":
    sys.exit(main())
