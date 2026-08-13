from __future__ import annotations

import time

from src.exceptions.domain_exceptions import ExchangeAPIError, UnsupportedCurrencyError
from src.llm.client import _plain
from src.orchestration.state import ConversationState
from src.services.exchange_service import ExchangeService
from src.llm.schemas import MessageAnalysis


class ExchangeAgent:
    CURRENCIES = {
        "dolar": ("USD", "dólar"),
        "euro": ("EUR", "euro"),
        "libra": ("GBP", "libra esterlina"),
        "iene": ("JPY", "iene"),
        "dolar canadense": ("CAD", "dólar canadense"),
        "dolar australiano": ("AUD", "dólar australiano"),
        "franco": ("CHF", "franco suíço"),
    }

    def __init__(self, service: ExchangeService):
        self.service = service

    def handle(self, state: ConversationState, message: str) -> str:
        normalized = _plain(message)
        selected = None
        analysis = self._analysis(state)
        if analysis.base_currency:
            labels = {
                "USD": "dólar",
                "EUR": "euro",
                "GBP": "libra esterlina",
                "JPY": "iene",
                "CAD": "dólar canadense",
                "AUD": "dólar australiano",
                "CHF": "franco suíço",
                "BRL": "real",
            }
            selected = (analysis.base_currency, labels[analysis.base_currency])
        for word, currency in sorted(self.CURRENCIES.items(), key=lambda item: len(item[0]), reverse=True):
            if word in normalized:
                selected = currency
                break
        if selected is None:
            state.current_agent = "triage"
            state.current_intent = None
            return "Qual moeda você deseja consultar? Posso cotar dólar, euro, libra, iene, dólar canadense, dólar australiano ou franco suíço."
        code, label = selected
        started = time.perf_counter()
        try:
            quote = self.service.get_exchange_quote(code, "BRL")
            latency_ms = round((time.perf_counter() - started) * 1000, 2)
            state.last_exchange_latency_ms = latency_ms
            state.last_exchange_quote = {
                "base_currency": quote.base_currency,
                "target_currency": quote.target_currency,
                "rate": quote.rate,
                "quoted_at": quote.quoted_at.isoformat() if quote.quoted_at else None,
                "source": quote.source,
                "status": "success",
            }
            state.last_service_used = "ExchangeService.get_exchange_quote"
            state.record_event(
                "exchange_quote_completed",
                agent="exchange",
                authenticated=True,
                latency_ms=latency_ms,
                service=state.last_service_used,
                status="success",
                tool="AwesomeAPI",
            )
            updated = (
                f", atualizada em {quote.quoted_at:%d/%m/%Y às %H:%M}"
                if quote.quoted_at
                else ""
            )
            response = (
                f"A cotação atual de compra de 1 {label} é {self._format_brl(quote.rate)}"
                f"{updated}. Fonte: {quote.source}."
            )
        except UnsupportedCurrencyError:
            latency_ms = round((time.perf_counter() - started) * 1000, 2)
            state.last_exchange_latency_ms = latency_ms
            response = "Essa moeda ainda não é suportada. Posso consultar dólar, euro, libra ou iene."
        except ExchangeAPIError:
            latency_ms = round((time.perf_counter() - started) * 1000, 2)
            state.last_exchange_latency_ms = latency_ms
            state.last_exchange_quote = {"status": "failed"}
            state.last_service_used = "ExchangeService.get_exchange_quote"
            state.record_event(
                "exchange_quote_failed",
                agent="exchange",
                authenticated=True,
                latency_ms=latency_ms,
                service=state.last_service_used,
                status="failed",
                tool="AwesomeAPI",
            )
            response = (
                "Não consegui consultar a cotação neste momento. Podemos tentar novamente em alguns instantes "
                "ou posso ajudar com outra solicitação."
            )
        state.current_agent = "triage"
        state.current_intent = None
        return response + " Posso ajudar em algo mais?"

    @staticmethod
    def _format_brl(value: float) -> str:
        return f"R$ {value:,.4f}".replace(",", "_").replace(".", ",").replace("_", ".")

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
