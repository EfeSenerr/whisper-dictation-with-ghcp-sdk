from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from threading import Lock


@dataclass(slots=True)
class TranscriptionEntry:
    timestamp: datetime
    raw_text: str
    cleaned_text: str


class TranscriptionHistory:
    def __init__(self, max_entries: int = 50) -> None:
        self._max_entries = max_entries
        self._entries: list[TranscriptionEntry] = []
        self._lock = Lock()

    def add(self, raw_text: str, cleaned_text: str) -> None:
        entry = TranscriptionEntry(
            timestamp=datetime.now(),
            raw_text=raw_text,
            cleaned_text=cleaned_text,
        )

        with self._lock:
            self._entries.append(entry)
            if len(self._entries) > self._max_entries:
                self._entries.pop(0)

    def get_all(self) -> list[TranscriptionEntry]:
        with self._lock:
            return list(reversed(self._entries))

    def get_recent(self, n: int = 10) -> list[TranscriptionEntry]:
        with self._lock:
            if n <= 0:
                return []
            return list(reversed(self._entries[-n:]))

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()
