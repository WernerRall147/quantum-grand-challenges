# Clean-ancilla ladder: the published baseline of the controlled increment

[`src/Main.qs`](src/Main.qs) adds a coin qubit to an n-qubit position register, mod 2^n, with
the clean-ancilla prefix-AND ladder that Khattar and Gidney describe. It is the published
construction that the [controlled-increment task](../../README.md) compares candidates with.
Its certified counts are in
[`docs/estimates/certified-kernels.json`](../../../../../../docs/estimates/certified-kernels.json).

## How it works

Position bit j, counting from the least significant, flips exactly when the coin and the j bits
below it are all 1. A ladder of Toffoli gates computes the AND of each prefix of (coin, bit 0,
bit 1, ...) on a clean ancilla. Working from the top bit down, a CNOT controlled on the prefix
below each bit flips it, and a Toffoli uncomputes that prefix before the bit it was computed from
changes. The prefix of the coin alone is the coin, so an n-qubit position takes n - 1 ancillas,
2(n - 1) Toffolis and n CNOTs, and Q = 2n with the coin and the register.
`tooling/test_kernel_tasks.py` checks these counts against the record at every certified width.

The register is big-endian, as problem 18's `IncrementSite`: `position[0]` is the most
significant bit.

## What it is not

It is one published construction, chosen because it can be rebuilt exactly from its
description, and it is not the cheapest known in every regime. Khattar and Gidney's own
incrementer, which their abstract gives as 3n Toffolis given log*₂ n clean ancillae, is not
rebuilt here, so no comparison with it is made. Constructions that uncompute an AND with a
measurement are outside the task's circuit model.

## Attribution

The construction is from Tanuj Khattar and Craig Gidney, "Rise of conditionally clean ancillae
for efficient quantum circuit constructions",
[arXiv:2407.17966v2](https://arxiv.org/abs/2407.17966v2) (revised 20 May 2025), in the passage
on computing and consuming every prefix AND: "If we had access to n clean ancilla qubits, one
could build a ladder of n AND/AND† gates such that the i'th ancilla qubit stores the
prefix/suffix AND of first/last i qubits. Then, we can consume each prefix/suffix AND using a
CNOT gate controlled on the i'th ancilla. This gives us a decomposition which uses 2n Toffoli
(or n pairs of AND/AND†) gates to compute/uncompute every prefix/suffix AND and we can consume
them using a single CNOT gate." The AND† gate uncomputes with a measurement, which this task's
circuit model does not allow, so each AND is uncomputed with a Toffoli, as in the paper's count
of 2n. No code was copied: the Q# was written from that description, for the controlled
increment as set out above.
