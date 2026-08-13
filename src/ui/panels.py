from __future__ import annotations

from typing import Any

import streamlit as st

from src.orchestration.state import ConversationState


def _format_brl(value: float) -> str:
    formatted = f"{value:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")
    return f"R$ {formatted}"


def build_evaluator_snapshot(state: ConversationState, workflow) -> dict[str, Any]:
    """Build an allow-listed technical view that cannot expose messages or identity data."""
    analysis = state.last_llm_analysis or state.last_interview_analysis or {}
    return {
        "agente_atual": state.current_agent,
        "autenticado": state.authenticated,
        "ultima_entrada": state.last_input_source,
        "ia": {
            "intencao": analysis.get("intent") or analysis.get("field"),
            "confianca": analysis.get("confidence"),
            "provedor": workflow.provider_name,
            "modelo": workflow.model_name,
            "prompt_guard_ativo": workflow.prompt_guard_enabled,
            "fallback_usado": state.last_fallback_used,
            "latencia_ms": state.last_llm_latency_ms,
        },
        "ultimo_servico": state.last_service_used,
        "latencia_cambio_ms": state.last_exchange_latency_ms,
        "decisao_credito": dict(state.last_credit_decision or {}),
        "ultima_cotacao": dict(state.last_exchange_quote or {}),
        "eventos_recentes": [dict(event) for event in state.technical_trace[-50:]],
    }


def render_evaluator_panel(state: ConversationState, workflow) -> None:
    if not workflow.evaluator_mode_enabled:
        return
    snapshot = build_evaluator_snapshot(state, workflow)
    with st.sidebar:
        st.header("Modo Avaliador")
        st.caption("Telemetria sanitizada em memória · sem CPF, nascimento ou mensagens")
        col1, col2 = st.columns(2)
        col1.metric("Agente", snapshot["agente_atual"])
        col2.metric("Autenticado", "Sim" if snapshot["autenticado"] else "Não")
        st.subheader("Interpretação da IA")
        st.json(snapshot["ia"], expanded=True)
        st.subheader("Serviços e decisões")
        st.json(
            {
                "ultimo_servico": snapshot["ultimo_servico"],
                "latencia_cambio_ms": snapshot["latencia_cambio_ms"],
                "decisao_credito": snapshot["decisao_credito"],
                "ultima_cotacao": snapshot["ultima_cotacao"],
            },
            expanded=False,
        )
        st.subheader("Eventos recentes")
        st.json(snapshot["eventos_recentes"], expanded=False)


def render_credit_explanation(state: ConversationState, workflow) -> None:
    decision = state.last_credit_decision
    if not decision:
        return
    with st.expander("Como chegamos a esta decisão?"):
        cols = st.columns(4)
        cols[0].metric("Limite anterior", _format_brl(decision["current_limit"]))
        cols[1].metric("Valor solicitado", _format_brl(decision["requested_limit"]))
        cols[2].metric("Score usado", str(decision["score"]))
        cols[3].metric("Teto da faixa", _format_brl(decision["maximum_allowed"]))
        st.code(decision["rule"], language=None)
        comparison = (
            f"{_format_brl(decision['requested_limit'])} <= "
            f"{_format_brl(decision['maximum_allowed'])}"
        )
        markdown_comparison = comparison.replace("$", r"\$")
        if decision["approved"]:
            st.success(
                f"{markdown_comparison} → solicitação aprovada pela regra do CreditService."
            )
        else:
            st.error(
                f"{markdown_comparison} é falso → solicitação rejeitada pela regra do CreditService."
            )
        interpreter = "A Groq" if workflow.provider_name == "groq" else "A camada de interpretação"
        st.caption(
            f"{interpreter} interpretou a solicitação, mas não aprovou nem rejeitou o crédito. "
            "A decisão foi calculada de forma determinística pelo CreditService."
        )
