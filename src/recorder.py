from __future__ import annotations

import threading
from typing import Optional

import numpy as np
import sounddevice as sd

SAMPLE_RATE = 16_000
CHANNELS = 1
DTYPE = "float32"
_START_TIMEOUT_SECONDS = 5.0


class RecorderError(RuntimeError):
    """Raised when recording cannot be started or completed."""


class _Recorder:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._buffers: list[np.ndarray] = []
        self._stream_thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._ready_event = threading.Event()
        self._error: Optional[BaseException] = None
        self._recording = False

    def start(self) -> None:
        with self._lock:
            if self._recording:
                raise RecorderError("Recording is already in progress.")

            self._buffers = []
            self._error = None
            self._stop_event.clear()
            self._ready_event.clear()
            self._stream_thread = threading.Thread(
                target=self._record_worker,
                name="whisper-recorder",
                daemon=True,
            )
            self._recording = True
            self._stream_thread.start()

        if not self._ready_event.wait(timeout=_START_TIMEOUT_SECONDS):
            self.stop()
            raise RecorderError("Timed out while starting audio recording.")

        if self._error is not None:
            error = self._error
            self.stop()
            raise RecorderError(f"Unable to start audio recording: {error}") from error

    def stop(self) -> np.ndarray:
        with self._lock:
            thread = self._stream_thread
            was_recording = self._recording
            self._stop_event.set()

        if thread is not None:
            thread.join(timeout=5.0)
            if thread.is_alive():
                raise RecorderError("Audio recording thread did not stop cleanly.")

        with self._lock:
            self._recording = False
            self._stream_thread = None
            error = self._error
            audio = self._combine_audio()
            self._buffers = []
            self._error = None
            self._stop_event.clear()
            self._ready_event.clear()

        if error is not None and was_recording:
            raise RecorderError(f"Audio recording failed: {error}") from error

        return audio

    def _record_worker(self) -> None:
        try:
            self._validate_input_device()
            with sd.InputStream(
                samplerate=SAMPLE_RATE,
                channels=CHANNELS,
                dtype=DTYPE,
                callback=self._audio_callback,
            ):
                self._ready_event.set()
                self._stop_event.wait()
        except BaseException as exc:
            with self._lock:
                self._error = exc
            self._ready_event.set()
        finally:
            with self._lock:
                self._recording = False

    def _audio_callback(self, indata: np.ndarray, frames: int, time, status: sd.CallbackFlags) -> None:  # type: ignore[no-untyped-def]
        if status:
            with self._lock:
                if self._error is None:
                    self._error = RecorderError(f"Audio input stream reported an issue: {status}")
            self._stop_event.set()
            return

        if frames <= 0 or indata.size == 0:
            return

        chunk = np.array(indata, dtype=np.float32, copy=True).reshape(-1)
        with self._lock:
            self._buffers.append(chunk)

    def _validate_input_device(self) -> None:
        try:
            default_device = sd.default.device
            input_device = default_device[0] if isinstance(default_device, (list, tuple)) else default_device
            if input_device in (None, -1):
                raise RecorderError("No default microphone is configured.")

            device_info = sd.query_devices(input_device, "input")
            max_input_channels = int(device_info.get("max_input_channels", 0))
            if max_input_channels < CHANNELS:
                raise RecorderError("The default microphone does not provide an input channel.")

            sd.check_input_settings(device=input_device, channels=CHANNELS, samplerate=SAMPLE_RATE, dtype=DTYPE)
        except RecorderError:
            raise
        except Exception as exc:
            raise RecorderError("No usable microphone was found.") from exc

    def _combine_audio(self) -> np.ndarray:
        if not self._buffers:
            return np.empty(0, dtype=np.float32)

        audio = np.concatenate(self._buffers).astype(np.float32, copy=False)
        if audio.size == 0:
            return np.empty(0, dtype=np.float32)

        audio = np.nan_to_num(audio, copy=False)
        max_abs = float(np.max(np.abs(audio)))
        if max_abs > 1.0:
            audio = audio / max_abs
        else:
            np.clip(audio, -1.0, 1.0, out=audio)

        return audio


_recorder = _Recorder()


def start_recording() -> None:
    """Begin capturing microphone audio in a background thread."""

    _recorder.start()



def stop_recording() -> np.ndarray:
    """Stop capturing audio and return mono float32 samples."""

    return _recorder.stop()


__all__ = [
    "CHANNELS",
    "DTYPE",
    "RecorderError",
    "SAMPLE_RATE",
    "start_recording",
    "stop_recording",
]
