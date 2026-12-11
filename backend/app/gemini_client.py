"""Gemini JSON client for the Debate reviewers and policy summary."""
import json
import re
from typing import Any, Dict

import httpx

from app.config import settings


class GeminiError(RuntimeError):
    def __init__(self, category: str, message: str):
        super().__init__(message)
        self.category = category


def gemini_enabled() -> bool:
    return bool(settings.GEMINI_API_KEY.strip() and settings.GEMINI_MODEL.strip())


def call_gemini_json(
    prompt: str,
    temperature: float = 0.1,
    max_output_tokens: int = 900,
    timeout: float = 28.0,
    max_attempts: int = 1,
) -> Dict[str, Any]:
    """Make one Gemini request; content repair is handled by the Debate workflow."""
    del max_attempts
    if not gemini_enabled():
        raise GeminiError("not_configured", "Gemini API key or model is not configured.")
    endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{settings.GEMINI_MODEL.strip()}:generateContent"
    try:
        response = httpx.post(
            endpoint,
            headers={"x-goog-api-key": settings.GEMINI_API_KEY.strip()},
            json={
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {
                    "temperature": temperature,
                    "maxOutputTokens": max_output_tokens,
                    "responseMimeType": "application/json",
                },
            },
            timeout=timeout,
        )
    except httpx.TimeoutException as exc:
        raise GeminiError("timeout", "Gemini did not respond before the time limit.") from exc
    except httpx.HTTPError as exc:
        raise GeminiError("unavailable", "Gemini could not be reached.") from exc

    if response.status_code >= 400:
        if response.status_code in (401, 403):
            raise GeminiError("authentication", "Gemini rejected the configured API key.")
        if response.status_code == 429:
            raise GeminiError("rate_limit", "Gemini is temporarily limiting requests. Try again later.")
        if response.status_code == 404:
            raise GeminiError("invalid_model", "The configured Gemini model was not found.")
        raise GeminiError("provider_error", f"Gemini could not complete the review (HTTP {response.status_code}).")

    try:
        payload = response.json()
        text = "".join(part.get("text", "") for part in payload["candidates"][0]["content"]["parts"])
        text = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", text, flags=re.IGNORECASE)
        result = json.loads(text)
        if not isinstance(result, dict):
            raise ValueError("Expected a JSON object")
        return result
    except (KeyError, IndexError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise GeminiError("malformed_response", "Gemini returned a reply that was not valid JSON.") from exc
