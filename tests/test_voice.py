"""Tests for Windows microphone selection and sample-rate conversion."""

import unittest
from types import SimpleNamespace

import numpy as np

from aurix.voice import VoiceService


class FakeSoundDevice:
    def __init__(self):
        self.default = SimpleNamespace(device=(-1, -1))
        self._devices = [
            {"name": "Saída", "max_input_channels": 0, "default_samplerate": 48000},
            {"name": "Microfone USB", "max_input_channels": 1, "default_samplerate": 48000},
        ]

    def query_devices(self, index=None):
        return self._devices if index is None else self._devices[index]

    def check_input_settings(self, *, device, channels, dtype, samplerate):
        if samplerate != 48000:
            raise ValueError("taxa não suportada")


class VoiceDeviceTests(unittest.TestCase):
    def test_selects_supported_native_rate_when_16khz_is_unavailable(self):
        device, sample_rate = VoiceService._select_input_device(FakeSoundDevice())
        self.assertEqual(device, 1)
        self.assertEqual(sample_rate, 48000)

    def test_resamples_48khz_pcm_to_16khz(self):
        source = np.arange(4800, dtype=np.int16)
        converted = VoiceService._resample_audio(source, 48000, np)
        self.assertEqual(converted.dtype, np.int16)
        self.assertEqual(converted.size, 1600)
        np.testing.assert_array_equal(converted, source[::3])

    def test_resamples_44100_pcm_to_16khz(self):
        source = np.arange(4410, dtype=np.int16)
        converted = VoiceService._resample_audio(source, 44100, np)
        self.assertEqual(converted.dtype, np.int16)
        self.assertEqual(converted.size, 1600)

    def test_16khz_audio_is_returned_without_modification(self):
        source = np.arange(1280, dtype=np.int16)
        converted = VoiceService._resample_audio(source, 16000, np)
        np.testing.assert_array_equal(converted, source)


if __name__ == "__main__":
    unittest.main()
