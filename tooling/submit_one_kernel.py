"""Submit one problem's HardwareKernel.qs to Azure Quantum and report the result.

`azure_submit_kernels.py` only walks `problems/`, so it silently skips anything
under `problems/archived/` - including `15_database_search`, which is the kernel
the Azure Friday demo is built on. This submits one named problem from either
location and waits for the answer.

It asserts on the histogram, not on the exit code. A job that reaches
"Succeeded" having measured noise is still a failed demo prop, so this checks
that the marked state actually dominates.

    python tooling/submit_one_kernel.py 15_database_search quantinuum.sim.h2-1e --shots 100 --expect "0, 1, 1, 1"

LOCALLY. The target `local` runs the same kernel on the QDK's local simulator and
prints the same table, with no Azure account. It is the baseline a cloud run is
read against.

    python tooling/submit_one_kernel.py 15_database_search local --expect "0, 1, 1, 1"

YOUR OWN WORKSPACE. Pass its resource ID, from the workspace's Overview page in the
portal; `az login` supplies the credential and the SDK looks up the region.
`rigetti.sim.qvm` is a free target and accepts this kernel.

    python tooling/submit_one_kernel.py 15_database_search rigetti.sim.qvm --expect "0, 1, 1, 1" --resource-id <id>

PERMISSION. From 11 January 2027 Azure Quantum takes jobs only from holders of the
Quantum Workspace Data Contributor role on the workspace, and shows results only to
them or to Quantum Workspace Data Reader. Owner and Contributor include neither. A 403
prints the command that assigns the role.

WHICH WORKSPACE. Defaults to `qgc-af-demo` in `qgc-af-demo-rg`, because the
original `Quantum-Grand-Challenges` workspace cannot accept jobs. It stages
payloads in a service-managed storage account inside a Microsoft-managed resource
group, and tenant policy `mcapsgovdeploypolicies` forced
`publicNetworkAccess=Disabled` on it. A deny assignment blocks writing to that
account and tagging its resource group, even as subscription Owner, so neither of
the policy's own escape hatches can reach it. Jobs there last succeeded 2026-06-10.
Use --resource-group/--workspace to point elsewhere.

HOW THE SECOND WORKSPACE WAS BUILT. The policy skips any resource whose resource
group carries `SecurityControl=Ignore`, and it evaluates that at creation time. So
the managed resource group was created *first*, already tagged, before the service
could put anything in it. That workspace ended up with no managed storage account
at all and uses its linked one. That held until another identity removed the tag
from `qgc-af-demo-rg` on 2026-10-24 and wrote to the linked account on 2026-10-25
(activity log). On 2026-12-11 the account refused public network and shared-key
access, and a submission failed with `StorageAccountInaccessible`. It was reopened
the same day by tagging only the storage account and enabling public network
access; shared-key access stays off. If that error returns, check the tag first.
See docs/AzureFriday/deck-notes.md, "Can you submit a job right now?".

QUOTA. h2-1e is metered in eHQC and the allowance is shared across the
subscription. 200 shots of this kernel wanted 75.36 and was rejected; 100 shots
went through. If you see `NotEnoughQuota`, lower --shots rather than retrying.

TOFFOLIS. Quantinuum's compiler rejects the Toffoli instruction the QDK emits, so for
a Quantinuum target each one is written out as Clifford+T before submission and both
hashes are printed: tooling/quantinuum_qir.py, #337.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from tooling.discover_problems import resolve_problem_dir  # noqa: E402
from tooling.quantinuum_qir import for_target  # noqa: E402
from tooling.quantum_provenance import qir_sha256  # noqa: E402

SUBSCRIPTION_ID = "82cd08af-0dac-4fc5-8a3a-f2ab9e4679c3"
TENANT_ID = "dc692f3e-104b-4247-b52c-23692694684a"

# Defaults to the workspace that can actually accept jobs - see module docstring.
DEFAULT_RESOURCE_GROUP = "qgc-af-demo-rg"
DEFAULT_WORKSPACE = "qgc-af-demo"

DATA_ROLE = "Quantum Workspace Data Contributor"
DATA_ROLE_DOCS = (
    "https://learn.microsoft.com/azure/quantum/how-to-create-workspace"
    "#assign-data-access-roles-for-users-in-the-workspace"
)


def resource_id(resource_group: str, workspace: str) -> str:
    return (
        f"/subscriptions/{SUBSCRIPTION_ID}"
        f"/resourceGroups/{resource_group}"
        f"/providers/Microsoft.Quantum/Workspaces/{workspace}"
    )


def find_kernel(problem_id: str) -> Path:
    try:
        candidate = (
            resolve_problem_dir(problem_id, REPO) / "qsharp" / "HardwareKernel.qs"
        )
    except FileNotFoundError as exc:
        raise SystemExit(f"FAIL: no HardwareKernel.qs for {problem_id}") from exc
    if not candidate.exists():
        raise SystemExit(f"FAIL: no HardwareKernel.qs for {problem_id}")
    return candidate


def compile_kernel(kernel_path: Path, target_id: str):
    from qdk import qsharp

    code = kernel_path.read_text(encoding="utf-8")
    match = re.search(r"@EntryPoint\(\)\s*\n\s*operation\s+(\w+)", code)
    if not match:
        raise SystemExit("FAIL: no @EntryPoint in the kernel")
    entry = match.group(1)

    # Every kernel is written for Adaptive_RI, and 16_error_correction branches on a
    # mid-circuit measurement, which Base rejects. The local simulator and Quantinuum
    # accept Adaptive_RI, as in run_simulator_matrix.py; the other cloud targets take Base.
    profile = (
        qsharp.TargetProfile.Adaptive_RI if target_id == "local" or "quantinuum" in target_id
        else qsharp.TargetProfile.Base
    )
    qsharp.init(target_profile=profile)
    qsharp.eval(code)
    return entry, qsharp.compile(f"{entry}()")


def run_locally(entry: str, shots: int) -> Counter:
    """Run the compiled kernel on the local simulator, keyed the way Azure displays outcomes."""
    from qdk import qsharp

    return Counter(
        "[" + ", ".join("1" if str(bit) == "One" else "0" for bit in shot) + "]"
        for shot in qsharp.run(f"{entry}()", shots=shots)
    )


def run_on_azure(qir, args) -> Counter | None:
    """Submit to Azure Quantum; returns None when asked not to wait."""
    from azure.core.exceptions import HttpResponseError
    from azure.identity import AzureCliCredential
    from qdk.azure import Workspace

    # The project's workspace sits in a tenant `az login` may not default to. Yours
    # uses whichever subscription `az login` selected.
    if args.resource_id:
        credential, rid, location = AzureCliCredential(), args.resource_id, args.location
    else:
        credential = AzureCliCredential(tenant_id=TENANT_ID)
        rid = resource_id(args.resource_group, args.workspace)
        location = args.location or "eastus"
    workspace = Workspace(resource_id=rid, location=location, credential=credential)
    try:
        return submit_and_wait(workspace, qir, args)
    except HttpResponseError as exc:
        if exc.status_code != 403:
            raise
        raise SystemExit(
            f"FAIL: Azure Quantum refused the request (403): {exc.message}\n"
            f"From 11 January 2027 it needs the {DATA_ROLE} role on the\n"
            "workspace to submit a job, and that role or Quantum Workspace Data Reader to read\n"
            "results; Owner and Contributor include neither. To give it to yourself, if you may\n"
            "assign roles there:\n"
            f'  az role assignment create --role "{DATA_ROLE}" '
            f'--assignee "$(az ad signed-in-user show --query id -o tsv)" --scope "{rid}"\n'
            f"{DATA_ROLE_DOCS}"
        ) from exc


def submit_and_wait(workspace, qir, args) -> Counter | None:
    target = workspace.get_targets(args.target_id)
    # get_targets returns a list, not a target, when the name matches nothing.
    if not target or isinstance(target, list):
        offered = ", ".join(sorted(t.name for t in workspace.get_targets())) or "no targets"
        raise SystemExit(
            f"FAIL: {args.target_id} is not in this workspace, which offers: {offered}. "
            "Add its provider under Providers in the portal."
        )

    job = target.submit(qir, f"qgc-{args.problem_id}", shots=args.shots)
    job_id = job.details.id if hasattr(job, "details") else str(job)
    print(f"job id : {job_id}")

    if args.no_wait:
        print("submitted; not waiting.")
        return None

    print("waiting for results...", flush=True)
    results = job.get_results(timeout_secs=args.timeout)

    # A job can reach Succeeded and still be useless as a demo prop, so assert on
    # the histogram rather than on the status.
    if isinstance(results, dict):
        # The v2 results format arrives as each outcome's share of the shots.
        scale = args.shots if abs(sum(float(v) for v in results.values()) - 1) < 1e-6 else 1
        return Counter({str(k): round(float(v) * scale) for k, v in results.items()})
    return Counter(str(r) for r in results)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("problem_id")
    parser.add_argument("target_id", nargs="?", default="quantinuum.sim.h2-1e",
                        help="an Azure Quantum target id, or 'local' for the local simulator")
    parser.add_argument("--shots", type=int, default=100)
    parser.add_argument("--resource-group", default=DEFAULT_RESOURCE_GROUP)
    parser.add_argument("--workspace", default=DEFAULT_WORKSPACE)
    parser.add_argument("--resource-id",
                        help="your workspace's resource ID; replaces --resource-group/--workspace")
    parser.add_argument("--location",
                        help="the workspace's region; with --resource-id the SDK looks it up if omitted")
    parser.add_argument("--timeout", type=int, default=1800,
                        help="seconds to wait for the job; the SDK default of 300 is often "
                             "shorter than the h2-1e queue")
    parser.add_argument("--no-wait", action="store_true", help="submit and exit without polling")
    parser.add_argument("--expect", default="",
                        help="bitstring that should dominate the histogram, e.g. 1110")
    parser.add_argument("--save", help="write the histogram JSON here")
    args = parser.parse_args()

    kernel = find_kernel(args.problem_id)
    local = args.target_id == "local"
    print(f"kernel : {kernel.relative_to(REPO)}")
    print(f"target : {args.target_id}  ({args.shots} shots)")
    if not local:
        print(f"space  : {args.resource_id or f'{args.workspace} in {args.resource_group}'}")

    entry, compiled = compile_kernel(kernel, args.target_id)
    print(f"entry  : {entry}()  - compiled to QIR")
    qir, rewritten = for_target(compiled, args.target_id)
    if rewritten:
        print(f"QIR    : {rewritten} Toffolis written out as Clifford+T for Quantinuum")
        print(f"         sha256 compiled {qir_sha256(compiled)}")
        print(f"         sha256 sent     {qir_sha256(qir)}")

    if local:
        counts = run_locally(entry, args.shots)
    else:
        counts = run_on_azure(qir, args)
        if counts is None:
            return 0

    total = sum(counts.values()) or 1
    print(f"\n{'OUTCOME':<12}{'COUNT':>8}{'SHARE':>9}")
    for outcome, n in counts.most_common(8):
        print(f"{outcome:<12}{n:>8}{n / total:>8.1%}")

    if args.save:
        Path(args.save).write_text(json.dumps(dict(counts), indent=2), encoding="utf-8")
        print(f"\nsaved to {args.save}")

    top, top_n = counts.most_common(1)[0]
    if args.expect:
        if args.expect not in top:
            print(f"\nFAIL: expected {args.expect!r} to dominate, got {top!r} at {top_n / total:.1%}")
            return 1
        print(f"\nOK: {top!r} dominates at {top_n / total:.1%} - the marked state was found")
    else:
        print(f"\ntop outcome {top!r} at {top_n / total:.1%}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
