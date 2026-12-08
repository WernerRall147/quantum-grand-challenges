"""Build website/data/solutionLibrary.json from recorded live-evaluator answers.

The solution library publishes what the Quantum Advantage Evaluator answered for the
questions in agents/evaluations/cases.json. Those questions were written for this
repository's evaluation set; nothing here reads what a visitor typed into the evaluator,
so the library cannot publish it. Only the fields listed below leave the recording.

The verdict shown is the deterministic router's (route_platform), which owns the verdict.
The model's own view is published beside it, and where it contradicts or narrows the
router that is labelled with the same rule score_narrative.py applies. A sentence of
model text that repeats a claim listed in tooling/test_advantage_claims.py RETRACTED is
replaced with a visible note, and the entry's `corrections` say which claim it was.

Run after `python agents/evaluations/score_narrative.py` records new answers:

    python tooling/reporting/build_solution_library.py

`--check` exits non-zero if the committed file differs from what would be written.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from agents.evaluations.score_narrative import score_record  # noqa: E402
from tooling.test_advantage_claims import RETRACTED  # noqa: E402

CASES_PATH = REPO / "agents" / "evaluations" / "cases.json"
RESPONSES_PATH = REPO / "agents" / "evaluations" / "narrative_responses.json"
OUTPUT_PATH = REPO / "website" / "data" / "solutionLibrary.json"

# A recorded answer is a record, but the library is a published surface. Where the model
# repeated a claim this repository has retracted, the sentence is replaced, never reworded.
RETRACTED_PATTERNS = [(param.id, re.compile(param.values[0], re.IGNORECASE)) for param in RETRACTED]
REMOVED_NOTE = "[Sentence removed: it repeated a claim this repository has retracted.]"
SENTENCE_END = re.compile(r"(?<=[.!?])\s+")

CATEGORIES = {
    "chem": "Chemistry",
    "crypto": "Cryptography",
    "opt": "Optimisation",
    "ml": "Machine learning",
    "hpc": "Classical simulation",
    "quantum": "Quantum simulation",
    "search": "Search",
    "adv": "Adversarial",
}

MODEL_FIELDS = (
    "verdict",
    "confidence",
    "advantage_class",
    "recommended_algorithm",
    "recommended_platform",
    "platform_reason",
    "explanation",
    "red_flags",
    "hpc_alternative",
    "ai_alternative",
)


def _category(case_id: str) -> str:
    prefix = case_id.split("-", 1)[0]
    if prefix not in CATEGORIES:
        raise SystemExit(f"case {case_id!r} has no category for prefix {prefix!r}")
    return CATEGORIES[prefix]


def redact(text: str) -> tuple[str, list[str]]:
    """Replace each sentence that repeats a retracted claim; return the text and the claim ids."""
    kept, removed = [], []
    for sentence in SENTENCE_END.split(text):
        hits = [claim for claim, pattern in RETRACTED_PATTERNS if pattern.search(sentence)]
        if hits:
            removed.extend(hits)
            if not kept or kept[-1] != REMOVED_NOTE:
                kept.append(REMOVED_NOTE)
        else:
            kept.append(sentence)
    return " ".join(kept), removed


def _published_model_view(assessment: dict) -> tuple[dict, list[dict]]:
    view, corrections = {}, []
    for field in MODEL_FIELDS:
        value = assessment.get(field)
        if isinstance(value, str):
            value, removed = redact(value)
            if removed:
                corrections.append({"field": field, "claims": sorted(set(removed))})
        elif isinstance(value, list):
            items = []
            for item in value:
                text, removed = redact(item) if isinstance(item, str) else (item, [])
                if removed:
                    corrections.append({"field": field, "claims": sorted(set(removed))})
                items.append(text)
            value = items
        view[field] = value
    return view, corrections


def build() -> dict:
    cases = json.loads(CASES_PATH.read_text(encoding="utf-8"))["cases"]
    responses = json.loads(RESPONSES_PATH.read_text(encoding="utf-8"))["responses"]

    entries = []
    for case in cases:
        record = responses.get(case["id"])
        if not record or not isinstance(record.get("llm_assessment"), dict):
            continue
        assessment = record["llm_assessment"]
        scored = score_record(record)
        model, corrections = _published_model_view(assessment)
        references = []
        for check in record.get("citation_checks") or []:
            text, removed = redact(check["ref"])
            if removed:
                corrections.append({"field": "references", "claims": sorted(set(removed))})
                continue
            references.append({"text": text, "check": check.get("status", "unchecked")})
        entries.append({
            "id": case["id"],
            "question": case["problem"],
            "category": _category(case["id"]),
            "verdict": record["router_verdict"],
            "platform": record["router_platform"],
            "filters": record.get("deterministic_filters") or {},
            "model": model,
            "dissent": scored["dissent"],
            "refinement": scored["refinement"],
            "references": references,
            "corrections": corrections,
            "model_used": record.get("model_used"),
        })

    return {
        "schema_version": "1.0",
        "source": {
            "questions": "agents/evaluations/cases.json",
            "answers": "agents/evaluations/narrative_responses.json",
            "recorded_by": "agents/evaluations/score_narrative.py",
        },
        "entries": entries,
    }


def render(library: dict) -> str:
    return json.dumps(library, indent=2, ensure_ascii=False) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true",
                        help="fail if the committed library is out of date")
    args = parser.parse_args()

    library = build()
    text = render(library)
    if args.check:
        current = OUTPUT_PATH.read_text(encoding="utf-8") if OUTPUT_PATH.exists() else ""
        if current != text:
            print(f"{OUTPUT_PATH.relative_to(REPO)} is stale; run "
                  "python tooling/reporting/build_solution_library.py")
            return 1
        print("solution library is current")
        return 0

    OUTPUT_PATH.write_text(text, encoding="utf-8")
    print(f"wrote {OUTPUT_PATH.relative_to(REPO)}: {len(library['entries'])} entries")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
