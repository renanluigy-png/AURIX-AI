"""Tests for the AURIX brain fast path and model-independent commands."""

import unittest
from unittest.mock import patch

from aurix.brain import AssistantBrain, _simple_local_command
from aurix.commands import ParsedCommand


class AssistantBrainTests(unittest.TestCase):
    def test_simple_open_app_is_executed_without_a_model_provider(self):
        brain = AssistantBrain()
        brain.provider = "none"
        with patch("aurix.brain.execute_command", return_value="Abrindo Spotify.") as execute:
            result = brain.respond("Abra o Spotify")
        self.assertEqual(result, "Abrindo Spotify.")
        execute.assert_called_once_with(ParsedCommand("open_app", "spotify"))

    def test_compound_open_request_is_not_treated_as_a_simple_command(self):
        self.assertIsNone(_simple_local_command("Abra o Spotify e toque minha playlist favorita"))

    def test_compound_search_with_summary_request_uses_the_model(self):
        self.assertIsNone(_simple_local_command("Pesquise sobre inteligência artificial e me explique os resultados"))

    def test_ollama_model_check_is_cached(self):
        brain = AssistantBrain()
        with patch.object(brain, "_ollama_post") as check:
            brain._ensure_ollama_model("http://localhost:11434", "qwen2.5:3b")
            brain._ensure_ollama_model("http://localhost:11434", "qwen2.5:3b")
        check.assert_called_once()

    def test_cancelled_request_stops_before_executing_any_command(self):
        import threading

        brain = AssistantBrain()
        cancel_event = threading.Event()
        cancel_event.set()
        with patch("aurix.brain.execute_command") as execute:
            with self.assertRaises(InterruptedError):
                brain.respond("Abra o Spotify", cancel_event=cancel_event)
        execute.assert_not_called()

    def test_cancelled_model_pull_stops_before_network_access(self):
        import threading

        brain = AssistantBrain()
        cancel_event = threading.Event()
        cancel_event.set()
        with patch.object(brain, "_ollama_post") as post:
            with self.assertRaises(InterruptedError):
                brain._ensure_ollama_model(
                    "http://localhost:11434",
                    "qwen2.5:3b",
                    cancel_event=cancel_event,
                )
        post.assert_not_called()

    def test_simple_date_command_has_a_fast_path(self):
        self.assertEqual(_simple_local_command("Que horas são?").name, "time")

    def test_voice_media_command_has_a_fast_path_without_ai(self):
        self.assertEqual(
            _simple_local_command("Hey Jarvis, aumenta o volume"),
            ParsedCommand("control_media", "volume_up"),
        )

    def test_voice_website_command_has_a_fast_path_without_ai(self):
        self.assertEqual(
            _simple_local_command("Abra o YouTube"),
            ParsedCommand("open_website", "https://www.youtube.com/"),
        )

    def test_voice_folder_command_has_a_fast_path_without_ai(self):
        self.assertEqual(
            _simple_local_command("Abra minha pasta de downloads"),
            ParsedCommand("open_folder", "downloads"),
        )


if __name__ == "__main__":
    unittest.main()
