"""Bicep Workspace Code Generator.

For problems that don't pass Troyer's quantum filters, the evaluator
recommends AI/ML or HPC. This module generates Bicep
templates for the recommended Azure workspace.

Pipeline:
1. Take problem description + recommended platform (QUANTUM/AI_ML/HPC)
2. Select the appropriate reference template + module skeleton
3. Ask GPT to customize the template (resource names, SKU sizing, region)
4. Compile with `az bicep build` and check the resources in the ARM output
5. Return the source and diagnostics, with deployment guidance only on success

This complements the Q# code generator for non-quantum-advantage problems.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, Optional

from azure.core.exceptions import AzureError
from azure.identity import DefaultAzureCredential
from openai import AzureOpenAI, OpenAIError

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from tooling.azure.cli_runner import run_az  # noqa: E402

OPENAI_ENDPOINT = os.environ.get("QGC_OPENAI_ENDPOINT", "https://qgc-openai.openai.azure.com/")
CHAT_DEPLOYMENT = os.environ.get("QGC_CHAT_DEPLOYMENT", "gpt-54-mini")
ROUTER_ENDPOINT = os.environ.get("QGC_ROUTER_ENDPOINT", "https://admin-mo1q7owo-eastus2.cognitiveservices.azure.com/")
ROUTER_DEPLOYMENT = os.environ.get("QGC_ROUTER_DEPLOYMENT", "model-router")
# Reasoning models spend this budget on thinking before they emit anything, so 2500
# returned a valid response carrying no content. generate.py hit the same wall first.
MAX_COMPLETION_TOKENS = int(os.environ.get("QGC_BICEPGEN_MAX_TOKENS", "4000"))
# Pinned for the same reason as the Q# generator: the router's model choice varies per
# request and a reasoning-heavy pick returns nothing. Verdicts still use the router.
USE_ROUTER = os.environ.get("QGC_CODEGEN_USE_ROUTER", "0") == "1"

# Same deployment as the Q# generator, and for the same reason: the verdict path's model
# is not a code model.
CODEGEN_DEPLOYMENT = os.environ.get("QGC_CODEGEN_DEPLOYMENT", "qgc-codegen")


# Reference templates per platform  minimal, working starting points
HPC_REFERENCE = """// Azure CycleCloud + Slurm HPC cluster
// Reference: https://learn.microsoft.com/azure/cyclecloud/overview-ccws
// Note: CycleCloud Workspace for Slurm is typically deployed via the Marketplace
// solution template. This Bicep deploys the underlying VM + storage scaffolding.

@description('Azure region for the HPC cluster')
param location string = 'eastus'

@description('Cluster name prefix')
param clusterName string = 'qgc-hpc'

@description('Compute VM SKU. HBv4 for MPI/CFD, NDv4 for GPU')
@allowed([
  'Standard_HB176rs_v4'
  'Standard_HB120rs_v3'
  'Standard_ND96amsr_A100_v4'
  'Standard_ND96isr_H100_v5'
])
param computeVmSku string = 'Standard_HB176rs_v4'

@description('Maximum number of compute nodes for autoscale')
param maxComputeNodes int = 16

@description('Admin SSH public key')
@secure()
param adminSshPublicKey string

resource vnet 'Microsoft.Network/virtualNetworks@2024-05-01' = {
  name: '${clusterName}-vnet'
  location: location
  properties: {
    addressSpace: { addressPrefixes: ['10.10.0.0/16'] }
    subnets: [
      { name: 'compute', properties: { addressPrefix: '10.10.1.0/24' } }
      { name: 'scheduler', properties: { addressPrefix: '10.10.0.0/24' } }
    ]
  }
}

resource storage 'Microsoft.Storage/storageAccounts@2024-01-01' = {
  name: 'stg${uniqueString(resourceGroup().id)}'
  location: location
  sku: { name: 'Premium_LRS' }
  kind: 'BlockBlobStorage'
  properties: { allowBlobPublicAccess: false, minimumTlsVersion: 'TLS1_2' }
}

output vnetId string = vnet.id
output storageAccountName string = storage.name
output deploymentNote string = 'Deploy CycleCloud Workspace for Slurm from Marketplace into this VNet, then submit jobs via SLURM. Compute VM SKU: ${computeVmSku}'
"""

AI_ML_REFERENCE = """// Azure AI Foundry hub workspace + dependent resources
// Reference: https://learn.microsoft.com/azure/machine-learning/how-to-manage-hub-workspace-template

@description('Azure region for the AI Foundry workspace')
param location string = 'eastus'

@description('Foundry hub name (5 chars or less, alphanumeric)')
@maxLength(5)
param aiHubName string = 'qgcai'

resource storage 'Microsoft.Storage/storageAccounts@2024-01-01' = {
  name: 'st${uniqueString(resourceGroup().id, aiHubName)}'
  location: location
  sku: { name: 'Standard_LRS' }
  kind: 'StorageV2'
  properties: {
    allowBlobPublicAccess: false
    minimumTlsVersion: 'TLS1_2'
  }
}

resource keyVault 'Microsoft.KeyVault/vaults@2024-04-01-preview' = {
  name: 'kv-${uniqueString(resourceGroup().id, aiHubName)}'
  location: location
  properties: {
    sku: { family: 'A', name: 'standard' }
    tenantId: subscription().tenantId
    enableRbacAuthorization: true
    enableSoftDelete: true
  }
}

resource appInsights 'Microsoft.Insights/components@2020-02-02' = {
  name: 'appi-${aiHubName}'
  location: location
  kind: 'web'
  properties: { Application_Type: 'web' }
}

resource aiServices 'Microsoft.CognitiveServices/accounts@2024-10-01' = {
  name: 'cogsvc-${uniqueString(resourceGroup().id, aiHubName)}'
  location: location
  kind: 'AIServices'
  sku: { name: 'S0' }
  identity: { type: 'SystemAssigned' }
  properties: {
    customSubDomainName: 'cogsvc-${uniqueString(resourceGroup().id, aiHubName)}'
    publicNetworkAccess: 'Enabled'
  }
}

resource aiHub 'Microsoft.MachineLearningServices/workspaces@2025-12-01' = {
  name: '${aiHubName}-hub'
  location: location
  kind: 'Hub'
  identity: { type: 'SystemAssigned' }
  properties: {
    friendlyName: '${aiHubName} Hub'
    storageAccount: storage.id
    keyVault: keyVault.id
    applicationInsights: appInsights.id
  }
}

resource aiProject 'Microsoft.MachineLearningServices/workspaces@2025-12-01' = {
  name: '${aiHubName}-proj'
  location: location
  kind: 'Project'
  identity: { type: 'SystemAssigned' }
  properties: {
    friendlyName: '${aiHubName} Project'
    hubResourceId: aiHub.id
  }
}

output hubId string = aiHub.id
output projectId string = aiProject.id
output aiServicesEndpoint string = aiServices.properties.endpoint
output deploymentNote string = 'AI Foundry hub + project ready. Connect models in the portal or via Bicep.'
"""

QUANTUM_REFERENCE = """// Azure Quantum workspace with Quantinuum + IonQ + Rigetti providers
// Reference: https://learn.microsoft.com/azure/templates/microsoft.quantum/workspaces
// Data roles: https://learn.microsoft.com/azure/quantum/how-to-create-workspace

@description('Azure region for the Quantum workspace')
@allowed([ 'eastus', 'westus', 'westeurope', 'northeurope' ])
param location string = 'eastus'

@description('Quantum workspace name')
param workspaceName string = 'qgc-quantum-${uniqueString(resourceGroup().id)}'

@description('Storage account name (max 24 chars, lowercase)')
param storageName string = 'qgcq${uniqueString(resourceGroup().id)}'

@description('Entra object IDs that need to submit and read Quantum workspace jobs')
@minLength(1)
param quantumDataContributorPrincipalIds array

@description('Entra object IDs that only need to read Quantum workspace jobs')
param quantumDataReaderPrincipalIds array = []

resource storage 'Microsoft.Storage/storageAccounts@2024-01-01' = {
  name: storageName
  location: location
  sku: { name: 'Standard_LRS' }
  kind: 'StorageV2'
  properties: { allowBlobPublicAccess: false, minimumTlsVersion: 'TLS1_2' }
}

resource quantumWorkspace 'Microsoft.Quantum/workspaces@2025-12-15-preview' = {
  name: workspaceName
  location: location
  identity: { type: 'SystemAssigned' }
  properties: {
    storageAccount: storage.id
    workspaceKind: 'V2'
    apiKeyEnabled: false
    providers: [
      { providerId: 'quantinuum', providerSku: 'h2-1' }
      { providerId: 'ionq', providerSku: 'aria-1' }
      { providerId: 'rigetti', providerSku: 'rigetti-credits' }
      { providerId: 'microsoft-qc', providerSku: 'learn-and-develop' }
    ]
  }
  dependsOn: [ storage ]
}

var quantumWorkspaceDataContributorRoleId = subscriptionResourceId(
  'Microsoft.Authorization/roleDefinitions',
  'c1410b24-3e69-4857-8f86-4d0a2e603250'
)
var quantumWorkspaceDataReaderRoleId = subscriptionResourceId(
  'Microsoft.Authorization/roleDefinitions',
  '27af9d98-85b7-4dad-bc1b-df53a7fc8877'
)

resource quantumDataContributorAssignments 'Microsoft.Authorization/roleAssignments@2022-04-01' = [
  for principalId in quantumDataContributorPrincipalIds: {
    name: guid(quantumWorkspace.id, principalId, quantumWorkspaceDataContributorRoleId)
    scope: quantumWorkspace
    properties: {
      principalId: principalId
      roleDefinitionId: quantumWorkspaceDataContributorRoleId
    }
  }
]

resource quantumDataReaderAssignments 'Microsoft.Authorization/roleAssignments@2022-04-01' = [
  for principalId in quantumDataReaderPrincipalIds: {
    name: guid(quantumWorkspace.id, principalId, quantumWorkspaceDataReaderRoleId)
    scope: quantumWorkspace
    properties: {
      principalId: principalId
      roleDefinitionId: quantumWorkspaceDataReaderRoleId
    }
  }
]

output workspaceId string = quantumWorkspace.id
output workspaceName string = quantumWorkspace.name
output storageAccountId string = storage.id
output quantumDataContributorRoleId string = quantumWorkspaceDataContributorRoleId
output quantumDataReaderRoleId string = quantumWorkspaceDataReaderRoleId
output deploymentNote string = 'Quantum data-plane roles are assigned. Submit Q# jobs with a principal from quantumDataContributorPrincipalIds.'
"""

QUANTUM_REQUIRED_ACCESS_BLOCKS = (
    """@description('Entra object IDs that need to submit and read Quantum workspace jobs')
@minLength(1)
param quantumDataContributorPrincipalIds array""",
    """@description('Entra object IDs that only need to read Quantum workspace jobs')
param quantumDataReaderPrincipalIds array = []""",
    """var quantumWorkspaceDataContributorRoleId = subscriptionResourceId(
  'Microsoft.Authorization/roleDefinitions',
  'c1410b24-3e69-4857-8f86-4d0a2e603250'
)
var quantumWorkspaceDataReaderRoleId = subscriptionResourceId(
  'Microsoft.Authorization/roleDefinitions',
  '27af9d98-85b7-4dad-bc1b-df53a7fc8877'
)""",
    """resource quantumDataContributorAssignments 'Microsoft.Authorization/roleAssignments@2022-04-01' = [
  for principalId in quantumDataContributorPrincipalIds: {
    name: guid(quantumWorkspace.id, principalId, quantumWorkspaceDataContributorRoleId)
    scope: quantumWorkspace
    properties: {
      principalId: principalId
      roleDefinitionId: quantumWorkspaceDataContributorRoleId
    }
  }
]""",
    """resource quantumDataReaderAssignments 'Microsoft.Authorization/roleAssignments@2022-04-01' = [
  for principalId in quantumDataReaderPrincipalIds: {
    name: guid(quantumWorkspace.id, principalId, quantumWorkspaceDataReaderRoleId)
    scope: quantumWorkspace
    properties: {
      principalId: principalId
      roleDefinitionId: quantumWorkspaceDataReaderRoleId
    }
  }
]""",
)


REFERENCE_TEMPLATES: Dict[str, Dict[str, str]] = {
    "HPC": {
        "reference": HPC_REFERENCE,
        "description": "Azure CycleCloud + Slurm HPC cluster scaffolding (HBv4/NDv4 compute)",
        "deploy_commands": (
            "az group create --name <rg> --location <region>\n"
            "az deployment group create --resource-group <rg> --template-file main.bicep \\\n"
            "  --parameters adminSshPublicKey=\"$(cat ~/.ssh/id_rsa.pub)\""
        ),
        "post_deploy_note": (
            "After deployment, install CycleCloud Workspace for Slurm from Azure Marketplace "
            "into the deployed VNet. See https://learn.microsoft.com/azure/cyclecloud/overview-ccws"
        ),
    },
    "AI_ML": {
        "reference": AI_ML_REFERENCE,
        "description": "Azure AI Foundry hub + project + AI Services (GPT, embeddings)",
        "deploy_commands": (
            "az group create --name <rg> --location <region>\n"
            "az deployment group create --resource-group <rg> --template-file main.bicep"
        ),
        "post_deploy_note": (
            "After deployment, deploy models (e.g. model-router, text-embedding-3-large) via the Foundry portal "
            "or by adding Microsoft.CognitiveServices/accounts/deployments resources to the template."
        ),
    },
    "QUANTUM": {
        "reference": QUANTUM_REFERENCE,
        "description": "Azure Quantum workspace with Quantinuum, IonQ, Rigetti, Microsoft providers",
        "deploy_commands": (
            "az group create --name <rg> --location eastus\n"
            "az deployment group create --resource-group <rg> --template-file main.bicep \\\n"
            "  --parameters quantumDataContributorPrincipalIds='[\"<entra-object-id>\"]'"
        ),
        "post_deploy_note": (
            "Before submitting jobs, pass the submitting managed identity or service principal "
            "object ID as quantumDataContributorPrincipalIds. Read-only principals can be passed "
            "as quantumDataReaderPrincipalIds. Connect with qdk.azure and managed identity."
        ),
    },
}


SYSTEM_PROMPT = """You are a Bicep template generator for Azure workspace provisioning.

Your job: tailor a reference Bicep template to a user's specific computational problem.

CRITICAL RULES:
- Use modern Bicep syntax (`resource X 'Provider/Type@apiVersion' = {}`)
- Use the latest stable API versions (2024+)
- Follow security best practices: managed identity, no public access, TLS 1.2+
- Size resources appropriately for the problem (small/medium/large workload)
- Include `@description()` decorators on all parameters
- Do NOT hardcode secrets  use `@secure()` parameters or Key Vault references
- Add `output` declarations for important resource IDs and endpoints
- Include a `deploymentNote` output with next-step guidance

SCHEMA INTEGRITY (avoid linter errors):
- Do NOT invent resource properties. Only use properties that exist in the reference template or are documented for the API version you target.
- Do NOT add `tags` to `Microsoft.MachineLearningServices/workspaces` (causes BCP037).
- Do NOT add `infrastructureEncryption` under `properties.encryption` on AI workspaces (use `keyVaultProperties` + `status` only if you need CMK).
- Do NOT add a `sku` block to `Microsoft.MachineLearningServices/workspaces` (it is not part of the schema).
- Do NOT add unnecessary `dependsOn` entries when the reference is implicit through symbolic name use.
- Do NOT declare parameters you don't reference in resources or outputs (causes no-unused-params warnings).
- Do NOT redeclare resources from the reference; KEEP the reference structure and only customize names, SKUs, region, descriptions, and add genuinely missing resources.
- For QUANTUM, preserve the contributor and reader principal parameters, built-in role IDs,
  and both roleAssignments resources. Never replace data-plane roles with generic Contributor.

OUTPUT: Return ONLY the Bicep source code. No markdown fences, no explanations. Just compilable Bicep starting with `// ` comment headers."""


class BicepWorkspaceGenerator:
    """Generates Bicep templates for HPC, AI/ML, or Quantum Azure workspaces."""

    def __init__(self):
        self.credential = DefaultAzureCredential()

    def _client(self) -> AzureOpenAI:
        token = self.credential.get_token("https://cognitiveservices.azure.com/.default")
        endpoint = ROUTER_ENDPOINT if USE_ROUTER else OPENAI_ENDPOINT
        return AzureOpenAI(
            azure_ad_token=token.token,
            azure_endpoint=endpoint,
            api_version="2024-10-21",
        )

    def _deployment(self) -> str:
        return ROUTER_DEPLOYMENT if USE_ROUTER else CODEGEN_DEPLOYMENT

    @staticmethod
    def _strip_fences(code: str) -> str:
        """Remove markdown code fences if the model adds them despite instructions."""
        m = re.search(r"```(?:bicep|hcl|terraform)?\s*(.+?)```", code, flags=re.DOTALL)
        if m:
            return m.group(1).strip()
        return code.strip()

    @staticmethod
    def get_reference(platform: str) -> Optional[Dict[str, str]]:
        """Return reference template metadata for a platform, or None."""
        return REFERENCE_TEMPLATES.get(platform.upper())

    @staticmethod
    def _require_platform_security_controls(code: str, platform: str) -> str:
        if platform != "QUANTUM":
            return code

        without_comments = re.sub(r"/\*.*?\*/", "", code, flags=re.DOTALL)
        without_comments = re.sub(
            r"(?m)^\s*//.*$", "", without_comments
        )
        compact = re.sub(r"\s+", " ", without_comments)
        missing = [
            f"access-control block {index}"
            for index, block in enumerate(
                QUANTUM_REQUIRED_ACCESS_BLOCKS, start=1
            )
            if re.sub(r"\s+", " ", block) not in compact
        ]
        assignments = re.findall(
            r"resource\s+\w+\s+'Microsoft\.Authorization/roleAssignments@"
            r"\d{4}-\d{2}-\d{2}'",
            without_comments,
        )
        if len(assignments) != 2:
            missing.append(
                f"exactly two Quantum role assignments (found {len(assignments)})"
            )
        if missing:
            raise RuntimeError(
                "Quantum Bicep customization removed required data-plane access controls: "
                + ", ".join(missing)
            )
        return code

    def generate(self, problem: str, platform: str = "AI_ML", customize: bool = True) -> str:
        """Generate a Bicep template for the given problem and platform.

        If customize=False, returns the reference template unchanged.
        If customize=True, asks the LLM to tailor it to the problem.
        """
        platform = platform.upper()
        ref = REFERENCE_TEMPLATES.get(platform)
        if not ref:
            raise ValueError(f"Unknown platform '{platform}'. Use one of: {list(REFERENCE_TEMPLATES)}")

        if not customize:
            return ref["reference"]

        user_msg = f"""PROBLEM: {problem}

TARGET PLATFORM: {platform} ({ref['description']})

REFERENCE TEMPLATE (modify resource sizes, region, names to fit the problem):
{ref['reference']}

Generate a customized Bicep template for this problem. Adjust SKUs based on workload size hints, change descriptions to mention the specific use case, and add any missing resources (e.g. additional model deployments for AI_ML, GPU-specific NCCL config for HPC, additional providers for QUANTUM)."""

        return self._request_template(platform, user_msg)

    def _request_template(self, platform: str, user_msg: str) -> str:
        client = self._client()
        resp = client.chat.completions.create(
            model=self._deployment(),
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_msg},
            ],
            max_completion_tokens=MAX_COMPLETION_TOKENS,
        )
        if not resp.choices:
            raise RuntimeError("model returned no Bicep choices")
        choice = resp.choices[0]
        code = self._strip_fences(choice.message.content or "")
        if not code:
            # `or ""` hid this, and an empty template compiles, so validation called it
            # a success and the page rendered with no code on it.
            usage = getattr(resp, "usage", None)
            raise RuntimeError(
                f"model returned no content (finish_reason={choice.finish_reason}, "
                f"model={getattr(resp, 'model', '?')}, "
                f"max_completion_tokens={MAX_COMPLETION_TOKENS}, usage={usage})"
            )
        return self._require_platform_security_controls(code, platform)

    def validate_bicep(self, code: str) -> Dict[str, Any]:
        """Require a successful build with a resource to create, not just valid syntax."""
        # An empty .bicep file compiles: exit 0, and 295 bytes of valid ARM JSON. So
        # "the compiler produced output" answered a neighbouring question to "is there
        # a template", and reported success for nothing at all.
        if not code.strip():
            return {
                "validated": False,
                "error": "no Bicep source to validate (generator returned an empty template)",
                "output_produced": False,
            }

        if not shutil.which("az"):
            return {"validated": False, "skipped": True, "reason": "az CLI not installed"}

        with tempfile.TemporaryDirectory() as td:
            bicep_path = Path(td) / "main.bicep"
            json_path = Path(td) / "main.json"
            bicep_path.write_text(code, encoding="utf-8")

            try:
                result = run_az(
                    ["bicep", "build", "--file", str(bicep_path), "--outfile", str(json_path)],
                    60,
                    check=False,
                )
            except (subprocess.TimeoutExpired, FileNotFoundError) as e:
                return {"validated": False, "error": str(e)[:200]}

            stderr = (result.stderr or "").strip().replace(str(bicep_path), bicep_path.name)
            stdout = (result.stdout or "").strip().replace(str(bicep_path), bicep_path.name)
            output_exists = json_path.exists() and json_path.stat().st_size > 0

            if result.returncode == 0 and output_exists and " : Error " not in stderr:
                try:
                    arm = json.loads(json_path.read_text(encoding="utf-8-sig"))
                except (OSError, UnicodeError, json.JSONDecodeError):
                    return {"validated": False, "error": "Could not read the compiled ARM template."}

                # Symbolic-name ARM templates use an object instead of an array and
                # can retain references to existing resources that will not be created.
                resources = arm.get("resources") if isinstance(arm, dict) else None
                if isinstance(resources, dict):
                    resources = list(resources.values())
                count = sum(
                    1 for item in resources
                    if isinstance(item, dict) and item.get("type") and not item.get("existing")
                ) if isinstance(resources, list) else 0
                if not count:
                    return {
                        "validated": False,
                        "resource_count": 0,
                        "error": "The compiled template contains no resources to deploy.",
                    }
                return {"validated": True, "resource_count": count, "warnings": stderr[:4000] or None}

            combined = stderr or stdout or f"Bicep build produced no usable template (exit {result.returncode})."
            error_lines = [
                line for line in combined.splitlines()
                if " : Error " in line or line.strip().startswith("ERROR:")
            ]
            error_summary = "\n".join(error_lines)[:2000] if error_lines else None

            return {
                "validated": False,
                "error": combined[:4000],
                "error_summary": error_summary,
                "output_produced": output_exists,
            }

    def generate_with_validation(self, problem: str, platform: str = "AI_ML") -> Dict[str, Any]:
        """Give a rejected draft one compiler-guided repair, never a substitute template."""
        platform = platform.upper()
        ref = REFERENCE_TEMPLATES.get(platform, {})

        code = self.generate(problem, platform, customize=True)
        validation = self.validate_bicep(code)
        # Pass line numbers and Bicep diagnostics, not local paths or CLI failures.
        diagnostics = re.findall(
            r"(?:\(\d+,\d+\) : )?Error BCP\d+:[^\r\n]+", validation.get("error_summary") or "",
        )
        if diagnostics:
            feedback = "\n".join(diagnostics)
            repair_prompt = (
                f"Fix the compiler errors in this {platform} workspace for: {problem}\n"
                "Keep the requested resources, access controls and parameter constraints. "
                "Return only the corrected Bicep.\n"
                f"COMPILER ERRORS:\n{feedback}\nDRAFT:\n{code}"
            )
            try:
                repaired = self._request_template(platform, repair_prompt)
            except (AzureError, OpenAIError, RuntimeError, TimeoutError) as exc:
                logging.getLogger(__name__).warning(
                    "Bicep repair failed (%s); retaining the rejected draft", type(exc).__name__,
                )
                validation["repair_failed"] = True
            else:
                code = repaired
                validation = self.validate_bicep(code)
        validation["attempt_count"] = 2 if diagnostics else 1
        validated = validation.get("validated") is True

        return {
            "bicep_template": code,
            "platform": platform,
            "validation": validation,
            "deploy_commands": ref.get("deploy_commands", "") if validated else "",
            "post_deploy_note": ref.get("post_deploy_note", "") if validated else "",
        }


def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: bicep_generator.py <problem description> [HPC|AI_ML|QUANTUM]")
        sys.exit(1)
    problem = sys.argv[1]
    platform = sys.argv[2] if len(sys.argv) > 2 else "AI_ML"

    gen = BicepWorkspaceGenerator()
    out = gen.generate_with_validation(problem, platform)

    print(f"=== Bicep Template ({platform}) ===")
    print(out["bicep_template"])
    print("\n=== Validation ===")
    print(json.dumps(out["validation"], indent=2))
    if out["validation"].get("validated") is not True:
        sys.exit(1)
    print("\n=== Deploy Commands ===")
    print(out["deploy_commands"])
    print("\n=== Post-Deploy ===")
    print(out["post_deploy_note"])


if __name__ == "__main__":
    main()
