"""Hardware profiles must share one execution, but concurrent generations must not.

The interpreter is a thread-bound object: used from another thread it panics ("Interpreter
is unsendable, but sent to another thread"). The API serves requests on a thread pool, so
two generations at once crashed in 6 of 6 trials on 2026-09-25, each program compiled by
one thread and estimated by the other. Uses only the public API, so it runs unchanged
against older versions of the generator.
"""

from __future__ import annotations

import sys
import threading
from pathlib import Path
from unittest.mock import Mock

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

pytest.importorskip("qdk.qsharp")

from qdk.qre import Trace  # noqa: E402
from qdk.qre.application import QSharpApplication  # noqa: E402

from agents.code_generator import generate  # noqa: E402
from agents.code_generator.generate import QSharpCodeGenerator  # noqa: E402


def _program(width: int | str) -> str:
    return f"""import Std.Math.*;
operation Main() : Result[] {{
    use qs = Qubit[{width}];
    for _ in 1..300 {{
        for q in qs {{
            Rz(0.1, q);
            H(q);
        }}
    }}
    return MResetEachZ(qs);
}}
"""


def test_all_profiles_estimate_the_same_execution(monkeypatch):
    """Compare a variable-width invocation with a fixed circuit of the width actually drawn."""
    widths: list[int] = []
    get_trace = QSharpApplication.get_trace

    def record_trace(self, parameters: None = None) -> Trace:
        trace = get_trace(self, parameters)
        widths.append(trace.total_qubits)
        return trace

    monkeypatch.setattr(QSharpApplication, "get_trace", record_trace)
    estimate = Mock(wraps=generate.estimate_summary)
    monkeypatch.setattr(generate, "estimate_summary", estimate)
    gen = QSharpCodeGenerator.__new__(QSharpCodeGenerator)
    source = _program("Std.Random.DrawRandomInt(2, 8)")
    result = gen.compile_and_estimate(source, multi_profile=True)
    assert "estimate_error" not in result, result
    width = result["num_qubits"]

    assert widths == [width]
    assert estimate.call_count == len(result["pareto_table"])
    assert 2 <= width <= 8
    assert result == gen.compile_and_estimate(_program(width), multi_profile=True)
    rows = result["pareto_table"]
    assert rows and all(row["num_qubits"] == width and row["rotation_count"] == 300 * width
                        for row in rows)
    default = next(row for row in rows if row["qubit_tech"] == generate.DEFAULT_QUBIT_MODEL
                   and row["qec_scheme"] == generate.DEFAULT_QEC_SCHEME)
    for field in ("physical_qubits", "runtime_ns", "logical_qubits", "logical_depth"):
        assert default[field] == result[field]


def test_failed_default_is_not_retried_or_substituted_in_the_sweep(monkeypatch):
    gen = QSharpCodeGenerator.__new__(QSharpCodeGenerator)
    gen.PARETO_MODELS = tuple(reversed(gen.PARETO_MODELS))
    estimate = generate.estimate_summary
    calls: list[tuple[str, str]] = []
    default = (generate.DEFAULT_QUBIT_MODEL, generate.DEFAULT_QEC_SCHEME)

    def fail_once(program, model, qec):
        calls.append((model, qec))
        if (model, qec) == default and calls.count(default) == 1:
            raise ValueError("no feasible configuration")
        return estimate(program, model, qec)

    monkeypatch.setattr(generate, "estimate_summary", fail_once)
    result = gen.compile_and_estimate(_program(3), multi_profile=True)
    rows = result["pareto_table"]
    expected = [(model.name, qec) for model, qec, _ in generate.iter_model_configs(gen.PARETO_MODELS)]
    assert [(row["qubit_tech"], row["qec_scheme"]) for row in rows] == expected
    assert sorted(calls) == sorted(expected)
    assert result["num_qubits"] == 3 and "physical_qubits" not in result
    for row, profile in zip(rows, expected):
        if profile == default:
            assert row["error"] == result["estimate_error"] == "no feasible configuration"
        else:
            assert row["physical_qubits"] > 0 and row["num_qubits"] == 3


def test_two_generations_at_once_each_estimate_their_own_program():
    gen = QSharpCodeGenerator.__new__(QSharpCodeGenerator)
    programs = {"narrow": _program(3), "wide": _program(9)}
    alone = {name: gen.compile_and_estimate(src)["physical_qubits"] for name, src in programs.items()}
    assert alone["narrow"] != alone["wide"]

    for _ in range(3):
        results: dict[str, dict] = {}

        def run(name: str) -> None:
            try:
                results[name] = gen.compile_and_estimate(programs[name], multi_profile=True)
            except BaseException as e:  # noqa: BLE001 - a Rust panic arrives as BaseException
                results[name] = {"crash": f"{type(e).__name__}: {str(e)[:120]}"}

        threads = [threading.Thread(target=run, args=(name,)) for name in programs]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        for name in programs:
            result = results[name]
            assert "crash" not in result, result
            assert result["physical_qubits"] == alone[name], (name, result.get("physical_qubits"))
            assert not [row["error"] for row in result["pareto_table"] if row.get("error")]
