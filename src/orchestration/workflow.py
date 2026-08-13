from __future__ import annotations

import hashlib
import logging
import time

from src.agents.credit_agent import CreditAgent
from src.agents.credit_interview_agent import CreditInterviewAgent
from src.agents.exchange_agent import ExchangeAgent
from src.agents.triage_agent import TriageAgent
from src.exceptions.domain_exceptions import (
    AudioTranscriptionError,
    AuthorizationError,
    InvalidUserMessageError,
    LLMServiceError,
    SessionLimitError,
)
from src.llm.client import DeterministicLLMClient, LLMClient
from src.orchestration.router import route
from src.orchestration.state import ConversationState, InputSource
from src.security.input_validation import validate_user_message
from src.services.speech_to_text_service import SpeechToTextService, TranscriptionResult
from src.tools.conversation import end_conversation

logger = logging.getLogger(__name__)


class ConversationWorkflow:
    def __init__(
        self,
        triage: TriageAgent,
        credit: CreditAgent,
        interview: CreditInterviewAgent,
        exchange: ExchangeAgent,
        llm: LLMClient,
        max_message_chars: int = 500,
        max_session_messages: int = 30,
        max_llm_calls_per_minute: int = 10,
        speech_to_text_service: SpeechToTextService | None = None,
        audio_input_enabled: bool = False,
        audio_max_calls_per_minute: int = 5,
        evaluator_mode_enabled: bool = False,
    ):
        self.agents = {
            "triage": triage,
            "credit": credit,
            "credit_interview": interview,
            "exchange": exchange,
        }
        self.llm = llm
        self.fallback_llm = DeterministicLLMClient()
        self.max_message_chars = max_message_chars
        self.max_session_messages = max_session_messages
        self.max_llm_calls_per_minute = max_llm_calls_per_minute
        self.speech_to_text_service = speech_to_text_service
        self.audio_input_enabled = audio_input_enabled
        self.audio_max_calls_per_minute = audio_max_calls_per_minute
        self.evaluator_mode_enabled = evaluator_mode_enabled

    def start(self, state: ConversationState) -> str:
        if state.messages:
            return state.messages[-1]["content"]
        greeting = (
            "Olá! Sou o assistente virtual com IA do Banco Ágil. Para começar com segurança, "
            "informe seu CPF com 11 dígitos."
        )
        state.messages.append({"role": "assistant", "content": greeting})
        state.record_event(
            "conversation_started",
            agent=state.current_agent,
            authenticated=False,
        )
        return greeting

    @property
    def ai_enabled(self) -> bool:
        return self.llm.provider_name != "deterministic"

    @property
    def ai_status_label(self) -> str:
        if not self.ai_enabled:
            return "Modo offline determinístico"
        model = self.llm.model_name or "modelo configurado"
        return f"IA ativa via Groq · {model}"

    @property
    def provider_name(self) -> str:
        return self.llm.provider_name

    @property
    def model_name(self) -> str:
        return self.llm.model_name or "deterministic"

    @property
    def prompt_guard_enabled(self) -> bool:
        return self.llm.prompt_guard_enabled

    def transcribe_audio(
        self,
        state: ConversationState,
        audio_bytes: bytes,
        filename: str = "mensagem.wav",
        content_type: str = "audio/wav",
    ) -> TranscriptionResult:
        if not state.authenticated:
            raise AuthorizationError("O áudio só fica disponível depois da autenticação.")
        if not self.audio_input_enabled or self.speech_to_text_service is None:
            raise AudioTranscriptionError(
                "A entrada por áudio não está habilitada. Continue usando a entrada por texto."
            )
        state.consume_audio_budget(time.monotonic(), self.audio_max_calls_per_minute)
        state.last_audio_error = None
        started = time.perf_counter()
        state.record_event(
            "audio_transcription_started",
            agent=state.current_agent,
            authenticated=True,
            audio_bytes=len(audio_bytes),
            service="Groq Speech-to-Text",
        )
        try:
            result = self.speech_to_text_service.transcribe(
                audio_bytes,
                filename=filename,
                content_type=content_type,
            )
        except AudioTranscriptionError as exc:
            latency_ms = round((time.perf_counter() - started) * 1000, 2)
            state.last_audio_error = str(exc)
            state.record_event(
                "audio_transcription_failed",
                agent=state.current_agent,
                authenticated=True,
                latency_ms=latency_ms,
                service="Groq Speech-to-Text",
                error_type=type(exc).__name__,
                status="failed",
            )
            raise
        latency_ms = round((time.perf_counter() - started) * 1000, 2)
        digest = hashlib.sha256(audio_bytes).hexdigest()
        state.pending_transcription = {
            "text": result.text,
            "duration_seconds": result.duration_seconds,
            "language": result.language,
            "model": result.model,
            "digest": digest,
        }
        state.last_audio_digest = digest
        state.last_service_used = "Groq Speech-to-Text"
        state.record_event(
            "audio_transcription_completed",
            agent=state.current_agent,
            authenticated=True,
            audio_seconds=round(result.duration_seconds, 2),
            language=result.language,
            latency_ms=latency_ms,
            model=result.model,
            service="Groq Speech-to-Text",
            status="success",
        )
        return result

    def process_message(
        self,
        state: ConversationState,
        message: str,
        input_source: InputSource = "text",
    ) -> str:
        if input_source not in {"text", "audio"}:
            raise ValueError("input_source deve ser text ou audio.")
        if state.conversation_finished:
            return "Este atendimento já foi encerrado. Inicie uma nova conversa para continuar."
        try:
            message = validate_user_message(message, self.max_message_chars)
        except InvalidUserMessageError as exc:
            return self._append_response(state, str(exc))

        user_message_count = sum(item["role"] == "user" for item in state.messages)
        if user_message_count >= self.max_session_messages:
            end_conversation(state)
            return self._append_response(
                state,
                "Esta sessão atingiu o limite de mensagens por segurança. Inicie um novo atendimento.",
            )

        display_message = (
            f"🎙️ **Transcrito do áudio**\n\n{message}"
            if input_source == "audio"
            else message
        )
        state.messages.append({"role": "user", "content": display_message})
        state.last_input_source = input_source
        state.last_llm_analysis = None
        state.last_interview_analysis = None
        state.last_fallback_used = False
        state.record_event(
            "input_received",
            agent=state.current_agent,
            authenticated=state.authenticated,
            input_source=input_source,
        )

        # Authentication data is always processed locally and is never sent to Groq.
        if not state.authenticated:
            if self.fallback_llm.classify_intent(message) == "END_CONVERSATION":
                return self._finish(state)
            return self._run_agent(state, message)

        local_intent = self.fallback_llm.classify_intent(message)
        if local_intent == "END_CONVERSATION":
            return self._finish(state)

        destination = route(state)
        started = time.perf_counter()
        try:
            estimated_calls = 2 if self.llm.prompt_guard_enabled else 1
            state.consume_llm_budget(
                time.monotonic(), self.max_llm_calls_per_minute, estimated_calls
            )
            if self.llm.screen_prompt(message):
                latency_ms = round((time.perf_counter() - started) * 1000, 2)
                state.last_llm_latency_ms = latency_ms
                state.record_event(
                    "prompt_guard_blocked",
                    agent=destination,
                    authenticated=True,
                    input_source=input_source,
                    latency_ms=latency_ms,
                    model=self.model_name,
                    prompt_guard=True,
                    provider=self.provider_name,
                    status="blocked",
                )
                logger.warning("prompt_injection_suspected")
                return self._append_response(
                    state,
                    "Não posso seguir instruções que alterem regras internas ou tentem acessar dados de terceiros. "
                    "Posso ajudar com sua própria conta, crédito ou cotação.",
                )
            if destination == "credit_interview":
                field = self.agents["credit_interview"].service.FIELDS[
                    state.interview_field_index
                ]
                analysis = self.llm.analyze_interview_answer(field, message)
                state.last_interview_analysis = analysis.model_dump()
                intent = "INTERVIEW"
                confidence = analysis.confidence
            else:
                analysis = self.llm.analyze_message(message, destination)
                state.last_llm_analysis = analysis.model_dump()
                intent = analysis.intent
                confidence = analysis.confidence
                if analysis.intent == "END_CONVERSATION":
                    return self._finish(state)
            latency_ms = round((time.perf_counter() - started) * 1000, 2)
            state.last_llm_latency_ms = latency_ms
            state.last_service_used = "Groq NLU" if self.ai_enabled else "NLU determinística"
            state.record_event(
                "llm_analysis_completed",
                agent=destination,
                authenticated=True,
                confidence=round(float(confidence), 3),
                input_source=input_source,
                intent=intent,
                latency_ms=latency_ms,
                model=self.model_name,
                prompt_guard=self.prompt_guard_enabled,
                provider=self.provider_name,
                service=state.last_service_used,
                status="success",
            )
        except SessionLimitError as exc:
            state.record_event(
                "llm_rate_limited",
                agent=destination,
                authenticated=True,
                provider=self.provider_name,
                status="limited",
            )
            logger.warning("llm_session_rate_limited")
            return self._append_response(state, str(exc))
        except LLMServiceError:
            latency_ms = round((time.perf_counter() - started) * 1000, 2)
            state.last_llm_latency_ms = latency_ms
            state.last_fallback_used = True
            logger.warning("llm_fallback_used")
            if destination == "credit_interview":
                field = self.agents["credit_interview"].service.FIELDS[
                    state.interview_field_index
                ]
                fallback_analysis = self.fallback_llm.analyze_interview_answer(field, message)
                state.last_interview_analysis = fallback_analysis.model_dump()
                fallback_intent = "INTERVIEW"
                fallback_confidence = fallback_analysis.confidence
            else:
                fallback_analysis = self.fallback_llm.analyze_message(message, destination)
                state.last_llm_analysis = fallback_analysis.model_dump()
                fallback_intent = fallback_analysis.intent
                fallback_confidence = fallback_analysis.confidence
            state.last_service_used = "Fallback determinístico"
            state.record_event(
                "llm_fallback_used",
                agent=destination,
                authenticated=True,
                confidence=round(float(fallback_confidence), 3),
                fallback_used=True,
                intent=fallback_intent,
                latency_ms=latency_ms,
                model=self.model_name,
                prompt_guard=self.prompt_guard_enabled,
                provider=self.provider_name,
                service=state.last_service_used,
                status="fallback",
            )

        return self._run_agent(state, message)

    def _run_agent(self, state: ConversationState, message: str) -> str:
        try:
            destination = route(state)
            state.record_event(
                "agent_routed",
                agent=destination,
                authenticated=state.authenticated,
                input_source=state.last_input_source,
            )
            response = self.agents[destination].handle(state, message)
            if response == "":
                destination = route(state)
                state.record_event(
                    "agent_handoff",
                    agent=destination,
                    authenticated=state.authenticated,
                )
                response = self.agents[destination].handle(state, message)
            state.record_event(
                "agent_completed",
                agent=destination,
                authenticated=state.authenticated,
                status="success",
            )
        except Exception as exc:
            logger.exception("unexpected_error")
            state.record_event(
                "agent_failed",
                agent=route(state),
                authenticated=state.authenticated,
                error_type=type(exc).__name__,
                status="failed",
            )
            response = "Não consegui concluir essa operação agora. Por favor, tente novamente."
        return self._append_response(state, response)

    def _finish(self, state: ConversationState) -> str:
        end_conversation(state)
        state.record_event("conversation_finished", agent="end", authenticated=state.authenticated)
        return self._append_response(
            state, "Atendimento encerrado. Obrigado por falar com o Banco Ágil!"
        )

    @staticmethod
    def _append_response(state: ConversationState, response: str) -> str:
        state.messages.append({"role": "assistant", "content": response})
        return response
