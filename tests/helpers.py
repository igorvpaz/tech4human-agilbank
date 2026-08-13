from __future__ import annotations

import csv
import tempfile
from pathlib import Path

from src.config import AppSettings, build_workflow
from src.orchestration.state import ConversationState


class DataTestCaseMixin:
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.data_dir = Path(self.temp_dir.name)
        (self.data_dir / "clientes.csv").write_text(
            "cpf,nome,data_nascimento,limite_credito,score\n"
            "12345678900,Ana Souza,1992-04-12,5000.00,720\n"
            "98765432100,Carlos Lima,1985-09-23,2500.00,540\n"
            "11122233344,Mariana Costa,1998-01-15,1000.00,400\n"
            "01234567890,João Santos,1979-12-30,800.00,280\n",
            encoding="utf-8",
        )
        (self.data_dir / "score_limite.csv").write_text(
            "score_min,score_max,limite_maximo\n"
            "0,299,1000\n300,499,3000\n500,699,7000\n700,849,15000\n850,1000,30000\n",
            encoding="utf-8",
        )
        (self.data_dir / "solicitacoes_aumento_limite.csv").write_text(
            "cpf_cliente,data_hora_solicitacao,limite_atual,"
            "novo_limite_solicitado,status_pedido\n",
            encoding="utf-8",
        )

    def tearDown(self):
        self.temp_dir.cleanup()

    def workflow(
        self,
        exchange_service=None,
        llm_client=None,
        speech_to_text_service=None,
        audio_input_enabled=False,
        evaluator_mode_enabled=False,
    ):
        settings = AppSettings(
            llm_provider="deterministic",
            groq_api_key="",
            groq_model="openai/gpt-oss-20b",
            groq_timeout_seconds=8,
            groq_max_retries=1,
            groq_max_output_tokens=200,
            groq_reasoning_effort="low",
            prompt_guard_enabled=False,
            prompt_guard_model="meta-llama/llama-prompt-guard-2-22m",
            max_message_chars=500,
            session_max_messages=30,
            session_max_llm_calls_per_minute=10,
            exchange_api_url="https://economia.awesomeapi.com.br/json/last",
            exchange_timeout_seconds=5,
            exchange_api_key="",
            audio_input_enabled=audio_input_enabled,
            groq_transcription_model="whisper-large-v3-turbo",
            max_audio_seconds=30,
            max_audio_bytes=2_000_000,
            audio_max_calls_per_minute=5,
            evaluator_mode_enabled=evaluator_mode_enabled,
        )
        return build_workflow(
            self.data_dir,
            exchange_service=exchange_service,
            llm_client=llm_client,
            speech_to_text_service=speech_to_text_service,
            settings=settings,
        )

    def authenticated(self, workflow=None, cpf="12345678900", birth="1992-04-12"):
        workflow = workflow or self.workflow()
        state = ConversationState()
        workflow.start(state)
        workflow.process_message(state, cpf)
        workflow.process_message(state, birth)
        return workflow, state

    def csv_rows(self, name):
        with (self.data_dir / name).open(encoding="utf-8", newline="") as handle:
            return list(csv.DictReader(handle))
