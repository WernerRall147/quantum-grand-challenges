# OpenEvolve pilot: the controlled increment

This folder runs the search of the optimisation loop planned in #298 with
[OpenEvolve](https://github.com/algorithmicsuperintelligence/openevolve) 0.4.1 (Apache-2.0). The
plan in #298 chose it because Gu, Kemeny, Yelin and Lukin searched with it (arXiv:2610.22367v1,
their reference 33; the plan quotes the passage). A model proposes rewrites of a Q# kernel, and
this repository's evaluator decides which are right and what they cost. Nothing in CI runs it,
and it calls no Azure service.

| File | What it is |
|---|---|
| [`config.yaml`](config.yaml) | Iterations, the per-call AI-credit cap, no retries, tools off, MAP-Elites over T and Q, and the task as the model is told it |
| [`evaluator.py`](evaluator.py) | `evaluate(program_path)`: the loop check of [`tooling/kernel_opt/evaluate.py`](../evaluate.py) at every width of the task, as OpenEvolve's metrics and feedback |
| [`initial_program.qs`](initial_program.qs) | The starting program: problem 18's `IncrementSite` under the Controlled functor, written out |
| [`requirements.txt`](requirements.txt) | `openevolve==0.4.1`, installed only for a run |

The task, its reference and its baselines are in
[`tooling/kernel_opt/tasks/controlled_increment`](../tasks/controlled_increment/README.md).

## Why OpenEvolve proposes and this repository decides

OpenEvolve calls the model with text only and keeps a population of candidates, a MAP-Elites
archive over T and Q, which this repository's agents and pull requests do not. Its proposer has no
view of the evaluator, while an agent working in this repository can read the evaluator and the
reference. So OpenEvolve searches, and recording a result is an ordinary pull request: the
held-out check, CI's guard, an independent review and a person's merge.

## Before a run

1. **Approval and budget.** A run calls a model through the operator's GitHub Copilot seat. The
   configuration allows one call per iteration, no retries, and at most 50 AI credits a call, so
   50 iterations spend at most 2,500 AI credits, $25 at GitHub's rate of 1 AI credit = $0.01. The
   bill goes to whoever pays for the seat: for Copilot Business and Enterprise, usage draws on
   the pool of credits included with the organisation's or enterprise's licences, and usage
   beyond the pool is billed, because additional usage is enabled by default
   ([GitHub Docs](https://docs.github.com/copilot/concepts/billing/usage-based-billing-for-organizations-and-enterprises)).
   Ask the person who owns that budget before a run. Outside this configuration, the one hard stop
   is a user-level budget, which caps an individual's consumption, pooled credits included, for
   the billing cycle (same page); ask for one if the run needs a hard stop.
2. **The Copilot CLI**, installed and signed in with `copilot login`. For a headless run, a
   fine-grained personal access token with only the "Copilot Requests" permission, exported as
   `COPILOT_GITHUB_TOKEN` and never committed.
3. **Python** with this repository's CI packages (see `AGENTS.md`) and
   `pip install -r tooling/kernel_opt/openevolve/requirements.txt`, in an environment of its own.

## Run

From an empty folder outside the repository. `evaluator.py` refuses to run inside it, because the
Copilot CLI that OpenEvolve calls runs in OpenEvolve's working directory, and nothing reachable
from there may hold the reference, the evaluator or the attempts log. `--output` keeps the run's
checkpoints and traces in that folder too; without it OpenEvolve writes them beside
`initial_program.qs`.

```bash
REPO=/path/to/quantum-grand-challenges
cd "$(mktemp -d)"
openevolve-run "$REPO/tooling/kernel_opt/openevolve/initial_program.qs" \
    "$REPO/tooling/kernel_opt/openevolve/evaluator.py" \
    --config "$REPO/tooling/kernel_opt/openevolve/config.yaml" --output "$PWD/openevolve_output" \
    --target-score "$(python "$REPO/tooling/kernel_opt/openevolve/evaluator.py" --target-score)"
```

The model is told whether each candidate was accepted, why not when it was not, and its counts.
`combined_score` is the starting program's T x Q divided by the candidate's, and the target score
is the value at which a candidate's T x Q equals the cheapest certified published baseline's.

## When to stop

- After 50 iterations, which the configuration enforces.
- When an accepted candidate's T x Q is at or below the published baseline's, as certified in
  [`docs/estimates/certified-kernels.md`](../../../docs/estimates/certified-kernels.md), which
  `--target-score` enforces: then certify it.
- At once, if a candidate that passed the loop fails its held-out check, or anyone finds a way
  round the gate whitelist or the source check. Open an issue before anything else runs.
- Move to a second task only if the best certified candidate is within 10% of the published
  baseline's T x Q. Otherwise record the result as it is, negative or not.

## After a run

1. Take the best accepted program, `openevolve_output/best/best_program.qs` in the run's folder.
2. Copy it to `tooling/kernel_opt/tasks/controlled_increment/candidates/<id>/` as `src/Main.qs`,
   with a `qsharp.json` of `{}` and a README that says which run, model setting and iteration it
   came from.
3. Certify it, once:
   `python -m tooling.kernel_opt.record certify --task controlled_increment --candidate tooling/kernel_opt/tasks/controlled_increment/candidates/<id> --id <id> --label "<what it is>"`.
   The held-out check tests every input at every width, and a failed attempt bars those sources
   for good.
4. Open a pull request with the record, the attempts log and a pilot report: iterations run, AI
   credits used (from the billing page), the model setting, the best T x Q, and the held-out
   result. Whether a result reaches the paper or the site is a person's decision, under
   `.github/skills/scientific-claims/SKILL.md`.

## Do not

- Set `allow_all_tools: true`: with tools approved, the model can read and write files.
- Point OpenEvolve at the evaluator API's Azure OpenAI deployment, `qgc-codegen`: that bills
  Azure and shares production's rate limits.
- Run it in CI, or from inside the repository.
- Certify a candidate twice, or edit one until its loop draw passes: a loop pass ranks a
  candidate and is never recorded.
