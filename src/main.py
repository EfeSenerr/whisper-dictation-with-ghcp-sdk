"""Whisper Dictation — Windows system tray speech-to-text with Copilot cleanup."""

from __future__ import annotations

import asyncio
import logging
import signal
import sys
import threading
import tkinter as tk
from enum import Enum
from typing import Optional

import keyboard
import numpy as np
from PIL import Image, ImageDraw
from pystray import Icon, Menu, MenuItem

from config import AppConfig, load_config, save_config
from gui import WhisperDictationGUI
from history import TranscriptionHistory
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


_COLORS = {
    AppState.IDLE: "#22c55e",
    AppState.RECORDING: "#ef4444",
    AppState.PROCESSING: "#eab308",
}

_STATUS_TEXT = {
    AppState.IDLE: ("Idle", "green"),
    AppState.RECORDING: ("Recording...", "red"),
    AppState.PROCESSING: ("Processing...", "#d97706"),
}


def _make_icon(state: AppState) -> Image.Image:
    size = 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    margin = 4
    draw.ellipse([margin, margin, size - margin, size - margin], fill=_COLORS[state])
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
        self._gui: Optional[WhisperDictationGUI] = None
        self._root: Optional[tk.Tk] = None
        self._hotkey_pressed = False

        self.history = TranscriptionHistory(max_entries=50)

        self.transcriber = Transcriber(
            model_name=config.whisper.model,
            language=config.whisper.language,
            compute_type=config.whisper.compute_type,
            hotwords=config.whisper.hotwords,
            initial_prompt=config.whisper.initial_prompt,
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

        self._async_loop: Optional[asyncio.AbstractEventLoop] = None
        self._async_thread: Optional[threading.Thread] = None

    def run(self) -> None:
        """Start the app — tkinter on main thread, pystray in background."""
        self._start_async_loop()
        self._start_copilot_client()
        self._register_hotkey()
        self._preload_whisper_model()

        # Build tkinter GUI on the main thread
        self._root = tk.Tk()

        self._gui = WhisperDictationGUI(
            root=self._root,
            config=self.config,
            history=self.history,
            on_save_config=self._handle_save_config,
            on_quit=self._shutdown,
            on_minimize_to_tray=self._minimize_to_tray,
        )

        # Wire pystray notification through the output handler
        # (will be set once the tray icon is created)
        self._start_tray_icon()

        self.output_handler.set_notifier(
            lambda message, title: self._icon.notify(message, title) if self._icon else None
        )

        # Fetch Copilot models in background
        self._fetch_copilot_models()

        signal.signal(signal.SIGINT, self._signal_handler)
        signal.signal(signal.SIGTERM, self._signal_handler)

        logger.info(
            "Whisper Dictation running. Hold '%s' to dictate.",
            self.config.hotkey,
        )

        # tkinter mainloop on main thread
        self._root.mainloop()

    # --- Tray icon (runs in background thread) ---

    def _start_tray_icon(self) -> None:
        self._icon = Icon(
            name="whisper-dictation",
            icon=_make_icon(AppState.IDLE),
            title="Whisper Dictation",
            menu=Menu(
                MenuItem("Open Window", self._tray_show_window, default=True),
                Menu.SEPARATOR,
                MenuItem("Quit", self._tray_quit),
            ),
        )

        tray_thread = threading.Thread(
            target=self._icon.run, name="tray-icon", daemon=True
        )
        tray_thread.start()

    def _tray_show_window(self, icon: Icon, item: MenuItem) -> None:
        if self._root and self._gui:
            self._root.after(0, self._gui.show)

    def _tray_quit(self, icon: Icon, item: MenuItem) -> None:
        logger.info("Quit from tray.")
        self._shutdown()

    def _minimize_to_tray(self) -> None:
        if self._gui:
            self._gui.hide()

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
        parts = self.config.hotkey.lower().split("+")
        modifiers = parts[:-1]
        for mod in modifiers:
            if mod == "ctrl" and not keyboard.is_pressed("ctrl"):
                return False
            if mod == "shift" and not keyboard.is_pressed("shift"):
                return False
            if mod == "alt" and not keyboard.is_pressed("alt"):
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

        thread = threading.Thread(
            target=self._process_recording, name="whisper-process", daemon=True
        )
        thread.start()

    # --- Pipeline ---

    def _process_recording(self) -> None:
        try:
            audio = stop_recording()
            if audio.size == 0:
                logger.info("No audio captured.")
                self._set_state(AppState.IDLE)
                return

            duration = audio.size / 16000
            logger.info("Recorded %.1f seconds of audio.", duration)

            logger.info("Transcribing...")
            raw_text = self.transcriber.transcribe(audio)
            if not raw_text.strip():
                logger.info("No speech detected.")
                self._set_state(AppState.IDLE)
                return

            logger.info("Raw transcription: %s", raw_text)

            logger.info("Cleaning up with Copilot...")
            future = asyncio.run_coroutine_threadsafe(
                self.cleaner.cleanup(raw_text), self._async_loop
            )
            cleaned_text = future.result(timeout=60)
            logger.info("Cleaned text: %s", cleaned_text)

            # Store in history
            self.history.add(raw_text, cleaned_text)

            self.output_handler.deliver(cleaned_text)

        except Exception:
            logger.exception("Processing failed.")
        finally:
            self._set_state(AppState.IDLE)

    # --- Config save ---

    def _handle_save_config(self, config: AppConfig) -> None:
        save_config(config)

        # Live-update components that can change at runtime
        old_model = self.transcriber.model_name
        old_compute = self.transcriber.compute_type

        self.cleaner.model = config.copilot.model
        self.cleaner.prompt = config.copilot.prompt
        self.transcriber.model_name = config.whisper.model
        self.transcriber.language = config.whisper.language
        self.transcriber.compute_type = config.whisper.compute_type
        self.transcriber.hotwords = config.whisper.hotwords
        self.transcriber.initial_prompt = config.whisper.initial_prompt

        # Only reload the heavy model if model name or compute type changed
        if config.whisper.model != old_model or config.whisper.compute_type != old_compute:
            self.transcriber._model = None
            logger.info("Whisper model will reload on next transcription (model or compute type changed).")

        self.output_handler.clipboard = config.output.clipboard
        self.output_handler.auto_type = config.output.auto_type
        self.output_handler.notification = config.output.notification

        # Update the active settings display in the GUI
        if self._gui:
            self._gui.update_active_settings(config)

        logger.info(
            "Settings applied — whisper=%s, lang=%s, copilot=%s, hotwords=%s",
            self.transcriber.model_name,
            self.transcriber.language,
            self.cleaner.model,
            self.transcriber.hotwords[:30] if self.transcriber.hotwords else "(none)",
        )

    # --- State management ---

    def _set_state(self, state: AppState) -> None:
        self.state = state
        if self._icon is not None:
            self._icon.icon = _make_icon(state)
            self._icon.title = f"Whisper Dictation ({state.value.title()})"
        if self._gui:
            text, color = _STATUS_TEXT.get(state, ("Idle", "green"))
            self._gui.set_status(text, color)

    # --- Copilot models fetch ---

    def _fetch_copilot_models(self) -> None:
        def _do_fetch():
            try:
                future = asyncio.run_coroutine_threadsafe(
                    self.cleaner.list_models(), self._async_loop
                )
                models = future.result(timeout=20)
                if models and self._gui and self._root:
                    self._root.after(0, self._gui.update_copilot_models, models)
                    logger.info("Fetched %d Copilot models.", len(models))
            except Exception:
                logger.warning("Could not fetch Copilot models; using defaults.")

        thread = threading.Thread(target=_do_fetch, name="fetch-models", daemon=True)
        thread.start()

    # --- Async loop ---

    def _preload_whisper_model(self) -> None:
        """Pre-load the Whisper model in a background thread so first transcription is fast."""
        def _do_preload():
            try:
                self.transcriber.preload_model()
            except Exception:
                logger.warning("Failed to preload Whisper model; will load on first use.")

        thread = threading.Thread(target=_do_preload, name="whisper-preload", daemon=True)
        thread.start()

    def _start_async_loop(self) -> None:
        self._async_loop = asyncio.new_event_loop()
        self._async_thread = threading.Thread(
            target=self._async_loop.run_forever, name="async-loop", daemon=True
        )
        self._async_thread.start()

    def _start_copilot_client(self) -> None:
        future = asyncio.run_coroutine_threadsafe(
            self.cleaner.start(), self._async_loop
        )
        try:
            future.result(timeout=20)
            logger.info("Copilot client started.")
        except Exception:
            logger.warning("Copilot client failed to start; cleanup will fall back to raw text.")

    # --- Shutdown ---

    def _signal_handler(self, signum: int, frame) -> None:
        logger.info("Received signal %s, shutting down...", signal.Signals(signum).name)
        self._shutdown()

    def _shutdown(self) -> None:
        keyboard.unhook_all()

        if self._async_loop is not None:
            future = asyncio.run_coroutine_threadsafe(
                self.cleaner.stop(), self._async_loop
            )
            try:
                future.result(timeout=10)
            except Exception:
                pass
            self._async_loop.call_soon_threadsafe(self._async_loop.stop)

        if self._icon is not None:
            try:
                self._icon.stop()
            except Exception:
                pass

        if self._root is not None:
            try:
                self._root.after(0, self._root.destroy)
            except Exception:
                pass


def main() -> None:
    config = load_config()
    app = WhisperDictationApp(config)
    app.run()


if __name__ == "__main__":
    main()
