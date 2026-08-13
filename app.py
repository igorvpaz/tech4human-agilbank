from dotenv import load_dotenv
import streamlit as st

from src.config import build_workflow, configure_logging
from src.orchestration.state import ConversationState

load_dotenv()
configure_logging()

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

if "conversation_state" not in st.session_state:
    st.session_state.conversation_state = ConversationState()
if "workflow" not in st.session_state:
    st.session_state.workflow = build_workflow()

state = st.session_state.conversation_state
workflow = st.session_state.workflow
workflow.start(state)

if workflow.ai_enabled:
    st.caption(f"🟢 {workflow.ai_status_label}")
else:
    st.caption(f"🟡 {workflow.ai_status_label}")

for item in state.messages:
    avatar = "🏦" if item["role"] == "assistant" else "👤"
    with st.chat_message(item["role"], avatar=avatar):
        st.markdown(item["content"])

if state.conversation_finished:
    st.info("Atendimento encerrado.")
    if st.button("Iniciar novo atendimento", type="primary"):
        st.session_state.conversation_state = ConversationState()
        st.rerun()
else:
    message = st.chat_input(
        "Digite sua mensagem...", max_chars=workflow.max_message_chars
    )
    if message:
        workflow.process_message(state, message)
        st.rerun()
