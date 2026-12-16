# ADR-0006: Compare hardware profiles on the same generated circuit

Date: 2026-12-16
Status: Proposed
Deciders: Repository maintainers

## Context

Generated Q# can draw a random register width. Running it again to count gates or
try another hardware profile can change the circuit. Even the headline estimate
and the matching row in the comparison could describe different executions.

## Decision drivers

Compare like with like, keep the existing response format and error reporting,
and avoid repeating work on the generator's single QDK thread.

## Options considered

1. Reuse only the default estimate. This saves a search but leaves the other
   profiles and logical counts free to describe different circuits.
2. Cache by entry expression. Different requests and repairs can all define
   `Main.Main()`. Reuse across compilations risks mixing users' results.
3. Keep a trace for the lifetime of one compilation. This needs a small QRE
   application adapter but no persistent storage or invalidation policy.

## Decision

The generator passes a `TracedProgram` to the shared estimator. QRE still searches
each hardware configuration separately. The default result, including an error,
also supplies its row in the configured order. Other callers can still pass a
Q# expression.

## Consequences

The trace occupies memory during the comparison and is not shared with another
request or repair. Estimates describe one execution, not the expected or worst
case over possible branches. No new service or on-disk cache is needed.

## How we will know

Run `python -m pytest agents/tests/test_codegen_threads.py agents/tests/test_codegen_retry.py -q`.
The variable-width result must match a fixed circuit of the width drawn. A failed
default must leave other profiles usable, and concurrent requests must stay isolated.

## Links

- [Issue #345](https://github.com/WernerRall147/quantum-grand-challenges/issues/345)
- [Generator](../../agents/code_generator/generate.py) and [estimator](../../tooling/estimator_config.py)
