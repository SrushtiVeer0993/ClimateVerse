"""Local Ollama inference for ClimateVerse. Never calls a cloud AI API."""
from __future__ import annotations

import json
import logging
import re
import time
from typing import Any, Dict, List, Optional

import httpx

from app.config import settings

logger = logging.getLogger(__name__)


class OllamaError(RuntimeError):
    """Classified local-model failure. Safe to return to the API/UI."""

    def __init__(self, category: str, message: str, guidance: str = "", status_code: int = 503):
        super().__init__(message)
        self.category = category
        self.guidance = guidance
        self.status_code = status_code

    def as_dict(self) -> Dict[str, str]:
        return {"category": self.category, "message": str(self), "guidance": self.guidance}


def ollama_base_url() -> str:
    return (getattr(settings, "OLLAMA_BASE_URL", None) or "http://localhost:11434").rstrip("/")


def ollama_model() -> str:
    return (getattr(settings, "OLLAMA_MODEL", None) or "qwen2.5:3b").strip()


def ollama_timeout(override: Optional[float] = None) -> float:
    configured = override if override is not None else getattr(settings, "OLLAMA_TIMEOUT_SECONDS", 120)
    return max(1.0, float(configured or 120))


def ollama_max_attempts() -> int:
    return max(1, min(2, int(getattr(settings, "OLLAMA_MAX_ATTEMPTS", 2) or 2)))


def ollama_max_concurrency() -> int:
    return max(1, min(2, int(getattr(settings, "OLLAMA_MAX_CONCURRENCY", 2) or 2)))


def ollama_num_predict(override: Optional[int] = None) -> int:
    configured = override if override is not None else getattr(settings, "OLLAMA_NUM_PREDICT", 700)
    return max(128, min(1200, int(configured or 700)))


def ollama_synthesis_num_predict() -> int:
    return ollama_num_predict(getattr(settings, "OLLAMA_SYNTHESIS_NUM_PREDICT", 768))


def ollama_debate_timeout() -> float:
    return max(30.0, float(getattr(settings, "OLLAMA_DEBATE_TIMEOUT_SECONDS", 240) or 240))


PULL_GUIDANCE = (
    "Install Ollama from https://ollama.com, start it, then pull the model with: "
    "ollama pull {model}. Debate uses only this local model (OLLAMA_BASE_URL={url}, "
    "OLLAMA_MODEL={model}). It will not download a model during a debate request."
)


def _guidance() -> str:
    return PULL_GUIDANCE.format(model=ollama_model(), url=ollama_base_url())


def _normalize_model_name(name: str) -> str:
    return (name or "").split(":")[0].strip().lower()


def check_ollama() -> Dict[str, Any]:
    """Ping Ollama and confirm the configured model is present. Does not pull."""
    url = ollama_base_url()
    model = ollama_model()
    try:
        with httpx.Client(timeout=5.0) as client:
            response = client.get(f"{url}/api/tags")
    except httpx.TimeoutException as exc:
        raise OllamaError(
            "timeout",
            f"Ollama did not respond at {url} within 5 seconds.",
            _guidance(),
        ) from exc
    except httpx.RequestError as exc:
        raise OllamaError(
            "unavailable",
            f"Ollama is not reachable at {url}. Start the Ollama application or run `ollama serve`.",
            _guidance(),
        ) from exc

    if response.status_code >= 400:
        raise OllamaError(
            "unavailable",
            f"Ollama returned HTTP {response.status_code} from {url}/api/tags.",
            _guidance(),
            status_code=502,
        )

    try:
        payload = response.json()
    except ValueError as exc:
        raise OllamaError("malformed_response", "Ollama /api/tags did not return JSON.", _guidance()) from exc

    names: List[str] = []
    for item in payload.get("models") or []:
        n = item.get("name") or item.get("model") or ""
        if n:
            names.append(n)

    exact = model in names
    family_match = any(
        n == model or n.startswith(model + ":") or _normalize_model_name(n) == _normalize_model_name(model)
        for n in names
    )
    if not exact and not family_match:
        listed = ", ".join(names[:12]) or "(none listed)"
        raise OllamaError(
            "model_missing",
            f"Ollama is running but the model '{model}' is not installed. Installed models: {listed}.",
            _guidance(),
        )
    return {"ok": True, "base_url": url, "model": model, "installed": names}


def _parse_json_object(text: str) -> Dict[str, Any]:
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", (text or "").strip())
    try:
        result = json.loads(cleaned)
    except ValueError:
        start, end = cleaned.find("{"), cleaned.rfind("}")
        if start < 0 or end <= start:
            raise OllamaError("invalid_json", "The local model reply was not valid JSON.", "")
        try:
            result = json.loads(cleaned[start : end + 1])
        except ValueError as exc:
            raise OllamaError("invalid_json", "The local model reply was not valid JSON.", "") from exc
    if not isinstance(result, dict):
        raise OllamaError("invalid_json", "The local model reply was JSON but not an object.", "")
    return result


def _output_schema(prompt: str) -> Dict[str, Any]:
    string_list = {"type": "array", "items": {"type": "string"}}
    if "You are the ClimateVerse general chat assistant" in prompt:
        return {
            "type": "object",
            "properties": {"reply": {"type": "string"}},
            "required": ["reply"],
        }
    if "You are the ClimateVerse Policy Planning Copilot" in prompt:
        nullable_string = {"type": ["string", "null"]}
        nullable_number = {"type": ["number", "null"]}
        return {
            "type": "object",
            "properties": {
                "intent": {"type": "string", "enum": [
                    "casual", "capability_question", "climate_planning",
                    "incomplete", "ambiguous", "invalid",
                ]},
                "needs_clarification": {"type": "boolean"},
                "missing_information": string_list,
                "correction": {"type": "string"},
                "city": nullable_string,
                "goal_domain": {"type": "string"},
                "goal_metric": {"type": "string"},
                "goal_direction": {"type": "string"},
                "domain": nullable_string,
                "indicator": nullable_string,
                "goal_action": nullable_string,
                "target": nullable_number,
                "target_unit": {"type": "string"},
                "target_direction": {"type": "string"},
                "budget": nullable_number,
                "budget_currency": {"type": "string"},
                "budget_unit": {"type": "string"},
                "deadline": {"type": ["integer", "null"]},
                "location": nullable_string,
                "constraints": string_list,
                "detected_keywords": string_list,
                "interventions": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "type": {"type": "string"},
                            "priority": {"type": "string", "enum": [
                                "low", "medium", "high",
                            ]},
                        },
                        "required": ["type", "priority"],
                    },
                },
                "requested_interventions_v2": string_list,
                "unsupported_requests": string_list,
                "priorities": {"type": "object"},
                "reply": {"type": "string"},
            },
            "required": [
                "intent", "needs_clarification", "missing_information", "correction",
                "city", "goal_domain", "goal_metric", "goal_direction", "domain",
                "indicator", "goal_action", "target", "target_unit", "target_direction",
                "budget", "budget_currency", "budget_unit", "deadline", "location",
                "constraints", "detected_keywords", "interventions",
                "requested_interventions_v2", "unsupported_requests", "priorities", "reply",
            ],
        }
    if "You write plain-language explanations of climate policies" in prompt:
        return {
            "type": "object",
            "properties": {
                "overview": {"type": "string"},
                "why": {"type": "string"},
            },
            "required": ["overview", "why"],
        }
    if ("Return zero to two distinct issues" in prompt
            or "one or two distinct, policy-specific findings" in prompt
            or "Return zero, one, or two distinct findings." in prompt):
        return {
            "type": "object",
            "properties": {
                "issues": {
                    "type": "array",
                    "maxItems": 2,
                    "items": {
                        "type": "object",
                        "properties": {
                            "problem": {"type": "string"},
                            "impact": {"type": "string"},
                            "suggested_solution": {"type": "string"},
                            "evidence_ids": string_list,
                            "evidence_status": {"type": "string", "enum": [
                                "model_supported", "planning_assumption", "needs_verification",
                            ]},
                        },
                        "required": [
                            "problem", "impact", "suggested_solution", "evidence_ids", "evidence_status",
                        ],
                    },
                }
            },
            "required": ["issues"],
        }
    claim = {
        "type": "object",
        "properties": {
            "text": {"type": "string"},
            "evidence_ids": string_list,
            "type": {"type": "string", "enum": ["fact", "inference", "assumption"]},
        },
        "required": ["text", "evidence_ids", "type"],
    }
    if ("You are the Policy Synthesizer" in prompt
            or "You are a concise policy review summarizer" in prompt
            or "Summarize this local policy review" in prompt):
        return {
            "type": "object",
            "properties": {
                "direct_answer": claim,
                "supporting_arguments": {"type": "array", "items": claim},
                "main_concerns": {"type": "array", "items": claim},
                "implementation_issues": {"type": "array", "items": claim},
                "strongest_disagreement": {
                    "type": "object",
                    "properties": {"between": string_list, "summary": {"type": "string"}},
                    "required": ["between", "summary"],
                },
                "key_tradeoff": claim,
                "addresses_target": {
                    "type": "object",
                    "properties": {
                        "answer": {"type": "string", "enum": ["yes", "partly", "no", "unknown"]},
                        "explanation": {"type": "string"},
                        "evidence_ids": string_list,
                    },
                    "required": ["answer", "explanation", "evidence_ids"],
                },
                "recommendation_context": {"type": "string"},
                "selection_recommendation": {
                    "type": "object",
                    "properties": {
                        "verdict": {"type": "string", "enum": [
                            "choose", "choose_with_conditions", "do_not_choose", "insufficient_evidence",
                        ]},
                        "reason": {"type": "string"},
                        "evidence_ids": string_list,
                    },
                    "required": ["verdict", "reason", "evidence_ids"],
                },
            },
            "required": [
                "direct_answer", "supporting_arguments", "main_concerns",
                "strongest_disagreement", "key_tradeoff", "addresses_target",
                "recommendation_context", "implementation_issues", "selection_recommendation",
            ],
        }
    if "CROSS-DOMAIN CHALLENGE STAGE" in prompt:
        return {
            "type": "object",
            "properties": {
                "challenges": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "id": {"type": "string"},
                            "topic": {"type": "string"},
                            "source_agent": {"type": "string"},
                            "challenged_agents": string_list,
                            "claim_quote": {"type": "string"},
                            "tension": {"type": "string"},
                            "evidence_ids": string_list,
                        },
                        "required": [
                            "id", "topic", "source_agent", "challenged_agents",
                            "claim_quote", "tension", "evidence_ids",
                        ],
                    },
                }
            },
            "required": ["challenges"],
        }
    if "BATCHED ROUND 2" in prompt:
        response = {
            "type": "object",
            "properties": {
                "agent": {"type": "string"},
                "challenge_id": {"type": "string"},
                "response": {"type": "string"},
                "revised_position": {
                    "type": "string",
                    "enum": ["supportive", "concerned", "neutral", "mixed"],
                },
                "revision_reason": {"type": "string"},
                "outcome": {"type": "string", "enum": ["defended", "revised", "withdrawn"]},
                "claims": {"type": "array", "items": claim},
            },
            "required": [
                "agent", "challenge_id", "response", "revised_position",
                "revision_reason", "outcome", "claims",
            ],
        }
        return {"type": "object", "properties": {"responses": {"type": "array", "items": response}}, "required": ["responses"]}
    # Unknown prompts should not be forced into the obsolete debate-agent shape.
    return {"type": "object"}


def _chat_via_http(
    prompt: str,
    temperature: float,
    num_predict: Optional[int] = None,
    timeout: Optional[float] = None,
) -> str:
    """Direct Ollama /api/chat call. One shared local model, no auto-pull."""
    url = ollama_base_url()
    model = ollama_model()
    payload = {
        "model": model,
        "stream": False,
        "keep_alive": "10m",
        "options": {
            "temperature": temperature,
            "num_predict": ollama_num_predict(num_predict),
        },
        "messages": [
            {
                "role": "system",
                "content": "You return only a JSON object. No markdown, no preamble.",
            },
            {"role": "user", "content": prompt},
        ],
        "format": _output_schema(prompt),
    }
    call_timeout = ollama_timeout(timeout)
    try:
        with httpx.Client(timeout=call_timeout) as client:
            response = client.post(f"{url}/api/chat", json=payload)
    except httpx.TimeoutException as exc:
        raise OllamaError(
            "timeout",
            f"Ollama timed out after {call_timeout:.0f}s generating with '{model}'.",
            _guidance(),
        ) from exc
    except httpx.RequestError as exc:
        raise OllamaError(
            "unavailable",
            f"Lost connection to Ollama at {url}: {type(exc).__name__}.",
            _guidance(),
        ) from exc

    if response.status_code == 404:
        raise OllamaError(
            "model_missing",
            f"Ollama does not have model '{model}'.",
            _guidance(),
        )
    if response.status_code >= 400:
        raise OllamaError(
            "unavailable",
            f"Ollama rejected the request (HTTP {response.status_code}).",
            _guidance(),
            status_code=502,
        )
    try:
        data = response.json()
    except ValueError as exc:
        raise OllamaError("malformed_response", "Ollama returned a non-JSON body.", "") from exc
    message = ((data.get("message") or {}).get("content")) or data.get("response") or ""
    if not str(message).strip():
        raise OllamaError("malformed_response", "Ollama returned an empty message.", "")
    return str(message)


def call_ollama_json(
    prompt: str,
    temperature: float = 0.2,
    num_predict: Optional[int] = None,
    timeout: Optional[float] = None,
    max_attempts: Optional[int] = None,
) -> Dict[str, Any]:
    """Generate a JSON object from the local Ollama model. Raises OllamaError."""
    attempts = max(1, min(2, int(max_attempts or ollama_max_attempts())))
    deadline = time.monotonic() + ollama_timeout(timeout)
    current_prompt = prompt
    current_num_predict = ollama_num_predict(num_predict)
    last_error: Optional[OllamaError] = None
    for attempt in range(attempts):
        try:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise OllamaError("timeout", "Ollama exceeded the per-call time limit.", _guidance())
            text = _chat_via_http(current_prompt, temperature, current_num_predict, remaining)
            return _parse_json_object(text)
        except OllamaError as exc:
            last_error = exc
            if attempt + 1 >= attempts or exc.category not in {
                "invalid_json", "malformed_response", "timeout", "unavailable",
            }:
                break
            if exc.category in {"invalid_json", "malformed_response"}:
                current_num_predict = min(1200, max(current_num_predict + 128, current_num_predict * 2))
                current_prompt = (
                    "The previous response was incomplete or malformed. Return one complete JSON object "
                    "matching the supplied schema. Keep every string and list concise; use empty lists "
                    "when there is no supported content.\n\n"
                    + prompt
                )
                logger.warning(
                    "Ollama returned malformed structured output; retrying once with num_predict=%s",
                    current_num_predict,
                )
            else:
                current_prompt = prompt
                logger.warning("Ollama %s; retrying once", exc.category)
        except Exception as exc:
            logger.exception("Ollama generation failed")
            raise OllamaError("unavailable", f"Local model generation failed: {type(exc).__name__}.", _guidance()) from exc
    if last_error and last_error.category in {"invalid_json", "malformed_response"}:
        raise OllamaError(
            "invalid_json",
            "Ollama returned incomplete or invalid structured JSON after one retry. "
            "The assessment was not used; try again, or increase OLLAMA_NUM_PREDICT if this persists.",
            _guidance(),
        ) from last_error
    raise last_error or OllamaError("unavailable", "Ollama generation failed.", _guidance())
