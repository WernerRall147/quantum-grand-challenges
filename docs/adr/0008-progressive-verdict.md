# ADR-0008: Deliver the verdict before the explanation on the same request

Date: 2026-12-18
Status: Proposed
Deciders: Repository maintainers

## Context

The deterministic router knows the verdict after retrieval. The browser used to
wait for the language model, prices, citation checks and any requested code before
showing it. The model's DiVincenzo assessment was also lost during the merge.

## Decision drivers

Show the decision promptly without changing who owns it, paying for a second
lookup, exposing draft sources or breaking JSON clients. Keep one trace.

## Options considered

1. Keep the single buffered result. Simple, but it hides the decision during the
   slowest work.
2. Make separate requests for the verdict and assessment. Repeating retrieval can
   change the evidence; sharing it would need a trusted handoff or stored state.
3. Send newline-delimited JSON over the existing POST. This requires a streaming
   reader and an explicit failure record, but no new service or stored inputs.

## Decision

Use the [opt-in stream](../deploy-evaluator-api.md#progressive-evaluation). Route
once and pass the same request-local decision to the model stage. Only the public
decision fields go out early. Both modes use the same final response validation,
generation and trace redaction. Hardware readiness is model commentary, not a
router input or a measured device result.

## Consequences

The user can see the verdict sooner, not necessarily the full answer. The browser
keeps one deadline and does not count a partial decision as a completed evaluation.
Older servers can still return ordinary JSON. A buffering proxy can delay both
records until completion, so check delivery through the public ingress after merge.

## How we will know

Run `python -m pytest agents/tests/test_trace_ordering.py -q` and, from `website/`,
`node --test scripts/evaluator-request.test.mjs`. The first body must leave the API
before the model call. The browser must accept a split record and reject a conflicting
or missing final result. Check the rendered page with the model held back.

## Links

- [Issue #349](https://github.com/WernerRall147/quantum-grand-challenges/issues/349)
- [Trace ordering](../tracing.md) and [request flow](../../website/pages/architecture.tsx)
