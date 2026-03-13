from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

import yaml

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = PROJECT_ROOT / "config.yaml"


@dataclass(slots=True)
class WhisperConfig:
    model: str = "large-v3"
    language: str = "auto"
    compute_type: str = "int8"
    hotwords: str = ""
    initial_prompt: str = ""


@dataclass(slots=True)
class CopilotConfig:
    model: str = "gpt-4.1"
    prompt: str = (
        "You are a professional proofreader and editor. Your task is to rewrite "
        "this dictation in a more professional format which can be used in a "
        "business setting. Please return only the result. Do not add any "
        "explanations or comments about your edits. Keep it short and direct, "
        "but use overall a friendly tone."
    )


@dataclass(slots=True)
class OutputConfig:
    clipboard: bool = True
    auto_type: bool = True
    notification: bool = True


@dataclass(slots=True)
class AppConfig:
    whisper: WhisperConfig = field(default_factory=WhisperConfig)
    copilot: CopilotConfig = field(default_factory=CopilotConfig)
    hotkey: str = "ctrl+shift+space"
    output: OutputConfig = field(default_factory=OutputConfig)


DEFAULT_CONFIG = AppConfig()


def load_config(config_path: str | Path | None = None) -> AppConfig:
    path = Path(config_path) if config_path is not None else CONFIG_PATH
    raw_config = _load_yaml(path)

    whisper_data = _as_dict(raw_config.get("whisper"), "whisper")
    copilot_data = _as_dict(raw_config.get("copilot"), "copilot")
    output_data = _as_dict(raw_config.get("output"), "output")

    return AppConfig(
        whisper=WhisperConfig(
            model=_get_str(whisper_data.get("model"), DEFAULT_CONFIG.whisper.model),
            language=_get_str(whisper_data.get("language"), DEFAULT_CONFIG.whisper.language),
            compute_type=_get_str(
                whisper_data.get("compute_type"),
                DEFAULT_CONFIG.whisper.compute_type,
            ),
            hotwords=_get_str(whisper_data.get("hotwords"), DEFAULT_CONFIG.whisper.hotwords),
            initial_prompt=_get_str(
                whisper_data.get("initial_prompt"),
                DEFAULT_CONFIG.whisper.initial_prompt,
            ),
        ),
        copilot=CopilotConfig(
            model=_get_str(copilot_data.get("model"), DEFAULT_CONFIG.copilot.model),
            prompt=_get_str(copilot_data.get("prompt"), DEFAULT_CONFIG.copilot.prompt),
        ),
        hotkey=_get_str(raw_config.get("hotkey"), DEFAULT_CONFIG.hotkey),
        output=OutputConfig(
            clipboard=_get_bool(output_data.get("clipboard"), DEFAULT_CONFIG.output.clipboard),
            auto_type=_get_bool(output_data.get("auto_type"), DEFAULT_CONFIG.output.auto_type),
            notification=_get_bool(
                output_data.get("notification"),
                DEFAULT_CONFIG.output.notification,
            ),
        ),
    )


def save_config(config: AppConfig, config_path: str | Path | None = None) -> None:
    path = Path(config_path) if config_path is not None else CONFIG_PATH
    path.parent.mkdir(parents=True, exist_ok=True)

    config_data = asdict(config)
    temp_path: Path | None = None

    try:
        with NamedTemporaryFile(
            "w",
            encoding="utf-8",
            dir=path.parent,
            delete=False,
            prefix=f"{path.stem}.",
            suffix=path.suffix,
        ) as handle:
            temp_path = Path(handle.name)
            yaml.dump(config_data, handle, default_flow_style=False, sort_keys=False)

        temp_path.replace(path)
    finally:
        if temp_path is not None and temp_path.exists():
            temp_path.unlink()


def _load_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}

    with path.open("r", encoding="utf-8") as handle:
        loaded = yaml.safe_load(handle) or {}

    if not isinstance(loaded, dict):
        raise ValueError(f"Config file must contain a YAML mapping: {path}")

    return loaded


def _as_dict(value: Any, section: str) -> dict[str, Any]:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError(f"Config section '{section}' must be a mapping")
    return value


def _get_str(value: Any, default: str) -> str:
    return value.strip() if isinstance(value, str) and value.strip() else default


def _get_bool(value: Any, default: bool) -> bool:
    return value if isinstance(value, bool) else default
