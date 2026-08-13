from __future__ import annotations

import hashlib

from dotenv import load_dotenv
import streamlit as st

from src.config import build_workflow, configure_logging
from src.exceptions.domain_exceptions import AudioTranscriptionError
from src.orchestration.state import ConversationState
from src.ui.panels import render_credit_explanation, render_evaluator_panel

load_dotenv()
configure_logging()
APP_STATE_VERSION = 2

st.set_page_config(page_title="Banco Ágil | Assistente Virtual", page_icon="🏦", layout="centered")

st.markdown(
    """
    <style>
    .stApp { background: #f5f7fb; }
    .brand { padding: 1rem 0 .3rem; }
    .brand h1 { color: #123c69; margin-bottom: 0; }
    .brand p { color: #52606d; margin-top: .15rem; }
    [data-testid="stChatMessage"] { background: white; border: 1px solid #e6eaf0; border-radius: 14px; }
    </style>
    <div class="brand"><h1>Banco Ágil</h1><p>Assistente Virtual</p></div>
    """,
    unsafe_allow_html=True,
)


def reset_audio_capture(state: ConversationState) -> None:
    state.pending_transcription = None
    state.last_audio_error = None
    state.last_audio_digest = None
    state.audio_widget_nonce += 1


def render_audio_capture(state: ConversationState, workflow) -> None:
    if not state.authenticated or not workflow.audio_input_enabled:
        return

    st.markdown("#### Enviar por áudio")
    st.caption("O áudio é transcrito em memória e só entra no atendimento depois da sua confirmação.")
    audio = st.audio_input(
        "Grave uma mensagem de até 30 segundos",
        sample_rate=16_000,
        key=f"audio_input_{state.audio_widget_nonce}",
    )
    if audio is not None:
        audio_bytes = audio.getvalue()
        digest = hashlib.sha256(audio_bytes).hexdigest()
        if digest != state.last_audio_digest:
            state.last_audio_digest = digest
            try:
                workflow.transcribe_audio(
                    state,
                    audio_bytes,
                    filename="mensagem.wav",
                    content_type="audio/wav",
                )
            except AudioTranscriptionError as exc:
                state.last_audio_error = str(exc)
            st.rerun()

    if state.last_audio_error:
        st.warning(state.last_audio_error)
        if st.button("Descartar gravação", key=f"discard_error_{state.audio_widget_nonce}"):
            reset_audio_capture(state)
            st.rerun()

    pending = state.pending_transcription
    if not pending:
        return
    edited = st.text_area(
        "Revise a transcrição antes de enviar",
        value=pending["text"],
        max_chars=workflow.max_message_chars,
        key=f"transcript_{pending['digest']}",
    )
    st.caption(
        f"Idioma: {pending['language']} · Duração: {pending['duration_seconds']:.1f}s · "
        f"Modelo: {pending['model']}"
    )
    send_col, discard_col = st.columns(2)
    if send_col.button("Enviar transcrição", type="primary", use_container_width=True):
        reset_audio_capture(state)
        workflow.process_message(state, edited, input_source="audio")
        st.rerun()
    if discard_col.button("Descartar", use_container_width=True):
        reset_audio_capture(state)
        st.rerun()


if st.session_state.get("app_state_version") != APP_STATE_VERSION:
    st.session_state.conversation_state = ConversationState()
    st.session_state.workflow = build_workflow()
    st.session_state.app_state_version = APP_STATE_VERSION

state = st.session_state.conversation_state
workflow = st.session_state.workflow
workflow.start(state)

if workflow.ai_enabled:
    st.caption(f"🟢 {workflow.ai_status_label}")
else:
    st.caption(f"🟡 {workflow.ai_status_label}")

render_evaluator_panel(state, workflow)

for item in state.messages:
    avatar = "🏦" if item["role"] == "assistant" else "👤"
    with st.chat_message(item["role"], avatar=avatar):
        st.markdown(item["content"])

render_credit_explanation(state, workflow)

if state.conversation_finished:
    st.info("Atendimento encerrado.")
    if st.button("Iniciar novo atendimento", type="primary"):
        st.session_state.conversation_state = ConversationState()
        st.rerun()
else:
    render_audio_capture(state, workflow)
    message = st.chat_input(
        "Digite sua mensagem...", max_chars=workflow.max_message_chars
    )
    if message:
        workflow.process_message(state, message, input_source="text")
        st.rerun()
