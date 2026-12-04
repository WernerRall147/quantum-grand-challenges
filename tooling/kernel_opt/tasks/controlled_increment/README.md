# Task: controlled increment mod 2^n

The first task of the kernel-optimisation loop planned in #298: add a coin qubit to an n-qubit
position register, mod 2^n. A model proposes rewrites of the kernel,
[`tooling/kernel_opt/evaluate.py`](../../evaluate.py) checks and scores each one, and a
candidate that passes its held-out check at every width is recorded, with the baselines, in
[`docs/estimates/certified-kernels.json`](../../../../docs/estimates/certified-kernels.json).

## The specification

[`task.json`](task.json) owns it:

- **What:** position becomes (position + coin) mod 2^n. The coin is unchanged, and every qubit
  the operation allocates is back in |0> when it is released.
- **Registers:** `coin` (1 qubit) and `position` (n qubits), big-endian, as problem 18's
  `IncrementSite`: `position[0]` is the most significant bit.
- **Candidate contract:** `operation ControlledIncrement(coin : Qubit, position : Qubit[]) : Unit`
  in `src/Main.qs`, called as `Main.ControlledIncrement(coin[0], position)`.
- **Widths:** checked at n = 2 to 10 and scored at n = 16. Certification tests every input at
  every width, the 131,072 at n = 16 included, because the policy's exhaustive limit is 2^17.
- **Circuit model:** X and SWAP gates with any number of controls, and nothing else.
- **Cost model:** T x Q at n = 16, where T counts Toffoli gates in the qdk trace and Q is the
  peak number of qubits, the measure of Gu, Kemeny, Yelin and Lukin (arXiv:2610.22367v1, Eq. 22).
- [`reference.py`](reference.py) is what every entry is checked against.

## Why this kernel

Few kernels in this repository qualify. The evaluator certifies only operations that map basis
states to basis states with X and SWAP gates, which rules out every rotation, phase oracle and
measurement. Problem 18's walk shifts its walker with `IncrementSite` under the Controlled
functor, a cascade of multi-controlled X gates whose Toffoli count grows with the square of the
width once qdk decomposes them into Toffolis (see the record). At the 2 position qubits problem 18
uses it is the cheaper of the two baselines, so the task asks the question at a width where the
construction matters, and says so in its notes.

## Baselines

- **This repository's kernel:** `Controlled Main.IncrementSite([coin[0]], position)` in
  `problems/18_photovoltaics/qsharp`, read where it is. Nothing here edits a file under
  `problems/`. The record holds the SHA-256 of every file that project compiles, so an edit there,
  even to a comment, fails `tooling/test_certified_kernels.py` until the baseline is certified
  again with the command the failure prints, about a minute and a half.
- **Published:** the clean-ancilla prefix-AND ladder of Khattar and Gidney, rebuilt in
  [`baselines/clean_ancilla_ladder`](baselines/clean_ancilla_ladder/README.md), whose README
  gives the attribution.

## Recording an entry

```bash
python -m tooling.kernel_opt.record certify --task controlled_increment --baseline clean-ancilla-ladder
python -m tooling.kernel_opt.record certify --task controlled_increment \
    --candidate tooling/kernel_opt/tasks/controlled_increment/candidates/<id> --id <id> --label "<what it is>"
```

`certify` runs the held-out check at every width. A sampled check is one attempt per candidate,
logged before it runs, and a failed or interrupted attempt bars those sources for good, so certify
only a candidate that has passed the loop; an exhaustive check that passed may be repeated. An
edited candidate is a new one. The attempts log only grows, and CI refuses attempts made by an
evaluator or harness that the same pull request changes, so merge such a change before certifying
with it. The exception is a change that alters a recorded count or candidate hash: the record fails
its checks until its entries are certified again, so it certifies them again in the same pull
request, one `certify` at a time, each listing the entries still to do. A maintainer reviews the
change to the evaluator or harness, adds the label `evaluator-change` to the pull request
(`gh label create evaluator-change` makes it the first time) and runs the CI job again. CI then
accepts attempts made by the evaluator and harness that pull request merges, lists them with their
hashes, and still refuses any other evaluator's; the log must still only grow. Agents do not add the
label (`AGENTS.md`, rule 7). CI reads it whenever the job runs, not for one commit, so remove it if
the evaluator changes again after the review. The OpenEvolve adapter that proposes candidates is in
[`tooling/kernel_opt/openevolve`](../../openevolve/README.md).
