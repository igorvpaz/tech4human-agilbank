from __future__ import annotations

import io
import logging
import wave
from abc import ABC, abstractmethod
from dataclasses import dataclass

from src.exceptions.domain_exceptions import AudioTranscriptionError, InvalidAudioError

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class TranscriptionResult:
    text: str
    duration_seconds: float
    language: str
    model: str


class SpeechToTextService(ABC):
    @abstractmethod
    def transcribe(
        self,
        audio_bytes: bytes,
        filename: str = "mensagem.wav",
        content_type: str = "audio/wav",
    ) -> TranscriptionResult:
        raise NotImplementedError


class GroqSpeechToTextService(SpeechToTextService):
    """Validates a WAV in memory and sends only authenticated voice messages to Groq."""

    def __init__(
        self,
        api_key: str,
        model: str = "whisper-large-v3-turbo",
        max_audio_seconds: int = 30,
        max_audio_bytes: int = 2_000_000,
        timeout_seconds: float = 15,
        max_retries: int = 1,
        client=None,
    ):
        if not api_key or not api_key.strip():
            raise ValueError("GROQ_API_KEY não configurada para transcrição.")
        if client is None:
            from groq import Groq

            client = Groq(
                api_key=api_key.strip(),
                timeout=timeout_seconds,
                max_retries=max_retries,
            )
        self.client = client
        self.model = model
        self.max_audio_seconds = max_audio_seconds
        self.max_audio_bytes = max_audio_bytes

    def transcribe(
        self,
        audio_bytes: bytes,
        filename: str = "mensagem.wav",
        content_type: str = "audio/wav",
    ) -> TranscriptionResult:
        duration = self._validate_wav(audio_bytes)
        try:
            transcription = self.client.audio.transcriptions.create(
                file=(filename, audio_bytes, content_type),
                model=self.model,
                language="pt",
                response_format="verbose_json",
                temperature=0,
            )
            text = str(getattr(transcription, "text", "") or "").strip()
            if not text:
                raise InvalidAudioError(
                    "Não identifiquei fala nesse áudio. Grave novamente ou use a entrada por texto."
                )
            response_duration = getattr(transcription, "duration", None)
            response_language = str(getattr(transcription, "language", "pt") or "pt")
            return TranscriptionResult(
                text=text,
                duration_seconds=float(response_duration or duration),
                language=response_language,
                model=self.model,
            )
        except InvalidAudioError:
            raise
        except Exception as exc:
            status_code = getattr(exc, "status_code", None)
            logger.warning(
                "audio_transcription_failure type=%s status=%s",
                type(exc).__name__,
                status_code,
            )
            if status_code == 429:
                raise AudioTranscriptionError(
                    "O serviço de áudio está temporariamente ocupado. Use o texto ou tente em instantes."
                ) from exc
            raise AudioTranscriptionError(
                "Não foi possível transcrever o áudio. A conversa continua disponível por texto."
            ) from exc

    def _validate_wav(self, audio_bytes: bytes) -> float:
        if not audio_bytes:
            raise InvalidAudioError("O áudio está vazio. Grave novamente ou use a entrada por texto.")
        if len(audio_bytes) > self.max_audio_bytes:
            raise InvalidAudioError(
                f"O áudio excede o limite de {self.max_audio_bytes // 1_000_000} MB. "
                "Grave uma mensagem mais curta."
            )
        try:
            with wave.open(io.BytesIO(audio_bytes), "rb") as wav:
                frame_rate = wav.getframerate()
                channels = wav.getnchannels()
                sample_width = wav.getsampwidth()
                if frame_rate != 16_000:
                    raise InvalidAudioError("O áudio deve estar em WAV com taxa de 16 kHz.")
                if channels not in {1, 2} or sample_width not in {1, 2, 3, 4}:
                    raise InvalidAudioError("O formato do áudio não é suportado.")
                max_frames = frame_rate * self.max_audio_seconds + 1
                frames = wav.readframes(max_frames)
                actual_frames = len(frames) / (channels * sample_width)
                duration = actual_frames / frame_rate
        except InvalidAudioError:
            raise
        except (EOFError, wave.Error) as exc:
            raise InvalidAudioError("O arquivo de áudio WAV é inválido.") from exc
        if duration <= 0:
            raise InvalidAudioError("O áudio está vazio. Grave novamente ou use a entrada por texto.")
        if duration > self.max_audio_seconds:
            raise InvalidAudioError(
                f"O áudio excede o limite de {self.max_audio_seconds} segundos."
            )
        return duration
