import csv
from pathlib import Path

from src.exceptions.domain_exceptions import CSVReadError, ScoreRuleNotFoundError


class ScoreLimitRepository:
    def __init__(self, path: str | Path):
        self.path = Path(path)

    def get_max_limit_for_score(self, score: int) -> float:
        try:
            with self.path.open("r", encoding="utf-8", newline="") as handle:
                for rule in csv.DictReader(handle):
                    if int(rule["score_min"]) <= score <= int(rule["score_max"]):
                        return float(rule["limite_maximo"])
        except (OSError, csv.Error, KeyError, ValueError) as exc:
            raise CSVReadError("Não foi possível ler as regras de score.") from exc
        raise ScoreRuleNotFoundError(f"Nenhuma regra encontrada para o score {score}.")
