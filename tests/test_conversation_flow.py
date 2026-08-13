import unittest

from src.orchestration.state import ConversationState
from src.services.exchange_service import ExchangeService
from tests.helpers import DataTestCaseMixin
from tests.test_exchange import FakeClient, FakeResponse


class ConversationFlowTests(DataTestCaseMixin, unittest.TestCase):
    def test_limit_flow_and_end_from_any_agent(self):
        workflow, state = self.authenticated()
        self.assertIn("R$ 5.000,00", workflow.process_message(state, "Qual é meu limite?"))
        workflow.process_message(state, "Quero aumentar meu limite")
        response = workflow.process_message(state, "tchau")
        self.assertTrue(state.conversation_finished)
        self.assertIn("encerrado", response)

    def test_approved_credit_flow(self):
        workflow, state = self.authenticated()
        self.assertIn("novo limite", workflow.process_message(state, "Quero aumentar meu limite"))
        response = workflow.process_message(state, "R$ 8.000")
        self.assertIn("aprovada", response)
        self.assertEqual(state.pending_credit_request["status"], "aprovado")

    def test_rejected_credit_offers_interview(self):
        workflow, state = self.authenticated()
        workflow.process_message(state, "Quero aumentar meu limite")
        response = workflow.process_message(state, "R$ 20.000")
        self.assertIn("informações financeiras", response)
        self.assertEqual(state.current_intent, "OFFER_INTERVIEW")

    def test_complete_interview_returns_to_credit_and_reuses_amount(self):
        workflow, state = self.authenticated()
        workflow.process_message(state, "Quero aumentar meu limite")
        workflow.process_message(state, "R$ 16.000")
        self.assertIn("renda mensal", workflow.process_message(state, "sim"))
        responses = []
        for answer in ("100000", "formal", "1", "0", "não"):
            responses.append(workflow.process_message(state, answer))
        self.assertIn("score agora é 1000", responses[-1])
        self.assertEqual(state.current_intent, "RETRY_CREDIT")
        result = workflow.process_message(state, "sim")
        self.assertIn("R$ 16.000,00", result)
        self.assertIn("aprovada", result)

    def test_interview_invalid_answer_does_not_advance(self):
        workflow, state = self.authenticated()
        workflow.process_message(state, "Quero aumentar meu limite")
        workflow.process_message(state, "20000")
        workflow.process_message(state, "sim")
        response = workflow.process_message(state, "abc")
        self.assertEqual(state.interview_field_index, 0)
        self.assertIn("renda mensal", response)

    def test_currency_flow_uses_external_service(self):
        exchange = ExchangeService(
            client=FakeClient(FakeResponse({"USDBRL": {"bid": "5.25"}}))
        )
        workflow = self.workflow(exchange)
        workflow, state = self.authenticated(workflow)
        response = workflow.process_message(state, "Quanto está o dólar?")
        self.assertIn("R$ 5,2500", response)

    def test_currency_failure_keeps_application_operational(self):
        exchange = ExchangeService(client=FakeClient(error=TimeoutError()))
        workflow = self.workflow(exchange)
        workflow, state = self.authenticated(workflow)
        response = workflow.process_message(state, "Cotação do euro")
        self.assertIn("Não consegui consultar", response)
        self.assertFalse(state.conversation_finished)

    def test_unknown_intent_asks_for_clarification(self):
        workflow, state = self.authenticated()
        response = workflow.process_message(state, "quero conversar sobre outra coisa")
        self.assertIn("Não entendi", response)

    def test_identity_questions_receive_distinct_contextual_answers(self):
        workflow, state = self.authenticated()
        name_response = workflow.process_message(state, "qual seu nome?")
        ai_response = workflow.process_message(state, "você é uma IA?")
        self.assertIn("Banco Ágil", name_response)
        self.assertIn("IA", ai_response)
        self.assertNotEqual(name_response, ai_response)
