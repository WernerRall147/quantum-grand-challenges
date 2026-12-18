"""Tests for the Bicep workspace code generator  offline, no Azure required."""

import json
import shutil
import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from agents.code_generator.bicep_generator import (
    BicepWorkspaceGenerator,
    REFERENCE_TEMPLATES,
    HPC_REFERENCE,
    AI_ML_REFERENCE,
    QUANTUM_REFERENCE,
)
from agents.code_generator.architecture import build_architecture


class TestReferenceTemplates:
    """Verify reference templates are well-formed Bicep."""

    def test_three_platforms_supported(self):
        assert "HPC" in REFERENCE_TEMPLATES
        assert "AI_ML" in REFERENCE_TEMPLATES
        assert "QUANTUM" in REFERENCE_TEMPLATES

    def test_hpc_has_compute_sku(self):
        assert "computeVmSku" in HPC_REFERENCE
        assert "Standard_HB" in HPC_REFERENCE  # MPI-class compute
        assert "Standard_ND" in HPC_REFERENCE  # GPU
        assert "vnet" in HPC_REFERENCE.lower()

    def test_ai_ml_has_foundry_hub(self):
        assert "Microsoft.MachineLearningServices/workspaces" in AI_ML_REFERENCE
        assert "kind: 'Hub'" in AI_ML_REFERENCE
        assert "kind: 'Project'" in AI_ML_REFERENCE
        assert "Microsoft.CognitiveServices/accounts" in AI_ML_REFERENCE

    def test_quantum_has_workspace_and_providers(self):
        assert "Microsoft.Quantum/workspaces" in QUANTUM_REFERENCE
        assert "quantinuum" in QUANTUM_REFERENCE
        assert "ionq" in QUANTUM_REFERENCE
        assert "rigetti" in QUANTUM_REFERENCE

    def test_quantum_requires_data_plane_contributor_and_optional_reader(self):
        assert "@minLength(1)" in QUANTUM_REFERENCE
        assert "param quantumDataContributorPrincipalIds array" in QUANTUM_REFERENCE
        assert "param quantumDataReaderPrincipalIds array = []" in QUANTUM_REFERENCE
        assert "c1410b24-3e69-4857-8f86-4d0a2e603250" in QUANTUM_REFERENCE
        assert "27af9d98-85b7-4dad-bc1b-df53a7fc8877" in QUANTUM_REFERENCE
        assert "quantumDataContributorAssignments 'Microsoft.Authorization/roleAssignments@2022-04-01'" in QUANTUM_REFERENCE
        assert "quantumDataReaderAssignments 'Microsoft.Authorization/roleAssignments@2022-04-01'" in QUANTUM_REFERENCE

    def test_all_templates_use_modern_api_versions(self):
        """All API versions should be 2024+ for stable, 2025+ for preview.

        Exception: Microsoft.Insights/components is GA at 2020-02-02 (no newer
        version published yet).
        """
        for platform, ref in REFERENCE_TEMPLATES.items():
            template = ref["reference"]
            import re
            # Find resource declarations: 'Provider/Type@apiVersion'
            resources = re.findall(r"'(Microsoft\.[A-Za-z]+/[A-Za-z/]+)@(20\d{2}-\d{2}-\d{2}(?:-preview)?)'", template)
            assert len(resources) > 0, f"{platform} has no API versions"
            for provider_type, version in resources:
                year = int(version.split("-")[0])
                # Application Insights and role assignments use the current stable
                # API versions documented for those resource types.
                if provider_type.startswith(
                    ("Microsoft.Insights/", "Microsoft.Authorization/roleAssignments")
                ):
                    continue
                assert year >= 2024, f"{platform} {provider_type} uses outdated API {version}"

    def test_all_templates_have_security_practices(self):
        """No public blob access, TLS 1.2+ where applicable."""
        for platform in ("HPC", "AI_ML", "QUANTUM"):
            template = REFERENCE_TEMPLATES[platform]["reference"]
            if "Microsoft.Storage/storageAccounts" in template:
                assert "minimumTlsVersion" in template, f"{platform} storage missing TLS config"
                assert "allowBlobPublicAccess: false" in template, f"{platform} storage allows public access"

    def test_all_templates_have_metadata(self):
        for platform, ref in REFERENCE_TEMPLATES.items():
            assert ref.get("description"), f"{platform} missing description"
            assert ref.get("deploy_commands"), f"{platform} missing deploy commands"
            assert ref.get("post_deploy_note"), f"{platform} missing post-deploy note"


class TestBicepGeneratorBasics:
    """Test the generator class without invoking Azure OpenAI."""

    def test_get_reference_returns_metadata(self):
        ref = BicepWorkspaceGenerator.get_reference("AI_ML")
        assert ref is not None
        assert "reference" in ref
        assert "description" in ref

    def test_get_reference_unknown_returns_none(self):
        assert BicepWorkspaceGenerator.get_reference("UNKNOWN") is None

    def test_get_reference_case_insensitive(self):
        assert BicepWorkspaceGenerator.get_reference("ai_ml") is not None
        assert BicepWorkspaceGenerator.get_reference("hpc") is not None
        assert BicepWorkspaceGenerator.get_reference("quantum") is not None

    def test_strip_fences_removes_markdown(self):
        gen = BicepWorkspaceGenerator.__new__(BicepWorkspaceGenerator)
        wrapped = "```bicep\nparam foo string\n```"
        assert gen._strip_fences(wrapped) == "param foo string"

    def test_strip_fences_passthrough(self):
        gen = BicepWorkspaceGenerator.__new__(BicepWorkspaceGenerator)
        plain = "// Hello\nparam foo string = 'bar'"
        assert gen._strip_fences(plain) == plain

    def test_generate_no_customize_returns_reference(self):
        """customize=False should return the reference template unchanged (no LLM call)."""
        gen = BicepWorkspaceGenerator.__new__(BicepWorkspaceGenerator)
        out = gen.generate("any problem", "AI_ML", customize=False)
        assert out == AI_ML_REFERENCE

    def test_generate_unknown_platform_raises(self):
        gen = BicepWorkspaceGenerator.__new__(BicepWorkspaceGenerator)
        with pytest.raises(ValueError):
            gen.generate("problem", "UNKNOWN", customize=False)


class TestBicepValidation:
    """Test the validation harness (gracefully skips when az CLI missing)."""

    @pytest.mark.parametrize("resources", [[], {"old": {"type": "Microsoft.Storage/storageAccounts", "existing": True}}])
    def test_compiling_without_creating_resources_is_not_a_workspace(self, monkeypatch, resources):
        from agents.code_generator import bicep_generator

        def compile_template(args, timeout, check):
            Path(args[-1]).write_text(json.dumps({"resources": resources}), encoding="utf-8")
            return subprocess.CompletedProcess(args, 0, "", "")

        monkeypatch.setattr(shutil, "which", lambda name: "az")
        monkeypatch.setattr(bicep_generator, "run_az", compile_template)
        gen = BicepWorkspaceGenerator.__new__(BicepWorkspaceGenerator)
        result = gen.validate_bicep("// resource placeholder\nparam region string = 'eastus'")

        assert result["validated"] is False
        assert "resource" in result["error"]

    @pytest.mark.skipif(not shutil.which("az"), reason="az CLI not installed")
    def test_compiler_rejection_gets_one_checked_repair(self, monkeypatch):
        gen = BicepWorkspaceGenerator.__new__(BicepWorkspaceGenerator)
        client = _FakeClient(content=None)
        invalid = AI_ML_REFERENCE.replace("= 'qgcai'", "= 'exceedsmaxlength'")
        complete = Mock(side_effect=[
            _FakeClient._Response(invalid), _FakeClient._Response(AI_ML_REFERENCE),
        ])
        monkeypatch.setattr(client.chat.completions, "create", complete)
        monkeypatch.setattr(gen, "_client", lambda: client)
        out = gen.generate_with_validation("Train a classifier", "AI_ML")

        assert out["validation"]["validated"] is True, out["validation"]
        assert out["validation"]["resource_count"] > 0
        assert out["bicep_template"] == AI_ML_REFERENCE.strip()
        assert out["deploy_commands"] and out["post_deploy_note"]
        assert "BCP332" in complete.call_args.kwargs["messages"][-1]["content"]

    def test_failed_repair_keeps_the_diagnostic_but_not_deployment_advice(self, monkeypatch):
        gen = BicepWorkspaceGenerator.__new__(BicepWorkspaceGenerator)
        monkeypatch.setattr(gen, "_client", lambda: _FakeClient(content="invalid"))
        validate = Mock(return_value={
            "validated": False, "error": "Invalid token",
            "error_summary": "main.bicep(61,5) : Error BCP001: Unrecognized token",
        })
        monkeypatch.setattr(gen, "validate_bicep", validate)
        result = gen.generate_with_validation("Train a classifier")

        assert validate.call_count == 2
        assert result["validation"]["error"] == "Invalid token"
        assert not result["deploy_commands"] and not result["post_deploy_note"]

    @pytest.mark.parametrize("failure", ["timeout", "empty", "missing_roles"])
    def test_unavailable_repair_preserves_rejected_draft(self, monkeypatch, failure):
        from fastapi.testclient import TestClient

        from agents.api import main

        draft = QUANTUM_REFERENCE + "\ninvalid"
        repair = {
            "timeout": TimeoutError("private detail"),
            "empty": _FakeClient(content=None),
            "missing_roles": _FakeClient(content="param location string"),
        }[failure]
        gen = BicepWorkspaceGenerator.__new__(BicepWorkspaceGenerator)
        monkeypatch.setattr(gen, "_client", Mock(side_effect=[_FakeClient(draft), repair]))
        error = "main.bicep(61,5) : Error BCP001: Unrecognized token"
        validate = Mock(return_value={"validated": False, "error": error, "error_summary": error})
        monkeypatch.setattr(gen, "validate_bicep", validate)
        monkeypatch.setattr(main, "get_bicepgen", lambda: gen)
        response = TestClient(main.app).post("/api/generate-bicep", json={
            "problem": "Set up a workspace", "platform": "QUANTUM",
        })

        assert response.status_code == 200 and "private detail" not in response.text
        result = response.json()
        assert result["bicep_template"] == draft
        assert result["validation"]["validated"] is False
        assert result["validation"]["repair_failed"] is True
        assert result["validation"]["error"] == error
        assert not result["deploy_commands"] and not result["post_deploy_note"]
        validate.assert_called_once_with(draft)

    def test_quantum_reference_compiles_with_role_assignments(self):
        result = BicepWorkspaceGenerator.__new__(
            BicepWorkspaceGenerator
        ).validate_bicep(QUANTUM_REFERENCE)

        if result.get("skipped"):
            pytest.skip(result["reason"])
        assert result["validated"], result

    def test_validate_skips_without_az_cli(self):
        """If az CLI is not installed, validation should skip gracefully (not crash)."""
        gen = BicepWorkspaceGenerator.__new__(BicepWorkspaceGenerator)
        result = gen.validate_bicep("// test")
        # Either validated successfully or skipped  never crashes
        assert "validated" in result
        if not result["validated"]:
            assert "skipped" in result or "error" in result


class TestArchitectureDiagrams:
    def test_model_generated_labels_cannot_inject_mermaid_directives(self):
        architecture = build_architecture(
            platform="QUANTUM",
            algorithm='QPE"]\n    click api "javascript:alert(1)',
        )
        diagram = architecture["mermaid"]

        assert "\n    click api" not in diagram
        assert "&quot;" in diagram


class TestEmptyOutputIsNotSuccess:
    """The failure the website showed: an artefact-free response reported as fine.

    `az bicep build` on an empty file exits 0 and writes 295 bytes of valid ARM
    JSON, so "the compiler produced output" was true while there was no template.
    Production returned bicep_validation {'validated': True} beside a
    zero-character bicep_template, and the page rendered an error with no reason.
    """

    @pytest.mark.parametrize("code", ["", "   ", "\n\n\t "])
    def test_empty_template_does_not_validate(self, code):
        result = BicepWorkspaceGenerator.__new__(BicepWorkspaceGenerator).validate_bicep(code)

        assert result["validated"] is False
        assert "error" in result

    def test_empty_model_response_raises_instead_of_returning_nothing(self):
        gen = BicepWorkspaceGenerator.__new__(BicepWorkspaceGenerator)
        gen._client = lambda: _FakeClient(content=None)
        gen._deployment = lambda: "fake-deployment"

        with pytest.raises(RuntimeError) as excinfo:
            gen.generate("any problem", platform="AI_ML", customize=True)

        # The message has to carry why, or the next person sees a blank page again.
        assert "finish_reason" in str(excinfo.value)
        assert "max_completion_tokens" in str(excinfo.value)

    def test_normal_response_still_returns_the_template(self):
        gen = BicepWorkspaceGenerator.__new__(BicepWorkspaceGenerator)
        gen._client = lambda: _FakeClient(content="param location string = 'eastus'")
        gen._deployment = lambda: "fake-deployment"

        assert gen.generate("any problem", platform="AI_ML") == "param location string = 'eastus'"

    def test_quantum_customization_cannot_remove_data_plane_roles(self):
        gen = BicepWorkspaceGenerator.__new__(BicepWorkspaceGenerator)
        gen._client = lambda: _FakeClient(content="param location string = 'eastus'")
        gen._deployment = lambda: "fake-deployment"

        with pytest.raises(RuntimeError, match="data-plane access controls"):
            gen.generate("any problem", platform="QUANTUM")

    @pytest.mark.parametrize(
        "mutated",
        [
            QUANTUM_REFERENCE.replace(
                "for principalId in quantumDataContributorPrincipalIds:",
                "for principalId in []:",
            ),
            QUANTUM_REFERENCE.replace(
                "roleDefinitionId: quantumWorkspaceDataContributorRoleId",
                "roleDefinitionId: quantumWorkspaceDataReaderRoleId",
            ),
            QUANTUM_REFERENCE
            + """
resource genericRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(quantumWorkspace.id, 'generic')
  scope: quantumWorkspace
  properties: {
    principalId: quantumDataContributorPrincipalIds[0]
    roleDefinitionId: subscriptionResourceId(
      'Microsoft.Authorization/roleDefinitions',
      'b24988ac-6180-42a0-ab88-20f7382dd24c'
    )
  }
}
""",
        ],
    )
    def test_quantum_customization_cannot_mutate_effective_roles(self, mutated):
        gen = BicepWorkspaceGenerator.__new__(BicepWorkspaceGenerator)
        gen._client = lambda: _FakeClient(content=mutated)
        gen._deployment = lambda: "fake-deployment"

        with pytest.raises(RuntimeError, match="data-plane access controls"):
            gen.generate("any problem", platform="QUANTUM")


class _FakeClient:
    """Minimal stand-in for the generator's chat client."""

    class _Message:
        def __init__(self, content):
            self.content = content

    class _Choice:
        def __init__(self, content):
            self.message = _FakeClient._Message(content)
            self.finish_reason = "length"

    class _Response:
        def __init__(self, content):
            self.choices = [_FakeClient._Choice(content)]
            self.usage = None
            self.model = "fake"

    class _Completions:
        def __init__(self, content):
            self._content = content

        def create(self, **kwargs):
            return _FakeClient._Response(self._content)

    class _Chat:
        def __init__(self, content):
            self.completions = _FakeClient._Completions(content)

    def __init__(self, content):
        self.chat = _FakeClient._Chat(content)


class TestAPIBicepIntegration:
    """Verify API model includes new Bicep fields."""

    def test_api_response_has_bicep_fields(self):
        try:
            from agents.api.main import EvaluateResponse, BicepRequest
        except ImportError:
            pytest.skip("FastAPI not installed")

        fields = EvaluateResponse.model_fields
        assert "bicep_template" in fields
        assert "bicep_validation" in fields
        assert "bicep_deploy_commands" in fields
        assert "bicep_post_deploy_note" in fields

        # BicepRequest exists with platform field
        req = BicepRequest(problem="test", platform="HPC")
        assert req.platform == "HPC"
