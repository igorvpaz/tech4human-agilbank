from __future__ import annotations

from dotenv import load_dotenv
import streamlit as st

from src.config import build_workflow, configure_logging
from src.exceptions.domain_exceptions import AudioTranscriptionError
from src.orchestration.state import ConversationState
from src.ui.panels import render_credit_explanation, render_evaluator_panel

load_dotenv()
configure_logging()
APP_STATE_VERSION = 3
COMPOSER_KEY = "message_composer"
COMPOSER_PREFILL_KEY = "message_composer_prefill"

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


def apply_composer_prefill() -> None:
    if COMPOSER_PREFILL_KEY in st.session_state:
        st.session_state[COMPOSER_KEY] = st.session_state.pop(COMPOSER_PREFILL_KEY)


def handle_composer_submission(state: ConversationState, workflow, submission) -> None:
    if isinstance(submission, str):
        text = submission.strip()
        audio = None
    else:
        text = submission.text.strip()
        audio = submission.audio

    if audio is not None:
        state.pending_transcription = None
        try:
            result = workflow.transcribe_audio(
                state,
                audio.getvalue(),
                filename=audio.name or "mensagem.wav",
                content_type=audio.type or "audio/wav",
            )
        except AudioTranscriptionError as exc:
            state.last_audio_error = str(exc)
        else:
            state.last_audio_error = None
            st.session_state[COMPOSER_PREFILL_KEY] = (
                f"{text} {result.text}".strip() if text else result.text
            )
        st.rerun()

    if text:
        input_source = "audio" if state.pending_transcription else "text"
        state.pending_transcription = None
        state.last_audio_error = None
        workflow.process_message(state, text, input_source=input_source)
        st.rerun()


if st.session_state.get("app_state_version") != APP_STATE_VERSION:
    st.session_state.conversation_state = ConversationState()
    st.session_state.workflow = build_workflow()
    st.session_state.app_state_version = APP_STATE_VERSION

state = st.session_state.conversation_state
workflow = st.session_state.workflow
workflow.start(state)
apply_composer_prefill()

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
        st.session_state.pop(COMPOSER_KEY, None)
        st.session_state.pop(COMPOSER_PREFILL_KEY, None)
        st.rerun()
else:
    if state.last_audio_error:
        st.caption(f"⚠️ {state.last_audio_error}")
    submission = st.chat_input(
        "Digite ou grave sua mensagem..." if state.authenticated else "Digite sua mensagem...",
        key=COMPOSER_KEY,
        max_chars=workflow.max_message_chars,
        max_upload_size=2,
        accept_audio=state.authenticated and workflow.audio_input_enabled,
        audio_sample_rate=16_000,
    )
    if submission:
        handle_composer_submission(state, workflow, submission)
