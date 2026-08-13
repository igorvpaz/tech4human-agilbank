from __future__ import annotations

import csv
import os
import tempfile
from pathlib import Path
from filelock import FileLock, Timeout

from src.exceptions.domain_exceptions import CSVReadError, CSVWriteError, CustomerNotFoundError


class CustomerRepository:
    FIELDNAMES = ["cpf", "nome", "data_nascimento", "limite_credito", "score"]

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._lock = FileLock(str(self.path) + ".lock", timeout=5)

    def _read_all(self) -> list[dict[str, str]]:
        try:
            with self.path.open("r", encoding="utf-8", newline="") as handle:
                return list(csv.DictReader(handle))
        except (OSError, csv.Error) as exc:
            raise CSVReadError("Não foi possível ler os clientes.") from exc

    def _write_all(self, customers: list[dict[str, str]]) -> None:
        temp_name: str | None = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                "w", encoding="utf-8", newline="", delete=False, dir=self.path.parent
            ) as handle:
                temp_name = handle.name
                writer = csv.DictWriter(handle, fieldnames=self.FIELDNAMES)
                writer.writeheader()
                writer.writerows(customers)
            os.replace(temp_name, self.path)
        except (OSError, csv.Error) as exc:
            if temp_name:
                Path(temp_name).unlink(missing_ok=True)
            raise CSVWriteError("Não foi possível atualizar os clientes.") from exc

    def find_by_cpf(self, cpf: str) -> dict[str, str]:
        normalized = "".join(char for char in str(cpf) if char.isdigit())
        for customer in self._read_all():
            if customer["cpf"] == normalized:
                return customer
        raise CustomerNotFoundError("Cliente não encontrado.")

    def authenticate(self, cpf: str, birth_date: str) -> dict[str, str] | None:
        try:
            customer = self.find_by_cpf(cpf)
        except CustomerNotFoundError:
            return None
        return customer if customer["data_nascimento"] == birth_date.strip() else None

    def update_score(self, cpf: str, score: int) -> dict[str, str]:
        return self._update(cpf, "score", str(int(score)))

    def update_credit_limit(self, cpf: str, limit: float) -> dict[str, str]:
        return self._update(cpf, "limite_credito", f"{float(limit):.2f}")

    def _update(self, cpf: str, field: str, value: str) -> dict[str, str]:
        try:
            with self._lock:
                customers = self._read_all()
                normalized = "".join(char for char in str(cpf) if char.isdigit())
                updated = None
                for customer in customers:
                    if customer["cpf"] == normalized:
                        customer[field] = value
                        updated = customer.copy()
                        break
                if updated is None:
                    raise CustomerNotFoundError("Cliente não encontrado.")
                self._write_all(customers)
                return updated
        except Timeout as exc:
            raise CSVWriteError("O arquivo de clientes está ocupado. Tente novamente.") from exc
