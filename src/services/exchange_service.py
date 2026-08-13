from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from src.exceptions.domain_exceptions import ExchangeAPIError, UnsupportedCurrencyError

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class ExchangeQuote:
    base_currency: str
    target_currency: str
    rate: float
    quoted_at: datetime | None
    source: str


class ExchangeService:
    SUPPORTED = {"BRL", "USD", "EUR", "GBP", "JPY", "CAD", "AUD", "CHF"}

    def __init__(
        self,
        base_url: str | None = None,
        timeout: float = 5.0,
        api_key: str | None = None,
        client=None,
    ):
        self.base_url = (
            base_url
            or os.getenv("EXCHANGE_API_URL")
            or "https://economia.awesomeapi.com.br/json/last"
        ).rstrip("/")
        self.timeout = timeout
        self.api_key = (api_key or os.getenv("EXCHANGE_API_KEY") or "").strip()
        self.client = client

    def get_exchange_rate(self, base_currency: str, target_currency: str) -> float:
        return self.get_exchange_quote(base_currency, target_currency).rate

    def get_exchange_quote(
        self, base_currency: str, target_currency: str
    ) -> ExchangeQuote:
        base = base_currency.upper().strip()
        target = target_currency.upper().strip()
        if base not in self.SUPPORTED or target not in self.SUPPORTED or base == target:
            raise UnsupportedCurrencyError("Moeda não suportada.")
        endpoint = f"{self.base_url}/{base}-{target}"
        params = {"token": self.api_key} if self.api_key else None
        try:
            if self.client is not None:
                response = self.client.get(endpoint, params=params, timeout=self.timeout)
            else:
                import httpx

                response = httpx.get(endpoint, params=params, timeout=self.timeout)
            response.raise_for_status()
            payload = response.json()
            quote_payload = payload[f"{base}{target}"]
            rate = float(quote_payload["bid"])
            if rate <= 0:
                raise ValueError("invalid rate")
            quoted_at = self._parse_timestamp(quote_payload)
            return ExchangeQuote(
                base_currency=base,
                target_currency=target,
                rate=rate,
                quoted_at=quoted_at,
                source="AwesomeAPI",
            )
        except UnsupportedCurrencyError:
            raise
        except Exception as exc:
            logger.exception("exchange_api_failure")
            raise ExchangeAPIError("Não foi possível consultar a cotação.") from exc

    @staticmethod
    def _parse_timestamp(payload: dict) -> datetime | None:
        try:
            return datetime.fromtimestamp(
                int(payload["timestamp"]), tz=timezone.utc
            ).astimezone(ZoneInfo("America/Sao_Paulo"))
        except (KeyError, TypeError, ValueError, OSError):
            return None
