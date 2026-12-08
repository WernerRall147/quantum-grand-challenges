"""A kernel-optimisation task: what a candidate must compute, at which widths, and what it is
compared with.

A task is a folder under tooling/kernel_opt/tasks/ holding task.json, the Python reference that
`evaluate` checks every entry against, and the baselines. task.json gives the registers with "n"
for the width that varies, the widths a kernel is checked at (every value of the input registers
at each, when the policy allows) and the width it is scored at, the candidate contract, and the
baselines: this repository's kernel, and published constructions rebuilt in Q# with their
attribution. `Task.spec(operation, width)` is the `evaluate.Spec` for one width.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from tooling.kernel_opt.evaluate import REPO_ROOT, Spec
from tooling.verify_reversible import Registers

TASKS = Path(__file__).resolve().parent / "tasks"
ROLES = ("repository-baseline", "published-baseline", "candidate")


@dataclass(frozen=True)
class Baseline:
    """A kernel a task's candidates are compared with. `project` is a Q# project, relative to the
    repository root; `attribution` says where a published construction comes from."""

    id: str
    role: str
    label: str
    project: str
    operation: str
    attribution: Mapping[str, str] | None = None


@dataclass(frozen=True)
class Task:
    folder: Path
    data: Mapping[str, Any]

    @classmethod
    def load(cls, name: str) -> "Task":
        folder = TASKS / name
        data = json.loads((folder / "task.json").read_text(encoding="utf-8"))
        task = cls(folder, data)
        task._validate()
        return task

    @property
    def id(self) -> str:
        return self.data["id"]

    @property
    def specification(self) -> Path:
        return self.folder / "task.json"

    @property
    def reference(self) -> Path:
        return self.folder / self.data["reference"]["file"]

    @property
    def checked_widths(self) -> tuple[int, ...]:
        return tuple(self.data["widths"]["checked"])

    @property
    def target_width(self) -> int:
        return self.data["widths"]["target"]

    @property
    def widths(self) -> tuple[int, ...]:
        """Every width an entry is certified at, smallest first, the target last."""
        return (*self.checked_widths, self.target_width)

    @property
    def candidate_operation(self) -> str:
        return self.data["candidate"]["operation"]

    @property
    def baselines(self) -> tuple[Baseline, ...]:
        return tuple(Baseline(**baseline) for baseline in self.data["baselines"])

    def baseline(self, baseline_id: str) -> Baseline:
        for baseline in self.baselines:
            if baseline.id == baseline_id:
                return baseline
        raise KeyError(f"task {self.id!r} has no baseline {baseline_id!r}")

    def registers(self, width: int) -> Registers:
        template = self.data["registers"]

        def widths(role: str) -> dict[str, int]:
            return {name: width if size == "n" else size for name, size in template.get(role, {}).items()}

        return Registers(inputs=widths("inputs"), outputs=widths("outputs"), ancillas=widths("ancillas"),
                         big_endian=template.get("big_endian", False))

    def spec(self, operation: str, width: int, **policy: Any) -> Spec:
        """The `evaluate.Spec` for `operation` at one width. `policy` overrides task.json's."""
        return Spec(task=self.id, operation=operation, registers=self.registers(width), reference=self.reference,
                    reference_function=self.data["reference"]["function"].format(n=width),
                    **{**self.data["policy"], **policy})

    def project(self, baseline: Baseline) -> Path:
        return REPO_ROOT / baseline.project

    def _validate(self) -> None:
        if self.folder.name.replace("_", "-") != self.id:
            raise ValueError(f"{self.specification}: id {self.id!r} does not match its folder {self.folder.name!r}")
        if not self.reference.is_file():
            raise ValueError(f"{self.specification}: no reference {self.reference}")
        if self.target_width in self.checked_widths or list(self.checked_widths) != sorted(set(self.checked_widths)):
            raise ValueError(f"{self.specification}: checked widths must ascend, without the target")
        ids = [baseline.id for baseline in self.baselines]
        if len(ids) != len(set(ids)):
            raise ValueError(f"{self.specification}: baseline ids repeat: {ids}")
        for baseline in self.baselines:
            if baseline.role not in ROLES[:2]:
                raise ValueError(f"{self.specification}: {baseline.id} has role {baseline.role!r}")
            if (baseline.role == "published-baseline") != bool(baseline.attribution):
                raise ValueError(f"{self.specification}: {baseline.id}: a published baseline needs an "
                                 f"attribution, and only a published baseline has one")
            if not (self.project(baseline) / "qsharp.json").is_file():
                raise ValueError(f"{self.specification}: {baseline.id}: {baseline.project} is not a Q# project")
