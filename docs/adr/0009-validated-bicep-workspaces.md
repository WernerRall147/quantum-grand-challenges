# ADR-0009: Require compiled resources before offering Bicep deployment instructions

Date: 2026-12-18
Status: Proposed
Deciders: Repository maintainers

## Context

The [deployment after #350](https://github.com/WernerRall147/quantum-grand-challenges/actions/runs/50249183670)
passed the schema check but failed the Bicep build. The website still recommended
deployment. Even a successful compiler invocation can produce an empty resource list.

## Decision drivers

Keep the evaluation useful when generation fails. Do not present a draft as a
workspace or mistake a syntax check for permission to deploy in a subscription.

## Options considered

1. Hide commands only on the website. Other callers would still receive them.
2. Require compilation alone. Comments and existing-only declarations can compile.
3. Check the compiled resources at the generator and require evidence in consumers.
   This adds a small JSON read but requires no Azure provisioning.

## Decision

Count resources in the compiler's ARM output, excluding `existing` references.
Require a successful build and a positive `resource_count` for `validated: true`. A Bicep
compiler diagnostic permits one correction, with the same checks on the new
source. Report `attempt_count` in the validation result. Do not retry missing
tools or substitute the reference template.

## Consequences

Repair can cost an additional model call. Failed and skipped builds retain their
diagnostics without commands or post-deployment notes. The website treats older
responses without a compiled count as drafts. No change to the routing verdict.

## How we will know

Exercise both outcomes in the [generator tests](../../agents/tests/test_bicep_generator.py)
and [browser checks](../../website/scripts/verify-clarity.mjs). After rollout, use
the [manual verification](../deploy-evaluator-api.md#manual-deployment).

## Links

- [Issue #351](https://github.com/WernerRall147/quantum-grand-challenges/issues/351)
- [Progressive evaluation](0008-progressive-verdict.md)
