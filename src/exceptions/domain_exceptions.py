class BancoAgilError(Exception):
    """Base exception safe for domain-level handling."""


class CustomerNotFoundError(BancoAgilError):
    pass


class AuthenticationError(BancoAgilError):
    pass


class CSVReadError(BancoAgilError):
    pass


class CSVWriteError(BancoAgilError):
    pass


class InvalidCreditAmountError(BancoAgilError):
    pass


class ScoreRuleNotFoundError(BancoAgilError):
    pass


class ExchangeAPIError(BancoAgilError):
    pass


class UnsupportedCurrencyError(ExchangeAPIError):
    pass


class InvalidInterviewInputError(BancoAgilError):
    pass


class ConfigurationError(BancoAgilError):
    pass


class LLMServiceError(BancoAgilError):
    pass


class LLMRateLimitError(LLMServiceError):
    pass


class InvalidLLMResponseError(LLMServiceError):
    pass


class InvalidUserMessageError(BancoAgilError):
    pass


class SessionLimitError(BancoAgilError):
    pass


class AuthorizationError(BancoAgilError):
    pass


class AudioTranscriptionError(BancoAgilError):
    pass


class InvalidAudioError(AudioTranscriptionError):
    pass


class AudioRateLimitError(AudioTranscriptionError):
    pass
