// The starting program of the controlled-increment pilot: problem 18's IncrementSite under the
// Controlled functor, written out with the coin as an argument.

// EVOLVE-BLOCK-START
/// position <- (position + coin) mod 2^n, with the coin unchanged and every allocated qubit
/// returned to |0>. The register is big-endian: position[0] is the most significant bit.
operation ControlledIncrement(coin : Qubit, position : Qubit[]) : Unit {
    let n = Length(position);
    // Each bit flips when the coin and every less significant bit are 1, most significant
    // first so that each sees the lower bits before they change.
    for i in 0..n - 2 {
        Controlled X([coin] + position[i + 1...], position[i]);
    }
    CNOT(coin, position[n - 1]);
}
// EVOLVE-BLOCK-END
