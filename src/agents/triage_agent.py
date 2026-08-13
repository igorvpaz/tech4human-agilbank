from __future__ import annotations

import logging
from datetime import date

from src.llm.client import LLMClient
from src.orchestration.state import ConversationState
from src.repositories.customer_repository import CustomerRepository
from src.tools.authentication import authenticate_customer
from src.llm.schemas import MessageAnalysis

logger = logging.getLogger(__name__)


class TriageAgent:
    def __init__(self, customers: CustomerRepository, llm: LLMClient):
        self.customers = customers
        self.llm = llm

    def handle(self, state: ConversationState, message: str) -> str:
        if not state.authenticated:
            return self._authenticate(state, message)
        analysis = (
            MessageAnalysis.model_validate(state.last_llm_analysis)
            if state.last_llm_analysis
            else self.llm.analyze_message(message, "triage")
        )
        intent = analysis.intent
        state.current_intent = intent
        if intent == "CREDIT":
            state.current_agent = "credit"
            return ""
        if intent == "EXCHANGE":
            state.current_agent = "exchange"
            return ""
        if intent == "GREETING":
            return analysis.conversational_reply or (
                "Olá! Posso ajudar com seu limite de crédito, aumento de limite "
                "ou cotação de moedas."
            )
        if analysis.conversational_reply:
            return analysis.conversational_reply
        return (
            "Não entendi completamente. Você quer consultar ou aumentar seu limite, "
            "ver uma cotação de moeda ou encerrar o atendimento?"
        )

    def _authenticate(self, state: ConversationState, message: str) -> str:
        if state.auth_step == "cpf":
            cpf = "".join(char for char in message if char.isdigit())
            if len(cpf) != 11:
                return "O CPF deve conter 11 dígitos. Por favor, tente novamente."
            state.pending_cpf = cpf
            state.auth_step = "birth_date"
            return "Agora informe sua data de nascimento no formato AAAA-MM-DD."

        try:
            date.fromisoformat(message.strip())
            valid_date = True
        except ValueError:
            valid_date = False
        if not valid_date:
            return "Use o formato AAAA-MM-DD, por exemplo 1992-04-12."

        customer = authenticate_customer(self.customers, state.pending_cpf or "", message.strip())
        if customer is not None:
            state.authenticated = True
            state.cpf = customer["cpf"]
            state.customer = customer
            state.current_agent = "triage"
            state.auth_step = "complete"
            logger.info("authentication_success")
            state.last_service_used = "AuthenticationService"
            state.record_event(
                "authentication_completed",
                agent="triage",
                authenticated=True,
                service=state.last_service_used,
                status="success",
                tool="autenticacao_local",
            )
            first_name = customer["nome"].split()[0]
            return f"Olá, {first_name}! Autenticação concluída. Como posso ajudar você hoje?"

        state.auth_attempts += 1
        state.pending_cpf = None
        state.auth_step = "cpf"
        logger.info("authentication_failure")
        state.record_event(
            "authentication_failed",
            agent="triage",
            authenticated=False,
            service="AuthenticationService",
            status="failed",
            tool="autenticacao_local",
        )
        if state.auth_attempts >= 3:
            state.conversation_finished = True
            state.current_agent = "end"
            logger.warning("authentication_blocked")
            return "Não foi possível concluir sua autenticação após três tentativas. O atendimento foi encerrado."
        remaining = 3 - state.auth_attempts
        return f"Os dados não conferem. Vamos tentar novamente; você ainda tem {remaining} tentativa(s). Informe seu CPF."
