import logging
from threading import Lock
from typing import Any

import numpy as np

logger = logging.getLogger(__name__)

_MIN_AUDIO_SAMPLES = 1600


class Transcriber:
    def __init__(
        self,
        model_name: str,
        language: str = "auto",
        compute_type: str = "int8",
        hotwords: str = "",
        initial_prompt: str = "",
    ) -> None:
        self.model_name = model_name
        self.language = language
        self.compute_type = compute_type
        self.hotwords = hotwords
        self.initial_prompt = initial_prompt
        self._model: Any | None = None
        self._model_lock = Lock()

    def _get_model(self) -> Any:
        if self._model is not None:
            return self._model

        with self._model_lock:
            if self._model is not None:
                return self._model

            logger.info(
                "Loading faster-whisper model '%s' on CPU with compute_type '%s'. This may take a while...",
                self.model_name,
                self.compute_type,
            )

            try:
                from faster_whisper import WhisperModel
            except Exception as exc:
                raise RuntimeError(
                    "Failed to import faster-whisper. Ensure the package is installed."
                ) from exc

            try:
                self._model = WhisperModel(
                    self.model_name,
                    device="cpu",
                    compute_type=self.compute_type,
                )
            except Exception as exc:
                raise RuntimeError(
                    f"Failed to load faster-whisper model '{self.model_name}' with compute_type "
                    f"'{self.compute_type}': {exc}"
                ) from exc

            logger.info("Loaded faster-whisper model '%s'.", self.model_name)

        return self._model

    def preload_model(self) -> None:
        """Pre-load the model (call from a background thread at startup)."""
        self._get_model()

    def transcribe(self, audio: np.ndarray) -> str:
        audio_array = self._prepare_audio(audio)
        if audio_array.size < _MIN_AUDIO_SAMPLES:
            return ""

        model = self._get_model()
        language = None if self.language == "auto" else self.language
        logger.info("Transcribing with language=%s (config=%s)", language or "auto-detect", self.language)

        # Build transcription kwargs with optional vocabulary hints
        kwargs: dict[str, Any] = {
            "language": language,
            "task": "transcribe",
            "vad_filter": True,
        }

        # When auto-detecting language, use more segments for better accuracy
        if language is None:
            kwargs["language_detection_segments"] = 2

        if self.initial_prompt and self.initial_prompt.strip():
            kwargs["initial_prompt"] = self.initial_prompt.strip()
        if self.hotwords and self.hotwords.strip():
            kwargs["hotwords"] = self.hotwords.strip()

        try:
            segments, info = model.transcribe(audio_array, **kwargs)
        except Exception as exc:
            raise RuntimeError(
                f"Failed to transcribe audio with model '{self.model_name}': {exc}"
            ) from exc

        if language is None and hasattr(info, "language"):
            logger.info("Detected language: %s (%.0f%%)", info.language, info.language_probability * 100)

        text = " ".join(
            segment.text.strip()
            for segment in segments
            if getattr(segment, "text", "").strip()
        ).strip()

        return text

    @staticmethod
    def _prepare_audio(audio: np.ndarray) -> np.ndarray:
        audio_array = np.asarray(audio, dtype=np.float32)
        if audio_array.size == 0:
            return np.empty(0, dtype=np.float32)

        audio_array = np.squeeze(audio_array)
        if audio_array.ndim != 1:
            raise ValueError("Audio must be a 1D mono numpy array.")

        if not np.any(np.isfinite(audio_array)):
            return np.empty(0, dtype=np.float32)

        return np.ascontiguousarray(audio_array)


__all__ = ["Transcriber"]
