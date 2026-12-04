"""The controlled-increment task of tooling/kernel_opt: its specification, its register convention and
its baselines.

The register convention is problem 18's: its kernel is right with position[0] the most significant
bit, and wrong with it the least. Certification tests every input at every width of the task, the
scoring width included. A baseline with one wire moved is rejected, each with its first failing
input named. The published baseline costs what its README says, 2(n - 1) Toffolis, n CNOTs and 2n
qubits, and this repository's kernel (n - 1)^2 Toffolis, as the task README says it grows, at every
width the record holds. Problem files are read, never changed: a broken copy is checked instead.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from tooling.kernel_opt.evaluate import Spec, evaluate  # noqa: E402
from tooling.kernel_opt.record import RESULTS  # noqa: E402
from tooling.kernel_opt.task import Task  # noqa: E402
from tooling.verify_reversible import Registers  # noqa: E402

TASK = Task.load("controlled_increment")
PROBLEM_18 = TASK.baseline("problem-18-increment-site")
LADDER = TASK.baseline("clean-ancilla-ladder")


def recorded(entry_id: str) -> list[dict]:
    record = json.loads(RESULTS.read_text(encoding="utf-8"))
    task = next(task for task in record["tasks"] if task["id"] == TASK.id)
    return next(entry for entry in task["entries"] if entry["id"] == entry_id)["results"]


def broken_copy(root: Path, baseline, original: str, moved: str) -> Path:
    source = (TASK.project(baseline) / "src" / "Main.qs").read_text(encoding="utf-8")
    # Exactly once, so that a change to the baseline fails here instead of checking an unbroken copy.
    assert source.count(original) == 1, f"{original!r} is not in {baseline.project} exactly once"
    (root / "src").mkdir(parents=True)
    (root / "qsharp.json").write_text("{}", encoding="utf-8")
    (root / "src" / "Main.qs").write_bytes(source.replace(original, moved).encode("utf-8"))
    return root


def test_certification_tests_every_input_at_every_width():
    for width in TASK.widths:
        spec = TASK.spec(TASK.candidate_operation, width)
        assert spec.domain_size <= max(spec.exhaustive_limit, spec.held_out_k), width
    assert TASK.target_width == 16 and TASK.spec(TASK.candidate_operation, 16).domain_size == 1 << 17


def test_the_reference_adds_the_coin_and_wraps():
    namespace: dict = {}
    exec(TASK.reference.read_text(encoding="utf-8"), namespace)
    width_3 = namespace["width_3"]
    assert width_3({"coin": 1, "position": 7}) == {"position": 0}
    assert width_3({"coin": 1, "position": 5}) == {"position": 6}
    assert width_3({"coin": 0, "position": 5}) == {"position": 5}


@pytest.mark.parametrize("big_endian", [True, False], ids=["big-endian", "little-endian"])
def test_the_register_convention_is_problem_18s(big_endian):
    registers = Registers(inputs={"coin": 1, "position": 3}, outputs={"position": 3}, big_endian=big_endian)
    spec = Spec(task="convention", operation=PROBLEM_18.operation, registers=registers, reference=TASK.reference,
                reference_function="width_3", loop_k=16)
    result = evaluate(TASK.project(PROBLEM_18), spec)
    assert result.accepted is big_endian, result.reason


@pytest.mark.parametrize(
    "baseline, original, moved",
    [(LADDER, "CNOT(prefix[j], bits[j + 1]);", "CNOT(prefix[j], bits[j]);"),
     (PROBLEM_18, "X(position[n - 1]);", "X(position[n - 2]);")],
    ids=["clean-ancilla-ladder", "problem-18-increment-site"],
)
def test_a_baseline_with_one_wire_moved_is_rejected(tmp_path, baseline, original, moved):
    root = broken_copy(tmp_path / "broken", baseline, original, moved)
    result = evaluate(root, TASK.spec(baseline.operation, 4))
    assert not result.accepted and result.verification["method"] == "exhaustive", result.reason
    assert result.verification["failed"] > 0 and "input coin=" in result.reason, result.reason


def test_the_published_baseline_costs_what_its_readme_says():
    results = recorded(LADDER.id)
    assert [result["width"] for result in results] == list(TASK.widths)
    for result in results:
        n = result["width"]
        assert (result["toffoli"], result["qubits"]) == (2 * (n - 1), 2 * n), result
        assert result["gates"] == {"X/ctl1": n, "X/ctl2": 2 * (n - 1)}, result


def test_this_repositorys_kernel_grows_with_the_square_of_the_width():
    for result in recorded(PROBLEM_18.id):
        n = result["width"]
        assert (result["toffoli"], result["qubits"]) == ((n - 1) ** 2, 2 * n - 1), result


def test_at_the_width_problem_18_uses_its_kernel_is_the_cheaper():
    """The task README and its notes say so: the comparison at n = 16 is of constructions."""
    ours, ladder = recorded(PROBLEM_18.id)[0], recorded(LADDER.id)[0]
    assert ours["width"] == ladder["width"] == 2
    assert ours["toffoli"] < ladder["toffoli"] and ours["qubits"] < ladder["qubits"]
