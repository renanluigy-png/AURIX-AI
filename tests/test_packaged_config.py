from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aurix import config


class PackagedAppConfigTests(unittest.TestCase):
    def test_msix_uses_package_local_state_for_user_data(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            with patch.object(config, "PACKAGE_FAMILY_NAME", "AURIXAI_testpublisher"), patch.dict(
                os.environ, {"LOCALAPPDATA": temporary}, clear=False
            ):
                result = config._resolve_app_data_dir()
            self.assertEqual(
                result,
                Path(temporary) / "Packages" / "AURIXAI_testpublisher" / "LocalState" / "AurixAI",
            )

    def test_classic_install_keeps_roaming_appdata_location(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            roaming = Path(temporary) / "Roaming"
            with patch.object(config, "PACKAGE_FAMILY_NAME", None), patch.dict(
                os.environ, {"APPDATA": str(roaming)}, clear=False
            ):
                result = config._resolve_app_data_dir()
            self.assertEqual(result, roaming / "AurixAI")

    def test_msix_does_not_write_classic_run_registry_entry(self) -> None:
        with patch.object(config, "is_packaged_app", return_value=True):
            ok, message = config.set_start_with_windows(True)
        self.assertFalse(ok)
        self.assertIn("gerenciada pelo Windows", message)

    def test_invalid_speech_provider_is_repaired_to_local_vosk(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            data_dir = Path(temporary) / "data"
            data_dir.mkdir()
            settings_path = data_dir / "settings.json"
            with patch.object(config, "APP_DATA_DIR", data_dir), patch.object(
                config, "SETTINGS_PATH", settings_path
            ):
                for invalid_provider in ("unknown", {"unexpected": True}, None):
                    settings_path.write_text(
                        json.dumps({"speech_provider": invalid_provider}),
                        encoding="utf-8",
                    )
                    settings = config.Settings.load()
                    self.assertEqual(settings.speech_provider, "vosk")
                    self.assertEqual(
                        json.loads(settings_path.read_text(encoding="utf-8"))["speech_provider"],
                        "vosk",
                    )

    def test_speech_provider_value_is_normalized(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            data_dir = Path(temporary) / "data"
            data_dir.mkdir()
            settings_path = data_dir / "settings.json"
            settings_path.write_text('{"speech_provider": " GOOGLE "}', encoding="utf-8")
            with patch.object(config, "APP_DATA_DIR", data_dir), patch.object(
                config, "SETTINGS_PATH", settings_path
            ):
                settings = config.Settings.load()
            self.assertEqual(settings.speech_provider, "google")

    def test_explicit_google_speech_provider_is_preserved(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            data_dir = Path(temporary) / "data"
            data_dir.mkdir()
            settings_path = data_dir / "settings.json"
            settings_path.write_text('{"speech_provider": "google"}', encoding="utf-8")
            with patch.object(config, "APP_DATA_DIR", data_dir), patch.object(
                config, "SETTINGS_PATH", settings_path
            ):
                settings = config.Settings.load()
            self.assertEqual(settings.speech_provider, "google")


if __name__ == "__main__":
    unittest.main()
