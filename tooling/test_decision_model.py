"""A decision model may only reach a paper classification through guards against over-claiming.

tooling/decision_model.py is the ADR-0004 experiment. Its answers are probabilistic and the
confidence field is documented only by other System One providers, so these tests pin the
three ways an over-claim could slip through: an option the model was never offered, a
STRONG answer with no confidence or a low one, and an exit code that ignores the operating
threshold. All hermetic: the transport is a stub, never the live API.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tooling"))

import decision_model  # noqa: E402
import eval_paper_classifier  # noqa: E402
from decision_model import (  # noqa: E402
    QUESTION, Decision, DecisionAPIError, decide_speedup, read_choice, to_classification,
)

STRONG, WEAK, INDETERMINATE = "STRONG", "WEAK", "INDETERMINATE"


def answer(choice, confidence=None):
    body = {"type": "choice", "choice": choice}
    if confidence is not None:
        body["confidence"] = confidence
    return {"answers": {QUESTION: body}}


class TestReadChoice:
    def test_an_option_that_was_not_offered_is_an_error_not_a_label(self):
        with pytest.raises(DecisionAPIError):
            read_choice(answer("QUANTUM_ADVANTAGE", 0.99))

    def test_a_response_without_the_question_is_an_error(self):
        with pytest.raises(DecisionAPIError):
            read_choice({"answers": {}})


class TestAbstention:
    def test_strong_without_confidence_abstains(self):
        assert to_classification(Decision(STRONG, None), 0.0).speedup_class == INDETERMINATE

    def test_strong_below_threshold_abstains_and_above_decides(self):
        assert to_classification(Decision(STRONG, 0.85), 0.9).speedup_class == INDETERMINATE
        assert to_classification(Decision(STRONG, 0.95), 0.9).speedup_class == STRONG

    def test_indeterminate_choice_abstains_however_confident(self):
        assert to_classification(Decision(INDETERMINATE, 1.0), 0.0).speedup_class == INDETERMINATE

    @pytest.mark.parametrize("bad", [float("nan"), float("inf"), 2, -0.1])
    def test_a_confidence_that_is_not_a_probability_abstains(self, bad):
        decision = read_choice(answer(STRONG, bad))
        assert to_classification(decision, 0.9).speedup_class == INDETERMINATE


class TestRequest:
    def test_sends_the_paper_and_exactly_the_three_classes(self):
        sent = []
        decide_speedup("Title X", "Abstract Y", lambda body: sent.append(body) or answer(WEAK, 0.9),
                       "my-deployment")
        body = sent[0]
        assert body["model"] == "my-deployment"
        assert body["state"] == {"title": "Title X", "abstract": "Abstract Y"}
        question = body["questions"][QUESTION]
        assert question["type"] == "choice"
        assert set(question["criteria"]) == {STRONG, WEAK, INDETERMINATE}

    def test_an_empty_paper_costs_no_call(self):
        def refuse(_body):
            raise AssertionError("called the API for an empty paper")
        assert decide_speedup("", "  ", refuse, "d") is None


class TestEvalExitCode:
    """The operating threshold, not the most lenient one in the sweep, decides the exit code."""

    @pytest.fixture
    def one_weak_paper_called_strong(self, monkeypatch):
        monkeypatch.setattr(eval_paper_classifier, "load_labelled", lambda: {"1": WEAK, "2": STRONG})
        monkeypatch.setattr(eval_paper_classifier, "load_docs_from_arxiv",
                            lambda ids: {i: {"title": f"t{i}", "abstract": "a"} for i in ids})
        monkeypatch.setattr(decision_model, "transport_from_env",
                            lambda: (lambda body: answer(STRONG, 0.8), "d"))

    def run(self, monkeypatch, *flags):
        monkeypatch.setattr(sys, "argv", ["eval", "--source", "arxiv", "--classifier", "decision", *flags])
        return eval_paper_classifier.main()

    def test_abstaining_below_the_default_threshold_passes(self, monkeypatch, one_weak_paper_called_strong):
        assert self.run(monkeypatch) == 0

    def test_the_same_answers_fail_at_a_lower_operating_threshold(self, monkeypatch, one_weak_paper_called_strong):
        assert self.run(monkeypatch, "--min-confidence", "0.5") == 1

    @pytest.mark.parametrize("bad", ["nan", "90"])
    def test_a_threshold_that_is_not_a_probability_is_rejected_before_any_call(self, monkeypatch, bad):
        monkeypatch.setattr(decision_model, "transport_from_env",
                            lambda: pytest.fail("reached the API with an invalid threshold"))
        with pytest.raises(SystemExit):
            self.run(monkeypatch, "--min-confidence", bad)

    def test_nothing_scored_fails_instead_of_crashing(self, monkeypatch):
        monkeypatch.setattr(eval_paper_classifier, "load_labelled", lambda: {"1": WEAK})
        monkeypatch.setattr(eval_paper_classifier, "load_docs_from_arxiv",
                            lambda ids: {i: {"title": "", "abstract": ""} for i in ids})
        monkeypatch.setattr(decision_model, "transport_from_env",
                            lambda: (lambda body: answer(STRONG, 0.99), "d"))
        assert self.run(monkeypatch) == 1
