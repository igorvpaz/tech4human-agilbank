from __future__ import annotations

import csv
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from filelock import FileLock, Timeout

from src.exceptions.domain_exceptions import CSVReadError, CSVWriteError


class CreditRequestRepository:
    FIELDNAMES = [
        "cpf_cliente",
        "data_hora_solicitacao",
        "limite_atual",
        "novo_limite_solicitado",
        "status_pedido",
    ]

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._lock = FileLock(str(self.path) + ".lock", timeout=5)

    def _ensure_schema(self) -> None:
        if not self.path.exists() or self.path.stat().st_size == 0:
            self._write_all([])
            return
        try:
            with self.path.open("r", encoding="utf-8", newline="") as handle:
                fields = csv.DictReader(handle).fieldnames or []
            if fields != self.FIELDNAMES:
                rows = self.list_all()
                self._write_all(rows)
        except OSError as exc:
            raise CSVReadError("Não foi possível ler as solicitações.") from exc

    def ensure_schema(self) -> None:
        try:
            with self._lock:
                self._ensure_schema()
        except Timeout as exc:
            raise CSVWriteError("O histórico de solicitações está ocupado.") from exc

    def list_all(self) -> list[dict[str, str]]:
        try:
            with self.path.open("r", encoding="utf-8", newline="") as handle:
                return list(csv.DictReader(handle))
        except (OSError, csv.Error) as exc:
            raise CSVReadError("Não foi possível ler as solicitações.") from exc

    def _write_all(self, rows: list[dict[str, str]]) -> None:
        temp_name: str | None = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                "w", encoding="utf-8", newline="", delete=False, dir=self.path.parent
            ) as handle:
                temp_name = handle.name
                writer = csv.DictWriter(handle, fieldnames=self.FIELDNAMES, extrasaction="ignore")
                writer.writeheader()
                writer.writerows(rows)
            os.replace(temp_name, self.path)
        except (OSError, csv.Error) as exc:
            if temp_name:
                Path(temp_name).unlink(missing_ok=True)
            raise CSVWriteError("Não foi possível persistir a solicitação.") from exc

    def create(self, cpf: str, current_limit: float, requested_limit: float) -> dict[str, str]:
        try:
            with self._lock:
                self._ensure_schema()
                requested_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
                row = {
                    "cpf_cliente": cpf,
                    "data_hora_solicitacao": requested_at,
                    "limite_atual": f"{current_limit:.2f}",
                    "novo_limite_solicitado": f"{requested_limit:.2f}",
                    "status_pedido": "pendente",
                }
                rows = self.list_all()
                rows.append(row)
                self._write_all(rows)
                return {**row, "request_id": requested_at}
        except Timeout as exc:
            raise CSVWriteError("O histórico de solicitações está ocupado.") from exc

    def update_status(self, request_id: str, status: str) -> dict[str, str]:
        if status not in {"pendente", "aprovado", "rejeitado"}:
            raise ValueError("Status de solicitação inválido.")
        try:
            with self._lock:
                rows = self.list_all()
                updated = None
                for row in rows:
                    if row.get("data_hora_solicitacao") == request_id:
                        row["status_pedido"] = status
                        updated = row.copy()
                        break
                if updated is None:
                    raise CSVWriteError("Solicitação não encontrada para atualização.")
                self._write_all(rows)
                return updated
        except Timeout as exc:
            raise CSVWriteError("O histórico de solicitações está ocupado.") from exc
