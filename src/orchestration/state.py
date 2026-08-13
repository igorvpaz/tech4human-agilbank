from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from src.exceptions.domain_exceptions import AuthorizationError, SessionLimitError
from src.security.auth_context import AuthenticatedCustomerContext

AgentName = Literal["triage", "credit", "credit_interview", "exchange", "end"]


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
