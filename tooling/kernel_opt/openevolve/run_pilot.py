"""Run the controlled-increment pilot: OpenEvolve 0.4.1, with the proposer isolated.

    cd "$(mktemp -d)"
    python /path/to/quantum-grand-challenges/tooling/kernel_opt/openevolve/run_pilot.py

Use this instead of openevolve-run, whose Copilot CLI backend leaves the model its read-only tools
(proposer.py says why); evaluator.py refuses a run this did not start. It refuses to start inside
the repository, makes an empty folder, proposer/, for the CLI to run in, removes environment
variables that would grant tools or load workspace MCP servers, and checks with one call, capped
at 30 AI credits, the CLI's smallest limit, that the model cannot read a file. Then it runs
OpenEvolve with config.yaml, writing to openevolve_output/, until max_iterations or until a
candidate's T x Q reaches the cheapest certified published baseline's. It certifies nothing:
README.md says what follows a run.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import shutil
import sys
from pathlib import Path

FOLDER = Path(__file__).resolve().parent
REPO_ROOT = FOLDER.parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tooling.kernel_opt.openevolve import evaluator, proposer  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--iterations", type=int, help="stop sooner than config.yaml's max_iterations")
    arguments = parser.parse_args(argv)

    evaluator.refuse_inside_repository()
    if shutil.which("copilot") is None:
        parser.error("the copilot CLI is not on PATH: see README.md")
    run = Path.cwd()
    folder = run / "proposer"
    if folder.exists() and any(folder.iterdir()):
        parser.error(f"{folder} is not empty: start from an empty folder")
    folder.mkdir(exist_ok=True)
    for name in proposer.GRANTING_ENVIRONMENT:
        os.environ.pop(name, None)
    os.environ[proposer.FOLDER_VARIABLE] = str(folder)

    from openevolve.config import Config
    from openevolve.controller import OpenEvolve

    config = Config.from_yaml(FOLDER / "config.yaml")
    if arguments.iterations is not None:
        if not 0 < arguments.iterations <= config.max_iterations:
            parser.error(f"--iterations must lie between 1 and {config.max_iterations}")
        config.max_iterations = arguments.iterations
    for model in config.llm.models + config.llm.evaluator_models:
        model.init_client = proposer.init_isolated_copilot

    client = proposer.init_isolated_copilot(config.llm.models[0])
    answer = proposer.preflight(lambda prompt: asyncio.run(client.generate(
        prompt, system_message="", max_ai_credits=proposer.PREFLIGHT_CREDITS)), folder)
    print(f"pre-flight: the model could not read a file in its folder (it answered {answer[:60]!r})", flush=True)

    controller = OpenEvolve(initial_program_path=str(FOLDER / "initial_program.qs"),
                            evaluation_file=str(FOLDER / "evaluator.py"), config=config,
                            output_dir=str(run / "openevolve_output"))
    best = asyncio.run(controller.run(iterations=config.max_iterations, target_score=evaluator.target_score()))
    if best is None:
        print("no program was kept")
        return 1
    print(f"best program: {run / 'openevolve_output' / 'best' / 'best_program.qs'}\nmetrics: {best.metrics}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
