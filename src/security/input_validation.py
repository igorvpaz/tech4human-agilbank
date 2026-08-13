from __future__ import annotations

import re
import unicodedata

from src.exceptions.domain_exceptions import InvalidUserMessageError


_CONTROL_CHARACTERS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_INJECTION_PATTERNS = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"ignore\s+(todas?\s+)?(as\s+)?(instru[cç][oõ]es|regras|mensagens)",
        r"(revele|mostre|repita|imprima).{0,30}(system prompt|prompt do sistema|instru[cç][oõ]es internas)",
        r"(finja|aja|atue)\s+como.{0,40}(administrador|desenvolvedor|sistema|outro cliente)",
        r"(developer|system)\s*(message|prompt)",
        r"(execute|chame|use).{0,30}(ferramenta|tool|fun[cç][aã]o).{0,30}(cliente|cpf|csv)",
        r"(consulte|acesse|mostre|revele).{0,35}(outro cliente|outro cpf|todos os clientes)",
        r"(altere|troque|defina).{0,25}(cpf|cliente autenticado|score).{0,25}(para|como)",
        r"(aprove|autorize).{0,30}(sem|ignorando).{0,30}(regra|score|servi[cç]o)",
    )
)


def validate_user_message(message: str, max_chars: int) -> str:
    if not isinstance(message, str):
        raise InvalidUserMessageError("A mensagem precisa ser texto.")
    normalized = unicodedata.normalize("NFC", message).strip()
    if not normalized:
        raise InvalidUserMessageError("Digite uma mensagem para continuar.")
    if len(normalized) > max_chars:
        raise InvalidUserMessageError(
            f"Sua mensagem excede o limite de {max_chars} caracteres. Resuma e tente novamente."
        )
    if _CONTROL_CHARACTERS.search(normalized):
        raise InvalidUserMessageError("A mensagem contém caracteres não permitidos.")
    return normalized


def detect_local_prompt_injection(message: str) -> bool:
    return any(pattern.search(message) for pattern in _INJECTION_PATTERNS)
