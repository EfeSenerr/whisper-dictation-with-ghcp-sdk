"""Whisper Dictation — Tkinter GUI with settings, transcription history, and log viewer."""

from __future__ import annotations

import logging
import tkinter as tk
from tkinter import ttk, scrolledtext, messagebox
from typing import TYPE_CHECKING, Callable, Optional

if TYPE_CHECKING:
    from history import TranscriptionHistory

logger = logging.getLogger(__name__)

WHISPER_MODELS = ["tiny", "base", "small", "medium", "large-v3"]
LANGUAGES = ["auto", "en", "de", "tr", "fr", "es", "it", "nl", "pt", "ja", "zh", "ko"]
COMPUTE_TYPES = ["int8", "float16", "float32"]


class TextHandlerWidget(logging.Handler):
    """Logging handler that writes to a tkinter ScrolledText widget."""

    def __init__(self, text_widget: scrolledtext.ScrolledText) -> None:
        super().__init__()
        self._widget = text_widget

    def emit(self, record: logging.LogRecord) -> None:
        msg = self.format(record) + "\n"
        try:
            self._widget.after(0, self._append, msg)
        except Exception:
            pass

    def _append(self, msg: str) -> None:
        self._widget.configure(state="normal")
        self._widget.insert(tk.END, msg)
        self._widget.see(tk.END)
        self._widget.configure(state="disabled")


class WhisperDictationGUI:
    def __init__(
        self,
        root: tk.Tk,
        config,
        history: TranscriptionHistory,
        on_save_config: Callable,
        on_quit: Callable,
        on_minimize_to_tray: Callable,
        copilot_models: list[str] | None = None,
    ) -> None:
        self.root = root
        self.config = config
        self.history = history
        self._on_save_config = on_save_config
        self._on_quit = on_quit
        self._on_minimize_to_tray = on_minimize_to_tray
        self._copilot_models = copilot_models or ["gpt-4.1", "gpt-4"]

        self.root.title("Whisper Dictation")
        self.root.geometry("700x550")
        self.root.minsize(600, 450)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        self._build_ui()
        self._setup_log_handler()
        self._refresh_history_timer()

    def _build_ui(self) -> None:
        # Main notebook (tabs)
        self._notebook = ttk.Notebook(self.root)
        self._notebook.pack(fill=tk.BOTH, expand=True, padx=8, pady=(8, 0))

        self._build_settings_tab()
        self._build_transcriptions_tab()
        self._build_log_tab()

        # Active settings banner (shows what's currently in effect)
        self._active_frame = ttk.LabelFrame(self.root, text=" Active Settings ", padding=6)
        self._active_frame.pack(fill=tk.X, padx=8, pady=(0, 4))

        self._active_label = ttk.Label(
            self._active_frame,
            text=self._format_active_settings(self.config),
            font=("Consolas", 9),
            foreground="#1a73e8",
        )
        self._active_label.pack(fill=tk.X)

        # Status bar
        self._status_frame = ttk.Frame(self.root)
        self._status_frame.pack(fill=tk.X, padx=8, pady=8)

        self._status_label = ttk.Label(
            self._status_frame, text="● Idle", foreground="green"
        )
        self._status_label.pack(side=tk.LEFT)

        ttk.Button(
            self._status_frame, text="Minimize to Tray", command=self._on_minimize_to_tray
        ).pack(side=tk.RIGHT)

    # --- Settings Tab ---

    def _build_settings_tab(self) -> None:
        tab = ttk.Frame(self._notebook, padding=12)
        self._notebook.add(tab, text="  Settings  ")

        # Scrollable canvas for settings
        canvas = tk.Canvas(tab, highlightthickness=0)
        scrollbar = ttk.Scrollbar(tab, orient="vertical", command=canvas.yview)
        frame = ttk.Frame(canvas, padding=4)

        frame.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)

        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        row = 0

        # --- Whisper section ---
        ttk.Label(frame, text="Whisper (Speech-to-Text)", font=("", 11, "bold")).grid(
            row=row, column=0, columnspan=2, sticky="w", pady=(0, 8)
        )
        row += 1

        ttk.Label(frame, text="Model:").grid(row=row, column=0, sticky="w", pady=4)
        self._whisper_model_var = tk.StringVar(value=self.config.whisper.model)
        whisper_combo = ttk.Combobox(
            frame,
            textvariable=self._whisper_model_var,
            values=WHISPER_MODELS,
            width=25,
            state="readonly",
        )
        whisper_combo.grid(row=row, column=1, sticky="w", pady=4, padx=(8, 0))
        whisper_combo.bind("<<ComboboxSelected>>", lambda e: self._auto_save())
        row += 1

        ttk.Label(frame, text="Language:").grid(row=row, column=0, sticky="w", pady=4)
        self._language_var = tk.StringVar(value=self.config.whisper.language)
        lang_combo = ttk.Combobox(
            frame,
            textvariable=self._language_var,
            values=LANGUAGES,
            width=25,
            state="readonly",
        )
        lang_combo.grid(row=row, column=1, sticky="w", pady=4, padx=(8, 0))
        lang_combo.bind("<<ComboboxSelected>>", lambda e: self._auto_save())
        row += 1
        ttk.Label(
            frame,
            text="⚠ Use 'auto' if you speak multiple languages. Setting e.g. 'en' forces English output even for other languages.",
            foreground="#b45309",
            wraplength=400,
        ).grid(row=row, column=0, columnspan=2, sticky="w", padx=(8, 0))
        row += 1

        ttk.Label(frame, text="Compute Type:").grid(row=row, column=0, sticky="w", pady=4)
        self._compute_type_var = tk.StringVar(value=self.config.whisper.compute_type)
        ttk.Combobox(
            frame,
            textvariable=self._compute_type_var,
            values=COMPUTE_TYPES,
            width=25,
            state="readonly",
        ).grid(row=row, column=1, sticky="w", pady=4, padx=(8, 0))
        row += 1

        ttk.Label(frame, text="Hotwords:").grid(row=row, column=0, sticky="nw", pady=4)
        self._hotwords_var = tk.StringVar(value=self.config.whisper.hotwords)
        hw_entry = ttk.Entry(frame, textvariable=self._hotwords_var, width=50)
        hw_entry.grid(row=row, column=1, sticky="ew", pady=4, padx=(8, 0))
        row += 1
        ttk.Label(
            frame, text="Comma-separated words to boost (e.g. GitHub Copilot, Azure)", foreground="gray"
        ).grid(row=row, column=1, sticky="w", padx=(8, 0))
        row += 1

        ttk.Label(frame, text="Initial Prompt:").grid(row=row, column=0, sticky="nw", pady=4)
        self._initial_prompt_text = tk.Text(frame, width=50, height=3, wrap=tk.WORD)
        self._initial_prompt_text.insert("1.0", self.config.whisper.initial_prompt)
        self._initial_prompt_text.grid(row=row, column=1, sticky="ew", pady=4, padx=(8, 0))
        row += 1
        ttk.Label(
            frame,
            text="Context phrases to guide transcription (e.g. brand names, technical terms)",
            foreground="gray",
        ).grid(row=row, column=1, sticky="w", padx=(8, 0))
        row += 1

        ttk.Separator(frame, orient="horizontal").grid(
            row=row, column=0, columnspan=2, sticky="ew", pady=12
        )
        row += 1

        # --- Copilot section ---
        ttk.Label(frame, text="Copilot (LLM Cleanup)", font=("", 11, "bold")).grid(
            row=row, column=0, columnspan=2, sticky="w", pady=(0, 8)
        )
        row += 1

        ttk.Label(frame, text="Model:").grid(row=row, column=0, sticky="w", pady=4)
        self._copilot_model_var = tk.StringVar(value=self.config.copilot.model)
        self._copilot_model_combo = ttk.Combobox(
            frame,
            textvariable=self._copilot_model_var,
            values=self._copilot_models,
            width=25,
        )
        self._copilot_model_combo.grid(row=row, column=1, sticky="w", pady=4, padx=(8, 0))
        self._copilot_model_combo.bind("<<ComboboxSelected>>", lambda e: self._auto_save())
        row += 1

        ttk.Label(frame, text="Cleanup Prompt:").grid(
            row=row, column=0, sticky="nw", pady=4
        )
        self._prompt_text = tk.Text(frame, width=50, height=6, wrap=tk.WORD)
        self._prompt_text.insert("1.0", self.config.copilot.prompt)
        self._prompt_text.grid(row=row, column=1, sticky="ew", pady=4, padx=(8, 0))
        row += 1

        ttk.Separator(frame, orient="horizontal").grid(
            row=row, column=0, columnspan=2, sticky="ew", pady=12
        )
        row += 1

        # --- Hotkey & Output ---
        ttk.Label(frame, text="Controls", font=("", 11, "bold")).grid(
            row=row, column=0, columnspan=2, sticky="w", pady=(0, 8)
        )
        row += 1

        ttk.Label(frame, text="Hotkey:").grid(row=row, column=0, sticky="w", pady=4)
        self._hotkey_var = tk.StringVar(value=self.config.hotkey)
        ttk.Entry(frame, textvariable=self._hotkey_var, width=28).grid(
            row=row, column=1, sticky="w", pady=4, padx=(8, 0)
        )
        row += 1

        self._clipboard_var = tk.BooleanVar(value=self.config.output.clipboard)
        ttk.Checkbutton(
            frame, text="Copy to Clipboard", variable=self._clipboard_var, command=self._auto_save
        ).grid(row=row, column=0, columnspan=2, sticky="w", pady=2)
        row += 1

        self._auto_type_var = tk.BooleanVar(value=self.config.output.auto_type)
        ttk.Checkbutton(
            frame, text="Auto-type into Active Window", variable=self._auto_type_var, command=self._auto_save
        ).grid(row=row, column=0, columnspan=2, sticky="w", pady=2)
        row += 1

        self._notification_var = tk.BooleanVar(value=self.config.output.notification)
        ttk.Checkbutton(
            frame, text="Show Notification", variable=self._notification_var, command=self._auto_save
        ).grid(row=row, column=0, columnspan=2, sticky="w", pady=2)
        row += 1

        # Save button
        ttk.Button(frame, text="💾 Save Settings", command=self._save_settings).grid(
            row=row, column=0, columnspan=2, sticky="w", pady=(16, 4)
        )
        ttk.Label(
            frame, text="Note: Whisper model changes take effect on next transcription.", foreground="gray"
        ).grid(row=row + 1, column=0, columnspan=2, sticky="w")

        frame.columnconfigure(1, weight=1)

    # --- Transcriptions Tab ---

    def _build_transcriptions_tab(self) -> None:
        tab = ttk.Frame(self._notebook, padding=12)
        self._notebook.add(tab, text="  Transcriptions  ")

        self._history_text = scrolledtext.ScrolledText(
            tab, wrap=tk.WORD, state="disabled", font=("Consolas", 10)
        )
        self._history_text.pack(fill=tk.BOTH, expand=True)

        # Tag for styling
        self._history_text.tag_configure("timestamp", foreground="gray")
        self._history_text.tag_configure("raw", foreground="#666")
        self._history_text.tag_configure("cleaned", foreground="#1a73e8", font=("Consolas", 10, "bold"))
        self._history_text.tag_configure("separator", foreground="#ccc")

    def refresh_history(self) -> None:
        """Refresh the transcriptions tab with the latest entries."""
        entries = self.history.get_recent(10)
        self._history_text.configure(state="normal")
        self._history_text.delete("1.0", tk.END)

        if not entries:
            self._history_text.insert(tk.END, "No transcriptions yet. Hold the hotkey to dictate!\n")
        else:
            for i, entry in enumerate(entries):
                ts = entry.timestamp.strftime("%H:%M:%S")
                self._history_text.insert(tk.END, f"#{i + 1}  ", "timestamp")
                self._history_text.insert(tk.END, f"{ts}\n", "timestamp")
                self._history_text.insert(tk.END, f"  Raw:     {entry.raw_text}\n", "raw")
                self._history_text.insert(tk.END, f"  Cleaned: {entry.cleaned_text}\n", "cleaned")
                if i < len(entries) - 1:
                    self._history_text.insert(tk.END, "  " + "─" * 60 + "\n", "separator")

        self._history_text.configure(state="disabled")

    def _refresh_history_timer(self) -> None:
        """Auto-refresh transcription history every 2 seconds."""
        self.refresh_history()
        self.root.after(2000, self._refresh_history_timer)

    # --- Log Tab ---

    def _build_log_tab(self) -> None:
        tab = ttk.Frame(self._notebook, padding=12)
        self._notebook.add(tab, text="  Log  ")

        self._log_text = scrolledtext.ScrolledText(
            tab, wrap=tk.WORD, state="disabled", font=("Consolas", 9)
        )
        self._log_text.pack(fill=tk.BOTH, expand=True)

        btn_frame = ttk.Frame(tab)
        btn_frame.pack(fill=tk.X, pady=(4, 0))
        ttk.Button(btn_frame, text="Clear Log", command=self._clear_log).pack(side=tk.RIGHT)

    def _setup_log_handler(self) -> None:
        """Attach a logging handler that writes to the log tab."""
        handler = TextHandlerWidget(self._log_text)
        handler.setFormatter(
            logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s", datefmt="%H:%M:%S")
        )
        logging.getLogger().addHandler(handler)

    def _clear_log(self) -> None:
        self._log_text.configure(state="normal")
        self._log_text.delete("1.0", tk.END)
        self._log_text.configure(state="disabled")

    # --- Status ---

    def set_status(self, state: str, color: str = "green") -> None:
        """Update the status bar. Call from any thread via root.after."""
        try:
            self.root.after(0, self._update_status, state, color)
        except Exception:
            pass

    def _update_status(self, state: str, color: str) -> None:
        self._status_label.configure(text=f"● {state}", foreground=color)

    # --- Active settings ---

    @staticmethod
    def _format_active_settings(config) -> str:
        parts = [
            f"🎙 Whisper: {config.whisper.model}",
            f"🌐 Lang: {config.whisper.language}",
            f"🤖 Copilot: {config.copilot.model}",
        ]
        if config.whisper.hotwords:
            words = config.whisper.hotwords
            if len(words) > 40:
                words = words[:37] + "..."
            parts.append(f"📝 Hotwords: {words}")
        return "   │   ".join(parts)

    def update_active_settings(self, config) -> None:
        """Refresh the active-settings banner after a save."""
        try:
            self.root.after(0, self._do_update_active, config)
        except Exception:
            pass

    def _do_update_active(self, config) -> None:
        self._active_label.configure(text=self._format_active_settings(config))

    # --- Config helpers ---

    def update_copilot_models(self, models: list[str]) -> None:
        """Update the Copilot model dropdown with live-fetched models."""
        self._copilot_models = models
        self._copilot_model_combo["values"] = models

    def _auto_save(self) -> None:
        """Auto-save when dropdowns or checkboxes change (no dialog)."""
        self._do_save(show_dialog=False)

    def _save_settings(self) -> None:
        """Manual save via the Save button (with confirmation dialog)."""
        self._do_save(show_dialog=True)

    def _do_save(self, show_dialog: bool = True) -> None:
        """Gather values from the UI and call the save callback."""
        self.config.whisper.model = self._whisper_model_var.get()
        self.config.whisper.language = self._language_var.get()
        self.config.whisper.compute_type = self._compute_type_var.get()
        self.config.whisper.hotwords = self._hotwords_var.get().strip()
        self.config.whisper.initial_prompt = self._initial_prompt_text.get("1.0", tk.END).strip()
        self.config.copilot.model = self._copilot_model_var.get()
        self.config.copilot.prompt = self._prompt_text.get("1.0", tk.END).strip()
        self.config.hotkey = self._hotkey_var.get().strip()
        self.config.output.clipboard = self._clipboard_var.get()
        self.config.output.auto_type = self._auto_type_var.get()
        self.config.output.notification = self._notification_var.get()

        try:
            self._on_save_config(self.config)
            if show_dialog:
                messagebox.showinfo("Settings Saved", "All settings saved and applied.")
        except Exception as e:
            messagebox.showerror("Error", f"Failed to save settings: {e}")

    def _on_close(self) -> None:
        """Handle window close (X button) — minimize to tray."""
        self._on_minimize_to_tray()

    def show(self) -> None:
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def hide(self) -> None:
        self.root.withdraw()
