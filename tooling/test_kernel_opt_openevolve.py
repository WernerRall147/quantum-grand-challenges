"""tooling/kernel_opt/openevolve: the configuration, evaluator and isolated runner of the OpenEvolve
pilot, checked without OpenEvolve and without a model call.

The configuration caps a run at one model call per iteration, 50 iterations and 50 AI credits a call,
plus one pre-flight call, with no retries, and searches over T and Q. The evaluator gives the counts
that tooling/kernel_opt/evaluate.py gives for the same program, checks every input below the scoring
width as its feedback says, and scores the starting program, problem 18's kernel written out, at
exactly 1. A wrong candidate and one outside the gate set are rejected, told why, and still carry the
MAP-Elites features OpenEvolve requires. It never runs a held-out check, and returns what OpenEvolve
0.4.1 expects. The proposer runs with every tool denied and the temporary directory disallowed, a
pre-flight check stops a model that can read a file, and neither the evaluator nor the runner starts
inside the repository. OpenEvolve itself is installed by its own requirements file and by nothing CI
or the API image runs.
"""

from __future__ import annotations

import dataclasses
import os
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
from tooling.kernel_opt.openevolve import proposer, run_pilot  # noqa: E402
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
    # One call per iteration, and run_pilot.py's one pre-flight call.
    worst = CONFIG["max_iterations"] * max(model["max_ai_credits"] for model in llm["models"]) + proposer.PREFLIGHT_CREDITS
    assert worst == 2505, "the README quotes 2,505 AI credits as the cap"
    assert "2,505 AI credits" in (FOLDER / "README.md").read_text(encoding="utf-8")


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

    checked = {}
    real = kernel_evaluate.evaluate

    def spy(project, spec, **kwargs):
        result = real(project, spec, **kwargs)
        checked[spec.registers.inputs["position"]] = (result.verification["method"], result.verification["k"])
        return result

    monkeypatch.setattr(kernel_evaluate, "certify", refuse)
    monkeypatch.setattr(kernel_evaluate, "evaluate", spy)
    metrics, artifacts = adapter.score(LADDER)
    assert metrics == {"combined_score": 6975 / 960, "toffoli": 30.0, "qubits": 32.0, "tq": 960.0, "accepted": 1.0}
    # The feedback says every input at n = 2 to 10, which loop_k = 1000 alone would not give at
    # n = 9 and 10, whose 1,024 and 2,048 inputs it would sample.
    assert "every input at n = 2 to 10" in artifacts["feedback"]
    assert {n: checked[n] for n in TASK.checked_widths} == {n: ("exhaustive", 2 ** (n + 1)) for n in TASK.checked_widths}
    assert checked[TASK.target_width] == ("sampled", 1000)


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
    # The runner too, before it imports OpenEvolve or calls a model.
    with pytest.raises(adapter.InsideRepository):
        run_pilot.main([])


def test_the_proposer_runs_with_every_tool_denied():
    """The Copilot CLI allows read-only tools unless they are denied; a deny rule outranks any approval."""
    base = ["copilot", "-p", "PROMPT", "--model", "auto", "--silent", "--max-ai-credits", "50"]
    command = proposer.isolated_command(base)
    assert command[:len(base)] == base
    assert command[len(base):] == ["--deny-tool=memory,read,shell,url,write", "--disallow-temp-dir"]
    for grant in ("--allow-all-tools", "--allow-tool=read", "--yolo", "--add-dir=/", "--allow-all-paths"):
        with pytest.raises(ValueError, match="every tool denied"):
            proposer.isolated_command([*base, grant])
    # A prompt that merely mentions an option grants nothing.
    assert proposer.isolated_command(["copilot", "-p", "--allow-all-tools"])[-2:] == list(proposer.ISOLATION_FLAGS)


@pytest.mark.parametrize("reads", [True, False], ids=["a-model-that-reads", "a-model-that-cannot"])
def test_the_preflight_stops_a_model_that_can_read_a_file(tmp_path, reads):
    def generate(prompt):
        assert "canary.txt" in prompt
        return (tmp_path / "canary.txt").read_text(encoding="utf-8") if reads else "CANNOT_READ"

    if reads:
        with pytest.raises(proposer.ProposerCanRead):
            proposer.preflight(generate, tmp_path)
    else:
        assert proposer.preflight(generate, tmp_path) == "CANNOT_READ"
    assert not (tmp_path / "canary.txt").exists()


def test_the_readme_runs_the_pilot_through_the_isolated_runner():
    readme = (FOLDER / "README.md").read_text(encoding="utf-8")
    assert 'python "$REPO/tooling/kernel_opt/openevolve/run_pilot.py"' in readme
    assert not re.search(r"^\s*openevolve-run ", readme, re.M), "a bare openevolve-run leaves the model its tools"


def test_a_run_stops_at_a_candidate_that_costs_what_the_published_baseline_does(outside):
    """The score at which run_pilot.py stops: the ladder's own, from the certified record."""
    printed = subprocess.run([sys.executable, str(FOLDER / "evaluator.py"), "--target-score"],
                             capture_output=True, text=True, check=True).stdout
    assert float(printed) == adapter.target_score() == 6975 / 960


@pytest.fixture
def stand_in_openevolve(outside, monkeypatch):
    """OpenEvolve's config and controller, and a model, replaced by stand-ins that record what the
    runner does with them. CI does not install OpenEvolve, and a test must not call a model."""
    seen: dict = {"generate": [], "controllers": []}
    models = [types.SimpleNamespace(init_client=None), types.SimpleNamespace(init_client=None)]
    config = types.SimpleNamespace(max_iterations=50, llm=types.SimpleNamespace(models=models[:1], evaluator_models=models[1:]))

    class Client:
        async def generate(self, prompt, **kwargs):
            seen["generate"].append((prompt, kwargs, os.environ.get("COPILOT_ALLOW_ALL")))
            canary = Path(os.environ[proposer.FOLDER_VARIABLE]) / "canary.txt"
            return canary.read_text(encoding="utf-8") if seen.get("model_reads") else "CANNOT_READ"

    class OpenEvolve:
        def __init__(self, **kwargs):
            seen["controllers"].append(kwargs)

        async def run(self, iterations, target_score):
            seen["run"] = (iterations, target_score)
            return types.SimpleNamespace(metrics={"combined_score": target_score})

    def from_yaml(path):
        seen["config"] = Path(path)
        return config

    package = types.ModuleType("openevolve")
    config_module, controller_module = types.ModuleType("openevolve.config"), types.ModuleType("openevolve.controller")
    config_module.Config = types.SimpleNamespace(from_yaml=from_yaml)
    controller_module.OpenEvolve = OpenEvolve
    for name, module in [("openevolve", package), ("openevolve.config", config_module),
                         ("openevolve.controller", controller_module)]:
        monkeypatch.setitem(sys.modules, name, module)
    monkeypatch.setattr(run_pilot.shutil, "which", lambda name: f"/stand-in/{name}")
    monkeypatch.setattr(proposer, "init_isolated_copilot", lambda model_cfg: Client())
    monkeypatch.setenv("COPILOT_ALLOW_ALL", "true")
    monkeypatch.delenv(proposer.FOLDER_VARIABLE, raising=False)
    seen["models"] = models
    return seen


def test_the_runner_isolates_the_proposer_checks_it_then_runs_to_the_target(outside, stand_in_openevolve):
    seen = stand_in_openevolve
    assert run_pilot.main(["--iterations", "3"]) == 0
    folder = Path.cwd() / "proposer"
    assert seen["config"] == FOLDER / "config.yaml"
    assert all(model.init_client is proposer.init_isolated_copilot for model in seen["models"])
    assert os.environ[proposer.FOLDER_VARIABLE] == str(folder) and "COPILOT_ALLOW_ALL" not in os.environ
    (prompt, kwargs, allow_all), = seen["generate"]
    assert prompt == proposer.PREFLIGHT_PROMPT and allow_all is None
    assert kwargs == {"system_message": "", "max_ai_credits": proposer.PREFLIGHT_CREDITS}
    assert folder.is_dir() and not any(folder.iterdir()), "the canary must be gone before the run"
    controller, = seen["controllers"]
    assert controller["output_dir"] == str(Path.cwd() / "openevolve_output")
    assert controller["initial_program_path"] == str(INITIAL)
    assert seen["run"] == (3, adapter.target_score())


def test_the_runner_does_not_start_when_the_model_can_read_a_file(outside, stand_in_openevolve):
    stand_in_openevolve["model_reads"] = True
    with pytest.raises(proposer.ProposerCanRead):
        run_pilot.main([])
    assert stand_in_openevolve["controllers"] == []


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
