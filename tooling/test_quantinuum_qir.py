"""Quantinuum rejects the Toffoli instruction, so what is sent there spells each one out (#337).

Quantinuum's compiler stopped accepting `__quantum__qis__ccx__body` between 2026-09-02 and
2026-12-11, and nine of the twenty hardware kernels emit it. tooling/quantinuum_qir.py writes
each call in a Quantinuum payload out as seven T or T-adjoint, six CNOT and two H. These tests
hold what makes that safe: nothing sent to Quantinuum contains a Toffoli, the circuit is the
Toffoli exactly, phase included, and every rewritten payload has the output distribution of the
QIR it was made from.
"""

from __future__ import annotations

import functools
import json
import math
import re
import shutil
import struct
import sys
import types
import uuid
from collections import Counter, defaultdict
from pathlib import Path

import jsonschema
import numpy as np
import pytest
from qdk import qsharp

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "tooling"))

import submit_one_kernel  # noqa: E402
from tooling.quantinuum_qir import (  # noqa: E402
    CCX,
    TOFFOLI,
    for_target,
    replace_toffolis,
    split_arguments,
)
from tooling.quantum_provenance import qir_sha256  # noqa: E402

KERNELS = sorted(REPO.glob("problems/*/qsharp/HardwareKernel.qs")) + sorted(
    REPO.glob("problems/archived/*/qsharp/HardwareKernel.qs")
)
QUANTINUUM = "quantinuum.sim.h2-1sc"

# The kernels whose Quantinuum QIR has a Toffoli, as compiled by qdk 1.31.0 on 2026-12-13.
WITH_TOFFOLIS = {
    "03_qae_risk": 30,
    "04_linear_solvers": 28,
    "06_high_frequency_trading": 1,
    "09_factorization": 5,
    "10_post_quantum_cryptography": 2,
    "11_quantum_machine_learning": 2,
    "13_climate_modeling": 28,
    "15_database_search": 18,
    "18_photovoltaics": 6,
}


def kernel(problem_id: str) -> Path:
    return submit_one_kernel.find_kernel(problem_id)


@functools.cache
def compiled(problem_id: str):
    """The QIR a Quantinuum submission compiles, before anything is rewritten."""
    return submit_one_kernel.compile_kernel(kernel(problem_id), QUANTINUUM)


# --- the circuit is the Toffoli --------------------------------------------------------------

H = np.array([[1, 1], [1, -1]]) / math.sqrt(2)
T = np.diag([1, np.exp(1j * math.pi / 4)])
ROLE = {"a": 0, "b": 1, "c": 2}

# A Toffoli up to a relative phase (Margolus): it maps every basis state as the Toffoli does,
# but gives |101> a sign of -1. A check that compared basis-state outputs only would pass it.
RELATIVE_PHASE_TOFFOLI = (
    ("ry", "c", math.pi / 4), ("cx", "b", "c"), ("ry", "c", math.pi / 4), ("cx", "a", "c"),
    ("ry", "c", -math.pi / 4), ("cx", "b", "c"), ("ry", "c", -math.pi / 4),
)


def on_qubit(matrix: np.ndarray, qubit: int) -> np.ndarray:
    """A one-qubit gate on three qubits, a being the most significant as in DumpMachine."""
    factors = [np.eye(2)] * 3
    factors[qubit] = matrix
    return np.kron(np.kron(factors[0], factors[1]), factors[2])


def cnot(control: int, target: int) -> np.ndarray:
    matrix = np.zeros((8, 8))
    for index in range(8):
        bits = [(index >> (2 - q)) & 1 for q in range(3)]
        bits[target] ^= bits[control]
        matrix[4 * bits[0] + 2 * bits[1] + bits[2], index] = 1
    return matrix


def unitary(gates) -> np.ndarray:
    total = np.eye(8, dtype=complex)
    for name, *on in gates:
        if name == "cx":
            gate = cnot(ROLE[on[0]], ROLE[on[1]])
        elif name == "ry":
            half = on[1] / 2
            gate = on_qubit(np.array([[math.cos(half), -math.sin(half)],
                                      [math.sin(half), math.cos(half)]]), ROLE[on[0]])
        else:
            gate = on_qubit({"h": H, "t": T, "t_adj": T.conj().T}[name], ROLE[on[0]])
        total = gate @ total
    return total


TOFFOLI_MATRIX = np.eye(8)[[0, 1, 2, 3, 4, 5, 7, 6]]


def test_the_circuit_is_the_toffoli_exactly():
    """The whole unitary, global phase included, and only gates Quantinuum accepts."""
    assert np.allclose(unitary(TOFFOLI), TOFFOLI_MATRIX, rtol=0, atol=1e-12)
    assert Counter(name for name, *_ in TOFFOLI) == {"t": 4, "t_adj": 3, "cx": 6, "h": 2}


def as_qsharp(gates) -> str:
    statements = []
    for name, *on in gates:
        if name == "cx":
            statements.append(f"CNOT({on[0]}, {on[1]});")
        elif name == "ry":
            statements.append(f"Ry({on[1]!r}, {on[0]});")
        else:
            statements.append({"h": "H", "t": "T", "t_adj": "Adjoint T"}[name] + f"({on[0]});")
    return " ".join(statements)


BASIS_INPUTS = [
    " ".join(f"X({q});" for q, bit in zip("abc", f"{index:03b}") if bit == "1")
    for index in range(8)
]
# Each puts weight on all eight basis states with differing phases, so a phase error shows.
SUPERPOSED_INPUTS = [
    "Ry(0.7, a); Ry(1.9, b); Ry(2.6, c); Rz(0.4, a); Rz(-1.1, b); Rz(2.3, c);",
    "H(a); H(b); H(c); T(a); S(b); Rz(1.3, c); CNOT(a, b); Ry(0.9, c); CNOT(c, a);",
    "Ry(1.2, a); Ry(0.5, c); CNOT(a, b); Ry(0.6, b); Rz(2.1, b); CNOT(b, c); Ry(2.2, c); Rx(0.8, a);",
]


def simulated(prepare: str, then: str) -> np.ndarray:
    """The QDK simulator's state of three qubits after `prepare` and then `then`."""
    dump = qsharp.run(
        "{ use (a, b, c) = (Qubit(), Qubit(), Qubit()); "
        f"{prepare} {then} Std.Diagnostics.DumpMachine(); ResetAll([a, b, c]); }}",
        shots=1, save_events=True,
    )[0]["dumps"][0]
    return np.asarray(dump.as_dense_state())


def matches_the_toffoli(gates) -> tuple[bool, bool]:
    """Whether `gates` gives CCNOT's measurement outcomes on the basis inputs, and whether it
    gives CCNOT's amplitudes on every input, as the QDK simulator computes them."""
    circuit = as_qsharp(gates)
    outcomes = amplitudes = True
    qsharp.init()
    for prepare in BASIS_INPUTS + SUPERPOSED_INPUTS:
        got, want = simulated(prepare, circuit), simulated(prepare, "CCNOT(a, b, c);")
        if prepare in BASIS_INPUTS:
            outcomes &= bool(np.allclose(np.abs(got) ** 2, np.abs(want) ** 2, rtol=0, atol=1e-12))
        amplitudes &= bool(np.allclose(got, want, rtol=0, atol=1e-12))
    return outcomes, amplitudes


def test_the_superposed_inputs_cover_every_basis_state_with_distinct_phases():
    qsharp.init()
    for prepare in SUPERPOSED_INPUTS:
        state = simulated(prepare, "")
        assert np.min(np.abs(state)) > 0.02, prepare
        assert len({round(float(np.angle(x)), 6) for x in state}) >= 4, prepare


def test_the_qdk_simulator_finds_the_circuit_equal_to_ccnot_on_every_input():
    assert matches_the_toffoli(TOFFOLI) == (True, True)


def test_a_toffoli_up_to_a_relative_phase_fails_the_same_check():
    """Shows the check above sees phases: this circuit gets every basis state right."""
    assert not np.allclose(unitary(RELATIVE_PHASE_TOFFOLI), TOFFOLI_MATRIX, rtol=0, atol=1e-12)
    assert matches_the_toffoli(RELATIVE_PHASE_TOFFOLI) == (True, False)


# --- nothing sent to Quantinuum contains a Toffoli -------------------------------------------

def fake_quantinuum(monkeypatch, problem_id: str) -> dict:
    """Stand in for azure.identity and qdk.azure; returns what submit_one_kernel submits."""
    seen: dict = {}

    class Target:
        name = QUANTINUUM

        def submit(self, qir, name, shots):
            seen["qir"] = qir
            return types.SimpleNamespace(details=types.SimpleNamespace(id="job-1"))

    class Workspace:
        def __init__(self, resource_id, location, credential):
            pass

        def get_targets(self, name=None):
            return Target() if name == QUANTINUUM else [Target()]

    fake_qdk_azure = types.ModuleType("qdk.azure")
    fake_qdk_azure.Workspace = Workspace
    fake_identity = types.ModuleType("azure.identity")
    fake_identity.AzureCliCredential = lambda **kwargs: kwargs
    monkeypatch.setitem(sys.modules, "qdk.azure", fake_qdk_azure)
    monkeypatch.setitem(sys.modules, "azure.identity", fake_identity)
    monkeypatch.setattr(sys, "argv", ["submit_one_kernel.py", problem_id, QUANTINUUM, "--no-wait"])
    return seen


@pytest.mark.parametrize("path", KERNELS, ids=[k.parts[-3] for k in KERNELS])
def test_no_quantinuum_submission_contains_a_toffoli(path, monkeypatch, capsys):
    """Every kernel, through submit_one_kernel.py: the bytes the SDK would send."""
    seen = fake_quantinuum(monkeypatch, path.parts[-3])

    assert submit_one_kernel.main() == 0
    sent = seen["qir"]._repr_qir_().decode("utf-8")
    assert "__quantum__qis__" in sent
    assert CCX not in sent


def test_the_kernels_with_toffolis_are_the_ones_listed():
    """If a kernel gains or loses a Toffoli, WITH_TOFFOLIS and the tests below follow it."""
    found = {}
    for path in KERNELS:
        count = str(compiled(path.parts[-3])[1]).count(f"call void @{CCX}(")
        if count:
            found[path.parts[-3]] = count
    assert found == WITH_TOFFOLIS


def test_other_targets_get_the_compiled_qir_itself():
    _, qir = compiled("15_database_search")
    for target in ("rigetti.sim.qvm", "ionq.simulator", "local", None):
        assert for_target(qir, target) == (qir, 0)


def test_the_payload_declares_every_function_it_calls_once():
    for problem_id, count in WITH_TOFFOLIS.items():
        payload, rewritten = for_target(compiled(problem_id)[1], QUANTINUUM)
        text = str(payload)
        called = set(re.findall(r"call void @(\w+)\(", text))
        declared = Counter(re.findall(r"^declare void @(\w+)\(", text, re.MULTILINE))
        assert rewritten == count
        assert called == set(declared), problem_id
        assert set(declared.values()) == {1}, problem_id


def test_opaque_pointers_are_rewritten_with_their_own_type():
    module = (
        "define i64 @ENTRYPOINT__main() #0 {\nblock_0:\n"
        "  call void @__quantum__qis__ccx__body(ptr null, ptr inttoptr (i64 1 to ptr), "
        "ptr inttoptr (i64 2 to ptr))\n  ret i64 0\n}\n\n"
        "declare void @__quantum__qis__ccx__body(ptr, ptr, ptr)\n"
    )

    text, count = replace_toffolis(module)

    assert count == 1 and CCX not in text
    assert "declare void @__quantum__qis__cx__body(ptr, ptr)" in text
    assert "call void @__quantum__qis__t__adj(ptr inttoptr (i64 2 to ptr))" in text
    assert "call void @__quantum__qis__t__body(ptr null)" in text


def test_a_toffoli_it_cannot_parse_is_an_error_not_a_payload():
    module = "  tail call void @__quantum__qis__ccx__body(ptr null, ptr null, ptr null)\n"

    with pytest.raises(ValueError):
        replace_toffolis(module)


# --- every rewritten payload has the distribution of the QIR it was made from ----------------

ONE_QUBIT = {
    ("h", "body"): H,
    ("x", "body"): np.array([[0, 1], [1, 0]]),
    ("y", "body"): np.array([[0, -1j], [1j, 0]]),
    ("z", "body"): np.diag([1, -1]),
    ("s", "body"): np.diag([1, 1j]),
    ("s", "adj"): np.diag([1, -1j]),
    ("t", "body"): T,
    ("t", "adj"): T.conj().T,
}


def rotation(axis: str, theta: float) -> np.ndarray:
    c, s = math.cos(theta / 2), math.sin(theta / 2)
    return {
        "x": np.array([[c, -1j * s], [-1j * s, c]]),
        "y": np.array([[c, -s], [s, c]]),
        "z": np.diag([complex(c, -s), complex(c, s)]),
    }[axis]


def pointer(argument: str) -> int:
    if argument.endswith(" null"):
        return 0
    return int(re.search(r"inttoptr \(i64 (\d+) to", argument)[1])


def angle(argument: str) -> float:
    value = argument.split()[-1]
    if value.lower().startswith("0x"):
        return struct.unpack(">d", bytes.fromhex(value[2:]))[0]
    return float(value)


def apply(state: np.ndarray, matrix: np.ndarray, qubits: list[int]) -> np.ndarray:
    moved = np.moveaxis(state, qubits, list(range(len(qubits))))
    out = (matrix @ moved.reshape(2 ** len(qubits), -1)).reshape(moved.shape)
    return np.moveaxis(out, list(range(len(qubits))), qubits)


def exact_distribution(ll: str) -> dict[str, float]:
    """The exact distribution of the results a QIR module records, by state vector.

    Covers the straight-line Adaptive_RI modules these kernels compile to: gates, measurements
    and resets with no branching. Anything else raises, so a module it cannot follow fails
    instead of passing on a partial reading.
    """
    qubits = int(re.search(r'"required_num_qubits"="(\d+)"', ll)[1])
    body = ll[ll.index("define "):]
    body = body[body.index("{") + 1:body.index("\n}")]
    branches = [(np.eye(1, 2 ** qubits, dtype=complex).reshape([2] * qubits), {})]
    recorded: list[int] = []
    swap = np.eye(4)[[0, 2, 1, 3]]
    for line in (raw.strip() for raw in body.splitlines()):
        if not line or line.endswith(":") or line == "ret i64 0":
            continue
        match = re.fullmatch(r"call void @(\w+)\((.*)\)", line)
        if not match:
            raise NotImplementedError(line)
        function = match[1].removeprefix("__quantum__")
        arguments = split_arguments(match[2])
        if function in ("rt__initialize", "rt__array_record_output"):
            continue
        if function == "rt__result_record_output":
            recorded.append(pointer(arguments[0]))
            continue
        gate, variant = function.removeprefix("qis__").rsplit("__", 1)
        measured = None
        if (gate, variant) in ONE_QUBIT:
            branches = [(apply(s, ONE_QUBIT[gate, variant], [pointer(arguments[0])]), r)
                        for s, r in branches]
        elif gate in ("rx", "ry", "rz"):
            matrix = rotation(gate[1], angle(arguments[0]))
            branches = [(apply(s, matrix, [pointer(arguments[1])]), r) for s, r in branches]
        elif gate in ("cx", "cy", "cz", "swap", "ccx"):
            on = [pointer(a) for a in arguments]
            if gate == "swap":
                matrix = swap
            else:
                target = ONE_QUBIT[gate[-1], "body"]
                matrix = np.eye(2 ** len(on), dtype=complex)
                matrix[-2:, -2:] = target
            branches = [(apply(s, matrix, on), r) for s, r in branches]
        elif gate in ("m", "mz", "mresetz", "reset"):
            measured = pointer(arguments[0])
            result = pointer(arguments[1]) if gate != "reset" else None
            resets = gate in ("mresetz", "reset")
        else:
            raise NotImplementedError(line)
        if measured is None:
            continue
        split = []
        for state, results in branches:
            for bit in (0, 1):
                part = np.zeros_like(state)
                index = [slice(None)] * qubits
                index[measured] = bit
                part[tuple(index)] = state[tuple(index)]
                if np.vdot(part, part).real < 1e-15:
                    continue
                if bit and resets:
                    part = apply(part, ONE_QUBIT["x", "body"], [measured])
                split.append((part, results if result is None else {**results, result: bit}))
        branches = split
    distribution: dict[str, float] = defaultdict(float)
    for state, results in branches:
        distribution["".join(str(results[r]) for r in recorded)] += np.vdot(state, state).real
    assert abs(sum(distribution.values()) - 1) < 1e-9
    return dict(distribution)


def sampled(problem_id: str, shots: int) -> Counter:
    qsharp.init(target_profile=qsharp.TargetProfile.Adaptive_RI)
    qsharp.eval(kernel(problem_id).read_text(encoding="utf-8"))
    return Counter(
        "".join("1" if str(r) == "One" else "0" for r in (shot if isinstance(shot, list) else [shot]))
        for shot in qsharp.run(f"{compiled(problem_id)[0]}()", shots=shots)
    )


@pytest.mark.parametrize("problem_id", sorted(WITH_TOFFOLIS))
def test_the_payload_has_the_exact_distribution_of_the_compiled_qir(problem_id):
    qir = compiled(problem_id)[1]
    payload, rewritten = for_target(qir, QUANTINUUM)
    assert rewritten == WITH_TOFFOLIS[problem_id]

    before, after = exact_distribution(str(qir)), exact_distribution(str(payload))

    assert set(before) == set(after)
    assert max(abs(before[k] - after[k]) for k in before) < 1e-10


TVD_BOUND = 0.08


@pytest.mark.parametrize("problem_id", sorted(WITH_TOFFOLIS))
def test_the_exact_distribution_is_what_the_qdk_simulator_samples(problem_id):
    """Holds the interpreter above to the QDK, so agreeing with itself is not all it shows.

    With k outcomes and N shots, the expected total variation distance of a correct reading
    is at most 0.5 * sqrt(k / N), and McDiarmid's inequality puts the chance of exceeding that
    by t below exp(-2 N t^2). The shots keep that chance under 1e-5 for the bound used here.
    """
    exact = exact_distribution(str(compiled(problem_id)[1]))
    outcomes = 2 ** len(next(iter(exact)))
    shots = 2000 if outcomes <= 4 else 4000
    margin = TVD_BOUND - 0.5 * math.sqrt(outcomes / shots)
    assert math.exp(-2 * shots * margin**2) < 1e-5

    counts = sampled(problem_id, shots)

    tvd = 0.5 * sum(abs(counts.get(k, 0) / shots - exact.get(k, 0.0)) for k in set(counts) | set(exact))
    assert tvd < TVD_BOUND, (problem_id, tvd)


# --- run_simulator_matrix.py submits the same payload and records both hashes ----------------

@pytest.fixture
def private_dir():
    # run_simulator_matrix prints its output paths relative to the repository.
    path = REPO / ".azure" / f"pytest-{uuid.uuid4().hex}"
    yield path
    shutil.rmtree(path, ignore_errors=True)


def test_the_simulator_matrix_sends_the_payload_and_records_both_hashes(monkeypatch, private_dir):
    from tooling import run_simulator_matrix as matrix

    sent = []

    class Job:
        details = types.SimpleNamespace(id="job-1")

        def wait_until_completed(self, timeout_secs):
            pass

        def get_results(self):
            return {"[0, 0, 0, 0]": 1.0}

    class Target:
        def submit(self, qir, name, shots):
            sent.append(qir)
            return Job()

    class Workspace:
        def __init__(self, resource_id, location, credential):
            pass

        def get_targets(self, name):
            return Target()

    fake_qdk_azure = types.ModuleType("qdk.azure")
    fake_qdk_azure.Workspace = Workspace
    fake_identity = types.ModuleType("azure.identity")
    fake_identity.AzureCliCredential = lambda **kwargs: kwargs
    monkeypatch.setitem(sys.modules, "qdk.azure", fake_qdk_azure)
    monkeypatch.setitem(sys.modules, "azure.identity", fake_identity)
    monkeypatch.setattr(matrix, "MATRIX_PATH", private_dir / "simulatorMatrix.json")
    monkeypatch.setattr(matrix, "PROVENANCE_PATH", private_dir / "job-provenance.json")
    monkeypatch.setattr(sys, "argv", ["run_simulator_matrix.py", "--targets", QUANTINUUM,
                                      "--problems", "15_database_search"])

    assert matrix.main() == 0

    qir = compiled("15_database_search")[1]
    assert len(sent) == 1 and CCX not in sent[0]._repr_qir_().decode("utf-8")
    job = json.loads((private_dir / "job-provenance.json").read_text(encoding="utf-8"))["jobs"][0]
    assert job["qir_sha256"] == job["input_sha256"] == qir_sha256(sent[0])
    assert job["compiled_qir_sha256"] == qir_sha256(qir) != job["qir_sha256"]
    schema = json.loads((REPO / "tooling" / "schema" / "quantum_run_provenance.json").read_text(encoding="utf-8"))
    jsonschema.validate(job, schema)
    public = json.loads((private_dir / "simulatorMatrix.json").read_text(encoding="utf-8"))["records"][0]
    assert public["compiled_qir_sha256"] == job["compiled_qir_sha256"] and "job_id" not in public
