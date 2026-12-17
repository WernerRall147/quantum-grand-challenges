# ADR-0007: Publish a fresh directory for each nightly estimate sweep

Date: 2026-12-17
Status: Proposed
Deciders: Repository maintainers

## Context

[Nightly run 49812509136](https://github.com/WernerRall147/quantum-grand-challenges/actions/runs/49812509136)
reported a successful sweep, but its archive contained historical files and none
of that run's estimates. A failed compilation also left an old estimate in the
checkout beside new results.

## Decision drivers

An archive must describe one complete run. Keep the existing result formats,
relative paths and local regeneration command.

## Options considered

1. Correct the upload patterns in the checkout. This still lets a file from a
   previous run stand in for a missing output.
2. Give the generator a fresh destination. This needs temporary disk space but
   makes the upload independent of everything already in the checkout.

## Decision

Use the second option. [Nightly](../../.github/workflows/nightly.yml) uploads
only the directory created by the [generator](../../tooling/generate_estimates.py).
The generator checks coverage against the configured entry points and finishes
all estimates before writing any. Each estimate uses [one trace](0006-generated-program-traces.md)
for its physical and logical counts.

## Consequences

The job needs no new service or credentials. A failed sweep produces no artifact.
A local in-place run also waits for all estimates, but a disk error during the
final writes can still interrupt it.

## How we will know

Run `python -m pytest tooling/test_estimate_provenance.py -q`. After merge, inspect
the next scheduled archive against the [file list](../../tooling/estimator/README.md#nightly-artifact)
and compare the recorded source commits with the workflow revision.

## Links

- [Issue #347](https://github.com/WernerRall147/quantum-grand-challenges/issues/347)
