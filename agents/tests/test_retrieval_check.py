"""The retrieval check has to fail on the ranking that hid #332, and on nothing it cannot see.

run_eval.py passed 22 of 22 on 2026-12-10 while Discrete Logarithm sat above Shor's
Algorithm for an RSA key and Element Distinctness above Grover's Search for a database
search. The router reads only the top match and both wrong entries share the right entry's
speedup class, so the verdicts survived. agents/evaluations/check_retrieval.py checks the
match itself; these tests hold its judgement and its labels in place.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "agents" / "evaluations"))

import check_retrieval as cr  # noqa: E402

SHOR = ["Shor's Algorithm"]


def m(name, score):
    return {"name": name, "score": score}


class TestJudgement:
    def test_the_rsa_key_ranking_recorded_on_2026_12_10_fails(self):
        """Recorded in cases_kb_cache.json by #333: a tie, listed in the wrong order."""
        matches = [m("Discrete Logarithm", 0.03306011110544205),
                   m("Shor's Algorithm", 0.03306011110544205),
                   m("Quantum Cryptanalysis", 0.030621785670518875)]

        ok, reason = cr.judge(SHOR, matches)

        assert not ok
        assert "Discrete Logarithm" in reason

    def test_a_tie_with_an_entry_outside_the_family_fails_even_when_listed_second(self):
        """The same tie in the other order would pass on luck, so it must not pass."""
        matches = [m("Grover's Search", 0.03306011110544205),
                   m("Element Distinctness", 0.03306011110544205)]

        ok, reason = cr.judge(["Grover's Search"], matches)

        assert not ok
        assert "tie" in reason

    def test_an_outright_top_match_in_the_family_passes(self):
        matches = [m("Shor's Algorithm", 0.03333333507180214),
                   m("Discrete Logarithm", 0.03226646035909653)]

        assert cr.judge(SHOR, matches) == (True, "ok")

    def test_a_tie_inside_the_family_passes(self):
        family = ["Quantum Phase Estimation (QPE)", "Preparing Eigenstates and Thermal States"]
        matches = [m(family[0], 0.0328), m(family[1], 0.0328)]

        assert cr.judge(family, matches)[0]

    def test_an_unanswerable_case_asserts_nothing(self):
        assert cr.judge(None, [m("Coupled Classical Oscillators Simulation", 0.0328)])[0]

    def test_no_matches_fails(self):
        assert not cr.judge(SHOR, [])[0]

    def test_crowding_counts_only_cases_an_entry_does_not_answer(self):
        cases = [{"id": "a", "expect_match": SHOR}, {"id": "b", "expect_match": None}]
        results = {"a": [m("Shor's Algorithm", 1), m("Decoded Quantum Interferometry (DQI)", 1)],
                   "b": [m("Decoded Quantum Interferometry (DQI)", 1)]}

        assert cr.crowding(cases, results) == {"Decoded Quantum Interferometry (DQI)": 1}


class TestKnownMisses:
    """A miss the zoo cannot fix yet is recorded with its reason, not hidden by a relabel."""

    WRONG = [m("Quantum Field Theory Simulation", 0.0328)]
    RIGHT = [m("Linear Differential Equations (Quantum)", 0.0328)]
    FAMILY = ["Linear Differential Equations (Quantum)"]

    def test_a_recorded_miss_is_reported_and_does_not_fail(self):
        case = {"id": "x", "expect_match": self.FAMILY, "known_miss": "no note says fluid"}

        status, reason = cr.outcome(case, self.WRONG)

        assert status == "known"
        assert "no note says fluid" in reason

    def test_a_recorded_miss_that_passes_fails_so_the_record_is_removed(self):
        case = {"id": "x", "expect_match": self.FAMILY, "known_miss": "no note says fluid"}

        assert cr.outcome(case, self.RIGHT)[0] == "FIXED"

    def test_an_unrecorded_miss_fails(self):
        assert cr.outcome({"id": "x", "expect_match": self.FAMILY}, self.WRONG)[0] == "FAIL"

    def test_a_recorded_miss_does_not_excuse_a_search_that_returned_nothing(self):
        """The record is for a wrong ranking. No matches means the evidence is missing."""
        case = {"id": "x", "expect_match": self.FAMILY, "known_miss": "no note says fluid"}

        status, reason = cr.outcome(case, [])

        assert status == "FAIL"
        assert "returned nothing" in reason

    def test_the_offline_check_fails_when_the_recorded_misses_have_no_matches(
            self, tmp_path, monkeypatch, capsys):
        """Found in review of #336: with the known misses' recorded matches emptied, the
        check still exited 0 and reported 16/21."""
        cache = json.loads(cr.CACHE_PATH.read_text(encoding="utf-8"))
        known = [c["id"] for c in cr.load_cases() if "known_miss" in c]
        assert known
        for case_id in known:
            cache["cases"][case_id]["matches"] = []
        emptied = tmp_path / "cases_kb_cache.json"
        emptied.write_text(json.dumps(cache), encoding="utf-8")
        monkeypatch.setattr(cr, "CACHE_PATH", emptied)
        monkeypatch.setattr(sys, "argv", ["check_retrieval.py", "--offline"])

        assert cr.main() == 1
        assert capsys.readouterr().out.count("retrieval returned nothing") == len(known)

    def test_a_recorded_miss_needs_a_reason_and_a_family(self):
        cases = [{"id": "x", "expect_match": self.FAMILY, "known_miss": " "},
                 {"id": "y", "expect_match": None, "match_why": "vague", "known_miss": "r"}]

        problems = cr.label_problems(cases, set(self.FAMILY))

        assert [p.split(":")[0] for p in problems] == ["x", "y"]


class TestLabels:
    def test_every_case_is_labelled_with_entries_the_zoo_has(self):
        assert cr.label_problems(cr.load_cases(), cr.zoo_names()) == []

    def test_a_renamed_entry_is_reported_rather_than_failing_forever(self):
        cases = [{"id": "x", "expect_match": ["Shor's algorithm"]}]

        problems = cr.label_problems(cases, {"Shor's Algorithm"})

        assert problems and "Shor's algorithm" in problems[0]

    def test_a_missing_or_unexplained_label_is_reported(self):
        cases = [{"id": "x"}, {"id": "y", "expect_match": None}, {"id": "z", "expect_match": []}]

        problems = cr.label_problems(cases, set())

        assert [p.split(":")[0] for p in problems] == ["x", "y", "z"]

    def test_the_offline_mode_reads_the_matches_run_eval_records(self):
        """Both read the same file, so the check needs no recording of its own."""
        cache = json.loads((ROOT / "agents" / "evaluations" / "cases_kb_cache.json")
                           .read_text(encoding="utf-8"))["cases"]

        assert {c["id"] for c in cr.load_cases()} <= set(cache)
        assert all({"name", "score"} <= set(entry["matches"][0]) for entry in cache.values())
