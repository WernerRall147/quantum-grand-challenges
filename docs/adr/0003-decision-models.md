# ADR-0003: Where a decision model may be used, and the experiment that decides whether it is

Date: 2026-12-03
Status: Proposed
Deciders: Werner Rall (repository owner)

## Context

Microsoft-Decision-1.1 is generally available in Microsoft Foundry. It takes a `state` and typed
questions (`noul` for yes or no, `choice` for one of a fixed set of options, `score` for a
position on an ordered scale) and returns probabilities rather than text, from
`{endpoint}/providers/microsoft/v1/systemone`
([Microsoft Learn](https://learn.microsoft.com/en-us/azure/foundry/foundry-models/how-to/use-foundry-models-microsoft-decision)).
Microsoft built Decision-1 by post-training Qwen3.5-9B, plans to rebase it on other models, and prices
input at $0.042 per million tokens with output free
([announcement](https://commandline.microsoft.com/microsoft-decision-1-model-foundry/)). Its
documented limitations include sensitivity to how questions and options are worded and
calibration that is strongest on familiar task types.

What this repository does today, checked against the code:

- **The verdict is not a model's.** `route_platform()` in
  `agents/classifier/platform_router.py` decides verdict and platform from the algorithm
  database and keyword scores before any model is called. `agents/orchestrator/evaluate.py`
  passes that decision to the model, which writes the explanation; a disagreement is recorded
  as `model_dissent` and never applied. The README states the promise this protects: identical
  input returns identical output.
- **The narrative is scored mechanically.** `agents/evaluations/score_narrative.py` refuses to
  grade a model with another model, because a judge adds variance and needs its own validation.
- **Model choice is already delegated.** Production calls the Azure AI Foundry model-router
  (`QGC_USE_ROUTER`, default on).
- **Two classification steps are keyword rules with known misses.**
  `agents/classifier/paper_classifier.py` reads the speedup a paper claims from its abstract. On
  the 358 Zoo-labelled papers it abstains on 310, is right on 43 of the 48 it decides, and reads
  2 of 119 WEAK papers as STRONG (measured again on 2026-12-03 with
  `python tooling/eval_paper_classifier.py --source arxiv`, matching the figures recorded on
  2026-08-24). `filter_advantage_relevance()` in `knowledge/ingest/arxiv_ingester.py` decides
  which arXiv papers enter the index; its docstring records a measured case where it dropped a
  classical-simulation paper and kept a natural-language paper that borrowed quantum vocabulary.
  There is no labelled set for the ingest filter.

The question is whether a decision model improves either step, and where else, if anywhere, it
may sit.

## Decision drivers

- No probabilistic component sets, upgrades or overrides a verdict, platform or advantage class.
  That is the repository's central guarantee, and it does not bend for a cheaper model.
- A model is adopted only on a measured improvement against a labelled set, by the metric that
  matters there. For speedup claims that is the over-claim rate, WEAK read as STRONG, not
  accuracy: always answering STRONG scores 67% on the labelled set.
- The model behind a deployment name can change. Microsoft has said it will rebase Decision-1 on
  other models, so any result must be re-measured when the version changes.
- Running cost and operational load. One more Azure deployment and one more dependency in a
  path whose model call already takes 28 to 38 seconds at the median (the measurements recorded
  beside `USE_AGENT` in `agents/orchestrator/evaluate.py`).
- What leaves the boundary. Paper titles and abstracts are public. User prompts to the evaluator
  are not ours to send to another service without a reason.

## Options considered

1. **Do nothing.** No cost and no new resource. The paper classifier keeps abstaining on 87% of
   labelled papers, and the ingest filter keeps its known misses.
2. **Put a decision model in the request path to set or adjust the verdict**, for example in
   place of the keyword check that a problem reads as quantum. It could read intent better than
   keyword fractions. It also makes identical input able to return different verdicts, ties the
   published result to a model that may be rebased, and sends every user prompt to a second
   service. Rejected on the first driver.
3. **Use it in the request path only as a gate or a logged second opinion**, such as a `noul`
   that rejects non-computational input before the model call, or a shadow corroboration check
   logged beside `model_dissent`. Cheap per call, but it adds a dependency to every request and
   sends user prompts out, for a benefit nobody has measured. Deferred: it needs its own ADR and
   a labelled set of prompts first.
4. **Use it for model routing.** The Foundry model-router already does this. Choosing a model
   per request can also reduce prompt-cache reuse, which was raised as a consideration rather
   than measured here. No gain over what runs.
5. **Use it to grade the narrative.** It would be faster and more consistent than an LLM judge,
   but `score_narrative.py` rejects model grading for reasons that apply to any model: the
   grader becomes a second thing to validate. Rejected.
6. **Use it offline, where a labelled set can measure it, starting with the paper
   classifier.** Ask a three-way `choice` (STRONG, WEAK, INDETERMINATE) of each abstract, treat
   INDETERMINATE and any answer below a confidence threshold as abstention, and score it with
   the existing eval on the existing labels. No request-path change and no user data. A full run
   sends about 611,000 characters, around 150,000 input tokens, which is under one cent at the
   published price. The labelled papers are public and old enough to be in the base model's
   training data, so a good score is an upper bound on what it would do with new papers.

## Decision

Option 6, as an experiment whose result decides adoption, with options 2 and 5 ruled out and
option 3 left for a future ADR.

- `tooling/decision_model.py` builds the request, reads the answer and maps it onto the phrase
  matcher's classes. It rejects an option that was not offered. It abstains when the model
  chooses INDETERMINATE, when it reports no confidence, and when the confidence is below the
  threshold. Microsoft's page documents the `choice` field. The `confidence` field is documented
  only by other providers of the same System One protocol, so a missing one means abstain.
- `tooling/eval_paper_classifier.py --classifier decision` scores it on the 358 labelled papers,
  sweeps several confidence thresholds from one set of calls, prints the first raw answer so the
  response shape can be checked, and judges its exit code at the operating threshold
  (`--min-confidence`, default 0.9). `--source arxiv` reads abstracts from the public arXiv API,
  so the measurement no longer depends on access to the search index.
- Nothing under `agents/` imports the experiment, and nothing it returns reaches
  `route_platform()`. If it is adopted, its output may replace the phrase matcher only where
  that matcher's output already goes: the labelled recent-work context block, which is off by
  default (`QGC_USE_PAPERS`), and `tooling/measure_corpus_decidability.py`.
- The ingest relevance filter comes second, after someone labels a sample of ingested papers to
  measure it against.

The resource this needs is one Microsoft-Decision-1.1 deployment, `GlobalStandard`, model
version 1, on the existing Foundry resource. A person with Cognitive Services Contributor on that
resource creates it, using the command on the Learn page, and supplies its endpoint and name as
`QGC_DECISION_ENDPOINT` and `QGC_DECISION_DEPLOYMENT`. No workflow creates or calls it.

## Consequences

- The paper classifier gets a measured challenger without any change to production.
- The eval gains a source that needs no Azure access. A Search failure now prints its actual
  error: on 2026-12-03 it was "Authentication token failed validation", where every read
  failing used to print as "not in index".
- One more Azure deployment to keep or remove, at negligible running cost for offline runs.
- A result is tied to the model version that produced it. When Microsoft rebases the model, the
  eval must be re-run before any earlier result is relied on.
- Adoption, if it happens, changes what an optional, default-off context block says. It does
  not change any verdict.

## How we will know

- `python -m pytest tooling/test_decision_model.py -q` passes, and each of its guards was seen
  failing when broken on purpose: accepting an option that was not offered, deciding without a
  confidence, and judging the exit code at the most lenient threshold.
- `python tooling/eval_paper_classifier.py --source arxiv` reproduces the phrase matcher's
  baseline: 310 of 358 abstained, 43 of 48 correct when decided, 2 of 119 WEAK read as STRONG.
- After the deployment exists, the pull request that proposes adopting it records the output of
  `python tooling/eval_paper_classifier.py --source arxiv --classifier decision`, including the
  raw answer it prints. Adopt only if, at the operating threshold, it reads no more than 2 of 119
  WEAK papers as STRONG and abstains on fewer than 310 of 358.
- By 2027-03-03, three months from now, either that run is recorded, or this ADR is marked
  Rejected and `tooling/decision_model.py` is removed with its test.

## Links

- Microsoft Learn: [Deploy and use Microsoft-Decision-1.1 in Microsoft Foundry](https://learn.microsoft.com/en-us/azure/foundry/foundry-models/how-to/use-foundry-models-microsoft-decision).
- Microsoft: [Introducing Microsoft-Decision-1](https://commandline.microsoft.com/microsoft-decision-1-model-foundry/).
- The System One response fields as documented by another provider:
  [melious.ai](https://melious.ai/docs/reference/systemone).
- ADR-0001, the delivery loop this decision was made in.
