from __future__ import annotations

import logging

from src.exceptions.domain_exceptions import InvalidInterviewInputError
from src.orchestration.state import ConversationState
from src.services.interview_service import InterviewService
from src.llm.schemas import InterviewAnalysis

logger = logging.getLogger(__name__)


class CreditInterviewAgent:
    QUESTIONS = {
        "renda_mensal": "Qual é sua renda mensal aproximada?",
        "tipo_emprego": "Você trabalha como formal, autônomo ou está desempregado?",
        "despesas_fixas_mensais": "Qual é o valor aproximado das suas despesas fixas mensais?",
        "numero_dependentes": "Quantos dependentes você possui?",
        "tem_dividas": "Você possui dívidas ativas? Responda sim ou não.",
    }

    def __init__(self, service: InterviewService):
        self.service = service

    def handle(self, state: ConversationState, message: str) -> str:
        fields = self.service.FIELDS
        index = state.interview_field_index
        field = fields[index]
        try:
            value = self.service.validate_answer(field, message)
        except InvalidInterviewInputError as exc:
            analysis = self._analysis(state, field)
            if not analysis.valid or not analysis.normalized_value:
                return f"{exc} {self.QUESTIONS[field]}"
            try:
                value = self.service.validate_answer(field, analysis.normalized_value)
            except InvalidInterviewInputError:
                return f"{exc} {self.QUESTIONS[field]}"
        state.interview_data[field] = value
        state.interview_field_index += 1
        if state.interview_field_index < len(fields):
            return self.QUESTIONS[fields[state.interview_field_index]]

        score = self.service.calculate_and_persist(
            state.require_customer_context(), state.interview_data
        )
        logger.info("score_updated")
        if state.customer is not None:
            state.customer["score"] = str(score)
        state.current_agent = "credit"
        state.current_intent = "RETRY_CREDIT"
        state.last_service_used = "InterviewService.calculate_and_persist"
        state.record_event(
            "credit_score_updated",
            agent="credit_interview",
            authenticated=True,
            service=state.last_service_used,
            status="success",
            tool="atualizacao_score",
        )
        return (
            f"Atualizei suas informações financeiras e seu score agora é {score}. "
            "Posso analisar novamente o limite solicitado anteriormente?"
        )

    @staticmethod
    def _analysis(state: ConversationState, field: str) -> InterviewAnalysis:
        if state.last_interview_analysis:
            return InterviewAnalysis.model_validate(state.last_interview_analysis)
        return InterviewAnalysis(
            field=field,
            normalized_value=None,
            valid=False,
            needs_clarification=True,
            confidence=0,
        )
