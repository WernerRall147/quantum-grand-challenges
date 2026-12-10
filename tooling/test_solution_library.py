"""Guards for the solution library page (website/data/solutionLibrary.json).

The library publishes the evaluator's recorded answers to this repository's own
evaluation questions. Its privacy rests on one property: every question it shows was
written in agents/evaluations/cases.json, never typed by a visitor. These tests hold
that property, and hold the published file to what the generator would write now.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from tooling.reporting import build_solution_library as lib  # noqa: E402

LIBRARY = json.loads(lib.OUTPUT_PATH.read_text(encoding="utf-8"))
CASES = {c["id"]: c for c in json.loads(lib.CASES_PATH.read_text(encoding="utf-8"))["cases"]}
RESPONSES = json.loads(lib.RESPONSES_PATH.read_text(encoding="utf-8"))["responses"]

ENTRY_FIELDS = {"id", "question", "category", "verdict", "platform", "filters", "model",
                "dissent", "refinement", "references", "corrections", "model_used"}


def test_library_matches_the_recorded_answers():
    expected = lib.render(lib.build())
    assert lib.OUTPUT_PATH.read_text(encoding="utf-8") == expected, (
        "website/data/solutionLibrary.json is stale; run "
        "python tooling/reporting/build_solution_library.py")


def test_every_question_comes_from_the_evaluation_cases():
    assert LIBRARY["entries"], "the library is empty"
    for entry in LIBRARY["entries"]:
        assert entry["id"] in CASES, f"{entry['id']} is not an evaluation case"
        assert entry["question"] == CASES[entry["id"]]["problem"], (
            f"{entry['id']}: the published question is not the case's text")


def test_only_allowlisted_fields_are_published():
    for entry in LIBRARY["entries"]:
        assert set(entry) == ENTRY_FIELDS, f"{entry['id']}: {sorted(set(entry) ^ ENTRY_FIELDS)}"
        assert set(entry["model"]) == set(lib.MODEL_FIELDS), entry["id"]
        for ref in entry["references"]:
            assert set(ref) == {"text", "check"}, entry["id"]


def test_the_verdict_shown_is_the_routers():
    for entry in LIBRARY["entries"]:
        assert entry["verdict"] == RESPONSES[entry["id"]]["router_verdict"], entry["id"]
        assert entry["platform"] == RESPONSES[entry["id"]]["router_platform"], entry["id"]


def test_a_retracted_claim_in_model_text_is_replaced_not_published():
    text, removed = lib.redact(
        "QAOA is a heuristic. Its speedup is at most quadratic in general. Use HPC instead.")
    assert removed == ["qaoa-at-most-quadratic"]
    assert "at most quadratic" not in text
    assert text == f"QAOA is a heuristic. {lib.REMOVED_NOTE} Use HPC instead."


def test_every_removal_is_disclosed_on_its_entry():
    for entry in LIBRARY["entries"]:
        published = json.dumps(entry["model"], ensure_ascii=False)
        assert (lib.REMOVED_NOTE in published) == any(
            c["field"] != "references" for c in entry["corrections"]), entry["id"]
