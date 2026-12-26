"""Unit tests for safe command parsing; no microphone or GUI needed."""

import unittest
from unittest.mock import patch

from aurix.commands import ParsedCommand, execute_command, normalize_text, parse_command


class CommandParsingTests(unittest.TestCase):
    def test_removes_portuguese_accents(self):
        self.assertEqual(normalize_text("Pesquise café"), "pesquise cafe")

    def test_opens_spotify(self):
        self.assertEqual(parse_command("Abre o Spotify"), ParsedCommand("open_app", "spotify"))

    def test_opens_whatsapp(self):
        self.assertEqual(
            parse_command("Por favor, abra o WhatsApp."),
            ParsedCommand("open_app", "whatsapp"),
        )

    def test_opens_vscode(self):
        self.assertEqual(parse_command("Inicie o VS Code"), ParsedCommand("open_app", "vscode"))

    def test_time_command(self):
        self.assertEqual(parse_command("Que horas são?"), ParsedCommand("time"))

    def test_date_command(self):
        self.assertEqual(parse_command("Qual é a data de hoje?"), ParsedCommand("date"))

    def test_search_command(self):
        self.assertEqual(
            parse_command("Pesquise por documentação do Python"),
            ParsedCommand("search_web", "documentacao do python"),
        )

    def test_accepts_wake_word_before_command(self):
        self.assertEqual(
            parse_command("Hey Jarvis, aumenta o volume"),
            ParsedCommand("control_media", "volume_up"),
        )

    def test_accepts_polite_suffix(self):
        self.assertEqual(
            parse_command("aumenta o volume por favor"),
            ParsedCommand("control_media", "volume_up"),
        )

    def test_pause_music(self):
        self.assertEqual(
            parse_command("pausa a música"),
            ParsedCommand("control_media", "play_pause"),
        )

    def test_next_track(self):
        self.assertEqual(
            parse_command("pule a música"),
            ParsedCommand("control_media", "next"),
        )

    def test_previous_track(self):
        self.assertEqual(
            parse_command("música anterior"),
            ParsedCommand("control_media", "previous"),
        )

    def test_volume_down(self):
        self.assertEqual(
            parse_command("abaixa o volume"),
            ParsedCommand("control_media", "volume_down"),
        )

    def test_mute(self):
        self.assertEqual(
            parse_command("silencie o áudio"),
            ParsedCommand("control_media", "mute"),
        )

    def test_open_downloads_folder(self):
        self.assertEqual(
            parse_command("abra minha pasta de downloads"),
            ParsedCommand("open_folder", "downloads"),
        )

    def test_open_documents_folder(self):
        self.assertEqual(
            parse_command("abre documentos"),
            ParsedCommand("open_folder", "documents"),
        )

    def test_open_known_website(self):
        self.assertEqual(
            parse_command("abra o YouTube"),
            ParsedCommand("open_website", "https://www.youtube.com/"),
        )

    def test_open_website_with_natural_site_prefix(self):
        self.assertEqual(
            parse_command("Hey Jarvis, abra o site do YouTube por favor"),
            ParsedCommand("open_website", "https://www.youtube.com/"),
        )

    def test_open_explicit_domain(self):
        self.assertEqual(
            parse_command("abra example.com"),
            ParsedCommand("open_website", "https://example.com"),
        )

    def test_unknown_command_is_not_executed(self):
        self.assertIsNone(parse_command("execute format c:"))

    def test_arbitrary_shell_is_not_a_command(self):
        self.assertIsNone(parse_command("abra cmd e apague todos os arquivos"))

    def test_media_command_uses_validated_tool(self):
        with patch("aurix.agent_tools.execute_tool", return_value="Volume aumentado.") as tool:
            result = execute_command(ParsedCommand("control_media", "volume_up"))
        self.assertEqual(result, "Volume aumentado.")
        tool.assert_called_once_with("control_media", {"action": "volume_up"})

    def test_search_command_reports_browser_failure(self):
        with patch("aurix.commands.webbrowser.open", return_value=False):
            result = execute_command(ParsedCommand("search_web", "python"))
        self.assertIn("Não consegui", result)

    def test_search_command_reports_browser_request(self):
        with patch("aurix.commands.webbrowser.open", return_value=True) as browser:
            result = execute_command(ParsedCommand("search_web", "python"))
        self.assertIn("Solicitei", result)
        browser.assert_called_once()

    def test_folder_command_uses_validated_tool(self):
        with patch("aurix.agent_tools.execute_tool", return_value="Pasta aberta.") as tool:
            result = execute_command(ParsedCommand("open_folder", "downloads"))
        self.assertEqual(result, "Pasta aberta.")
        tool.assert_called_once_with("open_known_folder", {"folder": "downloads"})


if __name__ == "__main__":
    unittest.main()
