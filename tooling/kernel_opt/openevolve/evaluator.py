"""OpenEvolve's evaluator for the controlled-increment task: the loop's check, and nothing more.

OpenEvolve 0.4.1 calls `evaluate(program_path)` with the Q# file a model proposed. This copies it
into a Q# project of its own and runs `tooling.kernel_opt.evaluate.evaluate`, the loop check, at
every width of the task, smallest first, stopping at the first width that rejects it: on every
input at the widths below the scoring width, and on the task's loop_k inputs at the scoring width.
The metrics are what OpenEvolve ranks and maps candidates by, and the feedback artifact is all the
model is told: whether the candidate was accepted, why not when it was not, and its counts. Neither
carries the reference, the evaluator's code or anything from a held-out check, which this module
never runs: a loop pass ranks a candidate and is never recorded (tooling/kernel_opt/record.py).

combined_score, the fitness OpenEvolve maximises, is the T x Q of this repository's kernel at the
scoring width, as certified in docs/estimates/certified-kernels.json, divided by the candidate's:
1.0 for the starting program, above 1 for a cheaper accepted candidate, 0.0 for a rejected one.
toffoli and qubits are the MAP-Elites feature dimensions, which OpenEvolve requires in every
result, so a rejected candidate carries them as 0.0.

The model must have no way to read the reference, the evaluator or the attempts log. run_pilot.py
runs it with its tools and MCP servers denied, in an empty folder, after checking that it cannot
read a file (proposer.py). `evaluate` refuses to run unless run_pilot.py started the run, and
inside the repository.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
from functools import lru_cache
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tooling.kernel_opt import evaluate as kernel_evaluate  # noqa: E402
from tooling.kernel_opt import record  # noqa: E402
from tooling.kernel_opt.openevolve import proposer  # noqa: E402
from tooling.kernel_opt.task import Task  # noqa: E402

TASK = Task.load("controlled_increment")
# Seconds a check at one width may take. The slowest, 1,000 inputs at n = 16, takes seconds;
# config.yaml gives OpenEvolve's own timeout room for a candidate that never halts at one width.
CHECK_TIMEOUT = 120.0
FEEDBACK_LIMIT = 2000


class InsideRepository(RuntimeError):
    """OpenEvolve was started inside this repository."""


class NotIsolated(RuntimeError):
    """OpenEvolve was started some other way than run_pilot.py, which isolates the proposer."""


def evaluate(program_path: str):
    """OpenEvolve's entry point: the metrics and the feedback, as an EvaluationResult."""
    from openevolve.evaluation_result import EvaluationResult

    metrics, artifacts = score(program_path)
    return EvaluationResult(metrics=metrics, artifacts=artifacts)


def score(program_path: str | Path) -> tuple[dict[str, float], dict[str, str]]:
    """The metrics and the feedback for one proposed program."""
    refuse_inside_repository()
    refuse_unless_isolated()
    starting = starting_tq()
    with tempfile.TemporaryDirectory(prefix="kernel-opt-candidate-") as scratch:
        project = Path(scratch)
        (project / "src").mkdir()
        (project / "qsharp.json").write_text("{}\n", encoding="utf-8")
        shutil.copyfile(program_path, project / "src" / "Main.qs")
        for width in TASK.widths:
            spec = TASK.spec(TASK.candidate_operation, width)
            if width in TASK.checked_widths:
                # Every input, as the feedback says. The task's loop_k samples at the scoring width.
                spec = TASK.spec(TASK.candidate_operation, width, loop_k=spec.domain_size)
            result = kernel_evaluate.evaluate(project, spec, timeout=CHECK_TIMEOUT)
            if not result.accepted:
                metrics = {"combined_score": 0.0, "toffoli": 0.0, "qubits": 0.0, "tq": 0.0, "accepted": 0.0}
                return metrics, {"feedback": f"Rejected at n = {width}: {result.reason}"[:FEEDBACK_LIMIT]}
    checked = TASK.checked_widths
    metrics = {"combined_score": starting / result.tq if result.tq else 0.0, "toffoli": float(result.toffoli),
               "qubits": float(result.qubits), "tq": float(result.tq), "accepted": 1.0}
    feedback = (f"Accepted by the loop check: right on every input at n = {checked[0]} to {checked[-1]}, and on "
                f"{result.verification['k']} inputs drawn at n = {TASK.target_width}. At n = {TASK.target_width}: "
                f"T = {result.toffoli} Toffoli gates, Q = {result.qubits} qubits, T x Q = {result.tq}. The starting "
                f"program has T x Q = {starting}.")
    return metrics, {"feedback": feedback}


def refuse_unless_isolated() -> None:
    """openevolve-run on its own leaves the model its read-only tools; run_pilot.py takes them away
    and marks the run by naming the proposer's folder. Without that, the first evaluation, which
    OpenEvolve makes before it calls a model, stops the run."""
    folder = os.environ.get(proposer.FOLDER_VARIABLE)
    if not folder or not Path(folder).is_dir():
        raise NotIsolated("Start the pilot with tooling/kernel_opt/openevolve/run_pilot.py, which denies the model "
                          "its tools before any call. openevolve-run on its own leaves it able to read files.")


def refuse_inside_repository() -> None:
    here = Path.cwd().resolve()
    if here == REPO_ROOT or REPO_ROOT in here.parents:
        raise InsideRepository(
            f"OpenEvolve is running in {here}, inside the repository. Start it from an empty folder outside "
            f"{REPO_ROOT} with run_pilot.py: the model must have no way to read the reference, the evaluator "
            f"or the attempts log. See tooling/kernel_opt/openevolve/README.md.")


@lru_cache(maxsize=1)
def starting_tq() -> int:
    """T x Q of this repository's kernel at the scoring width, from the certified record."""
    return min(_recorded_tq("repository-baseline"))


def target_score() -> float:
    """The combined_score at which a candidate's T x Q equals the cheapest published baseline's.
    OpenEvolve's --target-score stops a run when a candidate reaches it."""
    return starting_tq() / min(_recorded_tq("published-baseline"))


def _recorded_tq(role: str) -> list[int]:
    recorded = json.loads(record.RESULTS.read_text(encoding="utf-8"))
    found = [result["tq"] for task in recorded["tasks"] if task["id"] == TASK.id
             for entry in task["entries"] if entry["role"] == role
             for result in entry["results"] if result["width"] == TASK.target_width]
    if not found:
        raise LookupError(f"{record.RESULTS} certifies no {role} for {TASK.id} at n = {TASK.target_width}")
    return found


if __name__ == "__main__":
    if sys.argv[1:] != ["--target-score"]:
        sys.exit("usage: python evaluator.py --target-score")
    print(repr(target_score()))
