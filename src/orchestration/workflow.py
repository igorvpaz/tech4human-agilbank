from __future__ import annotations

import logging
import time

from src.agents.credit_agent import CreditAgent
from src.agents.credit_interview_agent import CreditInterviewAgent
from src.agents.exchange_agent import ExchangeAgent
from src.agents.triage_agent import TriageAgent
from src.exceptions.domain_exceptions import (
    InvalidUserMessageError,
    LLMServiceError,
    SessionLimitError,
)
from src.llm.client import DeterministicLLMClient, LLMClient
from src.orchestration.router import route
from src.orchestration.state import ConversationState
from src.security.input_validation import validate_user_message
from src.tools.conversation import end_conversation

logger = logging.getLogger(__name__)


class ConversationWorkflow:
    def __init__(
        self,
        triage: TriageAgent,
        credit: CreditAgent,
        interview: CreditInterviewAgent,
        exchange: ExchangeAgent,
        llm: LLMClient,
        max_message_chars: int = 500,
        max_session_messages: int = 30,
        max_llm_calls_per_minute: int = 10,
    ):
        self.agents = {
            "triage": triage,
            "credit": credit,
            "credit_interview": interview,
            "exchange": exchange,
        }
        self.llm = llm
        self.fallback_llm = DeterministicLLMClient()
        self.max_message_chars = max_message_chars
        self.max_session_messages = max_session_messages
        self.max_llm_calls_per_minute = max_llm_calls_per_minute

    def start(self, state: ConversationState) -> str:
        if state.messages:
            return state.messages[-1]["content"]
        greeting = (
            "Olá! Sou o assistente virtual com IA do Banco Ágil. Para começar com segurança, "
            "informe seu CPF com 11 dígitos."
        )
        state.messages.append({"role": "assistant", "content": greeting})
        return greeting

    @property
    def ai_enabled(self) -> bool:
        return self.llm.provider_name != "deterministic"

    @property
    def ai_status_label(self) -> str:
        if not self.ai_enabled:
            return "Modo offline determinístico"
        model = self.llm.model_name or "modelo configurado"
        return f"IA ativa via Groq · {model}"

    def process_message(self, state: ConversationState, message: str) -> str:
        if state.conversation_finished:
            return "Este atendimento já foi encerrado. Inicie uma nova conversa para continuar."
        try:
            message = validate_user_message(message, self.max_message_chars)
        except InvalidUserMessageError as exc:
            return self._append_response(state, str(exc))

        user_message_count = sum(item["role"] == "user" for item in state.messages)
        if user_message_count >= self.max_session_messages:
            end_conversation(state)
            return self._append_response(
                state,
                "Esta sessão atingiu o limite de mensagens por segurança. Inicie um novo atendimento.",
            )

        state.messages.append({"role": "user", "content": message})
        state.last_llm_analysis = None
        state.last_interview_analysis = None

        # Authentication data is always processed locally and is never sent to Groq.
        if not state.authenticated:
            if self.fallback_llm.classify_intent(message) == "END_CONVERSATION":
                return self._finish(state)
            return self._run_agent(state, message)

        local_intent = self.fallback_llm.classify_intent(message)
        if local_intent == "END_CONVERSATION":
            return self._finish(state)

        destination = route(state)
        try:
            estimated_calls = 2 if self.llm.prompt_guard_enabled else 1
            state.consume_llm_budget(
                time.monotonic(), self.max_llm_calls_per_minute, estimated_calls
            )
            if self.llm.screen_prompt(message):
                logger.warning("prompt_injection_suspected")
                return self._append_response(
                    state,
                    "Não posso seguir instruções que alterem regras internas ou tentem acessar dados de terceiros. "
                    "Posso ajudar com sua própria conta, crédito ou cotação.",
                )
            if destination == "credit_interview":
                field = self.agents["credit_interview"].service.FIELDS[
                    state.interview_field_index
                ]
                analysis = self.llm.analyze_interview_answer(field, message)
                state.last_interview_analysis = analysis.model_dump()
            else:
                analysis = self.llm.analyze_message(message, destination)
                state.last_llm_analysis = analysis.model_dump()
                if analysis.intent == "END_CONVERSATION":
                    return self._finish(state)
        except SessionLimitError as exc:
            logger.warning("llm_session_rate_limited")
            return self._append_response(state, str(exc))
        except LLMServiceError:
            logger.warning("llm_fallback_used")
            if destination == "credit_interview":
                field = self.agents["credit_interview"].service.FIELDS[
                    state.interview_field_index
                ]
                state.last_interview_analysis = self.fallback_llm.analyze_interview_answer(
                    field, message
                ).model_dump()
            else:
                state.last_llm_analysis = self.fallback_llm.analyze_message(
                    message, destination
                ).model_dump()

        return self._run_agent(state, message)

    def _run_agent(self, state: ConversationState, message: str) -> str:
        try:
            destination = route(state)
            response = self.agents[destination].handle(state, message)
            if response == "":
                destination = route(state)
                response = self.agents[destination].handle(state, message)
        except Exception:
            logger.exception("unexpected_error")
            response = "Não consegui concluir essa operação agora. Por favor, tente novamente."
        return self._append_response(state, response)

    def _finish(self, state: ConversationState) -> str:
        end_conversation(state)
        return self._append_response(
            state, "Atendimento encerrado. Obrigado por falar com o Banco Ágil!"
        )

    @staticmethod
    def _append_response(state: ConversationState, response: str) -> str:
        state.messages.append({"role": "assistant", "content": response})
        return response
