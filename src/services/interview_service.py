from __future__ import annotations

from src.exceptions.domain_exceptions import InvalidCreditAmountError, InvalidInterviewInputError
from src.repositories.customer_repository import CustomerRepository
from src.tools.credit import parse_money
from src.tools.credit_score import calculate_credit_score
from src.security.auth_context import AuthenticatedCustomerContext, require_auth_context


class InterviewService:
    FIELDS = (
        "renda_mensal",
        "tipo_emprego",
        "despesas_fixas_mensais",
        "numero_dependentes",
        "tem_dividas",
    )

    def __init__(self, customers: CustomerRepository):
        self.customers = customers

    def validate_answer(self, field: str, value: str):
        text = value.strip().lower()
        try:
            if field == "renda_mensal":
                return parse_money(value)
            if field == "despesas_fixas_mensais":
                if text in {"0", "0,00", "r$ 0", "r$ 0,00"}:
                    return 0.0
                return parse_money(value)
            if field == "tipo_emprego":
                normalized = text.replace("ô", "o").replace("ó", "o")
                aliases = {"autônomo": "autonomo", "autonomo": "autonomo"}
                normalized = aliases.get(text, normalized)
                if normalized not in {"formal", "autonomo", "desempregado"}:
                    raise InvalidInterviewInputError(
                        "Responda com formal, autônomo ou desempregado."
                    )
                return normalized
            if field == "numero_dependentes":
                dependents = int(text)
                if dependents < 0:
                    raise ValueError
                return dependents
            if field == "tem_dividas":
                if text in {"sim", "s", "tenho"}:
                    return True
                if text in {"não", "nao", "n", "nenhuma"}:
                    return False
                raise InvalidInterviewInputError("Responda sim ou não.")
        except (ValueError, TypeError, InvalidCreditAmountError) as exc:
            raise InvalidInterviewInputError("Resposta inválida para esta pergunta.") from exc
        raise InvalidInterviewInputError("Campo de entrevista desconhecido.")

    def calculate_and_persist(self, context: AuthenticatedCustomerContext, data: dict) -> int:
        cpf = require_auth_context(context)
        if any(field not in data for field in self.FIELDS):
            raise InvalidInterviewInputError("A entrevista ainda não está completa.")
        score = calculate_credit_score(
            data["renda_mensal"],
            data["tipo_emprego"],
            data["despesas_fixas_mensais"],
            data["numero_dependentes"],
            data["tem_dividas"],
        )
        self.customers.update_score(cpf, score)
        return score
