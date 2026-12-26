"""Audio capture for direct voice requests and the optional Hey Jarvis wake word."""

from __future__ import annotations

import json
import os
import queue
import threading
import time
import zipfile
from pathlib import Path
from urllib.request import urlopen

from PySide6.QtCore import QThread, Signal

from aurix.config import APP_DATA_DIR


class VoiceService(QThread):
    """Runs direct one-shot recording and optional background wake-word detection."""

    wake_detected = Signal()
    transcript_ready = Signal(str)
    status_changed = Signal(str)
    error = Signal(str)

    SAMPLE_RATE = 16000
    FRAME_SIZE = 1280
    MAX_CAPTURE_SECONDS = 18.0
    SILENCE_SECONDS = 1.15
    RMS_THRESHOLD = 130.0
    NO_SPEECH_TIMEOUT = 6.0

    def __init__(self, threshold: float = 0.55, parent=None) -> None:
        super().__init__(parent)
        self.threshold = max(0.1, min(0.95, threshold))
        self._stop_event = threading.Event()
        self._activity_event = threading.Event()
        self._manual_event = threading.Event()
        self._queue: queue.Queue = queue.Queue(maxsize=16)
        self._enabled = False
        self._enabled_lock = threading.Lock()
        self._vosk_model = None
        self._numpy = None
        self._capture_sample_rate = self.SAMPLE_RATE

    def stop(self) -> None:
        self._stop_event.set()
        self._activity_event.set()
        self._manual_event.set()

    def set_enabled(self, enabled: bool) -> None:
        with self._enabled_lock:
            self._enabled = bool(enabled)
        self._activity_event.set()

    def is_enabled(self) -> bool:
        with self._enabled_lock:
            return self._enabled

    def request_listen_once(self) -> None:
        """Record a single spoken request without requiring the wake phrase."""
        if self._stop_event.is_set():
            return
        self._manual_event.set()
        self._activity_event.set()

    @staticmethod
    def _select_input_device(sd) -> tuple[int, int]:
        """Choose a Windows input device and sample rate accepted by PortAudio."""
        candidates: list[tuple[int, dict]] = []
        seen: set[int] = set()
        try:
            default_device = sd.default.device
            default_input = int(default_device[0]) if isinstance(default_device, (tuple, list)) else int(default_device)
            if default_input >= 0:
                info = sd.query_devices(default_input)
                if int(info.get("max_input_channels", 0)) > 0:
                    candidates.append((default_input, info))
                    seen.add(default_input)
        except Exception:
            pass

        try:
            devices = sd.query_devices()
        except Exception as exc:
            raise RuntimeError(f"Não consegui listar os microfones disponíveis: {exc}") from exc

        for index, info in enumerate(devices):
            try:
                if index not in seen and int(info.get("max_input_channels", 0)) > 0:
                    candidates.append((index, info))
            except (AttributeError, TypeError, ValueError):
                continue

        last_error = None
        for device_id, info in candidates:
            try:
                native_rate = int(float(info.get("default_samplerate") or 48000))
            except (TypeError, ValueError):
                native_rate = 48000
            rates = []
            for rate in (16000, native_rate, 48000, 44100, 32000):
                if rate > 0 and rate not in rates:
                    rates.append(rate)
            for rate in rates:
                try:
                    sd.check_input_settings(
                        device=device_id,
                        channels=1,
                        dtype="int16",
                        samplerate=rate,
                    )
                    return device_id, rate
                except Exception as exc:
                    last_error = exc

        detail = f" Detalhe: {str(last_error).splitlines()[0][:140]}" if last_error else ""
        raise RuntimeError(
            "Nenhum microfone compatível foi encontrado. Confira o dispositivo de entrada "
            "e as permissões de microfone do Windows." + detail
        )

    @staticmethod
    def _resample_audio(audio, source_rate: int, np):
        """Convert device PCM to the 16 kHz format expected by Vosk/openWakeWord."""
        samples = np.asarray(audio, dtype=np.int16).reshape(-1)
        if source_rate == VoiceService.SAMPLE_RATE or samples.size == 0:
            return samples
        if source_rate % VoiceService.SAMPLE_RATE == 0:
            return samples[:: source_rate // VoiceService.SAMPLE_RATE].copy()
        target_count = max(1, round(samples.size * VoiceService.SAMPLE_RATE / source_rate))
        source_positions = np.arange(samples.size, dtype=np.float32)
        target_positions = np.linspace(0, samples.size - 1, target_count, dtype=np.float32)
        return np.interp(
            target_positions,
            source_positions,
            samples.astype(np.float32),
        ).astype(np.int16)

    def _audio_callback(self, indata, frames, timing, status) -> None:
        if self._stop_event.is_set():
            return
        try:
            audio = indata.copy().reshape(-1)
            if self._numpy is not None and self._capture_sample_rate != self.SAMPLE_RATE:
                audio = self._resample_audio(audio, self._capture_sample_rate, self._numpy)
            self._queue.put_nowait(audio)
        except queue.Full:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                pass
            try:
                self._queue.put_nowait(audio)
            except queue.Full:
                pass
        except Exception:
            # Keep callback exceptions away from the PortAudio native thread.
            return

    def _load_wakeword_model(self):
        """Load the wake detector only when the user has enabled Hey Jarvis."""
        from openwakeword import utils as wakeword_utils
        from openwakeword.model import Model

        model_dir = APP_DATA_DIR / "models" / "openwakeword"
        model_dir.mkdir(parents=True, exist_ok=True)
        model_path = model_dir / "hey_jarvis_v0.1.onnx"
        if not model_path.exists():
            self.status_changed.emit("Preparando Hey Jarvis pela primeira vez…")
            wakeword_utils.download_models(
                model_names=["hey_jarvis_v0.1"],
                target_directory=str(model_dir),
            )
        if not model_path.exists():
            candidates = list(model_dir.rglob("*hey*jarvis*.onnx"))
            if candidates:
                model_path = candidates[0]
        if not model_path.exists():
            raise FileNotFoundError("O modelo ONNX Hey Jarvis não foi encontrado após o download.")
        return Model(
            wakeword_models=[str(model_path)],
            inference_framework="onnx",
            melspec_model_path=str(model_dir / "melspectrogram.onnx"),
            embedding_model_path=str(model_dir / "embedding_model.onnx"),
        )

    def run(self) -> None:
        # Import heavy audio libraries only when voice is actually enabled/requested.
        np = None
        sd = None
        wake_model = None
        idle_status_sent = False
        self.status_changed.emit("Voz pronta · clique em FALAR ou ative Hey Jarvis")

        while not self._stop_event.is_set():
            manual_requested = self._manual_event.is_set()
            wake_enabled = self.is_enabled()

            if not wake_enabled and not manual_requested:
                # Drop ONNX sessions while continuous listening is paused.
                if wake_model is not None:
                    wake_model = None
                if not idle_status_sent:
                    self.status_changed.emit("Voz pronta · clique em FALAR ou ative Hey Jarvis")
                    idle_status_sent = True
                self._activity_event.clear()
                if self.is_enabled() or self._manual_event.is_set() or self._stop_event.is_set():
                    continue
                self._activity_event.wait(0.35)
                continue

            if np is None or sd is None:
                try:
                    import numpy as numpy_module
                    import sounddevice as sounddevice_module

                    np = numpy_module
                    sd = sounddevice_module
                    self._numpy = np
                except ImportError as exc:
                    self.error.emit(
                        "O módulo de áudio não foi carregado. Reinstale a versão mais recente do AURIX. "
                        f"Detalhe: {exc}"
                    )
                    return

            idle_status_sent = False

            if wake_enabled and wake_model is None:
                try:
                    wake_model = self._load_wakeword_model()
                    self.status_changed.emit("Hey Jarvis ativado · aguardando a palavra de ativação")
                except Exception as exc:
                    self.set_enabled(False)
                    self.error.emit(
                        "Hey Jarvis não foi inicializado. Você ainda pode usar o botão FALAR. "
                        f"Detalhe: {str(exc).splitlines()[0][:180]}"
                    )
                    continue

            manual_capture = self._manual_event.is_set()
            if manual_capture:
                self._manual_event.clear()

            self._clear_queue()
            capturing = manual_capture
            captured_frames: list[bytes] = []
            capture_started = time.monotonic() if manual_capture else 0.0
            last_voice_at = capture_started
            has_voice = False
            noise_floor = 35.0
            should_leave_stream = False

            if manual_capture:
                self.status_changed.emit("Ouvindo você · fale seu pedido agora")

            try:
                input_device, capture_rate = self._select_input_device(sd)
                self._capture_sample_rate = capture_rate
                try:
                    device_name = str(sd.query_devices(input_device).get("name", "microfone"))
                except Exception:
                    device_name = "microfone"
                self.status_changed.emit(
                    f"Microfone conectado · {device_name[:48]} · {capture_rate // 1000} kHz"
                )
                capture_blocksize = max(
                    self.FRAME_SIZE,
                    round(self.FRAME_SIZE * capture_rate / self.SAMPLE_RATE),
                )
                with sd.InputStream(
                    device=input_device,
                    samplerate=capture_rate,
                    blocksize=capture_blocksize,
                    channels=1,
                    dtype="int16",
                    callback=self._audio_callback,
                ):
                    if not manual_capture:
                        self.status_changed.emit("Em segundo plano · aguardando Hey Jarvis")

                    while not self._stop_event.is_set():
                        if not capturing and self._manual_event.is_set():
                            self._manual_event.clear()
                            manual_capture = True
                            capturing = True
                            captured_frames = []
                            capture_started = time.monotonic()
                            last_voice_at = capture_started
                            has_voice = False
                            self._clear_queue()
                            self.status_changed.emit("Ouvindo você · fale seu pedido agora")

                        if not capturing and not self.is_enabled():
                            break

                        try:
                            frame = self._queue.get(timeout=0.15)
                        except queue.Empty:
                            continue

                        now = time.monotonic()
                        audio = np.asarray(frame, dtype=np.int16).reshape(-1)

                        if capturing:
                            captured_frames.append(audio.tobytes())
                            rms = float(np.sqrt(np.mean(np.square(audio.astype(np.float32)))))
                            speech_threshold = max(self.RMS_THRESHOLD, noise_floor * 2.3)
                            if rms >= speech_threshold:
                                has_voice = True
                                last_voice_at = now
                            elif not has_voice:
                                # Adapt to room noise without requiring a fixed high volume.
                                noise_floor = min(260.0, noise_floor * 0.94 + rms * 0.06)

                            elapsed = now - capture_started
                            silence_finished = has_voice and now - last_voice_at >= self.SILENCE_SECONDS
                            no_speech_timeout = not has_voice and elapsed >= self.NO_SPEECH_TIMEOUT
                            time_limit = elapsed >= self.MAX_CAPTURE_SECONDS

                            if silence_finished or no_speech_timeout or time_limit:
                                if has_voice and captured_frames:
                                    self.status_changed.emit("Transcrevendo seu pedido…")
                                    raw_audio = b"".join(captured_frames)
                                    try:
                                        text = self._transcribe(raw_audio)
                                    except Exception as exc:
                                        self.error.emit(self._friendly_transcription_error(exc))
                                        text = ""
                                    self._clear_queue()
                                    if text:
                                        self.set_enabled(False)
                                        self.transcript_ready.emit(text)
                                        should_leave_stream = True
                                    else:
                                        self.status_changed.emit(
                                            "Não consegui reconhecer as palavras. Fale mais perto do microfone e tente novamente."
                                        )
                                        if manual_capture:
                                            should_leave_stream = True
                                        else:
                                            capturing = False
                                            captured_frames = []
                                            has_voice = False
                                else:
                                    self.status_changed.emit(
                                        "Não captei voz. Clique em FALAR e tente novamente."
                                        if manual_capture
                                        else "Não ouvi um pedido. Diga Hey Jarvis e tente novamente."
                                    )
                                    if manual_capture:
                                        should_leave_stream = True
                                    else:
                                        capturing = False
                                        captured_frames = []
                                        has_voice = False

                                if should_leave_stream:
                                    break
                                continue
                            continue

                        if self.is_enabled() and wake_model is not None:
                            prediction = wake_model.predict(audio)
                            score = max(prediction.values(), default=0.0)
                            if float(score) >= self.threshold:
                                capturing = True
                                manual_capture = False
                                captured_frames = []
                                capture_started = now
                                last_voice_at = now
                                has_voice = False
                                self.wake_detected.emit()
                                self.status_changed.emit("Hey Jarvis detectado · ouvindo seu pedido…")

            except Exception as exc:
                if not self._stop_event.is_set():
                    self.error.emit(
                        "Não consegui acessar o microfone. Verifique o dispositivo de entrada "
                        "e as permissões de microfone do Windows. "
                        f"Detalhe: {str(exc).splitlines()[0][:180]}"
                    )
                    if self.is_enabled():
                        self.set_enabled(False)
                continue

    def _clear_queue(self) -> None:
        while True:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                return

    def _transcribe(self, raw_audio: bytes) -> str:
        provider = os.getenv("AURIX_SPEECH_PROVIDER", "vosk").strip().lower()
        if provider == "vosk":
            return self._transcribe_vosk(raw_audio)
        if provider != "google":
            raise RuntimeError(
                f"Provedor de reconhecimento inválido ({provider or 'vazio'}). "
                "Selecione Local (Vosk) ou Online (Google) nas configurações."
            )

        import speech_recognition as sr

        audio = sr.AudioData(raw_audio, self.SAMPLE_RATE, 2)
        recognizer = sr.Recognizer()
        recognizer.operation_timeout = 10
        return recognizer.recognize_google(audio, language="pt-BR").strip()

    def _ensure_vosk_model(self) -> Path:
        """Download the small Brazilian Portuguese model into the user data folder."""
        configured = os.getenv("AURIX_VOSK_MODEL_PATH", "").strip()
        if configured and Path(configured).is_dir():
            return Path(configured)

        model_name = "vosk-model-small-pt-0.3"
        root = APP_DATA_DIR / "models" / "vosk"
        model_path = root / model_name
        if model_path.is_dir():
            return model_path

        root.mkdir(parents=True, exist_ok=True)
        archive = root / (model_name + ".zip")
        url = "https://alphacephei.com/vosk/models/vosk-model-small-pt-0.3.zip"
        self.status_changed.emit("Baixando o modelo de português (~31 MB) para reconhecimento local…")
        max_archive_bytes = 100 * 1024 * 1024
        max_extracted_bytes = 150 * 1024 * 1024
        max_archive_members = 5000
        try:
            with urlopen(url, timeout=10) as response, archive.open("wb") as output:
                content_length = response.headers.get("Content-Length")
                if content_length and content_length.isdigit() and int(content_length) > max_archive_bytes:
                    raise RuntimeError("O tamanho do modelo recebido excede o limite esperado.")
                downloaded = 0
                while True:
                    chunk = response.read(512 * 1024)
                    if not chunk:
                        break
                    if self._stop_event.is_set():
                        raise InterruptedError("O encerramento do AURIX foi solicitado.")
                    downloaded += len(chunk)
                    if downloaded > max_archive_bytes:
                        raise RuntimeError("O download do modelo excedeu o limite de 100 MB.")
                    output.write(chunk)

            with zipfile.ZipFile(archive) as compressed:
                root_resolved = root.resolve()
                members = compressed.infolist()
                if len(members) > max_archive_members:
                    raise RuntimeError("O arquivo de modelo contém itens demais.")
                total_uncompressed = sum(member.file_size for member in members)
                if total_uncompressed > max_extracted_bytes:
                    raise RuntimeError("O modelo extraído excederia o limite de 150 MB.")
                for member in members:
                    if chr(0) in member.filename:
                        raise RuntimeError("O arquivo de modelo contém um nome de arquivo inválido.")
                    destination = (root / member.filename).resolve()
                    if destination != root_resolved and root_resolved not in destination.parents:
                        raise RuntimeError("O arquivo de modelo contém um caminho inválido.")
                    unix_mode = (member.external_attr >> 16) & 0o170000
                    if unix_mode == 0o120000:
                        raise RuntimeError("O arquivo de modelo contém um link simbólico não permitido.")
                compressed.extractall(root)
        except Exception:
            try:
                archive.unlink(missing_ok=True)
            except OSError:
                pass
            raise
        finally:
            try:
                archive.unlink(missing_ok=True)
            except OSError:
                pass
        if not model_path.is_dir():
            raise FileNotFoundError("O download terminou, mas a pasta do modelo não foi encontrada.")
        os.environ["AURIX_VOSK_MODEL_PATH"] = str(model_path)
        return model_path

    def _transcribe_vosk(self, raw_audio: bytes) -> str:
        import vosk

        model_path = self._ensure_vosk_model()
        if self._vosk_model is None:
            self._vosk_model = vosk.Model(str(model_path))
        recognizer = vosk.KaldiRecognizer(self._vosk_model, self.SAMPLE_RATE)
        recognizer.SetWords(False)
        recognizer.AcceptWaveform(raw_audio)
        result = json.loads(recognizer.FinalResult())
        return str(result.get("text", "")).strip()

    @staticmethod
    def _friendly_transcription_error(exc: Exception) -> str:
        name = exc.__class__.__name__
        if name == "UnknownValueError":
            return "Não entendi a fala. Tente falar um pouco mais perto do microfone."
        if name == "RequestError":
            return "A transcrição online não respondeu. Verifique a internet ou configure Vosk local."
        return f"Falha na transcrição: {str(exc).splitlines()[0][:180]}"
