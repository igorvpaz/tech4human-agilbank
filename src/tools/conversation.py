from src.orchestration.state import ConversationState


def end_conversation(state: ConversationState) -> None:
    state.conversation_finished = True
    state.current_agent = "end"
