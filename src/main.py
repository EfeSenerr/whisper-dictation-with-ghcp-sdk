"""Whisper Dictation — Windows system tray speech-to-text with Copilot cleanup."""

from __future__ import annotations

import asyncio
import logging
import signal
import sys
import threading
from enum import Enum
from typing import Optional

import keyboard
import numpy as np
from PIL import Image, ImageDraw
from pystray import Icon, Menu, MenuItem

from config import AppConfig, load_config
from llm_cleanup import LLMCleaner
from output import OutputHandler
from recorder import start_recording, stop_recording, RecorderError
from transcriber import Transcriber

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("whisper-dictation")


class AppState(Enum):
    IDLE = "idle"
    RECORDING = "recording"
    PROCESSING = "processing"


# Icon colors per state
_COLORS = {
    AppState.IDLE: "#22c55e",       # green
    AppState.RECORDING: "#ef4444",  # red
    AppState.PROCESSING: "#eab308", # yellow
}


def _make_icon(state: AppState) -> Image.Image:
    """Generate a 64x64 circle icon for the given state."""
    size = 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    margin = 4
    draw.ellipse(
        [margin, margin, size - margin, size - margin],
        fill=_COLORS[state],
    )
    # Inner microphone-like shape (simple vertical bar + circle)
    cx, cy = size // 2, size // 2
    draw.ellipse([cx - 6, cy - 14, cx + 6, cy + 2], fill="white")
    draw.rectangle([cx - 3, cy + 2, cx + 3, cy + 10], fill="white")
    draw.arc([cx - 10, cy + 2, cx + 10, cy + 16], 0, 180, fill="white", width=2)
    draw.line([cx, cy + 16, cx, cy + 22], fill="white", width=2)
    return img


class WhisperDictationApp:
    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self.state = AppState.IDLE
        self._icon: Optional[Icon] = None
        self._hotkey_pressed = False

        # Components
        self.transcriber = Transcriber(
            model_name=config.whisper.model,
            language=config.whisper.language,
            compute_type=config.whisper.compute_type,
        )
        self.cleaner = LLMCleaner(
            model=config.copilot.model,
            prompt=config.copilot.prompt,
        )
        self.output_handler = OutputHandler(
            clipboard=config.output.clipboard,
            auto_type=config.output.auto_type,
            notification=config.output.notification,
        )

        # Async event loop for Copilot SDK (runs in a dedicated thread)
        self._async_loop: Optional[asyncio.AbstractEventLoop] = None
        self._async_thread: Optional[threading.Thread] = None

    def run(self) -> None:
        """Start the app — blocks until quit."""
        self._start_async_loop()
        self._start_copilot_client()
        self._register_hotkey()

        self._icon = Icon(
            name="whisper-dictation",
            icon=_make_icon(AppState.IDLE),
            title="Whisper Dictation (Idle)",
            menu=Menu(
                MenuItem("Whisper Dictation", None, enabled=False),
                Menu.SEPARATOR,
                MenuItem(
                    f"Model: {self.config.whisper.model}",
                    None,
                    enabled=False,
                ),
                MenuItem(
                    f"Hotkey: {self.config.hotkey}",
                    None,
                    enabled=False,
                ),
                Menu.SEPARATOR,
                MenuItem("Quit", self._on_quit),
            ),
        )

        # Wire pystray's built-in notification to the output handler
        self.output_handler.set_notifier(
            lambda message, title: self._icon.notify(message, title)
        )

        logger.info(
            "Whisper Dictation running. Hold '%s' to dictate. Right-click tray icon to quit. Ctrl+C to exit.",
            self.config.hotkey,
        )

        # Allow Ctrl+C to stop the app from the terminal
        signal.signal(signal.SIGINT, self._signal_handler)
        signal.signal(signal.SIGTERM, self._signal_handler)

        self._icon.run()

    # --- Hotkey handling ---

    def _register_hotkey(self) -> None:
        keyboard.on_press_key(
            self.config.hotkey.split("+")[-1],
            self._on_hotkey_press,
            suppress=False,
        )
        keyboard.on_release_key(
            self.config.hotkey.split("+")[-1],
            self._on_hotkey_release,
            suppress=False,
        )
        logger.info("Registered hotkey: %s", self.config.hotkey)

    def _check_modifiers(self) -> bool:
        """Check that all modifier keys in the hotkey combo are held."""
        parts = self.config.hotkey.lower().split("+")
        modifiers = parts[:-1]  # everything except the last key
        for mod in modifiers:
            if mod == "ctrl" and not (keyboard.is_pressed("ctrl")):
                return False
            if mod == "shift" and not (keyboard.is_pressed("shift")):
                return False
            if mod == "alt" and not (keyboard.is_pressed("alt")):
                return False
        return True

    def _on_hotkey_press(self, event: keyboard.KeyboardEvent) -> None:
        if self.state != AppState.IDLE:
            return
        if not self._check_modifiers():
            return
        if self._hotkey_pressed:
            return

        self._hotkey_pressed = True
        self._set_state(AppState.RECORDING)

        try:
            start_recording()
            logger.info("Recording started.")
        except RecorderError as e:
            logger.error("Failed to start recording: %s", e)
            self._hotkey_pressed = False
            self._set_state(AppState.IDLE)

    def _on_hotkey_release(self, event: keyboard.KeyboardEvent) -> None:
        if not self._hotkey_pressed:
            return

        self._hotkey_pressed = False

        if self.state != AppState.RECORDING:
            return

        self._set_state(AppState.PROCESSING)

        # Process in a background thread
        thread = threading.Thread(
            target=self._process_recording,
            name="whisper-process",
            daemon=True,
        )
        thread.start()

    # --- Pipeline ---

    def _process_recording(self) -> None:
        """Stop recording → transcribe → cleanup → output."""
        try:
            # 1. Stop recording
            audio = stop_recording()
            if audio.size == 0:
                logger.info("No audio captured.")
                self._set_state(AppState.IDLE)
                return

            duration = audio.size / 16000
            logger.info("Recorded %.1f seconds of audio.", duration)

            # 2. Transcribe
            logger.info("Transcribing...")
            raw_text = self.transcriber.transcribe(audio)
            if not raw_text.strip():
                logger.info("No speech detected.")
                self._set_state(AppState.IDLE)
                return

            logger.info("Raw transcription: %s", raw_text)

            # 3. LLM Cleanup (async — submit to the async loop)
            logger.info("Cleaning up with Copilot...")
            future = asyncio.run_coroutine_threadsafe(
                self.cleaner.cleanup(raw_text),
                self._async_loop,
            )
            cleaned_text = future.result(timeout=60)
            logger.info("Cleaned text: %s", cleaned_text)

            # 4. Output
            self.output_handler.deliver(cleaned_text)

        except Exception:
            logger.exception("Processing failed.")
        finally:
            self._set_state(AppState.IDLE)

    # --- State management ---

    def _set_state(self, state: AppState) -> None:
        self.state = state
        if self._icon is not None:
            titles = {
                AppState.IDLE: "Whisper Dictation (Idle)",
                AppState.RECORDING: "Whisper Dictation (Recording...)",
                AppState.PROCESSING: "Whisper Dictation (Processing...)",
            }
            self._icon.icon = _make_icon(state)
            self._icon.title = titles.get(state, "Whisper Dictation")

    # --- Async loop for Copilot SDK ---

    def _start_async_loop(self) -> None:
        """Start a background thread running an asyncio event loop."""
        self._async_loop = asyncio.new_event_loop()
        self._async_thread = threading.Thread(
            target=self._async_loop.run_forever,
            name="async-loop",
            daemon=True,
        )
        self._async_thread.start()

    def _start_copilot_client(self) -> None:
        """Initialize the Copilot client (async, submitted to the loop)."""
        future = asyncio.run_coroutine_threadsafe(
            self.cleaner.start(),
            self._async_loop,
        )
        try:
            future.result(timeout=20)
            logger.info("Copilot client started.")
        except Exception:
            logger.warning("Copilot client failed to start; cleanup will fall back to raw text.")

    # --- Quit ---

    def _signal_handler(self, signum: int, frame) -> None:
        """Handle Ctrl+C / SIGTERM from the terminal."""
        logger.info("Received signal %s, shutting down...", signal.Signals(signum).name)
        self._shutdown()

    def _shutdown(self) -> None:
        keyboard.unhook_all()

        # Stop Copilot client
        if self._async_loop is not None:
            future = asyncio.run_coroutine_threadsafe(
                self.cleaner.stop(),
                self._async_loop,
            )
            try:
                future.result(timeout=10)
            except Exception:
                pass

            self._async_loop.call_soon_threadsafe(self._async_loop.stop)

        if self._icon is not None:
            self._icon.stop()

    def _on_quit(self, icon: Icon, item: MenuItem) -> None:
        logger.info("Shutting down...")
        self._shutdown()


def main() -> None:
    config = load_config()
    app = WhisperDictationApp(config)
    app.run()


if __name__ == "__main__":
    main()
