"""tooling/kernel_opt/openevolve: the configuration and evaluator of the OpenEvolve pilot, checked
without OpenEvolve and without a model call.

The configuration caps a run at one model call per iteration, 50 iterations and 50 AI credits a call,
with tools unapproved and no retries, and searches over T and Q. The evaluator gives the counts that
tooling/kernel_opt/evaluate.py gives for the same program, and scores the starting program, problem
18's kernel written out, at exactly 1. A wrong candidate and one outside the gate set are rejected,
told why, and still carry the MAP-Elites features OpenEvolve requires. It refuses to run inside the
repository, never runs a held-out check, and returns what OpenEvolve 0.4.1 expects. OpenEvolve
itself is installed by its own requirements file and by nothing CI or the API image runs.
"""

from __future__ import annotations

import dataclasses
import re
import subprocess
import sys
import types
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from tooling.kernel_opt import evaluate as kernel_evaluate  # noqa: E402
from tooling.kernel_opt.openevolve import evaluator as adapter  # noqa: E402
from tooling.kernel_opt.task import Task  # noqa: E402

FOLDER = REPO_ROOT / "tooling" / "kernel_opt" / "openevolve"
CONFIG = yaml.safe_load((FOLDER / "config.yaml").read_text(encoding="utf-8"))
INITIAL = FOLDER / "initial_program.qs"
TASK = Task.load("controlled_increment")
LADDER = TASK.project(TASK.baseline("clean-ancilla-ladder")) / "src" / "Main.qs"
FEATURES = {"combined_score", "toffoli", "qubits", "tq", "accepted"}


@pytest.fixture
def outside(tmp_path, monkeypatch):
    """A working directory outside the repository, as a run needs."""
    folder = tmp_path / "run"
    folder.mkdir()
    monkeypatch.chdir(folder)
    return tmp_path


def program(folder: Path, source: str) -> Path:
    path = folder / "candidate.qs"
    path.write_text(source, encoding="utf-8")
    return path


def test_the_configuration_caps_what_a_run_can_spend():
    llm = CONFIG["llm"]
    assert llm["provider"] == "copilot_cli" and llm["retries"] == 0
    assert CONFIG["max_iterations"] == 50
    assert llm["models"], "no model configured"
    for model in llm["models"]:
        assert model["allow_all_tools"] is False and model["retries"] == 0
        assert 0 < model["max_ai_credits"] <= 50
    evaluator = CONFIG["evaluator"]
    assert evaluator["use_llm_feedback"] is False, "LLM feedback would make a second model call per iteration"
    worst = CONFIG["max_iterations"] * max(model["max_ai_credits"] for model in llm["models"])
    assert worst == 2500, "the README and the plan quote 2,500 AI credits as the cap"
    assert "2,500 AI credits" in (FOLDER / "README.md").read_text(encoding="utf-8")


def test_the_search_is_over_toffoli_and_qubits_inside_the_evolve_block():
    assert CONFIG["database"]["feature_dimensions"] == ["toffoli", "qubits"]
    assert (CONFIG["language"], CONFIG["file_suffix"], CONFIG["enforce_evolve_blocks"]) == ("qsharp", ".qs", True)
    assert CONFIG["evaluator"]["timeout"] > adapter.CHECK_TIMEOUT
    source = INITIAL.read_text(encoding="utf-8")
    assert source.count("// EVOLVE-BLOCK-START") == source.count("// EVOLVE-BLOCK-END") == 1


def test_the_model_is_told_the_task_and_nothing_of_the_evaluator():
    told = CONFIG["prompt"]["system_message"]
    for contract in (TASK.data["candidate"]["signature"], "big-endian", "n = 16"):
        assert contract in told
    assert not re.search(r"tooling/|reference\.py|evaluate\.py|attempts", told), told


def test_the_starting_program_scores_as_this_repositorys_kernel(outside):
    metrics, artifacts = adapter.score(INITIAL)
    # The same counts the evaluator gives the program on its own, at the scoring width.
    project = outside / "direct"
    (project / "src").mkdir(parents=True)
    (project / "qsharp.json").write_text("{}", encoding="utf-8")
    (project / "src" / "Main.qs").write_text(INITIAL.read_text(encoding="utf-8"), encoding="utf-8")
    direct = kernel_evaluate.evaluate(project, TASK.spec(TASK.candidate_operation, TASK.target_width))
    assert direct.accepted and (metrics["toffoli"], metrics["qubits"]) == (direct.toffoli, direct.qubits)
    assert metrics == {"combined_score": 1.0, "toffoli": 225.0, "qubits": 31.0, "tq": 6975.0, "accepted": 1.0}
    assert "T x Q = 6975" in artifacts["feedback"]


def test_the_published_baseline_scores_its_certified_counts_and_no_held_out_check_runs(outside, monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("the loop ran a held-out check")

    monkeypatch.setattr(kernel_evaluate, "certify", refuse)
    metrics, artifacts = adapter.score(LADDER)
    assert metrics == {"combined_score": 6975 / 960, "toffoli": 30.0, "qubits": 32.0, "tq": 960.0, "accepted": 1.0}
    assert "n = 2 to 10" in artifacts["feedback"]


@pytest.mark.parametrize("original, changed, told", [
    ("CNOT(prefix[j], bits[j + 1]);", "CNOT(prefix[j], bits[j]);", "Rejected at n = 2: FAILED"),
    ("CNOT(prefix[0], bits[1]);", "H(bits[1]); CNOT(prefix[0], bits[1]); H(bits[1]);", "Rejected at n = 2: its circuit contains H"),
], ids=["one-wire-moved", "outside-the-gate-set"])
def test_a_rejected_candidate_is_told_why_and_keeps_its_features(outside, original, changed, told):
    source = LADDER.read_text(encoding="utf-8")
    assert source.count(original) == 1
    metrics, artifacts = adapter.score(program(outside, source.replace(original, changed)))
    assert set(metrics) == FEATURES and metrics["combined_score"] == 0.0 and metrics["accepted"] == 0.0
    assert artifacts["feedback"].startswith(told), artifacts["feedback"]
    assert len(artifacts["feedback"]) <= adapter.FEEDBACK_LIMIT


def test_it_refuses_to_run_inside_the_repository(monkeypatch):
    monkeypatch.chdir(REPO_ROOT / "tooling")
    with pytest.raises(adapter.InsideRepository, match="outside"):
        adapter.score(INITIAL)


def test_a_run_stops_at_a_candidate_that_costs_what_the_published_baseline_does(outside):
    """--target-score, as the README runs it: the ladder's own score, from the certified record."""
    printed = subprocess.run([sys.executable, str(FOLDER / "evaluator.py"), "--target-score"],
                             capture_output=True, text=True, check=True).stdout
    assert float(printed) == adapter.target_score() == 6975 / 960
    assert '--target-score "$(python "$REPO/tooling/kernel_opt/openevolve/evaluator.py" --target-score)"' in \
        (FOLDER / "README.md").read_text(encoding="utf-8")


def test_it_returns_what_openevolve_expects(outside, monkeypatch):
    """OpenEvolve 0.4.1 passes artifacts to the model only from an EvaluationResult, so a dict would
    lose the feedback. A stand-in with its fields, since CI does not install OpenEvolve."""

    @dataclasses.dataclass
    class EvaluationResult:
        metrics: dict
        artifacts: dict = dataclasses.field(default_factory=dict)

    package, module = types.ModuleType("openevolve"), types.ModuleType("openevolve.evaluation_result")
    module.EvaluationResult = EvaluationResult
    monkeypatch.setitem(sys.modules, "openevolve", package)
    monkeypatch.setitem(sys.modules, "openevolve.evaluation_result", module)
    result = adapter.evaluate(str(program(outside, "operation ControlledIncrement(coin : Qubit, position : Qubit[]) : Unit {}\n")))
    assert isinstance(result, EvaluationResult) and set(result.metrics) == FEATURES
    assert result.artifacts["feedback"].startswith("Rejected at n = 2")


def test_openevolve_is_installed_by_its_own_requirements_and_nothing_else():
    assert re.search(r"^openevolve==0\.4\.1$", (FOLDER / "requirements.txt").read_text(encoding="utf-8"), re.M)
    installers = [REPO_ROOT / "Dockerfile", REPO_ROOT / "agents" / "api" / "requirements.txt",
                  *sorted((REPO_ROOT / ".github" / "workflows").glob("*.yml"))]
    for path in installers:
        assert "openevolve" not in path.read_text(encoding="utf-8").lower(), path
    assert "tooling/kernel_opt" not in (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
