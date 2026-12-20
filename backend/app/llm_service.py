"""Multi-provider LLM helpers for LearnLoop (Gemini free tier, Groq, and OpenAI)."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parents[2]

SUPPORTED_PROVIDERS = {"gemini", "groq", "openai"}
DEFAULT_PROVIDER = "gemini"
DEFAULT_MODELS = {
    "gemini": "gemini-3.5-flash-lite",
    "groq": "llama-3.3-70b-versatile",
    "openai": "gpt-6-luna",
}
DEFAULT_INSTRUCTIONS = (
    "You are LearnLoop, a patient study tutor. Explain ideas clearly for a beginner. "
    "When study material is supplied, base your answer on that material and say "
    "when it does not contain enough information."
)

_SECRET_PATTERN = re.compile(r"(AIza[0-9A-Za-z_-]{10,}|sk-[0-9A-Za-z_-]{10,}|gsk_[0-9A-Za-z_-]{10,})")


class LLMConfigurationError(RuntimeError):
    """Raised when the configured AI provider is missing required settings."""


class LLMServiceError(RuntimeError):
    """Raised when an AI provider request fails or returns unusable output."""


def _sanitize_error_text(message: str) -> str:
    """Ensure API key-like strings never leak into error messages."""
    cleaned = _SECRET_PATTERN.sub("[REDACTED]", message)
    return " ".join(cleaned.split())[:260]


def _load_env() -> None:
    load_dotenv(PROJECT_ROOT / ".env", override=False)


def _get_provider_and_model() -> tuple[str, str, str]:
    """Return (provider, model, api_key) from .env and environment variables."""
    _load_env()
    raw_provider = os.getenv("LLM_PROVIDER", "").strip().lower()

    if raw_provider:
        provider = raw_provider
    elif os.getenv("GEMINI_API_KEY", "").strip():
        provider = "gemini"
    elif os.getenv("GROQ_API_KEY", "").strip():
        provider = "groq"
    elif os.getenv("OPENAI_API_KEY", "").strip():
        provider = "openai"
    else:
        provider = DEFAULT_PROVIDER

    if provider not in SUPPORTED_PROVIDERS:
        allowed = ", ".join(sorted(SUPPORTED_PROVIDERS))
        raise LLMConfigurationError(
            f"Unsupported LLM_PROVIDER '{provider}'. Choose one of: {allowed}."
        )

    env_prefix = provider.upper()
    api_key = os.getenv(f"{env_prefix}_API_KEY", "").strip()
    model = os.getenv(f"{env_prefix}_MODEL", DEFAULT_MODELS[provider]).strip()

    if not api_key:
        if provider == "gemini":
            raise LLMConfigurationError(
                "GEMINI_API_KEY is missing. Get a free API key at "
                "https://aistudio.google.com/apikey and add it to your .env file."
            )
        if provider == "groq":
            raise LLMConfigurationError(
                "GROQ_API_KEY is missing. Get a free API key at "
                "https://console.groq.com/keys and add it to your .env file."
            )
        raise LLMConfigurationError(
            "OPENAI_API_KEY is missing. Add it to the project .env file."
        )

    if not model:
        raise LLMConfigurationError(f"{env_prefix}_MODEL cannot be empty.")

    return provider, model, api_key


def get_provider_status() -> dict[str, Any]:
    """Return safe, key-free status info for the /health endpoint."""
    try:
        provider, model, _api_key = _get_provider_and_model()
        return {
            "provider": provider,
            "model": model,
            "configured": True,
            "message": f"Connected using {provider} ({model})",
        }
    except LLMConfigurationError as exc:
        _load_env()
        provider = os.getenv("LLM_PROVIDER", DEFAULT_PROVIDER).strip().lower() or DEFAULT_PROVIDER
        env_prefix = provider.upper() if provider in SUPPORTED_PROVIDERS else "GEMINI"
        model = os.getenv(f"{env_prefix}_MODEL", DEFAULT_MODELS.get(provider, DEFAULT_MODELS["gemini"])).strip()
        return {
            "provider": provider,
            "model": model,
            "configured": False,
            "message": str(exc),
        }


def _strip_json_fences(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```(?:json)?\s*", "", stripped)
        stripped = re.sub(r"\s*```$", "", stripped)
    return stripped.strip()


def _format_api_exception(provider_label: str, exc: Exception) -> str:
    detail = _sanitize_error_text(str(exc))
    lower_detail = detail.lower()
    if "no credits" in lower_detail or "insufficient_quota" in lower_detail:
        return (
            f"{provider_label} has no API credits remaining. "
            "Switch LLM_PROVIDER=gemini in .env for a free API tier."
        )
    if "api_key_invalid" in lower_detail or "invalid api key" in lower_detail or "401" in lower_detail:
        return f"{provider_label} rejected the API key. Double-check the key in .env."
    if "429" in lower_detail or "rate limit" in lower_detail or "quota" in lower_detail:
        return f"{provider_label} rate limit reached. Wait a moment and try again. ({detail})"
    if detail:
        return f"{provider_label} request failed ({type(exc).__name__}): {detail}"
    return (
        f"{provider_label} request failed ({type(exc).__name__}). "
        "Check the API key, model setting, and network connection."
    )


def _request_gemini(
    api_key: str,
    model: str,
    prompt: str,
    *,
    instructions: str,
    schema: dict[str, Any] | None = None,
) -> str:
    try:
        from google import genai
    except ImportError as exc:
        raise LLMConfigurationError(
            "Install the Gemini SDK with: python -m pip install -U google-genai"
        ) from exc

    client = genai.Client(api_key=api_key, http_options={"timeout": 45_000})
    thinking_level = os.getenv("GEMINI_THINKING_LEVEL", "low").strip().lower()
    request: dict[str, Any] = {
        "model": model,
        "input": prompt,
        "system_instruction": instructions,
        "store": False,
    }
    if thinking_level:
        request["generation_config"] = {"thinking_level": thinking_level}
    if schema is not None:
        request["response_format"] = {
            "type": "text",
            "mime_type": "application/json",
            "schema": schema,
        }

    try:
        interaction = client.interactions.create(**request)
    except Exception as exc:
        raise LLMServiceError(_format_api_exception("Gemini", exc)) from exc

    text = (getattr(interaction, "output_text", None) or "").strip()
    if not text:
        raise LLMServiceError("Gemini returned an empty response.")
    return text


def _request_groq(
    api_key: str,
    model: str,
    prompt: str,
    *,
    instructions: str,
    schema: dict[str, Any] | None = None,
) -> str:
    try:
        from openai import OpenAI
    except ImportError as exc:
        raise LLMConfigurationError(
            "Install the OpenAI-compatible SDK with: python -m pip install openai"
        ) from exc

    client = OpenAI(api_key=api_key, base_url="https://api.groq.com/openai/v1")
    system_prompt = instructions
    request: dict[str, Any] = {
        "model": model,
        "messages": [],
    }
    if schema is not None:
        system_prompt += (
            "\n\nReturn ONLY a valid JSON object matching this JSON Schema:\n"
            f"{json.dumps(schema)}"
        )
        request["response_format"] = {"type": "json_object"}
    request["messages"] = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": prompt},
    ]

    try:
        response = client.chat.completions.create(**request)
    except Exception as exc:
        raise LLMServiceError(_format_api_exception("Groq", exc)) from exc

    content = response.choices[0].message.content if response.choices else ""
    text = (content or "").strip()
    if not text:
        raise LLMServiceError("Groq returned an empty response.")
    return _strip_json_fences(text) if schema is not None else text


def _request_openai(
    api_key: str,
    model: str,
    prompt: str,
    *,
    instructions: str,
    schema_name: str | None = None,
    schema: dict[str, Any] | None = None,
) -> str:
    try:
        from openai import OpenAI
    except ImportError as exc:
        raise LLMConfigurationError(
            "Install the OpenAI SDK with: python -m pip install openai"
        ) from exc

    client = OpenAI(api_key=api_key)
    request: dict[str, Any] = {
        "model": model,
        "instructions": instructions,
        "input": prompt,
    }
    if schema is not None and schema_name:
        request["text"] = {
            "format": {
                "type": "json_schema",
                "name": schema_name,
                "strict": True,
                "schema": schema,
            }
        }

    try:
        response = client.responses.create(**request)
    except Exception as exc:
        raise LLMServiceError(_format_api_exception("OpenAI", exc)) from exc

    if getattr(response, "status", None) == "incomplete":
        details = getattr(response, "incomplete_details", None)
        reason = getattr(details, "reason", None) or "the response was cut short"
        raise LLMServiceError(f"OpenAI returned an incomplete response: {reason}.")

    text = (getattr(response, "output_text", None) or "").strip()
    if not text:
        raise LLMServiceError("OpenAI returned an empty response.")
    return text


def _dispatch_request(
    prompt: str,
    *,
    instructions: str,
    schema_name: str | None = None,
    schema: dict[str, Any] | None = None,
) -> str:
    if not prompt.strip():
        raise ValueError("prompt cannot be empty")

    provider, model, api_key = _get_provider_and_model()
    if provider == "gemini":
        return _request_gemini(
            api_key, model, prompt, instructions=instructions, schema=schema
        )
    if provider == "groq":
        return _request_groq(
            api_key, model, prompt, instructions=instructions, schema=schema
        )
    return _request_openai(
        api_key,
        model,
        prompt,
        instructions=instructions,
        schema_name=schema_name,
        schema=schema,
    )


def generate_text(prompt: str, *, instructions: str | None = None) -> str:
    """Generate plain text, for example a quiz or a document-grounded answer."""
    return _dispatch_request(
        prompt,
        instructions=instructions or DEFAULT_INSTRUCTIONS,
    )


def generate_structured_json(
    prompt: str,
    *,
    schema_name: str,
    schema: dict[str, Any],
    instructions: str | None = None,
) -> dict[str, Any]:
    """Generate an object that follows a supplied JSON Schema."""
    if not schema_name.strip():
        raise ValueError("schema_name cannot be empty")
    if not isinstance(schema, dict) or not schema:
        raise ValueError("schema must be a non-empty JSON Schema object")

    raw_text = _dispatch_request(
        prompt,
        instructions=instructions or "Return the requested data in the supplied JSON schema.",
        schema_name=schema_name,
        schema=schema,
    )

    try:
        result = json.loads(_strip_json_fences(raw_text))
    except json.JSONDecodeError as exc:
        raise LLMServiceError("The AI provider did not return valid JSON.") from exc

    if not isinstance(result, dict):
        raise LLMServiceError("The AI provider's JSON response must be an object.")
    return result
