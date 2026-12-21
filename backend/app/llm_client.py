"""Strict temperature=0.0 LLM adapter with zero external tools or web search.

Supports OpenAI, OpenAI-compatible APIs (e.g., Ollama, OpenRouter), and Google Gemini.
"""

from __future__ import annotations

import json
import re
from typing import Any

from app.config import settings


class LLMNotConfiguredError(RuntimeError):
    """Raised when no LLM API key / endpoint is configured in backend/.env."""


class LLMGenerationError(RuntimeError):
    """Raised when the LLM returns invalid or unparseable output."""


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
                raise LLMGenerationError(f"OpenAI API request failed: {exc}") from exc

        content = response.choices[0].message.content if response.choices else None
        if not content:
            raise LLMGenerationError("LLM returned an empty response.")
        return content

    def _call_gemini(self, system_prompt: str, user_prompt: str, max_tokens: int) -> str:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=settings.gemini_api_key)
        # Explicitly disable Google Search / external grounding tools; enforce temperature=0.0
        config = types.GenerateContentConfig(
            system_instruction=system_prompt,
            temperature=0.0,
            max_output_tokens=max_tokens,
            response_mime_type="application/json",
            tools=[],
        )
        try:
            response = client.models.generate_content(
                model=settings.gemini_model,
                contents=user_prompt,
                config=config,
            )
        except Exception as exc:
            raise LLMGenerationError(f"Gemini API request failed: {exc}") from exc

        text = getattr(response, "text", None)
        if not text:
            raise LLMGenerationError("Gemini returned an empty response.")
        return text


llm_client = StrictLLMClient()
