# Whisper Dictation for Windows

A Windows app that records your voice, transcribes it locally with Whisper, cleans it up with GitHub Copilot, and delivers professional-quality text to your clipboard and active window.

**Inspired by** the Mac workflow using MacWhisper + [ghcp-sdk-oai-wrapper](https://github.com/olohmann/ghcp-sdk-oai-wrapper) — but built natively for Windows with no extra servers.

## How It Works

```
Hold Ctrl+Shift+Space → Speak → Release
    ↓
Record from microphone (sounddevice)
    ↓
Transcribe locally (faster-whisper, CPU optimized)
    ↓
Clean up with GitHub Copilot (github-copilot-sdk)
    ↓
→ Copied to clipboard
→ Auto-typed into your active window
→ Toast notification
```

## Prerequisites

1. **Python 3.10+** — [python.org/downloads](https://www.python.org/downloads/)
2. **uv** (fast Python package manager):
   ```powershell
   pip install uv
   # or: winget install astral-sh.uv
   ```
3. **FFmpeg** (required by faster-whisper):
   ```powershell
   winget install ffmpeg
   # or: choco install ffmpeg
   ```
4. **GitHub Copilot CLI** — installed and authenticated:
   ```powershell
   npm install -g @anthropic-ai/github-copilot-cli
   copilot auth login
   ```
5. **Active GitHub Copilot subscription**
6. A working **microphone**

## Setup

```powershell
cd whisper-dictation

# Create virtual environment with uv
uv venv .venv

# Activate it
.venv\Scripts\activate

# Install dependencies
uv pip install -r requirements.txt
```

## Usage

```powershell
.venv\Scripts\activate
python src\main.py
```

The app opens a **GUI window** with three tabs and a **system tray icon**.

### GUI Tabs

| Tab | What it shows |
|-----|--------------|
| **Settings** | Whisper model, Copilot model (auto-fetched), cleanup prompt, hotkey, output toggles. Save button writes to `config.yaml`. |
| **Transcriptions** | Last 10 dictations with timestamps — raw text and cleaned text side by side. |
| **Log** | Live application log — see recording, transcription, and cleanup in real time. |

### Controls

| Action | What happens |
|--------|-------------|
| **Hold** `Ctrl+Shift+Space` | Start recording (tray icon turns red) |
| **Release** | Stop recording, process (icon turns yellow) |
| **Close window (X)** | Minimizes to tray — double-click tray icon to restore |
| **Right-click tray → Quit** | Exit the app |
| **Ctrl+C** in terminal | Exit the app |

### Output

After processing, the cleaned text is:
1. **Copied to clipboard** — paste anywhere with `Ctrl+V`
2. **Auto-typed** into your currently focused text field
3. Shown as a **Windows notification**

## Configuration

All settings are editable from the GUI **Settings tab**, or manually in `config.yaml`:

```yaml
whisper:
  model: "base"               # tiny, base, small, medium, large-v3
  language: "en"               # or "auto" for auto-detect
  compute_type: "int8"         # int8 for CPU, float16 for GPU

copilot:
  model: "gpt-4.1"            # Copilot model — dropdown auto-fetches available models
  prompt: >                    # Customize the cleanup prompt
    You are a professional proofreader and editor...

hotkey: "ctrl+shift+space"     # Change the hotkey

output:
  clipboard: true              # Copy to clipboard
  auto_type: true              # Auto-type into active window
  notification: true           # Show toast notification
```

### Copilot Model Names

The app **auto-fetches available models** from your Copilot subscription and shows them in a dropdown. Known model IDs include:
- `gpt-4.1`, `gpt-4`
- `claude-sonnet-4`, `claude-sonnet-4.5`

Use the Settings tab to switch models without editing files.

### Whisper Model Size vs Speed (CPU, no GPU)

| Model | RAM | Processing time (10s audio) | Quality |
|-------|-----|---------------------------|---------|
| `tiny` | ~1 GB | ~1s | Basic |
| `base` | ~1 GB | ~2s | Decent |
| `small` | ~2 GB | ~5s | Good |
| `medium` | ~5 GB | ~10s | Very good |
| `large-v3` | ~10 GB | ~20s | Best |

**Tip:** Start with `base` or `small` for quick dictation. Use `large-v3` when accuracy matters.

## Architecture

```
src\main.py          — Entry point, app orchestration, tray icon
src\gui.py           — Tkinter GUI (settings, transcriptions, log)
src\recorder.py      — Microphone audio capture (sounddevice)
src\transcriber.py   — Local Whisper STT (faster-whisper)
src\llm_cleanup.py   — Text cleanup via GitHub Copilot SDK
src\output.py        — Clipboard + auto-type + notifications
src\config.py        — Configuration loader + saver
src\history.py       — In-memory transcription history
```

## Troubleshooting

- **"No default microphone"** — Check Windows sound settings, ensure a mic is set as default
- **Slow transcription** — Switch to a smaller model (`base` or `small`) in Settings tab
- **Copilot cleanup not working** — Ensure `copilot auth login` is done and your subscription is active
- **Hotkey not working** — Try running as Administrator (keyboard library may need it)
- **Auto-type in wrong window** — The 0.3s delay after recording gives you time to focus the right window

## License

MIT
