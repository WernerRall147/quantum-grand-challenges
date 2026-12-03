"""Measure a paper classifier against the Zoo-labelled set.

Labels come from knowledge/data/zoo_references.json: each reference carries the speedup
class of the algorithm citing it, which makes 358 papers usable as a two-class set
without anyone hand-labelling them.

Accuracy is reported but is not the number to read. The set is 239 STRONG against 119
WEAK, so answering STRONG every time scores 67% while being wrong about every paper whose
speedup does not survive error correction. The figure that decides whether this may ever
inform a verdict is the over-claim rate: WEAK papers called STRONG.

    python tooling/eval_paper_classifier.py
    python tooling/eval_paper_classifier.py --source arxiv
    python tooling/eval_paper_classifier.py --source arxiv --classifier decision

Abstracts come from the search index by default, or from the public arXiv API with
--source arxiv, which needs no Azure access. --classifier decision scores
Microsoft-Decision-1.1 (see tooling/decision_model.py and ADR-0004) and needs
QGC_DECISION_ENDPOINT and QGC_DECISION_DEPLOYMENT, plus QGC_DECISION_SUBSCRIPTION when the
az CLI's default account cannot reach the resource. Exits non-zero if the over-claim rate
exceeds the threshold.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
from agents.classifier.paper_classifier import (  # noqa: E402
    INDETERMINATE, STRONG, WEAK, PaperClassification, classify_paper,
)

ZOO_PATH = REPO / "knowledge" / "data" / "zoo_references.json"
SEARCH_ENDPOINT = "https://qgcsearcheval.search.windows.net"

STRONG_SPEEDUPS = {"superpolynomial", "exponential"}
WEAK_SPEEDUPS = {"polynomial", "constant factor"}

# An over-claim is a paper whose speedup does not survive error correction being read as
# one that does. Zero is the only defensible target if this ever informs a verdict; the
# threshold exists so the number is visible rather than aspirational.
MAX_OVERCLAIM_RATE = 0.05

# One response per batch; arXiv returns only 10 entries unless max_results says otherwise.
ARXIV_BATCH = 50

DECISION_THRESHOLDS = (0.0, 0.6, 0.7, 0.8, 0.9, 0.95)


def truth_label(cited_by: list[dict]) -> str:
    """The label implied by every algorithm citing this paper, or nothing if they disagree."""
    buckets = set()
    for citation in cited_by:
        speedup = citation["speedup"].strip().lower()
        if speedup in STRONG_SPEEDUPS:
            buckets.add(STRONG)
        elif speedup in WEAK_SPEEDUPS:
            buckets.add(WEAK)
    if len(buckets) == 1:
        return buckets.pop()
    return INDETERMINATE  # silent or contradictory; not usable as ground truth


def load_labelled() -> dict[str, str]:
    zoo = json.loads(ZOO_PATH.read_text(encoding="utf-8"))
    truth = {r["arxiv_id"]: truth_label(r["cited_by"]) for r in zoo["references"]}
    return {k: v for k, v in truth.items() if v in (STRONG, WEAK)}


@dataclass
class Report:
    matrix: Counter = field(default_factory=Counter)
    missing: int = 0
    overclaimed: list[tuple[str, list[str]]] = field(default_factory=list)

    @property
    def scored(self) -> int:
        return sum(self.matrix.values())

    @property
    def decided(self) -> int:
        return sum(v for (_, got), v in self.matrix.items() if got != INDETERMINATE)

    @property
    def correct(self) -> int:
        return self.matrix[(STRONG, STRONG)] + self.matrix[(WEAK, WEAK)]

    @property
    def weak_total(self) -> int:
        return sum(v for (exp, _), v in self.matrix.items() if exp == WEAK)

    @property
    def overclaim_rate(self) -> float:
        return len(self.overclaimed) / self.weak_total if self.weak_total else 0.0


def score(labelled: dict[str, str],
          results: dict[str, PaperClassification]) -> Report:
    """Score classifications against the labels. A paper with no result counts as missing."""
    report = Report()
    for arxiv_id, expected in labelled.items():
        result = results.get(arxiv_id)
        if result is None:
            report.missing += 1
            continue
        report.matrix[(expected, result.speedup_class)] += 1
        if expected == WEAK and result.speedup_class == STRONG:
            report.overclaimed.append((arxiv_id, result.evidence))
    return report


def load_docs_from_search(ids: list[str]) -> dict[str, dict]:
    from azure.core.credentials import AzureKeyCredential
    from azure.identity import DefaultAzureCredential
    from azure.search.documents import SearchClient

    key = os.environ.get("SEARCH_ADMIN_KEY")
    credential = AzureKeyCredential(key) if key else DefaultAzureCredential()
    client = SearchClient(SEARCH_ENDPOINT, "quantum-papers", credential)

    docs: dict[str, dict] = {}
    first_error: Exception | None = None
    for arxiv_id in ids:
        doc_id = arxiv_id.replace("/", "_").replace(".", "_")
        try:
            docs[arxiv_id] = client.get_document(key=doc_id)
        except Exception as exc:  # noqa: BLE001  a missing document and a refused one look alike here
            first_error = first_error or exc
    if first_error is not None:
        # Every read failing on authorisation used to print as "not in index".
        print(f"search: {len(ids) - len(docs)} reads failed; first error: "
              f"{type(first_error).__name__}: {str(first_error)[:200]}")
    return docs


def _bare_id(arxiv_id: str) -> str:
    return re.sub(r"v\d+$", "", arxiv_id.strip())


def load_docs_from_arxiv(ids: list[str]) -> dict[str, dict]:
    from knowledge.ingest.arxiv_ingester import (
        ARXIV_API, ARXIV_PAGE_DELAY, _open_arxiv_with_retry,
    )

    ns = {"atom": "http://www.w3.org/2005/Atom"}
    wanted = {_bare_id(i): i for i in ids}
    docs: dict[str, dict] = {}
    for start in range(0, len(ids), ARXIV_BATCH):
        if start:
            time.sleep(ARXIV_PAGE_DELAY)
        batch = ids[start:start + ARXIV_BATCH]
        query = urllib.parse.urlencode(
            {"id_list": ",".join(batch), "max_results": len(batch)})
        req = urllib.request.Request(
            f"{ARXIV_API}?{query}", headers={"User-Agent": "QuantumGrandChallenges/2.0"})
        root = ET.fromstring(_open_arxiv_with_retry(req, timeout=60).read().decode("utf-8"))
        for entry in root.findall("atom:entry", ns):
            id_text = entry.findtext("atom:id", default="", namespaces=ns)
            original = wanted.get(_bare_id(id_text.split("/abs/")[-1]))
            if original is None:
                continue  # an error entry, or an id arXiv rewrote
            docs[original] = {
                "title": " ".join(entry.findtext("atom:title", "", ns).split()),
                "abstract": " ".join(entry.findtext("atom:summary", "", ns).split()),
            }
    return docs


def print_report(report: Report, max_overclaim: float, label: str = "") -> None:
    if label:
        print(f"\n== {label} ==")
    print(f"scored: {report.scored}   not available: {report.missing}\n")
    if not report.scored:
        return
    print(f"{'':14}{'->STRONG':>10}{'->WEAK':>9}{'->INDET':>9}")
    for expected in (STRONG, WEAK):
        row = [report.matrix[(expected, got)] for got in (STRONG, WEAK, INDETERMINATE)]
        print(f"  truth {expected:<7}{row[0]:>10}{row[1]:>9}{row[2]:>9}")

    scored, decided = report.scored, report.decided
    strong_total = scored - report.weak_total
    print(f"\nabstained         : {scored - decided}/{scored} "
          f"({(scored - decided) / scored:.0%})")
    print(f"accuracy when decided: {report.correct}/{decided} "
          f"({report.correct / decided:.0%})" if decided else "accuracy: n/a")
    print(f"always-STRONG would score: {strong_total}/{scored} ({strong_total / scored:.0%})")
    print(f"\nOVER-CLAIM RATE   : {len(report.overclaimed)}/{report.weak_total} "
          f"({report.overclaim_rate:.1%})   threshold {max_overclaim:.0%}")
    if report.overclaimed:
        print("\nWEAK papers read as STRONG:")
        for arxiv_id, evidence in report.overclaimed[:10]:
            print(f"  {arxiv_id:<18} evidence: {evidence}")


def probability(text: str) -> float:
    value = float(text)
    if not math.isfinite(value) or not 0.0 <= value <= 1.0:
        raise argparse.ArgumentTypeError(f"{text} is not a probability between 0 and 1")
    return value


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--max-overclaim", type=float, default=MAX_OVERCLAIM_RATE)
    parser.add_argument("--source", choices=("search", "arxiv"), default="search")
    parser.add_argument("--classifier", choices=("phrases", "decision"), default="phrases")
    parser.add_argument("--min-confidence", type=probability, default=None,
                        help="decision classifier only: the threshold the exit code judges")
    parser.add_argument("--limit", type=int, default=None,
                        help="score only the first N labelled papers")
    args = parser.parse_args()

    labelled = load_labelled()
    if args.limit:
        labelled = dict(list(labelled.items())[:args.limit])
    print(f"labelled papers: {len(labelled)} "
          f"(STRONG {sum(1 for v in labelled.values() if v == STRONG)}, "
          f"WEAK {sum(1 for v in labelled.values() if v == WEAK)})")

    if args.classifier == "decision":
        from decision_model import DecisionAPIError, transport_from_env
        try:
            transport, deployment = transport_from_env()
        except DecisionAPIError as exc:
            print(f"FAIL: {exc}")
            return 1

    ids = list(labelled)
    docs = load_docs_from_arxiv(ids) if args.source == "arxiv" else load_docs_from_search(ids)
    if not docs:
        print("FAIL: no labelled paper could be read from the source.")
        return 1

    if args.classifier == "phrases":
        results = {i: classify_paper(d.get("title", ""), d.get("abstract", ""))
                   for i, d in docs.items()}
        report = score(labelled, results)
        print_report(report, args.max_overclaim)
    else:
        from decision_model import DEFAULT_MIN_CONFIDENCE, decide_speedup, to_classification

        decisions = {}
        for n, (arxiv_id, doc) in enumerate(docs.items(), 1):
            decision = decide_speedup(doc.get("title", ""), doc.get("abstract", ""),
                                      transport, deployment)
            if decision is not None:
                decisions[arxiv_id] = decision
            if n == 1 and decision is not None:
                # The confidence field is not in Microsoft's docs; show what came back.
                print(f"first raw answer: {json.dumps(decision.raw)[:400]}")
        operating = (args.min_confidence if args.min_confidence is not None
                     else DEFAULT_MIN_CONFIDENCE)
        for threshold in sorted(set(DECISION_THRESHOLDS) | {operating}):
            sweep = score(labelled, {i: to_classification(d, threshold)
                                     for i, d in decisions.items()})
            print_report(sweep, args.max_overclaim, f"decision model, min confidence {threshold:.2f}")
            if threshold == operating:
                report = sweep

    if report.scored == 0:
        print("FAIL: nothing was scored.")
        return 1
    if report.overclaim_rate > args.max_overclaim:
        print("\nOver-claim rate above threshold. This must not inform a verdict.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
