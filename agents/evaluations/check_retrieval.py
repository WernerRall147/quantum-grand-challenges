#!/usr/bin/env python3
"""Check that retrieval ranks the right algorithm first, not only that the verdict survives.

run_eval.py scores the platform route_platform() picks. The router reads only the top
match, so a verdict survives a wrong top match whenever the wrong entry shares a speedup
class. That is how #332 went unnoticed: after the notes for Shor's Algorithm, Discrete
Logarithm and DQI grew to carry every estimate's conditions, Discrete Logarithm tied with
Shor's Algorithm for an RSA key and was listed first, Element Distinctness did the same to
Grover's Search for a database search, and every verdict still passed.

Each case in cases.json lists, as expect_match, the zoo entries that answer the problem it
describes. A case passes when its top match is one of them and nothing outside the list
scores as high: a tie is settled by the search service's ordering, not by relevance.

A case may also carry known_miss: why retrieval does not find its family yet. It is reported
rather than failed, and the check fails if the case starts passing, so the record cannot
outlive the miss. It covers a wrong ranking only: a search that returns nothing still fails.

Modes:
  --offline   Check the matches recorded in cases_kb_cache.json. Needs no Azure.
  (default)   Query the index the evaluator reads. Read-only: it writes nothing, not even
              the cache, and fails unless every query ran as hybrid search.

Exit code is 1 if any labelled case fails, 2 if the labels or the cache are unusable.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
CASES_PATH = HERE / "cases.json"
CACHE_PATH = HERE / "cases_kb_cache.json"
ZOO_PATH = REPO / "knowledge" / "data" / "algorithm_zoo_index.json"

# classify_problem() asks for three, so these are the matches the router and the model see.
TOP = 3


def load_cases() -> list[dict]:
    return json.loads(CASES_PATH.read_text(encoding="utf-8"))["cases"]


def zoo_names() -> set[str]:
    return {a["name"] for a in json.loads(ZOO_PATH.read_text(encoding="utf-8"))["algorithms"]}


def label_problems(cases: list[dict], names: set[str]) -> list[str]:
    """Every case says which entries answer it, using names the zoo has."""
    problems = []
    for case in cases:
        if "expect_match" not in case:
            problems.append(f"{case['id']}: no expect_match; list the entries that answer "
                            f"it, or set null and say why in match_why")
            continue
        family = case["expect_match"]
        known = case.get("known_miss")
        if "known_miss" in case and not (isinstance(known, str) and known.strip()):
            problems.append(f"{case['id']}: known_miss must say why retrieval misses it")
        if family is None:
            if not case.get("match_why"):
                problems.append(f"{case['id']}: expect_match is null but match_why is empty")
            if "known_miss" in case:
                problems.append(f"{case['id']}: known_miss needs an expect_match to miss")
            continue
        if not isinstance(family, list) or not family:
            problems.append(f"{case['id']}: expect_match must be a non-empty list or null")
            continue
        unknown = sorted(set(family) - names)
        if unknown:
            problems.append(f"{case['id']}: expect_match names entries the zoo does not "
                            f"have, so it could never pass: {unknown}")
    return problems


def judge(family: list[str] | None, matches: list[dict]) -> tuple[bool, str]:
    """Is the top match in the family, outright? Pure, so it is tested."""
    if family is None:
        return True, "no entry answers this case"
    if not matches:
        return False, "retrieval returned nothing"
    top = matches[0]
    if top["name"] not in family:
        return False, f"top match {top['name']!r} is not in {family}"
    rivals = [m["name"] for m in matches[1:]
              if m["name"] not in family and m.get("score", 0) >= top.get("score", 0)]
    if rivals:
        return False, (f"{top['name']!r} ties with {rivals[0]!r}, which is not in the family, "
                       f"so the order is the search service's tie-break")
    return True, "ok"


def outcome(case: dict, matches: list[dict]) -> tuple[str, str]:
    """One case's result: ok, FAIL, known (a recorded miss) or FIXED (a recorded miss that
    passes, so its record is stale). FAIL and FIXED fail the check."""
    ok, reason = judge(case.get("expect_match"), matches)
    if case.get("expect_match") is None:
        return "-", reason
    if not matches:
        return "FAIL", reason
    if "known_miss" in case:
        if ok:
            return "FIXED", "passes now: remove known_miss from cases.json so a regression shows"
        return "known", f"{reason}; known miss: {case['known_miss']}"
    return ("ok", reason) if ok else ("FAIL", reason)


def crowding(cases: list[dict], results: dict[str, list[dict]]) -> Counter:
    """How many labelled cases each entry reaches the top matches of without belonging."""
    counts: Counter = Counter()
    for case in cases:
        family = case.get("expect_match")
        if family is None:
            continue
        for match in results[case["id"]]:
            if match["name"] not in family:
                counts[match["name"]] += 1
    return counts


def live_matches(cases: list[dict]) -> tuple[dict[str, list[dict]], list[str], str]:
    sys.path.insert(0, str(REPO))
    from knowledge.search import kb_client

    kb = kb_client.QuantumKnowledgeBase()
    results: dict[str, list[dict]] = {}
    degraded: list[str] = []
    for case in cases:
        results[case["id"]] = kb.search_algorithms(case["problem"], top=TOP)
        if kb.last_search_mode != "hybrid":
            degraded.append(f"{case['id']}: {kb.last_search_mode}")
    return results, degraded, f"{kb_client.SEARCH_ENDPOINT} index {kb_client.ALGORITHM_INDEX}"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--offline", action="store_true",
                    help="check the matches recorded in cases_kb_cache.json")
    args = ap.parse_args()

    cases = load_cases()
    problems = label_problems(cases, zoo_names())
    if problems:
        print("The labels cannot be checked:")
        for problem in problems:
            print(f"  - {problem}")
        return 2

    degraded: list[str] = []
    if args.offline:
        cache = json.loads(CACHE_PATH.read_text(encoding="utf-8"))["cases"]
        missing = [c["id"] for c in cases if c["id"] not in cache]
        if missing:
            print(f"No recorded matches for: {', '.join(missing)}. "
                  f"Run run_eval.py without --offline to record them.")
            return 2
        results = {c["id"]: cache[c["id"]]["matches"][:TOP] for c in cases}
        print(f"source: recorded matches in {CACHE_PATH.name}\n")
    else:
        results, degraded, source = live_matches(cases)
        print(f"source: {source}\n")

    failed = []
    known = []
    labelled = 0
    print(f"{'case':<26} result  top {TOP} matches (score)")
    for case in cases:
        status, reason = outcome(case, results[case["id"]])
        labelled += case.get("expect_match") is not None
        if status in ("FAIL", "FIXED"):
            failed.append(case["id"])
        if status == "known":
            known.append(case["id"])
        shown = " | ".join(f"{m['name']} {m.get('score', 0):.4f}" for m in results[case["id"]])
        print(f"{case['id']:<26} {status:<7} {shown}")
        if status not in ("ok", "-"):
            print(f"{'':<34} {reason}")

    counts = crowding(cases, results)
    if counts:
        print(f"\nIn the top {TOP} of cases they do not answer:")
        for name, count in counts.most_common(5):
            print(f"  {count:>2}  {name}")

    passed = labelled - len(failed) - len(known)
    print(f"\ntop match in the expected family: {passed}/{labelled} labelled cases"
          + (f", {len(known)} known misses" if known else ""))
    if degraded:
        print("Not hybrid search, so this is not the ranking the evaluator gets:")
        for line in degraded:
            print(f"  {line}")
    return 1 if failed or degraded else 0


if __name__ == "__main__":
    sys.exit(main())
