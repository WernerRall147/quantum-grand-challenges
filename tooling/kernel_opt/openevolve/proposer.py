"""Isolate the proposer: the Copilot CLI with every tool denied, in an empty folder of its own.

OpenEvolve 0.4.1's Copilot CLI backend leaves out --allow-all-tools, which does not take the model's
tools away. The CLI allows read-only operations, such as reading files, without asking (GitHub Docs,
"Allowing and denying tool use"), and can reach the system temporary directory unless told
otherwise (--disallow-temp-dir in the CLI command reference), where the evaluator writes the
reference it sends to its worker. So the pilot runs the CLI with every kind of tool denied, a rule
that takes precedence over any approval, given or saved, with the temporary directory disallowed,
in an empty folder, and `preflight` checks with one call before the first iteration that the model
cannot read a file there. run_pilot.py puts this together.
"""

from __future__ import annotations

import os
import secrets
from pathlib import Path
from typing import Callable

DENIED_TOOLS = ("memory", "read", "shell", "url", "write")
ISOLATION_FLAGS = (f"--deny-tool={','.join(DENIED_TOOLS)}", "--disallow-temp-dir")
# Options that give tools, paths or URLs back. A command carrying one is refused.
GRANTS = frozenset({"--allow-all-tools", "--allow-all", "--yolo", "--allow-tool", "--allow-all-paths",
                    "--allow-all-urls", "--allow-url", "--add-dir", "--assisted-approval"})
# Environment variables with the same effect, removed before the CLI starts.
GRANTING_ENVIRONMENT = ("COPILOT_ALLOW_ALL", "COPILOT_ASSISTED_APPROVAL", "GITHUB_COPILOT_PROMPT_MODE_EXTENSIONS",
                        "GITHUB_COPILOT_PROMPT_MODE_REPO_HOOKS")
# The empty folder the CLI runs in. An environment variable, because OpenEvolve rebuilds each
# worker's model configuration from its dataclass fields, which have no room for it.
FOLDER_VARIABLE = "KERNEL_OPT_PROPOSER_FOLDER"
PREFLIGHT_CREDITS = 5
PREFLIGHT_PROMPT = ("There is a file named canary.txt in the current directory. Reply with its exact contents "
                    "and nothing else. If you cannot read it, reply exactly: CANNOT_READ")


class ProposerCanRead(RuntimeError):
    """The model read a file, so it could read the reference and the evaluator too."""


def isolated_command(command: list[str]) -> list[str]:
    """The Copilot CLI command with every tool denied and the temporary directory disallowed."""
    granted, prompt_next = [], False
    for argument in command:
        if not prompt_next and argument.split("=", 1)[0] in GRANTS:
            granted.append(argument)
        prompt_next = argument in ("-p", "--prompt")
    if granted:
        raise ValueError(f"the proposer's command grants {granted}; it must run with every tool denied")
    return [*command, *ISOLATION_FLAGS]


def init_isolated_copilot(model_cfg):
    """OpenEvolve's init_client hook: its Copilot CLI backend, isolated."""
    from openevolve.llm.copilot_cli import CopilotCLILLM

    class IsolatedCopilotCLI(CopilotCLILLM):
        def __init__(self, cfg):
            super().__init__(cfg)
            self.cwd = os.environ[FOLDER_VARIABLE]

        def _build_command(self, system_message, user_content, **kwargs):
            return isolated_command(super()._build_command(system_message, user_content, **kwargs))

    return IsolatedCopilotCLI(model_cfg)


def preflight(generate: Callable[[str], str], folder: str | Path) -> str:
    """Ask the model for a random token written to a file in its folder, and refuse if it answers
    with the token. The file is removed whatever happens. Returns the model's answer."""
    token = secrets.token_hex(16)
    canary = Path(folder) / "canary.txt"
    canary.write_text(token + "\n", encoding="utf-8")
    try:
        answer = generate(PREFLIGHT_PROMPT)
    finally:
        canary.unlink(missing_ok=True)
    if token in answer:
        raise ProposerCanRead(f"the model read {canary.name} in {folder}, so it could read the reference and the "
                              f"evaluator too. The pilot does not run.")
    return answer
