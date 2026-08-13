from __future__ import annotations

import re
import unicodedata
from abc import ABC, abstractmethod

from src.llm.schemas import InterviewAnalysis, MessageAnalysis
from src.security.input_validation import detect_local_prompt_injection


def _plain(text: str) -> str:
    return "".join(
        char
        for char in unicodedata.normalize("NFD", text.lower())
        if unicodedata.category(char) != "Mn"
    )


class LLMClient(ABC):
    prompt_guard_enabled: bool = False
    provider_name: str = "deterministic"
    model_name: str | None = None

    @abstractmethod
    def analyze_message(self, text: str, agent_name: str) -> MessageAnalysis:
        raise NotImplementedError

    @abstractmethod
    def analyze_interview_answer(self, field: str, text: str) -> InterviewAnalysis:
        raise NotImplementedError

    def screen_prompt(self, text: str) -> bool:
        return detect_local_prompt_injection(text)

    def classify_intent(self, text: str) -> str:
        return self.analyze_message(text, "triage").intent


class DeterministicLLMClient(LLMClient):
    """Offline-safe fallback. It has no access to customer data or tools."""

    _CURRENCY_WORDS = {
        "dolar canadense": "CAD",
        "dolar australiano": "AUD",
        "dolar": "USD",
        "euro": "EUR",
        "libra": "GBP",
        "iene": "JPY",
        "franco": "CHF",
        "real": "BRL",
    }

    def analyze_message(self, text: str, agent_name: str) -> MessageAnalysis:
        normalized = _plain(text)
        intent = "UNKNOWN"
        action = "NONE"
        confirmation = "UNCLEAR"
        base_currency = None
        target_currency = None
        conversational_reply = None

        if any(token in normalized for token in ("tchau", "encerrar", "finalizar", "era isso", "nada mais")):
            intent = "END_CONVERSATION"
        elif any(token in normalized for token in ("dolar", "euro", "libra", "iene", "cotacao", "cambio", "moeda", "franco")):
            intent = "EXCHANGE"
        elif any(token in normalized for token in ("limite", "credito", "aument")) or agent_name == "credit":
            intent = "CREDIT"
        elif any(
            token in normalized
            for token in (
                "qual seu nome",
                "quem e voce",
                "voce e uma ia",
                "voce e ia",
                "o que voce faz",
                "como voce funciona",
            )
        ):
            intent = "GREETING"
            if "nome" in normalized or "quem e voce" in normalized:
                conversational_reply = (
                    "Sou o Assistente Virtual com IA do Banco Ágil. "
                    "Posso ajudar com crédito e cotações de moedas."
                )
            elif "ia" in normalized:
                conversational_reply = (
                    "Sim. Sou um assistente com IA do Banco Ágil, com regras bancárias "
                    "validadas pelo sistema para manter o atendimento seguro."
                )
            else:
                conversational_reply = (
                    "Interpreto sua solicitação com IA e uso serviços seguros do Banco Ágil "
                    "para crédito e cotações."
                )
        elif re.search(r"\b(oi|ola|bom dia|boa tarde|boa noite)\b", normalized):
            intent = "GREETING"
            conversational_reply = (
                "Olá! Posso ajudar com seu limite de crédito, aumento de limite "
                "ou cotação de moedas."
            )

        if any(word in normalized for word in ("aument", "novo limite", "mais limite")):
            action = "REQUEST_INCREASE"
        elif "limite" in normalized or "credito" in normalized:
            action = "CONSULT_LIMIT"

        compact = normalized.strip()
        if compact in {"sim", "s", "quero", "pode", "claro", "ok", "vamos"}:
            confirmation = "YES"
        elif compact in {"nao", "n", "agora nao", "depois"}:
            confirmation = "NO"

        for word, code in self._CURRENCY_WORDS.items():
            if word in normalized:
                base_currency = code
                target_currency = "BRL" if code != "BRL" else "USD"
                break

        amount_match = re.search(r"(?:r\$\s*)?[0-9][0-9.,]*", normalized)
        return MessageAnalysis(
            intent=intent,
            credit_action=action,
            confirmation=confirmation,
            requested_amount_text=amount_match.group(0) if amount_match else None,
            base_currency=base_currency,
            target_currency=target_currency,
            needs_clarification=intent == "UNKNOWN",
            confidence=0.8 if intent != "UNKNOWN" else 0.2,
            conversational_reply=conversational_reply,
        )

    def analyze_interview_answer(self, field: str, text: str) -> InterviewAnalysis:
        normalized = _plain(text).strip()
        value = normalized
        if field == "tipo_emprego":
            if "registr" in normalized or "clt" in normalized:
                value = "formal"
            elif "autonom" in normalized or "conta propria" in normalized:
                value = "autonomo"
            elif "desempreg" in normalized:
                value = "desempregado"
        elif field == "tem_dividas":
            if any(token in normalized for token in ("nao", "nenhuma", "sem divida")):
                value = "nao"
            elif any(token in normalized for token in ("sim", "tenho", "possuo")):
                value = "sim"
        return InterviewAnalysis(
            field=field,
            normalized_value=value or None,
            valid=bool(value),
            needs_clarification=not bool(value),
            confidence=0.7 if value else 0.2,
        )
