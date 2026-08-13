import re

from src.exceptions.domain_exceptions import InvalidCreditAmountError


def parse_money(value: str | float | int) -> float:
    if isinstance(value, (float, int)):
        amount = float(value)
    else:
        cleaned = re.sub(r"[^0-9,.-]", "", value.strip())
        if not cleaned:
            raise InvalidCreditAmountError("Informe um valor numérico válido.")
        if "," in cleaned:
            cleaned = cleaned.replace(".", "").replace(",", ".")
        elif "." in cleaned:
            parts = cleaned.split(".")
            if len(parts) > 2 or (len(parts) == 2 and len(parts[1]) == 3):
                cleaned = "".join(parts)
        try:
            amount = float(cleaned)
        except ValueError as exc:
            raise InvalidCreditAmountError("Informe um valor numérico válido.") from exc
    if amount <= 0:
        raise InvalidCreditAmountError("O valor deve ser maior que zero.")
    return round(amount, 2)
