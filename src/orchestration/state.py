from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal

from src.exceptions.domain_exceptions import (
    AudioRateLimitError,
    AuthorizationError,
    SessionLimitError,
)
from src.security.auth_context import AuthenticatedCustomerContext

AgentName = Literal["triage", "credit", "credit_interview", "exchange", "end"]
InputSource = Literal["text", "audio"]

_TRACE_ALLOWED_FIELDS = {
    "agent",
    "authenticated",
    "audio_bytes",
    "audio_seconds",
    "confidence",
    "error_type",
    "fallback_used",
    "input_source",
    "intent",
    "language",
    "latency_ms",
    "model",
    "prompt_guard",
    "provider",
    "service",
    "status",
    "tool",
}


@dataclass
class ConversationState:
    authenticated: bool = False
    cpf: str | None = None
    customer: dict[str, str] | None = None
    auth_attempts: int = 0
    auth_step: str = "cpf"
    pending_cpf: str | None = None
    current_agent: AgentName = "triage"
    current_intent: str | None = None
    conversation_finished: bool = False
    pending_credit_request: dict[str, Any] | None = None
    interview_data: dict[str, Any] = field(default_factory=dict)
    interview_field_index: int = 0
    messages: list[dict[str, str]] = field(default_factory=list)
    last_llm_analysis: dict[str, Any] | None = None
    last_interview_analysis: dict[str, Any] | None = None
    llm_call_timestamps: list[float] = field(default_factory=list)
    last_input_source: InputSource = "text"
    pending_transcription: dict[str, Any] | None = None
    audio_call_timestamps: list[float] = field(default_factory=list)
    audio_widget_nonce: int = 0
    last_audio_digest: str | None = None
    last_audio_error: str | None = None
    last_credit_decision: dict[str, Any] | None = None
    last_exchange_quote: dict[str, Any] | None = None
    technical_trace: list[dict[str, Any]] = field(default_factory=list)
    last_llm_latency_ms: float | None = None
    last_exchange_latency_ms: float | None = None
    last_fallback_used: bool = False
    last_service_used: str | None = None

    def require_customer_context(self) -> AuthenticatedCustomerContext:
        if not self.authenticated or not self.cpf:
            raise AuthorizationError("A operação exige autenticação.")
        return AuthenticatedCustomerContext(self.cpf)

    def consume_llm_budget(self, now: float, max_calls: int, calls: int = 1) -> None:
        self.llm_call_timestamps = [
            timestamp for timestamp in self.llm_call_timestamps if now - timestamp < 60
        ]
        if len(self.llm_call_timestamps) + calls > max_calls:
            raise SessionLimitError("Muitas solicitações em pouco tempo. Aguarde um minuto e tente novamente.")
        self.llm_call_timestamps.extend([now] * calls)

    def consume_audio_budget(self, now: float, max_calls: int) -> None:
        self.audio_call_timestamps = [
            timestamp for timestamp in self.audio_call_timestamps if now - timestamp < 60
        ]
        if len(self.audio_call_timestamps) >= max_calls:
            raise AudioRateLimitError(
                "Você atingiu o limite de transcrições por minuto. Aguarde um pouco ou use o texto."
            )
        self.audio_call_timestamps.append(now)

    def record_event(self, event: str, **metadata: Any) -> None:
        """Store only explicitly allowed, scalar telemetry; never user content or PII."""
        safe_event = "".join(char for char in event if char.isalnum() or char in "_-")[:64]
        if not safe_event:
            safe_event = "event"
        safe: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "event": safe_event,
        }
        for key, value in metadata.items():
            if key not in _TRACE_ALLOWED_FIELDS or value is None:
                continue
            if isinstance(value, (bool, int, float)):
                safe[key] = value
            elif isinstance(value, str):
                safe[key] = value[:100]
        self.technical_trace.append(safe)
        if len(self.technical_trace) > 50:
            self.technical_trace = self.technical_trace[-50:]
