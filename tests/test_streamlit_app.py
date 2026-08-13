from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest


APP_PATH = Path(__file__).resolve().parents[1] / "app.py"


def _has_evaluator_header(app_test: AppTest) -> bool:
    return any(header.value == "Modo Avaliador" for header in app_test.get("header"))


def test_audio_and_evaluator_are_hidden_by_default():
    env = {
        "LLM_PROVIDER": "deterministic",
        "AUDIO_INPUT_ENABLED": "false",
        "EVALUATOR_MODE_ENABLED": "false",
    }
    with patch.dict(os.environ, env, clear=False):
        app = AppTest.from_file(str(APP_PATH)).run(timeout=20)
    assert not app.exception
    assert len(app.get("audio_input")) == 0
    assert not _has_evaluator_header(app)


def test_authenticated_user_sees_audio_and_evaluator_when_enabled():
    env = {
        "LLM_PROVIDER": "deterministic",
        "GROQ_API_KEY": "test-key-not-used",
        "AUDIO_INPUT_ENABLED": "true",
        "EVALUATOR_MODE_ENABLED": "true",
    }
    with patch.dict(os.environ, env, clear=False):
        app = AppTest.from_file(str(APP_PATH)).run(timeout=20)
        assert len(app.get("audio_input")) == 0
        assert not app.chat_input[0].proto.accept_audio
        app.chat_input[0].set_value("12345678900").run(timeout=20)
        assert len(app.get("audio_input")) == 0
        assert not app.chat_input[0].proto.accept_audio
        app.chat_input[0].set_value("1992-04-12").run(timeout=20)
    assert not app.exception
    assert len(app.get("audio_input")) == 0
    assert len(app.get("text_area")) == 0
    assert app.chat_input[0].proto.accept_audio
    assert app.chat_input[0].proto.audio_sample_rate == 16_000
    assert app.chat_input[0].proto.max_upload_size_mb == 2
    assert _has_evaluator_header(app)


def test_transcription_prefills_and_submits_through_the_same_chat_input():
    env = {
        "LLM_PROVIDER": "deterministic",
        "GROQ_API_KEY": "test-key-not-used",
        "AUDIO_INPUT_ENABLED": "true",
        "EVALUATOR_MODE_ENABLED": "false",
    }
    with patch.dict(os.environ, env, clear=False):
        app = AppTest.from_file(str(APP_PATH)).run(timeout=20)
        app.chat_input[0].set_value("12345678900").run(timeout=20)
        app.chat_input[0].set_value("1992-04-12").run(timeout=20)
        state = app.session_state["conversation_state"]
        state.pending_transcription = {
            "text": "Quero consultar meu limite",
            "duration_seconds": 1.0,
            "language": "pt",
            "model": "whisper-large-v3-turbo",
            "digest": "test",
        }
        app.session_state["message_composer_prefill"] = "Quero consultar meu limite"
        app.run(timeout=20)
        assert app.chat_input[0].value == "Quero consultar meu limite"
        app.chat_input[0].set_value("Quero consultar meu limite").run(timeout=20)

    assert not app.exception
    state = app.session_state["conversation_state"]
    user_messages = [item["content"] for item in state.messages if item["role"] == "user"]
    assert user_messages[-1].startswith("🎙️ **Transcrito do áudio**")
    assert state.pending_transcription is None
