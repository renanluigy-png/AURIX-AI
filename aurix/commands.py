"""Safe, deterministic local commands.

Only actions declared in the allowlists below can be executed. This module
intentionally does not expose an arbitrary shell or Python executor.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import unicodedata
import webbrowser
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from urllib.parse import quote_plus


@dataclass(frozen=True)
class ParsedCommand:
    name: str
    argument: str = ""


@dataclass(frozen=True)
class AppTarget:
    kind: str
    value: str
    fallback_url: str = ""


APP_ALIASES: dict[str, str] = {
    "visual studio code": "vscode",
    "google chrome": "chrome",
    "microsoft edge": "edge",
    "explorador de arquivos": "explorer",
    "bloco de notas": "notepad",
    "calculadora": "calculator",
    "vs code": "vscode",
    "vscode": "vscode",
    "whatsapp": "whatsapp",
    "spotify": "spotify",
    "discord": "discord",
    "chrome": "chrome",
    "navegador": "browser",
    "browser": "browser",
    "edge": "edge",
    "explorador": "explorer",
    "pastas": "explorer",
    "notepad": "notepad",
    "calculator": "calculator",
    "terminal": "terminal",
    "powershell": "terminal",
}

APP_TARGETS: dict[str, AppTarget] = {
    "spotify": AppTarget("uri", "spotify:", "https://open.spotify.com/"),
    "whatsapp": AppTarget("uri", "whatsapp://", "https://web.whatsapp.com/"),
    "discord": AppTarget("uri", "discord://", "https://discord.com/app"),
    "browser": AppTarget("url", "https://www.google.com/"),
    "chrome": AppTarget("executable", "chrome"),
    "edge": AppTarget("executable", "msedge"),
    "vscode": AppTarget("executable", "code"),
    "explorer": AppTarget("executable", "explorer.exe"),
    "notepad": AppTarget("executable", "notepad.exe"),
    "calculator": AppTarget("executable", "calc.exe"),
    "terminal": AppTarget("executable", "wt.exe"),
}

APP_DISPLAY_NAMES = {
    "spotify": "Spotify",
    "whatsapp": "WhatsApp",
    "discord": "Discord",
    "browser": "navegador",
    "chrome": "Google Chrome",
    "edge": "Microsoft Edge",
    "vscode": "Visual Studio Code",
    "explorer": "Explorador de Arquivos",
    "notepad": "Bloco de Notas",
    "calculator": "Calculadora",
    "terminal": "Terminal do Windows",
}

WEBSITE_ALIASES = {
    "youtube": "https://www.youtube.com/",
    "youtube music": "https://music.youtube.com/",
    "google": "https://www.google.com/",
    "gmail": "https://mail.google.com/",
    "twitch": "https://www.twitch.tv/",
    "netflix": "https://www.netflix.com/",
    "github": "https://github.com/",
    "chatgpt": "https://chatgpt.com/",
}


def normalize_text(text: str) -> str:
    """Lowercase and remove accents for robust Portuguese command matching."""
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    unaccented = "".join(char for char in decomposed if not unicodedata.combining(char))
    return re.sub(r"\s+", " ", unaccented).strip(" \t\r\n.,!?;:")


def normalize_command_text(text: str) -> str:
    """Normalize a transcript and remove an optional spoken wake-word prefix."""
    normalized = normalize_text(text)
    normalized = re.sub(
        r"^(?:(?:hey|ei|ok|okay)\s+)?(?:jarvis|aurix)\b[\s,:-]*",
        "",
        normalized,
    ).strip()
    normalized = re.sub(r"\s+(?:por favor|para mim|pra mim|please)$", "", normalized)
    return normalized.strip()


def _clean_argument(value: str) -> str:
    value = value.strip(" \t\r\n.,!?;:")
    value = re.sub(r"\s+(?:por favor|para mim|please)$", "", value, flags=re.IGNORECASE)
    return value.strip()


_MEDIA_PATTERNS: dict[str, tuple[str, ...]] = {
    "play_pause": (
        r"^(?:pause|pausa|pausar)(?: a)?(?: musica| audio| reproducao)?$",
        r"^(?:continue|continuar|retome|retomar)(?: a)?(?: musica| audio| reproducao)?$",
        r"^(?:volte|voltar) a tocar(?: a)?(?: musica| audio)?$",
        r"^(?:pare|parar|desligue|desligar)(?: a)?(?: musica| reproducao)$",
    ),
    "next": (
        r"^(?:proxima musica|proxima faixa|pule(?: a)? musica|pular(?: a)? musica|"
        r"avance(?: para)?(?: a)? proxima(?: musica| faixa)?|pule para a proxima faixa)$",
    ),
    "previous": (
        r"^(?:musica anterior|faixa anterior|volte para a musica anterior|"
        r"voltar para a faixa anterior|faixa passada)$",
    ),
    "volume_up": (
        r"^(?:aumente|aumentar|aumenta|suba|subir|sobe) (?:o )?volume$",
        r"^mais volume$",
        r"^volume mais alto$",
    ),
    "volume_down": (
        r"^(?:abaixe|abaixar|abaixa|diminua|diminuir|diminui|reduza|reduzir) (?:o )?volume$",
        r"^menos volume$",
        r"^volume mais baixo$",
    ),
    "mute": (
        r"^(?:silencie|silenciar|mute|coloque no mudo|ative o mudo|desative o mudo)(?: o)?(?: som| audio)?$",
    ),
}

_FOLDER_ALIASES = {
    "desktop": "desktop",
    "area de trabalho": "desktop",
    "documentos": "documents",
    "documento": "documents",
    "downloads": "downloads",
    "download": "downloads",
}


def _parse_media_command(normalized: str) -> ParsedCommand | None:
    for action, patterns in _MEDIA_PATTERNS.items():
        if any(re.fullmatch(pattern, normalized) for pattern in patterns):
            return ParsedCommand("control_media", action)
    return None


def parse_command(text: str) -> ParsedCommand | None:
    """Recognize safe local actions from natural Portuguese or English phrases."""
    normalized = normalize_command_text(text)
    if not normalized:
        return None

    media_command = _parse_media_command(normalized)
    if media_command is not None:
        return media_command

    if re.search(r"\b(que horas sao|horas sao|hora atual|what time is it)\b", normalized):
        return ParsedCommand("time")
    if re.search(r"\b(qual e a data|data de hoje|que dia e hoje|what is the date)\b", normalized):
        return ParsedCommand("date")

    folder_match = re.match(
        r"^(?:por favor )?(?:abra|abrir|abre|mostre|mostrar|acesse|acessar|va para|ir para)\s+"
        r"(?:(?:a|o|meu|minha|meus|minhas)\s+)*"
        r"(?:(?:pasta|diretorio)\s+(?:(?:de|do|da)\s+)?)?(.+)$",
        normalized,
    )
    if folder_match:
        folder_name = _clean_argument(folder_match.group(1))
        folder_id = _FOLDER_ALIASES.get(folder_name)
        if folder_id:
            return ParsedCommand("open_folder", folder_id)

    open_match = re.match(
        r"^(?:por favor[,]?\s+)?(?:abra|abrir|abre|inicie|iniciar|inicia|execute|executa|lance|lancar|open|start)\s+"
        r"(?:(?:o|a|os|as)\s+)?(?:(?:aplicativo|app|programa)\s+)?(.+)$",
        normalized,
    )
    if open_match:
        requested = _clean_argument(open_match.group(1))
        requested = re.sub(r"^(?:(?:o|a)\s+)?(?:site|pagina)\s+(?:(?:do|da|de)\s+)?", "", requested).strip()
        if requested in APP_ALIASES:
            return ParsedCommand("open_app", APP_ALIASES[requested])
        if requested in WEBSITE_ALIASES:
            return ParsedCommand("open_website", WEBSITE_ALIASES[requested])
        if re.fullmatch(
            r"(?:https?://)?[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?\.[a-z]{2,}(?:/[^\s]*)?",
            requested,
        ):
            url = requested if requested.startswith(("http://", "https://")) else f"https://{requested}"
            return ParsedCommand("open_website", url)

    search_match = re.match(
        r"^(?:pesquise|pesquisar|pesquisa|procure|procurar|busque|buscar|search)\s+"
        r"(?:(?:por|sobre|na internet|na web|for)\s+)?(.+)$",
        normalized,
    )
    if search_match:
        query = _clean_argument(search_match.group(1))
        if query:
            return ParsedCommand("search_web", query)

    return None


def execute_command(command: ParsedCommand) -> str:
    """Execute a parsed command from the explicit allowlist."""
    if command.name == "time":
        return f"Agora são {datetime.now().strftime('%H:%M')}."
    if command.name == "date":
        return f"Hoje é {datetime.now().strftime('%d/%m/%Y')}."
    if command.name == "search_web":
        url = "https://www.google.com/search?q=" + quote_plus(command.argument)
        if not webbrowser.open(url, new=2):
            return "Não consegui solicitar ao navegador a abertura dessa pesquisa."
        return f"Solicitei ao navegador uma pesquisa por “{command.argument}”."
    if command.name == "open_app":
        return _open_app(command.argument)

    # Import lazily to avoid a module cycle: agent_tools reuses this parser.
    if command.name in {"control_media", "open_folder", "open_website"}:
        from aurix.agent_tools import execute_tool

        if command.name == "control_media":
            return execute_tool("control_media", {"action": command.argument})
        if command.name == "open_folder":
            return execute_tool("open_known_folder", {"folder": command.argument})
        return execute_tool("open_website", {"url": command.argument})

    return "Esse comando não está disponível por segurança."


def _resolve_executable(name: str) -> str | None:
    discovered = shutil.which(name)
    if discovered:
        return discovered
    if sys.platform != "win32":
        return None

    local = Path(os.getenv("LOCALAPPDATA", ""))
    program_files = Path(os.getenv("PROGRAMFILES", r"C:\Program Files"))
    program_files_x86 = Path(os.getenv("PROGRAMFILES(X86)", r"C:\Program Files (x86)"))
    candidates: dict[str, list[Path]] = {
        "chrome": [
            program_files / "Google/Chrome/Application/chrome.exe",
            program_files_x86 / "Google/Chrome/Application/chrome.exe",
            local / "Google/Chrome/Application/chrome.exe",
        ],
        "msedge": [
            program_files / "Microsoft/Edge/Application/msedge.exe",
            program_files_x86 / "Microsoft/Edge/Application/msedge.exe",
        ],
        "code": [
            local / "Programs/Microsoft VS Code/Code.exe",
            program_files / "Microsoft VS Code/Code.exe",
        ],
    }
    for candidate in candidates.get(name, []):
        if candidate.is_file():
            return str(candidate)

    if name.lower() in {"explorer.exe", "notepad.exe", "calc.exe", "wt.exe"}:
        return name
    return None


def _open_app(name: str) -> str:
    target = APP_TARGETS.get(name)
    if target is None:
        return "Esse aplicativo não está na lista de aplicativos permitidos."

    try:
        if target.kind == "url":
            if not webbrowser.open(target.value, new=2):
                return f"Não consegui solicitar a abertura de {APP_DISPLAY_NAMES[name]} ao navegador."
        elif target.kind == "uri":
            if sys.platform == "win32":
                try:
                    os.startfile(target.value)  # type: ignore[attr-defined]
                except OSError:
                    if target.fallback_url:
                        if not webbrowser.open(target.fallback_url, new=2):
                            return f"Não consegui abrir {APP_DISPLAY_NAMES[name]} pelo navegador."
                    else:
                        raise
            elif target.fallback_url:
                if not webbrowser.open(target.fallback_url, new=2):
                    return f"Não consegui abrir {APP_DISPLAY_NAMES[name]} pelo navegador."
            elif not webbrowser.open(target.value, new=2):
                return f"Não consegui abrir {APP_DISPLAY_NAMES[name]} pelo navegador."
        elif target.kind == "executable":
            executable = _resolve_executable(target.value)
            if executable is None:
                return (
                    f"Não encontrei {APP_DISPLAY_NAMES[name]} instalado. "
                    "Confira a instalação ou o PATH do aplicativo."
                )
            subprocess.Popen([executable], shell=False, close_fds=True)
        else:
            return "O tipo de ação não é permitido."
    except (OSError, subprocess.SubprocessError) as exc:
        return f"Não consegui abrir {APP_DISPLAY_NAMES[name]}: {exc}"

    return f"Abrindo {APP_DISPLAY_NAMES[name]}."
