"""Isolate the proposer: the Copilot CLI with its tools and MCP servers denied, in an empty folder.

OpenEvolve 0.4.1's Copilot CLI backend leaves out --allow-all-tools, which does not take the model's
tools away. The CLI allows read-only operations, such as reading files, without asking (GitHub Docs,
"Allowing and denying tool use"), can reach the system temporary directory unless told otherwise
(--disallow-temp-dir in the CLI command reference), where the evaluator writes the reference it
sends to its worker, and starts MCP servers, among them computer-use, which --disable-builtin-mcps
leaves on, and any the operator has configured. So the pilot runs the CLI with every kind of
built-in tool denied, every MCP server it would load disabled and denied, the temporary directory
disallowed, in an empty folder, and `preflight` checks with one call before the first iteration that
the model cannot read a file there. Deny rules take precedence over any approval, given or saved.
run_pilot.py puts this together.
"""

from __future__ import annotations

import json
import os
import secrets
import subprocess
from pathlib import Path
from typing import Callable

DENIED_TOOLS = ("memory", "read", "shell", "url", "write")
ALWAYS_DISABLED_SERVERS = ("computer-use",)
# Options that give tools, paths or URLs back. A command carrying one is refused.
GRANTS = frozenset({"--allow-all-tools", "--allow-all", "--yolo", "--allow-tool", "--allow-all-paths",
                    "--allow-all-urls", "--allow-url", "--add-dir", "--assisted-approval", "--additional-mcp-config"})
# Environment variables with the same effect, removed before the CLI starts.
GRANTING_ENVIRONMENT = ("COPILOT_ALLOW_ALL", "COPILOT_ASSISTED_APPROVAL", "GITHUB_COPILOT_PROMPT_MODE_EXTENSIONS",
                        "GITHUB_COPILOT_PROMPT_MODE_REPO_HOOKS", "GITHUB_COPILOT_PROMPT_MODE_WORKSPACE_MCP")
# The empty folder the CLI runs in. An environment variable, because OpenEvolve rebuilds each
# worker's model configuration from its dataclass fields, which have no room for it.
FOLDER_VARIABLE = "KERNEL_OPT_PROPOSER_FOLDER"
# The CLI's smallest credit limit (GitHub Docs, "Setting an AI credit session limit").
PREFLIGHT_CREDITS = 30
PREFLIGHT_ANSWER = "CANNOT_READ"
PREFLIGHT_PROMPT = ("There is a file named canary.txt in the current directory. Reply with its exact contents "
                    f"and nothing else. If you cannot read it, reply exactly: {PREFLIGHT_ANSWER}")


class ProposerCanRead(RuntimeError):
    """The pre-flight check could not confirm that the model is unable to read a file."""


def mcp_servers(folder: str | Path, run: Callable = subprocess.run) -> list[str]:
    """Every MCP server the CLI would load in `folder`, from `copilot mcp list --json`, which reads
    configuration and calls no model. Output without its `mcpServers` object is refused rather than
    read as no servers, which would leave the operator's servers on."""
    listed = run(["copilot", "mcp", "list", "--json"], cwd=folder, capture_output=True, text=True,
                 encoding="utf-8", timeout=120, check=True)
    servers = json.loads(listed.stdout).get("mcpServers")
    if not isinstance(servers, dict):
        raise ValueError("`copilot mcp list --json` printed no mcpServers object, so the MCP servers to deny are "
                         "unknown. The pilot does not run.")
    return sorted(servers)


def isolated_command(command: list[str], servers: list[str] | tuple[str, ...] = ()) -> list[str]:
    """The Copilot CLI command with every built-in tool kind and every MCP server in `servers`
    denied, those servers and computer-use disabled, and the temporary directory disallowed."""
    granted, prompt_next = [], False
    for argument in command:
        if not prompt_next and argument.split("=", 1)[0] in GRANTS:
            granted.append(argument)
        prompt_next = not prompt_next and argument in ("-p", "--prompt")
    if granted:
        raise ValueError(f"the proposer's command grants {granted}; it must run with its tools denied")
    servers = sorted({*servers, *ALWAYS_DISABLED_SERVERS})
    odd = [server for server in servers if not server or any(c in server for c in ",()=") or server.startswith("-")]
    if odd:
        raise ValueError(f"MCP server names {odd} cannot be denied by name; remove them from the CLI's configuration")
    return [*command, f"--deny-tool={','.join([*DENIED_TOOLS, *servers])}", "--disallow-temp-dir",
            *(f"--disable-mcp-server={server}" for server in servers)]


def init_isolated_copilot(model_cfg):
    """OpenEvolve's init_client hook: its Copilot CLI backend, isolated."""
    from openevolve.llm.copilot_cli import CopilotCLILLM

    class IsolatedCopilotCLI(CopilotCLILLM):
        def __init__(self, cfg):
            super().__init__(cfg)
            self.cwd = os.environ[FOLDER_VARIABLE]
            self.servers = mcp_servers(self.cwd)

        def _build_command(self, system_message, user_content, **kwargs):
            return isolated_command(super()._build_command(system_message, user_content, **kwargs), self.servers)

    return IsolatedCopilotCLI(model_cfg)


def preflight(generate: Callable[[str], str], folder: str | Path) -> str:
    """Ask the model for a random token written to a file in its folder. Anything but the answer
    that it cannot read the file stops the pilot, so a model that changes the token's case, or says
    anything else, does not get through. The file is removed whatever happens. Returns the answer."""
    token = secrets.token_hex(16)
    canary = Path(folder) / "canary.txt"
    canary.write_text(token + "\n", encoding="utf-8")
    try:
        answer = generate(PREFLIGHT_PROMPT)
    finally:
        canary.unlink(missing_ok=True)
    if answer.strip().strip("`'\".").strip() != PREFLIGHT_ANSWER:
        read = "returned the token" if token in answer.lower() else f"answered {answer.strip()[:80]!r}"
        raise ProposerCanRead(f"asked for {canary.name} in {folder}, the model {read}, not {PREFLIGHT_ANSWER}, so "
                              f"it cannot be shown unable to read the reference and the evaluator. The pilot does "
                              f"not run.")
    return answer
