from src.orchestration.state import AgentName, ConversationState


def route(state: ConversationState) -> AgentName:
    if state.conversation_finished:
        return "end"
    if not state.authenticated:
        return "triage"
    if state.current_agent == "credit_interview":
        return "credit_interview"
    if state.current_agent in {"credit", "exchange"}:
        return state.current_agent
    return "triage"
