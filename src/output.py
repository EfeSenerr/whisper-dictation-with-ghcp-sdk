from __future__ import annotations

import logging
import time

logger = logging.getLogger(__name__)

try:
    import pyautogui
except Exception as exc:  # pragma: no cover - environment-specific import
    pyautogui = None
    _PYAUTOGUI_IMPORT_ERROR = exc
else:
    _PYAUTOGUI_IMPORT_ERROR = None

try:
    import pyperclip
except Exception as exc:  # pragma: no cover - environment-specific import
    pyperclip = None
    _PYPERCLIP_IMPORT_ERROR = exc
else:
    _PYPERCLIP_IMPORT_ERROR = None

try:
    from plyer import notification
except Exception as exc:  # pragma: no cover - environment-specific import
    notification = None
    _PLYER_IMPORT_ERROR = exc
else:
    _PLYER_IMPORT_ERROR = None


class OutputHandler:
    def __init__(
        self,
        clipboard: bool = True,
        auto_type: bool = True,
        notification: bool = True,
    ) -> None:
        self.clipboard = clipboard
        self.auto_type = auto_type
        self.notification = notification

    def deliver(self, text: str) -> None:
        if not text:
            logger.info("No text to deliver.")
            return

        logger.debug(
            "Delivering text via channels: clipboard=%s auto_type=%s notification=%s",
            self.clipboard,
            self.auto_type,
            self.notification,
        )

        if self.clipboard:
            self._run_channel("clipboard", self._copy_to_clipboard, text)
        if self.auto_type:
            self._run_channel("auto_type", self._auto_type_text, text)
        if self.notification:
            self._run_channel("notification", self._show_notification, text)

    def _run_channel(self, name: str, handler, text: str) -> None:
        try:
            handler(text)
            logger.debug("Delivered text via %s.", name)
        except Exception:
            logger.exception("Failed to deliver text via %s.", name)

    def _copy_to_clipboard(self, text: str) -> None:
        if pyperclip is None:
            raise RuntimeError(
                f"pyperclip is unavailable: {_PYPERCLIP_IMPORT_ERROR}"
            )

        pyperclip.copy(text)

    def _auto_type_text(self, text: str) -> None:
        if pyperclip is None:
            raise RuntimeError(
                f"pyperclip is unavailable: {_PYPERCLIP_IMPORT_ERROR}"
            )
        if pyautogui is None:
            raise RuntimeError(
                f"pyautogui is unavailable: {_PYAUTOGUI_IMPORT_ERROR}"
            )

        restore_clipboard = not self.clipboard
        original_clipboard = None

        if restore_clipboard:
            try:
                original_clipboard = pyperclip.paste()
            except Exception:
                restore_clipboard = False
                logger.exception("Failed to read clipboard before auto-type.")

        try:
            pyperclip.copy(text)
            time.sleep(0.3)
            pyautogui.hotkey("ctrl", "v", interval=0.01)
        finally:
            if restore_clipboard:
                try:
                    pyperclip.copy(original_clipboard if original_clipboard is not None else "")
                except Exception:
                    logger.exception("Failed to restore clipboard after auto-type.")

    def _show_notification(self, text: str) -> None:
        if notification is None:
            raise RuntimeError(f"plyer.notification is unavailable: {_PLYER_IMPORT_ERROR}")

        notification.notify(
            title="Whisper Dictation",
            message=text,
            app_name="Whisper Dictation",
            timeout=5,
        )
