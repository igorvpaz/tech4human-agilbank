import unittest
from datetime import datetime

from src.exceptions.domain_exceptions import InvalidCreditAmountError, InvalidInterviewInputError
from src.repositories.credit_request_repository import CreditRequestRepository
from src.repositories.customer_repository import CustomerRepository
from src.repositories.score_limit_repository import ScoreLimitRepository
from src.services.credit_service import CreditService
from src.services.interview_service import InterviewService
from src.tools.credit import parse_money
from src.tools.credit_score import calculate_credit_score
from src.security.auth_context import AuthenticatedCustomerContext
from tests.helpers import DataTestCaseMixin


class CreditAndScoreTests(DataTestCaseMixin, unittest.TestCase):
    context = AuthenticatedCustomerContext("12345678900")

    def service(self):
        return CreditService(
            CustomerRepository(self.data_dir / "clientes.csv"),
            CreditRequestRepository(self.data_dir / "solicitacoes_aumento_limite.csv"),
            ScoreLimitRepository(self.data_dir / "score_limite.csv"),
        )

    def test_consult_existing_limit(self):
        self.assertEqual(self.service().get_current_credit_limit(self.context), 5000.0)

    def test_approved_request_is_persisted_and_updates_limit(self):
        decision = self.service().process_credit_limit_request(self.context, 8000)
        self.assertTrue(decision.approved)
        self.assertEqual(decision.score, 720)
        self.assertEqual(decision.maximum_allowed, 15000)
        rows = self.csv_rows("solicitacoes_aumento_limite.csv")
        self.assertEqual(rows[-1]["status_pedido"], "aprovado")
        self.assertEqual(float(rows[-1]["novo_limite_solicitado"]), 8000)
        self.assertEqual(
            list(rows[-1]),
            [
                "cpf_cliente",
                "data_hora_solicitacao",
                "limite_atual",
                "novo_limite_solicitado",
                "status_pedido",
            ],
        )
        datetime.fromisoformat(rows[-1]["data_hora_solicitacao"].replace("Z", "+00:00"))
        self.assertEqual(self.service().get_current_credit_limit(self.context), 8000)

    def test_rejected_request_is_persisted_without_updating_limit(self):
        decision = self.service().process_credit_limit_request(self.context, 20000)
        self.assertFalse(decision.approved)
        self.assertEqual(self.csv_rows("solicitacoes_aumento_limite.csv")[-1]["status_pedido"], "rejeitado")
        self.assertEqual(self.service().get_current_credit_limit(self.context), 5000)

    def test_request_starts_pending_with_exact_pdf_columns(self):
        repository = CreditRequestRepository(
            self.data_dir / "solicitacoes_aumento_limite.csv"
        )
        created = repository.create("12345678900", 5000, 8000)
        self.assertEqual(created["status_pedido"], "pendente")
        rows = self.csv_rows("solicitacoes_aumento_limite.csv")
        self.assertEqual(
            list(rows[-1]),
            [
                "cpf_cliente",
                "data_hora_solicitacao",
                "limite_atual",
                "novo_limite_solicitado",
                "status_pedido",
            ],
        )
        repository.update_status(created["request_id"], "aprovado")
        self.assertEqual(
            self.csv_rows("solicitacoes_aumento_limite.csv")[-1]["status_pedido"],
            "aprovado",
        )

    def test_legacy_uuid_column_is_migrated_without_losing_request(self):
        path = self.data_dir / "solicitacoes_aumento_limite.csv"
        path.write_text(
            "id_solicitacao,cpf_cliente,data_hora_solicitacao,limite_atual,"
            "novo_limite_solicitado,status_pedido\n"
            "abc,12345678900,2026-08-10T12:00:00Z,5000.00,8000.00,aprovado\n",
            encoding="utf-8",
        )
        CreditRequestRepository(path).ensure_schema()
        rows = self.csv_rows("solicitacoes_aumento_limite.csv")
        self.assertEqual(len(rows), 1)
        self.assertNotIn("id_solicitacao", rows[0])
        self.assertEqual(rows[0]["status_pedido"], "aprovado")

    def test_request_not_above_current_limit_is_invalid(self):
        with self.assertRaises(InvalidCreditAmountError):
            self.service().process_credit_limit_request(self.context, 5000)

    def test_money_parser_handles_brazilian_and_rejects_invalid(self):
        self.assertEqual(parse_money("R$ 8.123,45"), 8123.45)
        for value in ("abc", "0", "-500"):
            with self.subTest(value=value), self.assertRaises(InvalidCreditAmountError):
                parse_money(value)

    def test_score_employment_dependents_and_debt(self):
        formal = calculate_credit_score(5000, "formal", 2500, 0, False)
        autonomous = calculate_credit_score(5000, "autonomo", 2500, 1, False)
        unemployed = calculate_credit_score(5000, "desempregado", 2500, 2, True)
        many_dependents = calculate_credit_score(5000, "formal", 2500, 3, False)
        self.assertGreater(formal, autonomous)
        self.assertGreater(autonomous, unemployed)
        self.assertGreater(formal, many_dependents)

    def test_score_is_clamped_to_0_and_1000(self):
        self.assertEqual(calculate_credit_score(1_000_000, "formal", 0, 0, False), 1000)
        self.assertEqual(calculate_credit_score(0, "desempregado", 1000, 4, True), 0)

    def test_invalid_score_inputs(self):
        with self.assertRaises(InvalidInterviewInputError):
            calculate_credit_score(-1, "formal", 100, 0, False)
        with self.assertRaises(InvalidInterviewInputError):
            calculate_credit_score(1000, "informal", 100, 0, False)

    def test_interview_validates_and_persists_score(self):
        service = InterviewService(CustomerRepository(self.data_dir / "clientes.csv"))
        data = {
            "renda_mensal": service.validate_answer("renda_mensal", "R$ 10.000"),
            "tipo_emprego": service.validate_answer("tipo_emprego", "autônomo"),
            "despesas_fixas_mensais": service.validate_answer("despesas_fixas_mensais", "0"),
            "numero_dependentes": service.validate_answer("numero_dependentes", "3"),
            "tem_dividas": service.validate_answer("tem_dividas", "não"),
        }
        score = service.calculate_and_persist(self.context, data)
        saved = CustomerRepository(self.data_dir / "clientes.csv").find_by_cpf("12345678900")
        self.assertEqual(int(saved["score"]), score)

    def test_each_interview_field_rejects_invalid_input(self):
        service = InterviewService(CustomerRepository(self.data_dir / "clientes.csv"))
        invalid_answers = {
            "renda_mensal": "abc",
            "tipo_emprego": "informal",
            "despesas_fixas_mensais": "-100",
            "numero_dependentes": "-1",
            "tem_dividas": "talvez",
        }
        for field, answer in invalid_answers.items():
            with self.subTest(field=field), self.assertRaises(InvalidInterviewInputError):
                service.validate_answer(field, answer)
