// The clean-ancilla prefix-AND ladder that Khattar and Gidney describe (arXiv:2407.17966v2),
// rebuilt as a controlled increment. The README of this baseline gives the attribution.

import Std.Arrays.Reversed;

/// position <- (position + coin) mod 2^n, with the coin unchanged and every ancilla returned
/// to |0>. The register is big-endian, as problem 18's IncrementSite: position[0] is the most
/// significant bit.
///
/// A Toffoli ladder stores the AND of each prefix of (coin, least significant bit, ..., most
/// significant bit) on a clean ancilla, a CNOT controlled on each ancilla flips the next bit,
/// and the ladder is uncomputed with Toffolis: 2(n - 1) Toffolis and n - 1 ancillas.
operation ControlledIncrement(coin : Qubit, position : Qubit[]) : Unit {
    let n = Length(position);
    // bits[0] is the coin and bits[j + 1] the j-th least significant bit of position.
    let bits = [coin] + Reversed(position);
    use ancillas = Qubit[n - 1];
    // prefix[j] holds bits[0] AND ... AND bits[j]; prefix[0] is the coin itself.
    let prefix = [coin] + ancillas;
    for j in 1..n - 1 {
        CCNOT(prefix[j - 1], bits[j], prefix[j]);
    }
    // Bit j + 1 flips when prefix[j] is 1. From the top down, so that each prefix is
    // uncomputed before the bit it was computed from changes.
    for j in (n - 1)..-1..1 {
        CNOT(prefix[j], bits[j + 1]);
        CCNOT(prefix[j - 1], bits[j], prefix[j]);
    }
    CNOT(prefix[0], bits[1]);
}
