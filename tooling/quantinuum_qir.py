"""The QIR sent to a Quantinuum target, with each Toffoli written out as Clifford+T.

Quantinuum's compiler stopped accepting `__quantum__qis__ccx__body` between 2026-09-02 and
2026-12-11: the Grover kernel passed the `h2-1sc` syntax checker on the first date and failed
with "Encountered Unexpected Instruction" on the second (#337). It still accepts h, cx, t and
t_adj, and the QDK emits ccx for a doubly controlled X, in 1.35.0 as in the pinned 1.31.0.

So each ccx call in a payload for Quantinuum becomes the circuit in TOFFOLI, which equals the
Toffoli exactly, phase included. Kernels, estimates and circuit diagrams keep the Toffoli; only
the payload changes, so a run's provenance records both hashes. Stdlib only.
"""

from __future__ import annotations

import re
from typing import Any

CCX = "__quantum__qis__ccx__body"

# The ccx gate of OpenQASM 2.0's qelib1.inc: controls a and b, target c. Seven T or T-adjoint,
# six CNOT and two H. test_quantinuum_qir.py checks that it is the Toffoli exactly.
TOFFOLI = (
    ("h", "c"),
    ("cx", "b", "c"),
    ("t_adj", "c"),
    ("cx", "a", "c"),
    ("t", "c"),
    ("cx", "b", "c"),
    ("t_adj", "c"),
    ("cx", "a", "c"),
    ("t", "b"),
    ("t", "c"),
    ("h", "c"),
    ("cx", "a", "b"),
    ("t", "a"),
    ("t_adj", "b"),
    ("cx", "a", "b"),
)

QIS = {
    "h": "__quantum__qis__h__body",
    "cx": "__quantum__qis__cx__body",
    "t": "__quantum__qis__t__body",
    "t_adj": "__quantum__qis__t__adj",
}

_CALL = re.compile(rf"^(?P<indent>[ \t]*)call void @{CCX}\((?P<args>.*)\)[ \t]*$", re.MULTILINE)
_DECLARATION = re.compile(rf"^declare void @{CCX}\((?P<qubit>[^,]+),.*$", re.MULTILINE)


def split_arguments(text: str) -> list[str]:
    """Split a call's argument list at the commas outside parentheses and brackets."""
    parts, depth, start = [], 0, 0
    for i, char in enumerate(text):
        if char in "([":
            depth += 1
        elif char in ")]":
            depth -= 1
        elif char == "," and depth == 0:
            parts.append(text[start:i].strip())
            start = i + 1
    parts.append(text[start:].strip())
    return parts


def replace_toffolis(ll: str) -> tuple[str, int]:
    """Return the module with every ccx call written out as TOFFOLI, and how many there were.

    Raises ValueError if a ccx remains, for example a call in a form this does not parse,
    rather than return a payload Quantinuum would reject.
    """
    count = 0

    def expand(match: re.Match) -> str:
        nonlocal count
        count += 1
        qubits = dict(zip("abc", split_arguments(match["args"]), strict=True))
        return "\n".join(
            f"{match['indent']}call void @{QIS[gate]}({', '.join(qubits[q] for q in on)})"
            for gate, *on in TOFFOLI
        )

    out = _CALL.sub(expand, ll)
    declaration = _DECLARATION.search(out)
    if count and declaration:
        qubit = declaration["qubit"].strip()
        signatures = {"h": qubit, "cx": f"{qubit}, {qubit}", "t": qubit, "t_adj": qubit}
        missing = [
            f"declare void @{QIS[gate]}({signature})"
            for gate, signature in signatures.items()
            if not re.search(rf"^declare void @{QIS[gate]}\(", out, re.MULTILINE)
        ]
        out = out[: declaration.start()] + "\n\n".join(missing) + out[declaration.end():]
    if CCX in out:
        raise ValueError(f"{CCX} is still in the module after the rewrite")
    return out, count


def for_target(qir: Any, target_id: str | None) -> tuple[Any, int]:
    """The QIR to submit to `target_id`, and how many Toffolis were rewritten for it.

    `qir` is what `qsharp.compile` returns. Targets other than Quantinuum get it unchanged.
    """
    if not target_id or "quantinuum" not in target_id.lower():
        return qir, 0
    text, count = replace_toffolis(str(qir))
    if not count:
        return qir, 0
    # The same class keeps the protocol azure-quantum submits: _name and _repr_qir_.
    return type(qir)(qir._name, text), count
