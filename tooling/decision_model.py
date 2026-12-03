"""Ask Microsoft-Decision-1.1 what speedup a paper claims. An experiment, not a component.

ADR-0004 allows a decision model only where a labelled set can measure it and nothing it
returns reaches a verdict. This module is that experiment for the paper classifier:
eval_paper_classifier.py --classifier decision scores it on the same Zoo-labelled papers,
by the same over-claim rate, as the phrase matcher in agents/classifier/paper_classifier.py.
Nothing under agents/ imports it, and route_platform() still owns every verdict.

The request shape is Microsoft's: POST {endpoint}/providers/microsoft/v1/systemone with a
deployment name, a state and typed questions
(https://learn.microsoft.com/en-us/azure/foundry/foundry-models/how-to/use-foundry-models-microsoft-decision).
That page documents a choice answer's `choice` field. The `confidence` field read here is
documented by other providers of the same System One protocol and was returned by Microsoft's
endpoint on every call of the 2026-12-03 run; a response without it still abstains rather than
decides.
"""

from __future__ import annotations

import json
import math
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from agents.classifier.paper_classifier import (  # noqa: E402
    INDETERMINATE, STRONG, WEAK, PaperClassification,
)

ENDPOINT_ENV = "QGC_DECISION_ENDPOINT"
DEPLOYMENT_ENV = "QGC_DECISION_DEPLOYMENT"
# Optional: take the token from the az CLI account that owns this subscription.
SUBSCRIPTION_ENV = "QGC_DECISION_SUBSCRIPTION"
API_PATH = "/providers/microsoft/v1/systemone"
TOKEN_SCOPE = "https://cognitiveservices.azure.com/.default"
QUESTION = "speedup"
# A GlobalStandard deployment at capacity 50 allows 50 requests a minute, so a full run
# meets 429s; each is retried after the delay the service asks for.
MAX_ATTEMPTS = 6

# The same three classes the phrase matcher returns, so the two are scored identically.
# INDETERMINATE is an option rather than a fallback because Microsoft's guidance is to offer
# an abstention option when the model should not make a forced choice, and a forced choice
# between STRONG and WEAK is how an over-claim gets made.
SPEEDUP_CRITERIA = {
    STRONG: (
        "The abstract claims an exponential or superpolynomial speedup over the best "
        "known classical algorithm."
    ),
    WEAK: (
        "The abstract claims at most a polynomial speedup, such as quadratic or "
        "Grover-type, or argues that a quantum speedup is absent or can be matched "
        "by a classical algorithm."
    ),
    INDETERMINATE: (
        "The abstract does not state the size of a speedup, or states different sizes "
        "for different regimes."
    ),
}
SPEEDUP_INSTRUCTIONS = (
    "What size of quantum speedup over classical computation does this paper's abstract "
    "claim? Judge only what the abstract states."
)

# A starting point, not a measured optimum. The eval sweeps several thresholds from one set
# of calls so the operating point can be chosen from the over-claim rate it produces.
DEFAULT_MIN_CONFIDENCE = 0.9

Transport = Callable[[dict], dict]


class DecisionAPIError(RuntimeError):
    """The decision API did not return an answer this module can read."""


@dataclass
class Decision:
    choice: str
    confidence: float | None
    raw: dict[str, Any] = field(default_factory=dict)


def speedup_request(deployment: str, title: str, abstract: str) -> dict:
    return {
        "model": deployment,
        "state": {"title": title, "abstract": abstract},
        "questions": {
            QUESTION: {
                "type": "choice",
                "instructions": SPEEDUP_INSTRUCTIONS,
                "criteria": dict(SPEEDUP_CRITERIA),
            }
        },
    }


def read_choice(payload: Any, question: str = QUESTION,
                options: dict[str, str] = SPEEDUP_CRITERIA) -> Decision:
    """Read one choice answer, rejecting anything outside the options that were offered."""
    if not isinstance(payload, dict) or not isinstance(payload.get("answers"), dict):
        raise DecisionAPIError("response has no answers object")
    answer = payload["answers"].get(question)
    if not isinstance(answer, dict) or answer.get("type") != "choice":
        raise DecisionAPIError(f"response has no choice answer for {question!r}")
    choice = answer.get("choice")
    if choice not in options:
        raise DecisionAPIError(f"model chose an option that was not offered: {choice!r}")
    confidence = answer.get("confidence")
    # A value that is not a probability is treated as missing, so the answer abstains.
    if (isinstance(confidence, bool) or not isinstance(confidence, (int, float))
            or not math.isfinite(confidence) or not 0.0 <= confidence <= 1.0):
        confidence = None
    return Decision(choice=choice, confidence=confidence, raw=answer)


def to_classification(decision: Decision, min_confidence: float) -> PaperClassification:
    """Map a decision onto the phrase matcher's classes, abstaining below the threshold."""
    if decision.choice == INDETERMINATE:
        return PaperClassification(INDETERMINATE, [f"decision-model: {INDETERMINATE}"])
    if decision.confidence is None:
        return PaperClassification(
            INDETERMINATE, [f"decision-model: {decision.choice} with no confidence reported"])
    if decision.confidence < min_confidence:
        return PaperClassification(
            INDETERMINATE,
            [f"decision-model: {decision.choice} at {decision.confidence:.2f}, "
             f"below {min_confidence:.2f}"])
    return PaperClassification(
        decision.choice, [f"decision-model: {decision.choice} at {decision.confidence:.2f}"])


def decide_speedup(title: str, abstract: str, transport: Transport,
                   deployment: str) -> Decision | None:
    """One call per paper. Returns None for an empty paper rather than paying to abstain."""
    if not (title or "").strip() and not (abstract or "").strip():
        return None
    return read_choice(transport(speedup_request(deployment, title, abstract)))


def default_token() -> Callable[[], str]:
    from azure.identity import DefaultAzureCredential

    credential = DefaultAzureCredential()
    return lambda: credential.get_token(TOKEN_SCOPE).token


def cli_token(subscription: str) -> Callable[[], str]:
    """A token from the az CLI account that owns this subscription.

    DefaultAzureCredential takes the CLI's default account, which on a machine signed in to
    several tenants is often not the one that can reach the Foundry resource.
    """
    cached: dict[str, Any] = {}

    def token() -> str:
        if cached.get("expires_on", 0) - time.time() < 300:
            out = subprocess.run(
                ["az", "account", "get-access-token", "--subscription", subscription,
                 "--resource", "https://cognitiveservices.azure.com",
                 "--query", "{t:accessToken,e:expires_on}", "-o", "json"],
                capture_output=True, text=True, shell=os.name == "nt", check=False)
            if out.returncode != 0:
                raise DecisionAPIError(f"az could not get a token: {out.stderr.strip()[:300]}")
            data = json.loads(out.stdout)
            cached.update(token=data["t"], expires_on=float(data["e"]))
        return cached["token"]

    return token


def _retry_after(exc: urllib.error.HTTPError, attempt: int) -> float:
    header = exc.headers.get("Retry-After") if exc.headers else None
    try:
        return float(header)
    except (TypeError, ValueError):
        return min(60.0, 2.0 * 2 ** attempt)


def azure_transport(endpoint: str, token: Callable[[], str], timeout: float = 60.0,
                    sleep: Callable[[float], None] = time.sleep) -> Transport:
    """POST to a Foundry resource's decision endpoint with a Microsoft Entra ID token."""
    url = endpoint.rstrip("/") + API_PATH

    def send(body: dict) -> dict:
        data = json.dumps(body).encode("utf-8")
        for attempt in range(MAX_ATTEMPTS):
            request = urllib.request.Request(
                url,
                data=data,
                headers={
                    "Authorization": f"Bearer {token()}",
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                },
                method="POST",
            )
            try:
                with urllib.request.urlopen(request, timeout=timeout) as response:
                    return json.loads(response.read())
            except urllib.error.HTTPError as exc:
                if exc.code != 429 or attempt == MAX_ATTEMPTS - 1:
                    raise DecisionAPIError(f"decision API returned HTTP {exc.code}") from exc
                sleep(_retry_after(exc, attempt))
            except urllib.error.URLError as exc:
                raise DecisionAPIError(f"could not reach the decision API: {exc.reason}") from exc
            except (json.JSONDecodeError, UnicodeDecodeError) as exc:
                raise DecisionAPIError("decision API returned invalid JSON") from exc
        raise DecisionAPIError("unreachable")

    return send


def transport_from_env() -> tuple[Transport, str]:
    endpoint = os.environ.get(ENDPOINT_ENV)
    deployment = os.environ.get(DEPLOYMENT_ENV)
    if not endpoint or not deployment:
        raise DecisionAPIError(
            f"set {ENDPOINT_ENV} to the Foundry resource endpoint and {DEPLOYMENT_ENV} to "
            "the Microsoft-Decision-1.1 deployment name")
    subscription = os.environ.get(SUBSCRIPTION_ENV)
    token = cli_token(subscription) if subscription else default_token()
    return azure_transport(endpoint, token), deployment
