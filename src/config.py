from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path

from src.agents.credit_agent import CreditAgent
from src.agents.credit_interview_agent import CreditInterviewAgent
from src.agents.exchange_agent import ExchangeAgent
from src.agents.triage_agent import TriageAgent
from src.exceptions.domain_exceptions import ConfigurationError
from src.llm.client import DeterministicLLMClient
from src.llm.groq_client import GroqLLMClient
from src.orchestration.workflow import ConversationWorkflow
from src.repositories.credit_request_repository import CreditRequestRepository
from src.repositories.customer_repository import CustomerRepository
from src.repositories.score_limit_repository import ScoreLimitRepository
from src.services.credit_service import CreditService
from src.services.exchange_service import ExchangeService
from src.services.interview_service import InterviewService


def _bool_env(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    normalized = raw.strip().lower()
    if normalized in {"1", "true", "yes", "sim", "on"}:
        return True
    if normalized in {"0", "false", "no", "nao", "off"}:
        return False
    raise ConfigurationError(f"Variável {name} deve ser true ou false.")


def _int_env(name: str, default: int, minimum: int, maximum: int) -> int:
    try:
        value = int(os.getenv(name, str(default)))
    except ValueError as exc:
        raise ConfigurationError(f"Variável {name} deve ser um número inteiro.") from exc
    if not minimum <= value <= maximum:
        raise ConfigurationError(f"Variável {name} deve estar entre {minimum} e {maximum}.")
    return value


@dataclass(frozen=True, slots=True)
class AppSettings:
    llm_provider: str
    groq_api_key: str
    groq_model: str
    groq_timeout_seconds: int
    groq_max_retries: int
    groq_max_output_tokens: int
    groq_reasoning_effort: str
    prompt_guard_enabled: bool
    prompt_guard_model: str
    max_message_chars: int
    session_max_messages: int
    session_max_llm_calls_per_minute: int
    exchange_api_url: str
    exchange_timeout_seconds: int
    exchange_api_key: str

    @classmethod
    def from_env(cls) -> "AppSettings":
        settings = cls(
            llm_provider=os.getenv("LLM_PROVIDER", "deterministic").strip().lower(),
            # LLM_API_KEY remains a temporary compatibility fallback for the existing .env.
            groq_api_key=(os.getenv("GROQ_API_KEY") or os.getenv("LLM_API_KEY") or "").strip(),
            groq_model=os.getenv("GROQ_MODEL", "openai/gpt-oss-20b").strip(),
            groq_timeout_seconds=_int_env("GROQ_TIMEOUT_SECONDS", 8, 1, 30),
            groq_max_retries=_int_env("GROQ_MAX_RETRIES", 1, 0, 2),
            groq_max_output_tokens=_int_env("GROQ_MAX_OUTPUT_TOKENS", 200, 32, 500),
            groq_reasoning_effort=os.getenv("GROQ_REASONING_EFFORT", "low").strip().lower(),
            prompt_guard_enabled=_bool_env("PROMPT_GUARD_ENABLED", True),
            prompt_guard_model=os.getenv(
                "PROMPT_GUARD_MODEL", "meta-llama/llama-prompt-guard-2-22m"
            ).strip(),
            max_message_chars=_int_env("MAX_MESSAGE_CHARS", 500, 50, 2000),
            session_max_messages=_int_env("SESSION_MAX_MESSAGES", 30, 5, 100),
            session_max_llm_calls_per_minute=_int_env(
                "SESSION_MAX_LLM_CALLS_PER_MINUTE", 30, 1, 60
            ),
            exchange_api_url=os.getenv(
                "EXCHANGE_API_URL", "https://economia.awesomeapi.com.br/json/last"
            ).rstrip("/"),
            exchange_timeout_seconds=_int_env("EXCHANGE_TIMEOUT_SECONDS", 5, 1, 20),
            exchange_api_key=os.getenv("EXCHANGE_API_KEY", "").strip(),
        )
        if settings.llm_provider not in {"groq", "deterministic"}:
            raise ConfigurationError("LLM_PROVIDER deve ser groq ou deterministic.")
        if settings.llm_provider == "groq" and not settings.groq_api_key:
            raise ConfigurationError("GROQ_API_KEY é obrigatória quando LLM_PROVIDER=groq.")
        if settings.groq_reasoning_effort not in {"low", "medium", "high"}:
            raise ConfigurationError("GROQ_REASONING_EFFORT deve ser low, medium ou high.")
        if not settings.exchange_api_url.startswith("https://"):
            raise ConfigurationError("EXCHANGE_API_URL deve usar HTTPS.")
        return settings


def configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )


def build_workflow(
    data_dir: str | Path | None = None,
    exchange_service=None,
    llm_client=None,
    settings: AppSettings | None = None,
) -> ConversationWorkflow:
    settings = settings or AppSettings.from_env()
    root = Path(__file__).resolve().parents[1]
    data = Path(data_dir) if data_dir else root / "data"
    customers = CustomerRepository(data / "clientes.csv")
    requests = CreditRequestRepository(data / "solicitacoes_aumento_limite.csv")
    requests.ensure_schema()
    score_limits = ScoreLimitRepository(data / "score_limite.csv")

    if llm_client is not None:
        llm = llm_client
    elif settings.llm_provider == "groq":
        llm = GroqLLMClient(
            api_key=settings.groq_api_key,
            model=settings.groq_model,
            timeout_seconds=settings.groq_timeout_seconds,
            max_retries=settings.groq_max_retries,
            max_output_tokens=settings.groq_max_output_tokens,
            reasoning_effort=settings.groq_reasoning_effort,
            prompt_guard_enabled=settings.prompt_guard_enabled,
            prompt_guard_model=settings.prompt_guard_model,
        )
    else:
        llm = DeterministicLLMClient()

    credit_service = CreditService(customers, requests, score_limits)
    interview_service = InterviewService(customers)
    exchange_service = exchange_service or ExchangeService(
        base_url=settings.exchange_api_url,
        timeout=settings.exchange_timeout_seconds,
        api_key=settings.exchange_api_key,
    )
    return ConversationWorkflow(
        TriageAgent(customers, llm),
        CreditAgent(credit_service),
        CreditInterviewAgent(interview_service),
        ExchangeAgent(exchange_service),
        llm,
        max_message_chars=settings.max_message_chars,
        max_session_messages=settings.session_max_messages,
        max_llm_calls_per_minute=settings.session_max_llm_calls_per_minute,
    )
