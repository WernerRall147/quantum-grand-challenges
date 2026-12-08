# ADR-0005: A public solution library of evaluator answers, without publishing what visitors type

Date: 2026-12-08
Status: Proposed
Deciders: Werner Rall (repository owner)

## Context

The idea is to show, on the website, problems that were put to the Quantum Advantage Evaluator and
what it answered, so a visitor can find an existing answer before asking, and so the evaluator's
behaviour is visible across many questions rather than one at a time.

What exists now, checked against the code on 2026-12-08:

- `POST /api/evaluate` (`agents/api/main.py`) returns its answer and keeps no record of it. No
  endpoint writes an evaluation anywhere. When `APPLICATIONINSIGHTS_CONNECTION_STRING` is set, the
  per-step trace spans are mirrored to Application Insights (`agents/observability/trace.py`);
  that is operational telemetry, not a library.
- The request's `problem` field is free text up to `MAX_PROBLEM_CHARS`. Anything can be in it:
  a name, a company's plans, a credential pasted by mistake.
- `agents/evaluations/narrative_responses.json` holds the live evaluator's full answers to the 22
  questions in `agents/evaluations/cases.json`, recorded by
  `agents/evaluations/score_narrative.py` against production. Those questions were written for
  this repository.
- The website is a static export on GitHub Pages. It has no server to query a store at request
  time.

The user who asked for this said no personal information should be stored, only the results. The
difficulty is that the result is only useful next to the question, and the question is the part
that can carry personal or confidential information.

## Decision drivers

- Nothing a visitor typed is published unless that visitor chose to share it and a person
  reviewed it.
- The verdict shown is the deterministic router's, as everywhere else (the model's text is
  context, its dissent is recorded, not applied).
- Published answers are generated text, so each must carry what makes it checkable: the filters
  that decided it and which references resolved.
- The website stays a static export. No new always-on service for a feature of this size.
- The cost of being wrong once (publishing someone's confidential problem) is far higher than the
  cost of a slower library.

## Options considered

1. **Do nothing.** No library. Visitors cannot see prior answers; the evaluator's behaviour is
   visible only in the evaluation scores.
2. **Library from the evaluation set only.** Build the library from
   `narrative_responses.json` joined to `cases.json`, regenerated when the evaluation is re-run.
   Privacy: no visitor input at all. Cost: none; it is a static JSON file. Reliability: as fresh
   as the last live recording. Limit: only the repository's own questions, 22 today.
3. **Automatic capture of every evaluation.** Store each request and answer and publish them.
   The most complete library and the worst option on the first driver: it publishes free text
   no one has reviewed, and it invites abuse (spam, prompt-injected text, defamation) on a page
   under this project's name. Rejected.
4. **Capture only the structured result, without the question** (a hash or a category). Safe,
   but a library that cannot say what was asked cannot be searched or read. A model-written
   paraphrase of the question was considered and rejected: it can still carry the detail it was
   meant to remove, and it would be a second model output presented as fact.
5. **Opt-in submission with review.** The evaluate page gets an unticked "suggest this for the
   public library" control. Only when it is ticked does the API store the question and the
   structured answer, in a store with a short retention (for example Azure Table Storage, 30
   days), marked pending. A maintainer reviews pending entries, removes anything personal or
   confidential, and promotes a submission by pull request into a reviewed data file that the
   library generator reads beside the evaluation set. Nothing unreviewed reaches the website.
   Cost: one storage table and a small write endpoint; operational load is the review queue.
   Security: a new unauthenticated write path, so it needs the existing size cap, rate limiting,
   no fields beyond the allowlist, and deletion on expiry.

## Decision

Option 2 now, shipped in the pull request that adds this ADR: `tooling/reporting/build_solution_library.py`
writes `website/data/solutionLibrary.json`, and `/library/` renders it. It satisfies every driver
and needs no new resource. The library is a published surface, so it is held to the same
retracted-claims list as every other one (`RETRACTED` in `tooling/test_advantage_claims.py`): a
sentence of model text that repeats a retracted claim is replaced with a visible note, not
reworded, and the entry says which claim it was. The first build found one, the QAOA "at most
quadratic" wording, which the model still produces because the knowledge-base entry it reads is
exempt from that guard until it is corrected.

Option 5 next, if the owner accepts this ADR: it is the only option that adds visitors' questions
while keeping the first driver, because consent and a person's review both stand between the text
box and the page. Promotion through a pull request keeps the library under the same review as
every other claim in this repository.

## Consequences

- Better: visitors can search what the evaluator answered, with the router's verdict, the
  filters, the model's dissent and which references resolved. The evaluation set becomes
  visible, which also exposes its weak answers; that is intended.
- Worse: the library is small until option 5 lands, and it only changes when someone re-runs
  `score_narrative.py` live and regenerates the file.
- Follow-up for option 5: an opt-in field on `EvaluateRequest`, the storage resource in the
  deployment, a retention policy, a maintainer review procedure, the reviewed data file and its
  guard, and a privacy note on the evaluate page saying exactly what is stored when the box is
  ticked.

## How we will know

- `python -m pytest tooling/test_solution_library.py -q` passes: the published file equals the
  generator's output, every question is an evaluation case, only allowlisted fields are
  published, and the verdict is the router's. The test was watched failing on an injected
  question.
- For option 5, before it ships: a test that `POST /api/evaluate` without the opt-in writes
  nothing, a test that the library's questions come only from `cases.json` or the reviewed
  file, and a check that pending entries older than the retention period are gone.

## Links

- `agents/evaluations/cases.json`, `agents/evaluations/narrative_responses.json`,
  `agents/evaluations/score_narrative.py`
- `tooling/reporting/build_solution_library.py`, `website/pages/library.tsx`,
  `tooling/test_solution_library.py`
- ADR 0001 (agentic delivery loop) for how a promotion pull request is reviewed
