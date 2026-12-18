"""Modular LLM provider interface and Google Gemini SDK implementation."""

from __future__ import annotations

import json
import logging
import time
from abc import ABC, abstractmethod
from typing import Any, Literal, Optional

from google import genai
from google.genai import errors as genai_errors
from pydantic import BaseModel, Field, model_validator

from backend.agent.prompts import (
    ANSWER_GENERATION_SYSTEM_PROMPT,
    SQL_CORRECTION_SYSTEM_PROMPT,
    SQL_GENERATION_SYSTEM_PROMPT,
    build_answer_generation_prompt,
    build_sql_correction_prompt,
    build_sql_generation_prompt,
)
from backend.config import get_settings

logger = logging.getLogger(__name__)


class SQLGenerationOutput(BaseModel):
    """Structured output returned by the LLM for SQL generation or correction."""

    status: Literal["query", "clarification", "unsupported"]
    sql: Optional[str] = Field(default=None, description="PostgreSQL SELECT query or null.")
    clarification: Optional[str] = Field(
        default=None,
        description="Clarification question or unsupported explanation, or null.",
    )

    @model_validator(mode="after")
    def _validate_consistency(self) -> "SQLGenerationOutput":
        if self.status == "query" and (not self.sql or not self.sql.strip()):
            raise ValueError("Structured output status='query' requires a non-empty sql field.")
        if self.status in ("clarification", "unsupported") and (
            not self.clarification or not self.clarification.strip()
        ):
            self.clarification = (
                "Could you please clarify your analytical question?"
                if self.status == "clarification"
                else "This request is not supported against the analytics database."
            )
        return self


class LLMProviderError(Exception):
    """Base error for LLM provider failures."""

    def __init__(self, message: str, error_code: str = "LLM_ERROR") -> None:
        super().__init__(message)
        self.error_code = error_code


class BaseLLMProvider(ABC):
    """Abstract LLM provider interface to allow future Ollama/Groq providers in v2.0."""

    @abstractmethod
    def generate_sql(
        self,
        question: str,
        schema_text: str,
        business_metrics_text: str,
    ) -> SQLGenerationOutput:
        """Convert a natural-language question into structured SQL output."""

    @abstractmethod
    def correct_sql(
        self,
        question: str,
        schema_text: str,
        business_metrics_text: str,
        failed_sql: str,
        error_message: str,
    ) -> SQLGenerationOutput:
        """Repair a previously failed SQL query using the sanitized error message."""

    @abstractmethod
    def generate_answer(
        self,
        question: str,
        validated_sql: str,
        result_summary: dict[str, Any],
    ) -> str:
        """Summarize verified database results in plain English."""


def _build_generation_config(model_name: str) -> dict[str, Any]:
    """
    Build model-compatible generation config.

    Gemini 4 / 3.5-flash-lite models use thinking_level instead of temperature,
    while earlier/custom models support low temperature=0.0.
    """
    lower = model_name.lower()
    if lower.startswith(("gemini-4", "gemini-3.5", "gemini-3.6", "gemini-3.8")):
        return {"thinking_level": "low"}
    return {"temperature": 0.0}


def _strip_json_fences(raw_text: str) -> str:
    text = (raw_text or "").strip()
    if text.startswith("```"):
        lines = [line for line in text.splitlines() if not line.strip().startswith("```")]
        text = "\n".join(lines).strip()
    return text


class GeminiLLMProvider(BaseLLMProvider):
    """Google Gemini provider using the official google-genai Interactions API."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        timeout_seconds: Optional[int] = None,
        max_transient_retries: int = 2,
    ) -> None:
        settings = get_settings()
        self.api_key = (api_key if api_key is not None else settings.GEMINI_API_KEY).strip()
        self.model = (model if model is not None else settings.GEMINI_MODEL).strip()
        self.timeout_seconds = timeout_seconds or settings.GEMINI_TIMEOUT_SECONDS
        self.max_transient_retries = max_transient_retries
        self._client: Optional[genai.Client] = None

    def _get_client(self) -> genai.Client:
        if not self.api_key or "your_gemini_api_key" in self.api_key:
            raise LLMProviderError(
                "Gemini API key is not configured. Please set GEMINI_API_KEY in your .env file.",
                error_code="INVALID_API_KEY",
            )
        if self._client is None:
            self._client = genai.Client(api_key=self.api_key)
        return self._client

    def _call_interaction(
        self,
        system_instruction: str,
        prompt: str,
        response_schema: Optional[dict[str, Any]] = None,
    ) -> str:
        client = self._get_client()
        kwargs: dict[str, Any] = {
            "model": self.model,
            "system_instruction": system_instruction,
            "input": prompt,
            "generation_config": _build_generation_config(self.model),
            "store": False,
            "timeout": float(self.timeout_seconds),
        }
        if response_schema is not None:
            kwargs["response_format"] = {
                "type": "text",
                "mime_type": "application/json",
                "schema": response_schema,
            }

        last_exc: Optional[Exception] = None
        for attempt in range(self.max_transient_retries + 1):
            try:
                interaction = client.interactions.create(**kwargs)
                if getattr(interaction, "status", None) == "failed":
                    err_detail = str(getattr(interaction, "errors", "") or "Interaction failed")
                    raise LLMProviderError(
                        f"Gemini failed to generate a response: {err_detail}",
                        error_code="GEMINI_INTERACTION_FAILED",
                    )
                text = getattr(interaction, "output_text", "") or ""
                if not text.strip():
                    raise LLMProviderError(
                        "Gemini returned an empty response.",
                        error_code="EMPTY_LLM_RESPONSE",
                    )
                return text
            except LLMProviderError:
                raise
            except genai_errors.ClientError as exc:
                msg = str(exc)
                status_code = getattr(exc, "code", None)
                if status_code in (401, 403) or "API_KEY_INVALID" in msg or "API key" in msg:
                    raise LLMProviderError(
                        "Gemini API authentication failed. Please verify GEMINI_API_KEY in .env.",
                        error_code="INVALID_API_KEY",
                    ) from exc
                if status_code == 429 or "RESOURCE_EXHAUSTED" in msg or "quota" in msg.lower():
                    raise LLMProviderError(
                        "Gemini API rate limit or free-tier quota exceeded. Please wait briefly and try again.",
                        error_code="QUOTA_EXHAUSTED",
                    ) from exc
                raise LLMProviderError(
                    f"Gemini request rejected ({status_code}): {msg.splitlines()[0]}",
                    error_code="GEMINI_CLIENT_ERROR",
                ) from exc
            except (genai_errors.ServerError, TimeoutError) as exc:
                last_exc = exc
                if attempt < self.max_transient_retries:
                    time.sleep(0.75 * (attempt + 1))
                    continue
                raise LLMProviderError(
                    "Gemini service timed out or is temporarily unavailable. Please try again.",
                    error_code="GEMINI_TRANSIENT_ERROR",
                ) from exc
            except Exception as exc:
                last_exc = exc
                msg = str(exc)
                err_name = type(exc).__name__
                is_transient = (
                    "timeout" in msg.lower()
                    or "timed out" in msg.lower()
                    or "disconnected" in msg.lower()
                    or "eof" in msg.lower()
                    or "service_unavailable" in msg.lower()
                    or err_name in ("APIConnectionError", "APITimeoutError", "APIStatusError")
                )
                if is_transient and attempt < self.max_transient_retries:
                    time.sleep(0.75 * (attempt + 1))
                    continue
                if "timeout" in msg.lower() or "timed out" in msg.lower():
                    raise LLMProviderError(
                        "Gemini API request timed out. Please try again.",
                        error_code="GEMINI_TIMEOUT",
                    ) from exc
                logger.warning("Unexpected Gemini error (%s): %s", err_name, msg)
                raise LLMProviderError(
                    f"Gemini API error ({err_name}): {msg.splitlines()[0]}",
                    error_code="GEMINI_UNEXPECTED_ERROR",
                ) from exc

        raise LLMProviderError(
            f"Gemini API failed after retries: {last_exc}",
            error_code="GEMINI_RETRY_EXHAUSTED",
        )

    def generate_sql(
        self,
        question: str,
        schema_text: str,
        business_metrics_text: str,
    ) -> SQLGenerationOutput:
        prompt = build_sql_generation_prompt(question, schema_text, business_metrics_text)
        raw = self._call_interaction(
            system_instruction=SQL_GENERATION_SYSTEM_PROMPT,
            prompt=prompt,
            response_schema=SQLGenerationOutput.model_json_schema(),
        )
        try:
            return SQLGenerationOutput.model_validate_json(_strip_json_fences(raw))
        except Exception as exc:
            raise LLMProviderError(
                f"Gemini returned invalid structured SQL output: {exc}",
                error_code="INVALID_STRUCTURED_OUTPUT",
            ) from exc

    def correct_sql(
        self,
        question: str,
        schema_text: str,
        business_metrics_text: str,
        failed_sql: str,
        error_message: str,
    ) -> SQLGenerationOutput:
        prompt = build_sql_correction_prompt(
            question=question,
            schema_text=schema_text,
            business_metrics_text=business_metrics_text,
            failed_sql=failed_sql,
            error_message=error_message,
        )
        raw = self._call_interaction(
            system_instruction=SQL_CORRECTION_SYSTEM_PROMPT,
            prompt=prompt,
            response_schema=SQLGenerationOutput.model_json_schema(),
        )
        try:
            return SQLGenerationOutput.model_validate_json(_strip_json_fences(raw))
        except Exception as exc:
            raise LLMProviderError(
                f"Gemini returned invalid structured SQL correction: {exc}",
                error_code="INVALID_STRUCTURED_OUTPUT",
            ) from exc

    def generate_answer(
        self,
        question: str,
        validated_sql: str,
        result_summary: dict[str, Any],
    ) -> str:
        prompt = build_answer_generation_prompt(
            question=question,
            validated_sql=validated_sql,
            result_summary_json=json.dumps(result_summary, default=str),
        )
        return self._call_interaction(
            system_instruction=ANSWER_GENERATION_SYSTEM_PROMPT,
            prompt=prompt,
            response_schema=None,
        ).strip()


def get_llm_provider() -> BaseLLMProvider:
    """Factory returning the configured LLM provider (Gemini in v1.0)."""
    return GeminiLLMProvider()
