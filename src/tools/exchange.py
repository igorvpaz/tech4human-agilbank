from src.services.exchange_service import ExchangeService


def get_exchange_rate(service: ExchangeService, base_currency: str, target_currency: str) -> float:
    return service.get_exchange_rate(base_currency, target_currency)
