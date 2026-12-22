"""Strict temperature=0.0 LLM adapter with zero external tools or web search.

Supports OpenAI, OpenAI-compatible APIs (e.g., Ollama, OpenRouter), and Google Gemini,
with exponential backoff + automatic model fallback for transient Gemini 503/429 errors.
"""

from __future__ import annotations

import json
import logging
import random
import re
import time
from collections.abc import Callable
from typing import Any

import httpx

from app.config import settings


logger = logging.getLogger(__name__)

GEMINI_MAX_RETRIES_PER_MODEL = 3
GEMINI_BACKOFF_SCHEDULE_SECONDS: tuple[float, ...] = (2.0, 4.0, 8.0)
GEMINI_JITTER_MAX_SECONDS = 0.5

GEMINI_UNAVAILABLE_USER_MESSAGE = (
    "Gemini is temporarily experiencing high demand across primary and fallback models. "
    "Please wait a moment and try again."
)

_TRANSIENT_STATUS_CODES = {429, 503, 504}
_TRANSIENT_MESSAGE_SIGNALS = (
    "503",
    "unavailable",
    "high demand",
    "overloaded",
    "429",
    "resource_exhausted",
    "resource exhausted",
    "rate limit",
    "too many requests",
    "timed out",
    "timeout",
    "deadline exceeded",
    "deadline_exceeded",
    "temporarily unavailable",
    "connection reset",
    "connection aborted",
    "service unavailable",
)


class LLMNotConfiguredError(RuntimeError):
    """Raised when no LLM API key / endpoint is configured in backend/.env."""


class LLMServiceUnavailableError(RuntimeError):
    """Raised when an upstream LLM provider is temporarily unavailable (HTTP 503/429)."""


class LLMGenerationError(RuntimeError):
    """Raised when the LLM returns invalid or unparseable output."""


def _extract_status_code(exc: Exception) -> int | None:
    """Best-effort extraction of an integer HTTP status code from SDK exceptions."""
    for attr in ("code", "status_code"):
        val = getattr(exc, attr, None)
        if isinstance(val, int):
            return val
    resp = getattr(exc, "response", None)
    if resp is not None:
        val = getattr(resp, "status_code", None)
        if isinstance(val, int):
            return val
    return None


def is_transient_gemini_error(exc: Exception) -> bool:
    """Return True if `exc` represents a transient 503/429/timeout error eligible for retry."""
    if isinstance(
        exc,
        (
            TimeoutError,
            ConnectionError,
            httpx.TimeoutException,
            httpx.ConnectError,
            httpx.RemoteProtocolError,
        ),
    ):
        return True

    status_code = _extract_status_code(exc)
    if status_code in _TRANSIENT_STATUS_CODES:
        return True

    msg_lower = str(exc).lower()
    return any(signal in msg_lower for signal in _TRANSIENT_MESSAGE_SIGNALS)


def _sanitized_non_transient_gemini_message(exc: Exception) -> str:
    """Convert non-transient Gemini SDK failures into safe user messages without leaking keys/dicts."""
    status_code = _extract_status_code(exc)
    msg_lower = str(exc).lower()
    if status_code in (401, 403) or "api key" in msg_lower or "permission_denied" in msg_lower:
        return "Gemini authentication failed. Please verify GEMINI_API_KEY in backend/.env."
    if status_code == 404 or "not_found" in msg_lower or "not found" in msg_lower:
        return "Configured Gemini model was not found. Please check GEMINI_MODEL in backend/.env."
    return "Gemini could not complete the request. Please check your configuration and try again."


def _extract_json_payload(raw_text: str) -> Any:
    """Parse JSON safely, stripping optional markdown code fences if present."""
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
        cleaned = cleaned.strip()

    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        # Attempt to locate the outermost JSON object or array
        obj_start = cleaned.find("{")
        obj_end = cleaned.rfind("}")
        if obj_start != -1 and obj_end > obj_start:
            try:
                return json.loads(cleaned[obj_start : obj_end + 1])
            except json.JSONDecodeError:
                pass
        arr_start = cleaned.find("[")
        arr_end = cleaned.rfind("]")
        if arr_start != -1 and arr_end > arr_start:
            try:
                return json.loads(cleaned[arr_start : arr_end + 1])
            except json.JSONDecodeError:
                pass
        raise LLMGenerationError(
            "LLM did not return valid JSON output. Please retry or check model configuration."
        )


class StrictLLMClient:
    """Zero-temperature, single-source-of-truth LLM client (no tools, no web search)."""

    def __init__(
        self,
        sleep_fn: Callable[[float], None] | None = None,
        max_retries_per_model: int = GEMINI_MAX_RETRIES_PER_MODEL,
        backoff_schedule: tuple[float, ...] = GEMINI_BACKOFF_SCHEDULE_SECONDS,
        jitter_fn: Callable[[], float] | None = None,
    ) -> None:
        self._sleep_fn = sleep_fn
        self.max_retries_per_model = max_retries_per_model
        self.backoff_schedule = backoff_schedule
        self._jitter_fn = jitter_fn

    def _sleep(self, seconds: float) -> None:
        if self._sleep_fn is not None:
            self._sleep_fn(seconds)
        else:
            time.sleep(seconds)

    def _compute_backoff(self, attempt_index: int) -> float:
        """Compute exponential backoff delay (2s, 4s, 8s) with small random jitter."""
        if attempt_index < len(self.backoff_schedule):
            base = float(self.backoff_schedule[attempt_index])
        else:
            base = float(2.0 * (2**attempt_index))
        jitter = (
            float(self._jitter_fn())
            if self._jitter_fn is not None
            else random.uniform(0.0, GEMINI_JITTER_MAX_SECONDS)
        )
        return round(base + max(0.0, jitter), 3)

    def generate_json(
        self,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int = 4096,
    ) -> Any:
        provider = settings.active_llm_provider
        if not provider:
            raise LLMNotConfiguredError(
                "No LLM API key configured. Add OPENAI_API_KEY or GEMINI_API_KEY "
                "to backend/.env and restart the FastAPI server."
            )

        if provider in ("openai", "openai_compatible"):
            raw = self._call_openai(system_prompt, user_prompt, max_tokens=max_tokens)
        elif provider == "gemini":
            raw = self._call_gemini(system_prompt, user_prompt, max_tokens=max_tokens)
        else:
            raise LLMNotConfiguredError(f"Unsupported LLM_PROVIDER: {provider}")

        return _extract_json_payload(raw)

    def _call_openai(self, system_prompt: str, user_prompt: str, max_tokens: int) -> str:
        from openai import OpenAI

        kwargs: dict[str, Any] = {
            "api_key": settings.openai_api_key or "not-needed",
        }
        if settings.openai_base_url:
            kwargs["base_url"] = settings.openai_base_url

        client = OpenAI(**kwargs)
        request_params: dict[str, Any] = {
            "model": settings.openai_model,
            "temperature": 0.0,
            "max_tokens": max_tokens,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        try:
            response = client.chat.completions.create(**request_params)
        except Exception as exc:
            # Some OpenAI-compatible local models reject response_format=json_object
            if "response_format" in str(exc).lower():
                request_params.pop("response_format", None)
                response = client.chat.completions.create(**request_params)
            else:
                raise LLMGenerationError(
                    "OpenAI API request failed. Please check your API key, model, and network."
                ) from exc

        content = response.choices[0].message.content if response.choices else None
        if not content:
            raise LLMGenerationError("LLM returned an empty response.")
        return content

    def _build_gemini_client(self) -> Any:
        from google import genai

        return genai.Client(api_key=settings.gemini_api_key)

    def _invoke_gemini_once(
        self,
        client: Any,
        model: str,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int,
    ) -> str:
        from google.genai import types

        # Explicitly disable Google Search / external grounding tools; enforce temperature=0.0
        config = types.GenerateContentConfig(
            system_instruction=system_prompt,
            temperature=0.0,
            max_output_tokens=max_tokens,
            response_mime_type="application/json",
            tools=[],
        )
        response = client.models.generate_content(
            model=model,
            contents=user_prompt,
            config=config,
        )
        text = getattr(response, "text", None)
        if not text:
            raise LLMGenerationError("Gemini returned an empty response.")
        return text

    def _call_gemini(self, system_prompt: str, user_prompt: str, max_tokens: int) -> str:
        candidate_models = settings.gemini_candidate_models
        if not candidate_models:
            raise LLMNotConfiguredError(
                "No Gemini model configured. Set GEMINI_MODEL in backend/.env."
            )

        client = self._build_gemini_client()
        last_transient_error: Exception | None = None

        for model_idx, model_name in enumerate(candidate_models):
            # Initial call + up to `max_retries_per_model` retries (2s, 4s, 8s + jitter)
            total_attempts = 1 + max(0, self.max_retries_per_model)
            for attempt_idx in range(total_attempts):
                try:
                    return self._invoke_gemini_once(
                        client=client,
                        model=model_name,
                        system_prompt=system_prompt,
                        user_prompt=user_prompt,
                        max_tokens=max_tokens,
                    )
                except LLMGenerationError:
                    # Empty response is not a transient HTTP/network failure
                    raise
                except Exception as exc:
                    if not is_transient_gemini_error(exc):
                        status_code = _extract_status_code(exc)
                        logger.error(
                            "Gemini non-transient failure on model '%s' (status=%s, type=%s).",
                            model_name,
                            status_code,
                            type(exc).__name__,
                        )
                        raise LLMGenerationError(
                            _sanitized_non_transient_gemini_message(exc)
                        ) from exc

                    last_transient_error = exc
                    status_code = _extract_status_code(exc)
                    if attempt_idx < self.max_retries_per_model:
                        delay = self._compute_backoff(attempt_idx)
                        logger.warning(
                            "Transient Gemini error on model '%s' (retry %d/%d, status=%s); "
                            "retrying in %.2fs.",
                            model_name,
                            attempt_idx + 1,
                            self.max_retries_per_model,
                            status_code,
                            delay,
                        )
                        self._sleep(delay)
                    else:
                        has_next_model = (model_idx + 1) < len(candidate_models)
                        if has_next_model:
                            next_model = candidate_models[model_idx + 1]
                            logger.warning(
                                "Gemini model '%s' failed after %d retries (status=%s); "
                                "falling back to '%s'.",
                                model_name,
                                self.max_retries_per_model,
                                status_code,
                                next_model,
                            )
                        else:
                            logger.error(
                                "All Gemini candidate models (%s) exhausted transient retries (last status=%s).",
                                ", ".join(candidate_models),
                                status_code,
                            )

        raise LLMServiceUnavailableError(GEMINI_UNAVAILABLE_USER_MESSAGE) from last_transient_error


llm_client = StrictLLMClient()
