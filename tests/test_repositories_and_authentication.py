import unittest

from src.exceptions.domain_exceptions import CSVReadError, CustomerNotFoundError
from src.orchestration.state import ConversationState
from src.repositories.customer_repository import CustomerRepository
from tests.helpers import DataTestCaseMixin


class RepositoryAndAuthenticationTests(DataTestCaseMixin, unittest.TestCase):
    def test_cpf_with_leading_zero_is_preserved(self):
        customer = CustomerRepository(self.data_dir / "clientes.csv").find_by_cpf("012.345.678-90")
        self.assertEqual(customer["cpf"], "01234567890")

    def test_unknown_customer_raises_domain_error(self):
        with self.assertRaises(CustomerNotFoundError):
            CustomerRepository(self.data_dir / "clientes.csv").find_by_cpf("00000000000")

    def test_missing_customer_csv_raises_controlled_domain_error(self):
        with self.assertRaises(CSVReadError):
            CustomerRepository(self.data_dir / "missing.csv").find_by_cpf("12345678900")

    def test_valid_cpf_and_birth_date_authenticate(self):
        _, state = self.authenticated()
        self.assertTrue(state.authenticated)
        self.assertEqual(state.auth_attempts, 0)
        self.assertEqual(state.customer["nome"], "Ana Souza")

    def test_invalid_credentials_increment_attempt(self):
        workflow = self.workflow()
        state = ConversationState()
        workflow.process_message(state, "12345678900")
        response = workflow.process_message(state, "2000-01-01")
        self.assertEqual(state.auth_attempts, 1)
        self.assertIn("2 tentativa", response)

    def test_third_failed_attempt_terminates(self):
        workflow = self.workflow()
        state = ConversationState()
        for _ in range(3):
            workflow.process_message(state, "12345678900")
            response = workflow.process_message(state, "2000-01-01")
        self.assertTrue(state.conversation_finished)
        self.assertIn("três tentativas", response)

    def test_authenticated_customer_is_not_reauthenticated(self):
        workflow, state = self.authenticated()
        response = workflow.process_message(state, "Qual é meu limite?")
        self.assertIn("R$ 5.000,00", response)
        self.assertEqual(state.auth_attempts, 0)

    def test_account_action_before_auth_is_treated_as_cpf_input(self):
        workflow = self.workflow()
        state = ConversationState()
        response = workflow.process_message(state, "Qual é meu limite?")
        self.assertFalse(state.authenticated)
        self.assertIn("CPF", response)
