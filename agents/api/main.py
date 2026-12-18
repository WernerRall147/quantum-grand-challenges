"""Quantum Advantage Evaluator  FastAPI backend.

Exposes the orchestrator as an HTTP API for the website chat interface.
Deployed as an Azure Container App.

Usage:
    uvicorn agents.api.main:app --host 0.0.0.0 --port 8000
"""

import json
import logging
import os
import sys
from collections.abc import AsyncIterator
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

# Add project root to path
ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from agents.observability.trace import (  # noqa: E402  must follow sys.path setup
    exporter_status,
    span,
    start_trace,
    trace_payload,
)

logger = logging.getLogger(__name__)
MAX_PROBLEM_CHARS = 5000
MAX_ALGORITHM_CHARS = 100
MAX_PLATFORM_CHARS = 20

app = FastAPI(
    title="Quantum Advantage Evaluator API",
    description="Evaluates whether a scientific problem is better solved on quantum or HPC",
    version="1.0.0",
)

# CORS  allow the GitHub Pages frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://wernerrall147.github.io",
        "https://qgc-eval-api.jollysea-98a0f8cb.eastus.azurecontainerapps.io",
        "http://localhost:3000",
        "http://localhost:8000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class EvaluateRequest(BaseModel):
    problem: str = Field(max_length=MAX_PROBLEM_CHARS)
    generate_code: bool = False
    stream: bool = Field(default=False, description="Return the routing decision, then the full result as NDJSON.")


class EvaluateResponse(BaseModel):
    verdict: str
    confidence: float
    advantage_class: str
    recommended_algorithm: str
    recommended_platform: str = ""
    platform_reason: str = ""
    workspace_guidance: dict = {}
    troyer_filters: dict
    divincenzo_assessment: dict = {}
    red_flags: list
    hpc_alternative: str
    ai_alternative: str = ""
    explanation: str
    similar_problems: list
    references: list
    model_dissent: dict = {}
    error_correction_codes: list = []
    model_used: str = ""
    tokens_used: int = 0
    model_seconds: float = 0.0
    used_agent: bool = False
    qsharp_code: str = ""
    estimation: dict = {}
    resource_estimate_pareto: list = []
    bicep_template: str = ""
    bicep_validation: dict = {}
    bicep_deploy_commands: str = ""
    bicep_post_deploy_note: str = ""
    cost_analysis: dict = {}
    architecture: dict = {}
    architecture_diagram: str = ""
    solution_pricing: dict = {}
    # Every step of the pipeline that produced the fields above, in order, with
    # what each one decided. Costs about 1-2 KB. This is what makes the ordering
    # claim - router first, model fourth - checkable by whoever is reading the
    # response rather than a promise made in the docs.
    trace: dict = {}


class CodeRequest(BaseModel):
    problem: str = Field(max_length=MAX_PROBLEM_CHARS)
    algorithm: str = Field(default="QPE", max_length=MAX_ALGORITHM_CHARS)


class BicepRequest(BaseModel):
    problem: str = Field(max_length=MAX_PROBLEM_CHARS)
    # HPC | AI_ML | QUANTUM
    platform: str = Field(default="AI_ML", max_length=MAX_PLATFORM_CHARS)


# Lazy-load the evaluator to avoid import overhead on cold start
_evaluator = None
_codegen = None
_bicepgen = None


def get_evaluator():
    global _evaluator
    if _evaluator is None:
        from agents.orchestrator.evaluate import QuantumEvaluator
        _evaluator = QuantumEvaluator()
    return _evaluator


def get_codegen():
    global _codegen
    if _codegen is None:
        from agents.code_generator.generate import QSharpCodeGenerator
        _codegen = QSharpCodeGenerator()
    return _codegen


def get_bicepgen():
    global _bicepgen
    if _bicepgen is None:
        from agents.code_generator.bicep_generator import BicepWorkspaceGenerator
        _bicepgen = BicepWorkspaceGenerator()
    return _bicepgen


def _public_trace_payload():
    """Keep span status visible without publishing exception details."""
    trace = trace_payload()
    for span_entry in trace.get("spans") or []:
        if span_entry.get("error"):
            span_entry["error"] = "details redacted"
    return trace


@app.get("/")
def health():
    # The exporter's own status is reported rather than assumed. An exporter that
    # silently does nothing is the failure mode this repo has shipped before, so
    # "why is Azure export off" is answerable without reading container logs.
    return {
        "status": "ok",
        "service": "quantum-advantage-evaluator",
        "tracing": exporter_status(),
    }


@app.post(
    "/api/evaluate",
    response_model=EvaluateResponse,
    responses={200: {"content": {"application/x-ndjson": {"schema": {"type": "string"}}}}},
)
def evaluate(request: EvaluateRequest):
    if not request.problem.strip():
        raise HTTPException(status_code=400, detail="Problem description is required")

    if request.stream:
        return StreamingResponse(
            _stream_evaluation(request),
            media_type="application/x-ndjson",
            headers={"Cache-Control": "no-store, no-transform", "X-Accel-Buffering": "no"},
        )

    try:
        with start_trace("POST /api/evaluate"):
            result = get_evaluator().evaluate(request.problem.strip())
            return _final_response(request, result)
    except Exception as exc:
        logger.exception("Evaluation failed")
        raise HTTPException(status_code=500, detail="Evaluation failed") from exc


async def _stream_evaluation(request: EvaluateRequest) -> AsyncIterator[str]:
    # Keep the trace in one async context across the yield. Only blocking work
    # runs in the thread pool, which propagates that context to each worker.
    try:
        with start_trace("POST /api/evaluate"):
            evaluator = await run_in_threadpool(get_evaluator)
            routed = await run_in_threadpool(evaluator.route_problem, request.problem.strip())
            yield json.dumps({"type": "verdict", "data": routed.verdict_fields()}) + "\n"
            result = await run_in_threadpool(evaluator.complete_evaluation, routed)
            response = await run_in_threadpool(_final_response, request, result)
        yield json.dumps({"type": "result", "data": response.model_dump(mode="json")}, allow_nan=False) + "\n"
    except Exception:
        # Headers have already been sent. Never put an internal exception on the wire.
        logger.exception("Streaming evaluation failed")
        yield '{"type":"error","detail":"Evaluation failed"}\n'


def _final_response(request: EvaluateRequest, result: dict) -> EvaluateResponse:
    if request.generate_code:
        verdict = result.get("verdict", "").upper()
        platform = result.get("recommended_platform", "").upper()
        if verdict == "QUANTUM_ADVANTAGE" or platform == "QUANTUM":
            try:
                with span("9. generate Q# + resource estimate"):
                    codegen = get_codegen()
                    code_out = codegen.generate_with_estimate(
                        request.problem.strip(),
                        algorithm=result.get("recommended_algorithm", "QPE"),
                        multi_profile=True,
                    )
                    result["qsharp_code"] = code_out.get("qsharp_code", "")
                    estimation = code_out.get("estimation", {})
                    result["estimation"] = estimation
                    result["resource_estimate_pareto"] = estimation.get("pareto_table", [])
            except Exception:  # noqa: BLE001
                logger.exception("Q# generation failed")
                result["qsharp_code"] = ""
                result["estimation"] = {"error": "Q# generation failed"}
                result["resource_estimate_pareto"] = []
        elif platform in ("HPC", "AI_ML"):
            try:
                with span("9. generate Bicep workspace", platform=platform) as _bicep_span:
                    bicepgen = get_bicepgen()
                    bicep_out = bicepgen.generate_with_validation(
                        request.problem.strip(), platform=platform,
                    )
                    result["bicep_template"] = bicep_out.get("bicep_template", "")
                    result["bicep_validation"] = bicep_out.get("validation", {})
                    result["bicep_deploy_commands"] = bicep_out.get("deploy_commands", "")
                    result["bicep_post_deploy_note"] = bicep_out.get("post_deploy_note", "")
                    _bicep_span.set(
                        chars=len(result["bicep_template"]),
                        valid=bool((result["bicep_validation"] or {}).get("valid")),
                    )
            except Exception:  # noqa: BLE001
                logger.exception("Bicep generation failed")
                result["bicep_template"] = ""
                result["bicep_validation"] = {"error": "Bicep generation failed"}

        try:
            confidence = float(result.get("confidence") or 0.0)
            min_conf = float(os.environ.get("QGC_ARCH_MIN_CONFIDENCE", "0.6"))
            if confidence >= min_conf:
                with span("10. architecture + pricing", confidence=confidence):
                    from agents.code_generator.architecture import build_architecture
                    from agents.classifier.cost_model import price_solution
                    is_quantum = verdict == "QUANTUM_ADVANTAGE" or platform in ("QUANTUM", "HYBRID")
                    resolved_platform = platform or ("QUANTUM" if is_quantum else "AI_ML")
                    q_target = (result.get("cost_analysis") or {}).get("recommended_quantum_target") if is_quantum else None
                    estimation = result.get("estimation") or {}
                    arch = build_architecture(
                        platform=resolved_platform,
                        algorithm=result.get("recommended_algorithm", ""),
                        estimation=estimation,
                        quantum_target=q_target,
                        confidence=confidence,
                    )
                    result["architecture"] = arch
                    result["architecture_diagram"] = arch.get("mermaid", "")
                    result["solution_pricing"] = price_solution(
                        platform=resolved_platform,
                        algorithm=result.get("recommended_algorithm", ""),
                        estimation=estimation,
                        quantum_target=q_target,
                    )
        except Exception:  # noqa: BLE001
            logger.exception("Architecture and pricing generation failed")
            result.setdefault("architecture", {})
            result.setdefault("architecture_diagram", "")
            result.setdefault(
                "solution_pricing",
                {"error": "Architecture and pricing generation failed"},
            )

    result["trace"] = _public_trace_payload()
    return EvaluateResponse.model_validate(result)


@app.post("/api/generate-code")
def generate_code(request: CodeRequest):
    """Generate Q# code for a problem + algorithm, compile, and estimate resources."""
    if not request.problem.strip():
        raise HTTPException(status_code=400, detail="Problem description is required")
    try:
        codegen = get_codegen()
        return codegen.generate_with_estimate(request.problem.strip(), request.algorithm)
    except Exception as exc:
        logger.exception("Code generation failed")
        raise HTTPException(status_code=500, detail="Code generation failed") from exc


@app.post("/api/generate-bicep")
def generate_bicep(request: BicepRequest):
    """Generate a Bicep workspace template for HPC, AI/ML, or Quantum platforms.

    Use this for problems that don't pass Troyer quantum filters but need
    Azure infrastructure provisioning.
    """
    if not request.problem.strip():
        raise HTTPException(status_code=400, detail="Problem description is required")
    platform = request.platform.upper()
    if platform not in ("HPC", "AI_ML", "QUANTUM"):
        raise HTTPException(status_code=400, detail="platform must be HPC | AI_ML | QUANTUM")
    try:
        bicepgen = get_bicepgen()
        return bicepgen.generate_with_validation(request.problem.strip(), platform=platform)
    except Exception as exc:
        logger.exception("Bicep generation failed")
        raise HTTPException(status_code=500, detail="Bicep generation failed") from exc


@app.get("/api/algorithms")
def list_algorithms():
    """List all algorithms in the knowledge base."""
    try:
        evaluator = get_evaluator()
        algos = evaluator.kb.search_algorithms("quantum algorithm", top=20)
        return {"algorithms": algos}
    except Exception as exc:
        logger.exception("Algorithm lookup failed")
        raise HTTPException(status_code=500, detail="Algorithm lookup failed") from exc


@app.get("/api/reference-problems")
def list_reference_problems():
    """List active reference problems."""
    try:
        evaluator = get_evaluator()
        active = evaluator.kb.get_reference_problems("active")
        archived = evaluator.kb.get_reference_problems("archived")
        return {"active": active, "archived": archived}
    except Exception as exc:
        logger.exception("Reference problem lookup failed")
        raise HTTPException(status_code=500, detail="Reference problem lookup failed") from exc
