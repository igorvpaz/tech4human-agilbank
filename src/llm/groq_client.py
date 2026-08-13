from __future__ import annotations

import json
import logging
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from src.exceptions.domain_exceptions import (
    InvalidLLMResponseError,
    LLMRateLimitError,
    LLMServiceError,
)
from src.llm.client import LLMClient
from src.llm.prompts import analysis_prompt, interview_prompt
from src.llm.schemas import InterviewAnalysis, MessageAnalysis
from src.security.input_validation import detect_local_prompt_injection

logger = logging.getLogger(__name__)
SchemaT = TypeVar("SchemaT", bound=BaseModel)


class GroqLLMClient(LLMClient):
    """Groq-backed NLU. It only returns validated data and owns no banking tools."""

    provider_name = "groq"

    def __init__(
        self,
        api_key: str,
        model: str = "openai/gpt-oss-20b",
        timeout_seconds: float = 8,
        max_retries: int = 1,
        max_output_tokens: int = 200,
        reasoning_effort: str = "low",
        prompt_guard_enabled: bool = True,
        prompt_guard_model: str = "meta-llama/llama-prompt-guard-2-22m",
        client=None,
    ):
        if not api_key or not api_key.strip():
            raise ValueError("GROQ_API_KEY não configurada.")
        if client is None:
            from groq import Groq

            client = Groq(
                api_key=api_key.strip(),
                timeout=timeout_seconds,
                max_retries=max_retries,
            )
        self.client = client
        self.model = model
        self.model_name = model
        self.max_output_tokens = max_output_tokens
        self.reasoning_effort = reasoning_effort
        self.prompt_guard_enabled = prompt_guard_enabled
        self.prompt_guard_model = prompt_guard_model

    def analyze_message(self, text: str, agent_name: str) -> MessageAnalysis:
        return self._structured_completion(
            MessageAnalysis,
            analysis_prompt(agent_name),
            text,
            "banking_message_analysis",
        )

    def analyze_interview_answer(self, field: str, text: str) -> InterviewAnalysis:
        result = self._structured_completion(
            InterviewAnalysis,
            interview_prompt(field),
            text,
            "interview_answer_analysis",
        )
        if result.field != field:
            raise InvalidLLMResponseError("A IA retornou um campo de entrevista inesperado.")
        return result

    def screen_prompt(self, text: str) -> bool:
        if detect_local_prompt_injection(text):
            return True
        if not self.prompt_guard_enabled:
            return False
        try:
            response = self.client.chat.completions.create(
                model=self.prompt_guard_model,
                messages=[{"role": "user", "content": text}],
                temperature=0,
                max_completion_tokens=20,
            )
            content = (response.choices[0].message.content or "").strip().lower()
        except Exception as exc:
            logger.warning("prompt_guard_failure type=%s", type(exc).__name__)
            return False
        malicious_labels = ("injection", "jailbreak", "malicious", "unsafe", "attack")
        return any(label in content for label in malicious_labels)

    def _structured_completion(
        self,
        schema: type[SchemaT],
        system_prompt: str,
        user_text: str,
        schema_name: str,
    ) -> SchemaT:
        response_format = {
            "type": "json_schema",
            "json_schema": {
                "name": schema_name,
                "strict": True,
                "schema": schema.model_json_schema(),
            },
        }
        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_text},
                ],
                response_format=response_format,
                temperature=0,
                max_completion_tokens=self.max_output_tokens,
                reasoning_effort=self.reasoning_effort,
            )
            content = response.choices[0].message.content
            if not content:
                raise InvalidLLMResponseError("A IA retornou uma resposta vazia.")
            return schema.model_validate(json.loads(content))
        except (json.JSONDecodeError, ValidationError, KeyError, IndexError) as exc:
            logger.warning("llm_invalid_output schema=%s", schema_name)
            raise InvalidLLMResponseError("A IA retornou um formato inválido.") from exc
        except InvalidLLMResponseError:
            raise
        except Exception as exc:
            status_code = getattr(exc, "status_code", None)
            if status_code == 429:
                logger.warning("llm_rate_limited")
                raise LLMRateLimitError("Limite temporário da IA atingido.") from exc
            logger.warning("llm_request_failure type=%s status=%s", type(exc).__name__, status_code)
            raise LLMServiceError("Não foi possível consultar a IA.") from exc
