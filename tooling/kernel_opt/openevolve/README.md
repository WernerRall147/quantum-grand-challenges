# OpenEvolve pilot: the controlled increment

This folder runs the search of the optimisation loop planned in #298 with
[OpenEvolve](https://github.com/algorithmicsuperintelligence/openevolve) 0.4.1 (Apache-2.0). The
plan in #298 chose it because Gu, Kemeny, Yelin and Lukin searched with it (arXiv:2610.22367v1,
their reference 33; the plan quotes the passage). A model proposes rewrites of a Q# kernel, and
this repository's evaluator decides which are right and what they cost. Nothing in CI runs it,
and it calls no Azure service.

| File | What it is |
|---|---|
| [`run_pilot.py`](run_pilot.py) | The way to run it: OpenEvolve with the proposer isolated, after a pre-flight check |
| [`proposer.py`](proposer.py) | The isolation: the Copilot CLI with its tools and MCP servers denied, in an empty folder, and the pre-flight check |
| [`config.yaml`](config.yaml) | Iterations, the per-call AI-credit cap, no retries, MAP-Elites over T and Q, and the task as the model is told it |
| [`evaluator.py`](evaluator.py) | `evaluate(program_path)`: the loop check of [`tooling/kernel_opt/evaluate.py`](../evaluate.py) at every width of the task, as OpenEvolve's metrics and feedback |
| [`initial_program.qs`](initial_program.qs) | The starting program: problem 18's `IncrementSite` under the Controlled functor, written out |
| [`requirements.txt`](requirements.txt) | `openevolve==0.4.1`, installed only for a run |

The task, its reference and its baselines are in
[`tooling/kernel_opt/tasks/controlled_increment`](../tasks/controlled_increment/README.md).

## Why OpenEvolve proposes and this repository decides

OpenEvolve calls the model for text and keeps a population of candidates, a MAP-Elites archive
over T and Q, which this repository's agents and pull requests do not. An agent working in this
repository can read the evaluator and the reference; the proposer here must not, and
`run_pilot.py` is there to stop it. So OpenEvolve searches, and recording a result is an ordinary pull
request: the held-out check, CI's guard, an independent review and a person's merge.

## How the proposer is kept from the evaluator

OpenEvolve's Copilot CLI backend leaves out `--allow-all-tools`, but that does not take the model's
tools away. The CLI allows read-only operations such as reading files without asking
([GitHub Docs](https://docs.github.com/copilot/how-tos/copilot-cli/use-copilot-cli/allowing-tools)).
It can reach the system temporary directory, where the evaluator writes the reference it sends to
its worker. And it starts MCP servers: `computer-use`, which `--disable-builtin-mcps` leaves on, and
any server the operator has configured
([CLI command reference](https://docs.github.com/copilot/reference/copilot-cli-reference/cli-command-reference#built-in-mcp-servers)).
`run_pilot.py` therefore:

1. refuses to start inside the repository, and runs the CLI in an empty folder, `proposer/`;
2. adds `--deny-tool=memory,read,shell,url,write,<servers>`, `--disallow-temp-dir` and
   `--disable-mcp-server=<server>` to every call. Here `<servers>` is `computer-use` and every
   server `copilot mcp list --json` reports, a command that calls no model. It refuses a command
   that grants anything back. Deny rules take precedence over every approval, given or saved (the
   first GitHub Docs page above);
3. removes `COPILOT_ALLOW_ALL` and the other environment variables that grant tools or load
   workspace MCP servers;
4. before the first iteration, writes a random token to `proposer/canary.txt` and asks the model
   for the file's contents. It stops unless the answer is exactly `CANNOT_READ`.

`evaluator.py` refuses to score a run that `run_pilot.py` did not start, so `openevolve-run` on its
own stops at its first evaluation, before any model call. The model sees the task, the programs and
the evaluator's feedback: whether each candidate was accepted, why not when it was not, and its
counts.

## Before a run

1. **Approval and budget.** A run calls a model through the operator's GitHub Copilot seat: one
   pre-flight call capped at 30 AI credits, the CLI's smallest limit, then one call per iteration
   with no retries, each capped at 50. The CLI's credit limits are soft: a response in progress when
   the limit is reached completes, so usage may slightly exceed it
   ([GitHub Docs](https://docs.github.com/copilot/how-tos/copilot-cli/use-copilot-cli/set-session-limit)).
   50 iterations therefore spend about 2,530 AI credits, $25.30 at GitHub's rate of 1 AI credit =
   $0.01, and possibly a little more. The bill goes to whoever pays for the seat: for Copilot
   Business and Enterprise, usage draws on the pool of credits included with the organisation's
   or enterprise's licences, and usage beyond the pool is billed, because additional usage is
   enabled by default
   ([GitHub Docs](https://docs.github.com/copilot/concepts/billing/usage-based-billing-for-organizations-and-enterprises)).
   Ask the person who owns that budget before a run. Hard stops are set outside this
   configuration (same page): a user-level budget caps an individual's consumption, pooled credits
   included, and always stops usage at the limit; an enforced spending limit caps what is billed
   beyond the pool; and turning off the "AI credits paid usage" policy blocks usage once the pool
   is used up.
2. **The Copilot CLI**, installed and signed in with `copilot login`. For a headless run, a
   fine-grained personal access token with only the "Copilot Requests" permission, exported as
   `COPILOT_GITHUB_TOKEN` and never committed.
3. **Python** with this repository's CI packages (see `AGENTS.md`) and
   `pip install -r tooling/kernel_opt/openevolve/requirements.txt`, in an environment of its own.

## Run

```bash
REPO=/path/to/quantum-grand-challenges
cd "$(mktemp -d)"
python "$REPO/tooling/kernel_opt/openevolve/run_pilot.py"
```

The run writes its checkpoints, traces and best program to `openevolve_output/` in that folder.
`combined_score` is the starting program's T x Q divided by the candidate's, and the run stops early
when it reaches the score at which a candidate's T x Q equals the cheapest certified published
baseline's, which `python "$REPO/tooling/kernel_opt/openevolve/evaluator.py" --target-score`
prints.

## When to stop

- After 50 iterations, which the configuration enforces.
- When an accepted candidate's T x Q is at or below the published baseline's, as certified in
  [`docs/estimates/certified-kernels.md`](../../../docs/estimates/certified-kernels.md), which
  `run_pilot.py` enforces: then certify it.
- At once, if the pre-flight check fails, if a candidate that passed the loop fails its held-out
  check, or if anyone finds a way round the tool denial, the gate whitelist or the source check.
  Open an issue before anything else runs.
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
   for good. Certify with the evaluator already on `main`: CI refuses attempts made by an
   evaluator or harness that the same pull request changes, with the one exception the task's
   [README](../tasks/controlled_increment/README.md#recording-an-entry) describes.
4. Open a pull request with the record, the attempts log and a pilot report: iterations run, AI
   credits used (from the billing page), the model setting, the best T x Q, and the held-out
   result. Whether a result reaches the paper or the site is a person's decision, under
   `.github/skills/scientific-claims/SKILL.md`.

## Do not

- Run `openevolve-run` on this folder directly: its Copilot CLI backend leaves the model its
  read-only tools. Use `run_pilot.py`.
- Set `allow_all_tools: true`, or add tools or directories to the CLI.
- Point OpenEvolve at the evaluator API's Azure OpenAI deployment, `qgc-codegen`: that bills
  Azure and shares production's rate limits.
- Run it in CI, or from inside the repository.
- Certify a candidate twice, or edit one until its loop draw passes: a loop pass ranks a
  candidate and is never recorded.
