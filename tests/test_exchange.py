import unittest

from src.exceptions.domain_exceptions import ExchangeAPIError, UnsupportedCurrencyError
from src.services.exchange_service import ExchangeService


class FakeResponse:
    def __init__(self, payload=None, error=None):
        self.payload = payload
        self.error = error

    def raise_for_status(self):
        if self.error:
            raise self.error

    def json(self):
        return self.payload


class FakeClient:
    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error
        self.last_call = None

    def get(self, *args, **kwargs):
        self.last_call = (args, kwargs)
        if self.error:
            raise self.error
        return self.response


class ExchangeTests(unittest.TestCase):
    def test_successful_quote(self):
        client = FakeClient(
            FakeResponse(
                {
                    "USDBRL": {
                        "bid": "5.4321",
                        "timestamp": "1786543200",
                    }
                }
            )
        )
        service = ExchangeService(client=client)
        self.assertEqual(service.get_exchange_rate("usd", "brl"), 5.4321)
        self.assertIsNone(client.last_call[1]["params"])
        self.assertTrue(client.last_call[0][0].endswith("/USD-BRL"))

    def test_optional_api_key_is_sent_as_token(self):
        client = FakeClient(FakeResponse({"EURBRL": {"bid": "6.1"}}))
        service = ExchangeService(api_key="secret", client=client)
        service.get_exchange_rate("EUR", "BRL")
        self.assertEqual(client.last_call[1]["params"], {"token": "secret"})

    def test_unsupported_currency(self):
        with self.assertRaises(UnsupportedCurrencyError):
            ExchangeService(client=FakeClient()).get_exchange_rate("BTC", "BRL")

    def test_timeout_and_http_failure(self):
        for error in (TimeoutError("timeout"), RuntimeError("http 500")):
            with self.subTest(error=error), self.assertRaises(ExchangeAPIError):
                ExchangeService(client=FakeClient(error=error)).get_exchange_rate("USD", "BRL")

    def test_malformed_payload(self):
        with self.assertRaises(ExchangeAPIError):
            ExchangeService(client=FakeClient(FakeResponse({"wrong": {}}))).get_exchange_rate("USD", "BRL")
