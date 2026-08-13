from src.exceptions.domain_exceptions import InvalidInterviewInputError


EMPLOYMENT_WEIGHTS = {"formal": 300, "autonomo": 200, "desempregado": 0}


def calculate_credit_score(
    monthly_income: float,
    employment_type: str,
    monthly_expenses: float,
    dependents: int,
    has_debt: bool,
) -> int:
    if monthly_income < 0 or monthly_expenses < 0 or dependents < 0:
        raise InvalidInterviewInputError("Valores financeiros não podem ser negativos.")
    employment = employment_type.strip().lower()
    if employment not in EMPLOYMENT_WEIGHTS:
        raise InvalidInterviewInputError("Tipo de emprego inválido.")
    dependent_weight = {0: 100, 1: 80, 2: 60}.get(dependents, 30)
    debt_weight = -100 if has_debt else 100
    score = (
        (monthly_income / (monthly_expenses + 1)) * 30
        + EMPLOYMENT_WEIGHTS[employment]
        + dependent_weight
        + debt_weight
    )
    return max(0, min(1000, round(score)))
