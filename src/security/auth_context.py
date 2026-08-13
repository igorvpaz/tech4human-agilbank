from __future__ import annotations

from dataclasses import dataclass

from src.exceptions.domain_exceptions import AuthorizationError


@dataclass(frozen=True, slots=True)
class AuthenticatedCustomerContext:
    """Server-created identity. LLM outputs must never construct this object."""

    cpf: str

    def __post_init__(self) -> None:
        normalized = "".join(char for char in self.cpf if char.isdigit())
        if len(normalized) != 11:
            raise AuthorizationError("Contexto de cliente autenticado inválido.")
        object.__setattr__(self, "cpf", normalized)


def require_auth_context(context: AuthenticatedCustomerContext) -> str:
    if not isinstance(context, AuthenticatedCustomerContext):
        raise AuthorizationError("A operação exige um cliente autenticado.")
    return context.cpf
