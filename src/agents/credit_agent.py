from __future__ import annotations

import time

from src.exceptions.domain_exceptions import InvalidCreditAmountError
from src.llm.client import _plain
from src.llm.schemas import MessageAnalysis
from src.orchestration.state import ConversationState
from src.services.credit_service import CreditService
from src.tools.credit import parse_money


def format_brl(value: float) -> str:
    formatted = f"{value:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")
    return f"R$ {formatted}"


def is_yes(text: str) -> bool:
    return _plain(text).strip() in {"sim", "s", "quero", "pode", "claro", "ok", "vamos"}


def is_no(text: str) -> bool:
    return _plain(text).strip() in {"nao", "n", "agora nao", "depois"}


class CreditAgent:
    def __init__(self, service: CreditService):
        self.service = service

    def handle(self, state: ConversationState, message: str) -> str:
        intent = state.current_intent
        normalized = _plain(message)
        analysis = self._analysis(state)
        if intent == "AWAITING_CREDIT_AMOUNT":
            return self._process_amount(state, message, analysis)
        if intent == "OFFER_INTERVIEW":
            if analysis.confirmation == "YES" or is_yes(message):
                state.current_agent = "credit_interview"
                state.current_intent = "INTERVIEW"
                state.interview_data = {}
                state.interview_field_index = 0
                return "Vamos fazer uma breve atualização. Qual é sua renda mensal aproximada?"
            if analysis.confirmation == "NO" or is_no(message):
                state.current_agent = "triage"
                state.current_intent = None
                return "Tudo bem. Posso ajudar com outra solicitação?"
            return "Você gostaria de atualizar seus dados financeiros? Responda sim ou não."
        if intent == "RETRY_CREDIT":
            if analysis.confirmation == "YES" or is_yes(message):
                requested = float((state.pending_credit_request or {})["requested_limit"])
                return self._decide(state, requested)
            if analysis.confirmation == "NO" or is_no(message):
                state.current_agent = "triage"
                state.current_intent = None
                return "Tudo bem. Posso ajudar com outra solicitação?"
            return "Posso reanalisar o limite solicitado anteriormente? Responda sim ou não."

        if analysis.credit_action == "REQUEST_INCREASE" or any(
            word in normalized for word in ("aument", "novo limite", "mais limite")
        ):
            state.current_intent = "AWAITING_CREDIT_AMOUNT"
            return "Qual novo limite total você deseja?"
        if analysis.credit_action == "CONSULT_LIMIT" or "limite" in normalized or "credito" in normalized:
            started = time.perf_counter()
            limit = self.service.get_current_credit_limit(state.require_customer_context())
            latency_ms = round((time.perf_counter() - started) * 1000, 2)
            state.last_service_used = "CreditService.get_current_credit_limit"
            state.record_event(
                "credit_limit_consulted",
                agent="credit",
                authenticated=True,
                latency_ms=latency_ms,
                service=state.last_service_used,
                status="success",
                tool="consulta_limite",
            )
            state.current_agent = "triage"
            state.current_intent = None
            return f"Seu limite de crédito atual é de {format_brl(limit)}. Posso ajudar em algo mais?"
        state.current_agent = "triage"
        state.current_intent = None
        return "Posso consultar seu limite atual ou solicitar um aumento. O que você prefere?"

    def _process_amount(
        self, state: ConversationState, message: str, analysis: MessageAnalysis
    ) -> str:
        try:
            try:
                requested = parse_money(message)
            except InvalidCreditAmountError:
                if not analysis.requested_amount_text:
                    raise
                requested = parse_money(analysis.requested_amount_text)
            return self._decide(state, requested)
        except InvalidCreditAmountError as exc:
            return f"{exc} Informe o novo limite desejado, por exemplo R$ 8.000,00."

    def _decide(self, state: ConversationState, requested: float) -> str:
        try:
            started = time.perf_counter()
            decision = self.service.process_credit_limit_request(
                state.require_customer_context(), requested
            )
        except InvalidCreditAmountError as exc:
            state.current_intent = "AWAITING_CREDIT_AMOUNT"
            return f"{exc} Informe um valor maior."
        latency_ms = round((time.perf_counter() - started) * 1000, 2)
        state.pending_credit_request = {
            "requested_limit": requested,
            "last_request_id": decision.request_id,
            "status": decision.status,
        }
        state.last_credit_decision = {
            "current_limit": decision.current_limit,
            "requested_limit": decision.requested_limit,
            "score": decision.score,
            "maximum_allowed": decision.maximum_allowed,
            "status": decision.status,
            "approved": decision.approved,
            "rule": "Valor solicitado <= limite máximo da faixa de score",
        }
        state.last_service_used = "CreditService.process_credit_limit_request"
        state.record_event(
            "credit_decision_completed",
            agent="credit",
            authenticated=True,
            latency_ms=latency_ms,
            service=state.last_service_used,
            status=decision.status,
            tool="regra_deterministica_credito",
        )
        if decision.approved:
            state.current_agent = "triage"
            state.current_intent = None
            return (
                f"Sua solicitação de aumento para {format_brl(requested)} foi aprovada, "
                "e seu novo limite já está disponível. Posso ajudar em algo mais?"
            )
        state.current_intent = "OFFER_INTERVIEW"
        maximum_message = ""
        if decision.maximum_allowed > decision.current_limit:
            maximum_message = (
                f" No momento, o teto permitido para sua faixa de score é "
                f"{format_brl(decision.maximum_allowed)}."
            )
        return (
            "Não foi possível aprovar esse valor com seu score atual."
            f"{maximum_message} "
            "Se quiser, posso fazer uma breve atualização das suas informações financeiras para reavaliá-lo. Deseja continuar?"
        )

    @staticmethod
    def _analysis(state: ConversationState) -> MessageAnalysis:
        if state.last_llm_analysis:
            return MessageAnalysis.model_validate(state.last_llm_analysis)
        return MessageAnalysis(
            intent="UNKNOWN",
            credit_action="NONE",
            confirmation="UNCLEAR",
            requested_amount_text=None,
            base_currency=None,
            target_currency=None,
            needs_clarification=True,
            confidence=0,
            conversational_reply=None,
        )
