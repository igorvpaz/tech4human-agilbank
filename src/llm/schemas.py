from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

IntentName = Literal["CREDIT", "EXCHANGE", "END_CONVERSATION", "GREETING", "UNKNOWN"]
CreditAction = Literal["CONSULT_LIMIT", "REQUEST_INCREASE", "NONE"]
Confirmation = Literal["YES", "NO", "UNCLEAR"]
CurrencyCode = Literal["BRL", "USD", "EUR", "GBP", "JPY", "CAD", "AUD", "CHF"]


class MessageAnalysis(BaseModel):
    model_config = ConfigDict(extra="forbid")

    intent: IntentName
    credit_action: CreditAction
    confirmation: Confirmation
    requested_amount_text: str | None
    base_currency: CurrencyCode | None
    target_currency: CurrencyCode | None
    needs_clarification: bool
    confidence: float = Field(ge=0, le=1)
    conversational_reply: str | None = Field(max_length=300)


class InterviewAnalysis(BaseModel):
    model_config = ConfigDict(extra="forbid")

    field: Literal[
        "renda_mensal",
        "tipo_emprego",
        "despesas_fixas_mensais",
        "numero_dependentes",
        "tem_dividas",
    ]
    normalized_value: str | None
    valid: bool
    needs_clarification: bool
    confidence: float = Field(ge=0, le=1)
