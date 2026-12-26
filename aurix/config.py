"""User settings, environment loading, and Windows startup integration."""

from __future__ import annotations

import json
import math
import os
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[1]
_ENV_FILE = Path.cwd() / ".env"
if not _ENV_FILE.is_file():
    _ENV_FILE = PROJECT_ROOT / ".env"
load_dotenv(_ENV_FILE, override=False)

APP_NAME = "AURIX AI"


def _get_package_family_name() -> str | None:
    """Return the MSIX package family name, or None for a classic desktop install."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        get_family = ctypes.windll.kernel32.GetCurrentPackageFamilyName
        get_family.argtypes = [ctypes.POINTER(wintypes.UINT), wintypes.LPWSTR]
        get_family.restype = wintypes.LONG
        length = wintypes.UINT(0)
        result = int(get_family(ctypes.byref(length), None))
        if result == 15700:  # APPMODEL_ERROR_NO_PACKAGE
            return None
        if result != 122 or length.value <= 1:  # ERROR_INSUFFICIENT_BUFFER
            return None
        buffer = ctypes.create_unicode_buffer(length.value)
        result = int(get_family(ctypes.byref(length), buffer))
        return buffer.value if result == 0 and buffer.value else None
    except Exception:
        return None


PACKAGE_FAMILY_NAME = _get_package_family_name()


def is_packaged_app() -> bool:
    """True when AURIX is running with an MSIX package identity."""
    return bool(PACKAGE_FAMILY_NAME)


def _resolve_app_data_dir() -> Path:
    override = os.getenv("AURIX_DATA_DIR")
    if override:
        return Path(override).expanduser()
    if PACKAGE_FAMILY_NAME:
        local_app_data = Path(os.getenv("LOCALAPPDATA", str(Path.home() / "AppData" / "Local")))
        return local_app_data / "Packages" / PACKAGE_FAMILY_NAME / "LocalState" / "AurixAI"
    roaming = Path(os.getenv("APPDATA", str(Path.home() / "AppData" / "Roaming")))
    return roaming / "AurixAI"


APP_DATA_DIR = _resolve_app_data_dir()
SETTINGS_PATH = APP_DATA_DIR / "settings.json"
LOG_PATH = APP_DATA_DIR / "aurix.log"


@dataclass
class Settings:
    """Persisted, non-secret user preferences."""

    wake_word_enabled: bool = False
    tts_enabled: bool = True
    start_with_windows: bool = False
    wake_threshold: float = 0.55
    first_run_complete: bool = False
    llm_provider: str = "ollama"
    ollama_model: str = "qwen2.5:3b"
    model_migrated: bool = False
    performance_migrated: bool = True
    speech_provider: str = "vosk"
    vosk_model_path: str = ""

    @classmethod
    def load(cls) -> "Settings":
        APP_DATA_DIR.mkdir(parents=True, exist_ok=True)
        try:
            raw: Any = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raw = {}
        except (OSError, json.JSONDecodeError):
            raw = {}
        allowed = set(cls.__dataclass_fields__)
        values = {key: value for key, value in raw.items() if key in allowed}
        defaults = cls()
        repaired = False

        # JSON is user-editable and can be partially corrupted. In particular, never
        # treat strings such as "false" as truthy for microphone/autostart switches.
        boolean_fields = (
            "wake_word_enabled",
            "tts_enabled",
            "start_with_windows",
            "first_run_complete",
            "model_migrated",
            "performance_migrated",
        )
        for field_name in boolean_fields:
            if field_name in values and type(values[field_name]) is not bool:
                values[field_name] = getattr(defaults, field_name)
                repaired = True

        raw_threshold = values.get("wake_threshold", defaults.wake_threshold)
        if (
            isinstance(raw_threshold, bool)
            or not isinstance(raw_threshold, (int, float))
            or not math.isfinite(float(raw_threshold))
        ):
            raw_threshold = defaults.wake_threshold
            repaired = True
        threshold = float(raw_threshold)
        env_threshold = os.getenv("AURIX_WAKE_THRESHOLD")
        if env_threshold is not None:
            try:
                override_threshold = float(env_threshold)
                if math.isfinite(override_threshold):
                    threshold = override_threshold
            except (TypeError, ValueError):
                pass
        values["wake_threshold"] = max(0.1, min(0.95, threshold))

        raw_provider = values.get("llm_provider", defaults.llm_provider)
        if isinstance(raw_provider, str) and raw_provider.strip().lower() in {"ollama", "openai", "none"}:
            normalized_provider = raw_provider.strip().lower()
            if "llm_provider" in values and values["llm_provider"] != normalized_provider:
                repaired = True
            values["llm_provider"] = normalized_provider
        elif "llm_provider" in values:
            values["llm_provider"] = defaults.llm_provider
            repaired = True

        raw_model = values.get("ollama_model", defaults.ollama_model)
        if isinstance(raw_model, str) and raw_model.strip() and len(raw_model.strip()) <= 120:
            normalized_model = raw_model.strip()
            if "ollama_model" in values and values["ollama_model"] != normalized_model:
                repaired = True
            values["ollama_model"] = normalized_model
        elif "ollama_model" in values:
            values["ollama_model"] = defaults.ollama_model
            repaired = True

        raw_vosk_path = values.get("vosk_model_path", defaults.vosk_model_path)
        if isinstance(raw_vosk_path, str) and len(raw_vosk_path) <= 4096:
            normalized_path = raw_vosk_path.strip()
            if "vosk_model_path" in values and values["vosk_model_path"] != normalized_path:
                repaired = True
            values["vosk_model_path"] = normalized_path
        elif "vosk_model_path" in values:
            values["vosk_model_path"] = defaults.vosk_model_path
            repaired = True

        # Earlier installers selected a heavier 7B model by default. Migrate it once;
        # a user who explicitly saves another model afterwards keeps that preference.
        if values.get("ollama_model") == "llama3.2" and not values.get("model_migrated", False):
            values["ollama_model"] = "qwen2.5:3b"
            values["model_migrated"] = True
            values["performance_migrated"] = True
            repaired = True
        elif values.get("ollama_model") == "qwen2.5:7b" and not values.get("performance_migrated", False):
            values["ollama_model"] = "qwen2.5:3b"
            values["performance_migrated"] = True
            repaired = True
        else:
            values.setdefault("performance_migrated", True)

        raw_speech_provider = values.get("speech_provider", "vosk")
        speech_provider = (
            raw_speech_provider.strip().lower()
            if isinstance(raw_speech_provider, str)
            else ""
        )
        if speech_provider not in {"vosk", "google"}:
            # Fail closed: corrupted preferences must never silently upload audio.
            values["speech_provider"] = "vosk"
            repaired = True
        else:
            values["speech_provider"] = speech_provider

        try:
            settings = cls(**values)
            if repaired:
                settings.save()
            return settings
        except (TypeError, ValueError):
            return cls()

    def save(self) -> None:
        APP_DATA_DIR.mkdir(parents=True, exist_ok=True)
        temporary = SETTINGS_PATH.with_suffix(".tmp")
        temporary.write_text(
            json.dumps(asdict(self), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        temporary.replace(SETTINGS_PATH)


def _startup_command() -> str:
    """Run the source checkout directly; pythonw keeps a console window hidden."""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --background'
    current = Path(sys.executable)
    windowless = current.with_name("pythonw.exe")
    executable = windowless if sys.platform == "win32" and windowless.exists() else current
    launcher = PROJECT_ROOT / "run_aurix.py"
    if launcher.is_file():
        return f'"{executable}" "{launcher}" --background'
    return f'"{executable}" -m aurix --background'


def is_start_with_windows_enabled() -> bool:
    if sys.platform != "win32" or is_packaged_app():
        return False
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Run",
            0,
            winreg.KEY_READ,
        ) as key:
            value, _ = winreg.QueryValueEx(key, "AURIX AI")
        return str(value) == _startup_command()
    except (OSError, ImportError):
        return False


def set_start_with_windows(enabled: bool) -> tuple[bool, str]:
    """Configure classic startup registration; MSIX startup is managed by Windows."""
    if is_packaged_app():
        return False, "A inicialização automática desta versão é gerenciada pelo Windows."
    if sys.platform != "win32":
        return False, "A inicialização automática só é configurada no Windows."

    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Run",
            0,
            winreg.KEY_SET_VALUE,
        ) as key:
            if enabled:
                winreg.SetValueEx(key, "AURIX AI", 0, winreg.REG_SZ, _startup_command())
            else:
                try:
                    winreg.DeleteValue(key, "AURIX AI")
                except FileNotFoundError:
                    pass
        return True, "Preferência de inicialização atualizada."
    except (OSError, ImportError) as exc:
        return False, f"Não foi possível atualizar a inicialização: {exc}"


def configure_runtime_settings(settings: Settings) -> None:
    """Load preferences and retrieve API credentials from the OS credential store."""
    os.environ["AURIX_LLM_PROVIDER"] = settings.llm_provider
    os.environ["AURIX_OLLAMA_MODEL"] = settings.ollama_model or "qwen2.5:3b"
    os.environ["AURIX_SPEECH_PROVIDER"] = settings.speech_provider or "vosk"
    if settings.vosk_model_path:
        os.environ["AURIX_VOSK_MODEL_PATH"] = settings.vosk_model_path
    else:
        os.environ.pop("AURIX_VOSK_MODEL_PATH", None)

    if settings.llm_provider == "openai":
        try:
            import keyring

            secret = keyring.get_password("AURIX AI", "openai_api_key")
            if secret:
                os.environ["OPENAI_API_KEY"] = secret
        except Exception:
            # Keep an explicitly supplied environment/.env key as a development fallback.
            pass
