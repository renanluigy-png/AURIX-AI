"""Desktop application lifecycle, tray menu, hotkey, and request routing."""

from __future__ import annotations

import hashlib
import logging
import subprocess
import sys
import threading

from PySide6.QtCore import QObject, QRunnable, QThread, QThreadPool, QTimer, Signal, Slot, Qt
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPixmap
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QProgressDialog, QSystemTrayIcon

from aurix.brain import AssistantBrain
from aurix.commands import parse_command
from aurix.config import (
    APP_DATA_DIR,
    LOG_PATH,
    Settings,
    configure_runtime_settings,
    is_start_with_windows_enabled,
    set_start_with_windows,
    is_packaged_app,
)
from aurix.onboarding import SetupDialog
from aurix.hud import HUDWindow
from aurix.voice import VoiceService
from aurix.build_info import APP_VERSION
from aurix.updater import UpdateCheckWorker, UpdateDownloadWorker


def _configure_logging() -> None:
    APP_DATA_DIR.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        filename=LOG_PATH,
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        encoding="utf-8",
    )


def _instance_server_name() -> str:
    identity = str(APP_DATA_DIR.resolve()).casefold().encode("utf-8")
    return "aurix-ai-" + hashlib.sha256(identity).hexdigest()[:16]


def _notify_existing_instance(name: str) -> bool:
    socket = QLocalSocket()
    socket.connectToServer(name)
    if not socket.waitForConnected(300):
        socket.abort()
        return False
    socket.write(b"show\n")
    socket.flush()
    socket.waitForBytesWritten(300)
    socket.disconnectFromServer()
    return True


def _create_instance_server(app: QApplication) -> tuple[QLocalServer | None, str]:
    name = _instance_server_name()
    if _notify_existing_instance(name):
        return None, name
    server = QLocalServer(app)
    if server.listen(name):
        return server, name
    if _notify_existing_instance(name):
        return None, name
    QLocalServer.removeServer(name)
    if not server.listen(name):
        logging.error("Could not create single-instance IPC endpoint: %s", server.errorString())
    return server, name


def _make_icon() -> QIcon:
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setPen(QColor(82, 239, 255, 240))
    painter.setBrush(QColor(5, 24, 44, 250))
    painter.drawEllipse(4, 4, 56, 56)
    painter.setPen(QColor(85, 225, 255, 240))
    painter.drawEllipse(12, 12, 40, 40)
    painter.setPen(QColor(200, 253, 255, 255))
    painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, "A")
    painter.end()
    return QIcon(pixmap)


class WorkerSignals(QObject):
    finished = Signal(str, bool)
    status = Signal(str)


class SpeechSignals(QObject):
    status = Signal(str)


class RequestWorker(QRunnable):
    def __init__(self, text: str, speak_result: bool, brain: AssistantBrain) -> None:
        super().__init__()
        self.text = text
        self.speak_result = speak_result
        self.brain = brain
        self.signals = WorkerSignals()
        self.cancel_event = threading.Event()

    def cancel(self) -> None:
        self.cancel_event.set()

    @Slot()
    def run(self) -> None:
        try:
            # The selected model chooses whether to converse or call one of the tools.
            result = self.brain.respond(
                self.text,
                status_callback=self.signals.status.emit,
                cancel_event=self.cancel_event,
            )
        except InterruptedError:
            result = "Solicitação cancelada."
        except Exception:
            logging.exception("Unhandled error while processing a request")
            result = "Ocorreu um erro inesperado ao processar o pedido. Veja o log local do AURIX."
        self.signals.finished.emit(result, self.speak_result)


class HotkeyService(QThread):
    activated = Signal()
    error = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._stop_event = threading.Event()
        self._listener = None

    def stop(self) -> None:
        self._stop_event.set()
        if self._listener is not None:
            try:
                self._listener.stop()
            except Exception:
                pass

    def run(self) -> None:
        try:
            from pynput import keyboard
        except ImportError:
            self.error.emit("Atalho global indisponível: instale pynput. O ícone da bandeja continua disponível.")
            return

        try:
            self._listener = keyboard.GlobalHotKeys({"<ctrl>+<alt>+space": self.activated.emit})
            self._listener.start()
            while not self._stop_event.wait(0.25):
                if not self._listener.is_alive():
                    break
            self._listener.stop()
            self._listener.join(timeout=2)
        except Exception as exc:
            if not self._stop_event.is_set():
                self.error.emit(f"Não consegui registrar Ctrl+Alt+Espaço: {exc}")


class AurixController(QObject):
    def __init__(self, app: QApplication) -> None:
        super().__init__(app)
        self.app = app
        self.settings = Settings.load()
        configure_runtime_settings(self.settings)
        self.brain = AssistantBrain()
        self.thread_pool = QThreadPool.globalInstance()
        self.thread_pool.setMaxThreadCount(1)
        self._request_in_flight = False
        self._active_worker = None
        self._update_checker = None
        self._update_downloader = None
        self._update_progress = None
        self._manual_update_check = False
        self._update_prompt_visible = False

        self.window = HUDWindow()
        self._speech_signals = SpeechSignals(self)
        self._speech_signals.status.connect(self.window.set_status)
        self.window.exit_requested.connect(self.shutdown)
        self.window.command_submitted.connect(self.handle_request)
        self.window.settings_requested.connect(self._open_setup_dialog)
        self.window.voice_toggle_requested.connect(self._toggle_voice_from_hud)
        self.window.listen_once_requested.connect(self._listen_once_from_hud)
        self.window.set_voice_enabled(self.settings.wake_word_enabled)

        self.voice = VoiceService(threshold=self.settings.wake_threshold)
        self.voice.wake_detected.connect(self.on_wake_detected)
        self.voice.transcript_ready.connect(self.on_voice_transcript)
        self.voice.status_changed.connect(self.window.set_status)
        self.voice.error.connect(self.on_voice_error)
        self.voice.set_enabled(self.settings.wake_word_enabled)

        self.hotkey = HotkeyService()
        self.hotkey.activated.connect(self.window.show_hud)
        self.hotkey.error.connect(self.window.set_status)

        self.tray = QSystemTrayIcon(_make_icon(), self)
        self.tray.setToolTip("AURIX AI — assistente pessoal")
        self._build_tray_menu()
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

        self.voice.start()
        self.hotkey.start()
        logging.info("AURIX desktop process started")
        if not is_packaged_app():
            QTimer.singleShot(3200, self._check_for_updates)

        if not QSystemTrayIcon.isSystemTrayAvailable():
            self.window.show_hud()
            QMessageBox.information(
                self.window,
                "AURIX AI",
                "A bandeja do sistema não está disponível. A interface foi aberta para você continuar.",
            )

    def _build_tray_menu(self) -> None:
        menu = QMenu()
        show_action = QAction("Abrir HUD  ·  Ctrl+Alt+Espaço", menu)
        show_action.triggered.connect(self.window.show_hud)
        menu.addAction(show_action)

        self.voice_action = QAction("Escuta de ativação por voz", menu)
        self.voice_action.setCheckable(True)
        self.voice_action.setChecked(self.settings.wake_word_enabled)
        self.voice_action.toggled.connect(self._toggle_voice)
        menu.addAction(self.voice_action)

        setup_action = QAction("Configurar IA e voz…", menu)
        setup_action.triggered.connect(self._open_setup_dialog)
        menu.addAction(setup_action)

        if not is_packaged_app():
            self.autostart_action = QAction("Iniciar com o Windows", menu)
            self.autostart_action.setCheckable(True)
            self.autostart_action.setChecked(is_start_with_windows_enabled())
            self.autostart_action.toggled.connect(self._toggle_autostart)
            menu.addAction(self.autostart_action)

            updates_action = QAction("Verificar atualizações", menu)
            updates_action.triggered.connect(lambda: self._check_for_updates(manual=True))
            menu.addAction(updates_action)

        menu.addSeparator()
        exit_action = QAction("Sair do AURIX", menu)
        exit_action.triggered.connect(self.shutdown)
        menu.addAction(exit_action)
        self.tray.setContextMenu(menu)

    @Slot()
    def on_wake_detected(self) -> None:
        self.window.show_hud()
        self.window.set_status("Ativado · ouvindo seu pedido…")
        self.window.set_response("Estou ouvindo. Diga o que você precisa.")

    @Slot(str)
    def on_voice_transcript(self, text: str) -> None:
        self.window.show_hud()
        self.voice.set_enabled(False)
        self.handle_request(text, True)

    @Slot(str)
    def on_voice_error(self, message: str) -> None:
        logging.warning(message)
        self.window.set_status(message)
        self.tray.setToolTip("AURIX AI — verifique o status da voz")
        lowered = message.casefold()
        if "hey jarvis não foi inicializado" in lowered or "não consegui acessar o microfone" in lowered:
            self.settings.wake_word_enabled = False
            self.settings.save()
            if hasattr(self, "voice_action"):
                self.voice_action.blockSignals(True)
                self.voice_action.setChecked(False)
                self.voice_action.blockSignals(False)
            self.window.set_voice_enabled(False)
            self.tray.showMessage(
                "AURIX AI · voz",
                "A ativação contínua foi pausada. Você ainda pode tentar o botão FALAR.",
                QSystemTrayIcon.MessageIcon.Warning,
                4500,
            )

    @Slot(str, bool)
    def handle_request(self, text: str, speak_result: bool = False) -> None:
        if self._request_in_flight:
            self.window.set_response("Ainda estou processando o pedido anterior. Tente novamente em instantes.")
            if speak_result and self.settings.wake_word_enabled:
                self.voice.set_enabled(True)
            return
        self._request_in_flight = True
        self.window.append_message("Você", text)
        self.window.set_busy(True)
        self.window.set_status("Processando solicitação…")
        worker = RequestWorker(text, speak_result, self.brain)
        worker.signals.status.connect(self.window.set_status)
        worker.signals.finished.connect(self._on_request_finished)
        self._active_worker = worker
        self.thread_pool.start(worker)

    @Slot(str, bool)
    def _on_request_finished(self, result: str, speak_result: bool) -> None:
        self._request_in_flight = False
        self.window.set_busy(False)
        self.window.set_status("Concluído · aguardando próximo comando")
        self.window.set_response(result)
        self._active_worker = None
        logging.info("Request completed")
        if speak_result and self.settings.tts_enabled:
            threading.Thread(target=self._speak_and_resume, args=(result,), daemon=True).start()
        elif speak_result and self.settings.wake_word_enabled:
            self.voice.set_enabled(True)

    def _speak_and_resume(self, text: str) -> None:
        try:
            self._speak(text)
            self._speech_signals.status.emit("Resposta falada · AURIX pronto.")
        except Exception as exc:
            logging.exception("Could not play the assistant response")
            self._speech_signals.status.emit(
                "Não consegui reproduzir a resposta. Confira o dispositivo e o volume de saída."
            )
        finally:
            if self.settings.wake_word_enabled and not getattr(self, "_shutdown_started", False):
                self.voice.set_enabled(True)

    def _speak(self, text: str) -> None:
        from aurix.speech import speak_text

        speak_text(text, status_callback=self._speech_signals.status.emit)

    @Slot()
    def _listen_once_from_hud(self) -> None:
        """Start direct push-to-talk capture; no wake word is needed."""
        if getattr(self, "_shutdown_started", False):
            return
        try:
            if not self.voice.isRunning():
                self.voice.start()
            self.voice.request_listen_once()
            self.window.set_status("Ouvindo você · fale seu pedido agora")
        except RuntimeError:
            logging.exception("Could not start direct voice capture")
            self.window.set_status("Não consegui iniciar o microfone. Tente novamente.")

    @Slot()
    def _toggle_voice_from_hud(self) -> None:
        self.voice_action.setChecked(not self.voice_action.isChecked())

    @Slot(bool)
    def _toggle_voice(self, enabled: bool) -> None:
        self.settings.wake_word_enabled = enabled
        self.settings.save()
        self.voice.set_enabled(enabled)
        if enabled and not self.voice.isRunning():
            try:
                self.voice.start()
            except RuntimeError:
                logging.exception("Could not restart the voice worker")
        self.window.set_voice_enabled(enabled)
        self.window.set_status(
            "Escuta de ativação ativa." if enabled else "Escuta pausada. O microfone será fechado."
        )

    @Slot(bool)
    def _toggle_autostart(self, enabled: bool) -> None:
        ok, message = set_start_with_windows(enabled)
        if not ok:
            self.autostart_action.blockSignals(True)
            self.autostart_action.setChecked(not enabled)
            self.autostart_action.blockSignals(False)
            self.window.set_status(message)
            self.tray.showMessage("AURIX AI", message, QSystemTrayIcon.MessageIcon.Warning, 4000)
            return
        self.settings.start_with_windows = enabled
        self.settings.save()
        self.tray.showMessage("AURIX AI", message, QSystemTrayIcon.MessageIcon.Information, 2500)

    @Slot()
    def _open_setup_dialog(self) -> None:
        dialog = SetupDialog(self.settings, self.window)
        if dialog.exec() != SetupDialog.DialogCode.Accepted:
            return
        self.settings = Settings.load()
        configure_runtime_settings(self.settings)
        self.brain = AssistantBrain()
        self.voice.threshold = self.settings.wake_threshold
        self.voice.set_enabled(self.settings.wake_word_enabled)
        if self.settings.wake_word_enabled and not self.voice.isRunning():
            try:
                self.voice.start()
            except RuntimeError:
                logging.exception("Could not restart the voice worker after setup")
        self.window.set_voice_enabled(self.settings.wake_word_enabled)
        if not is_packaged_app():
            if self.settings.start_with_windows:
                ok, message = set_start_with_windows(True)
                if not ok:
                    self.window.set_status(message)
            else:
                set_start_with_windows(False)
            self.autostart_action.blockSignals(True)
            self.autostart_action.setChecked(self.settings.start_with_windows)
            self.autostart_action.blockSignals(False)
        else:
            self.settings.start_with_windows = False
            self.settings.save()
        self.voice_action.blockSignals(True)
        self.voice_action.setChecked(self.settings.wake_word_enabled)
        self.voice_action.blockSignals(False)
        self.window.set_response("Configurações atualizadas.")
        self.window.set_status("Pronto para ajudar.")

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in {
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        }:
            self.window.show_hud()

    @Slot()
    def _check_for_updates(self, manual: bool = False) -> None:
        if is_packaged_app():
            if manual:
                QMessageBox.information(
                    self.window,
                    "Atualizações do AURIX AI",
                    "Esta versão é atualizada automaticamente pela Microsoft Store.",
                )
            return
        if getattr(self, "_shutdown_started", False):
            return
        self._manual_update_check = self._manual_update_check or manual
        if self._update_checker is not None and self._update_checker.isRunning():
            return

        checker = UpdateCheckWorker(self)
        self._update_checker = checker
        checker.update_available.connect(self._on_update_available)
        checker.up_to_date.connect(self._on_up_to_date)
        checker.check_failed.connect(self._on_update_check_failed)
        checker.start()
        if manual:
            self.window.set_status("Verificando atualizações…")

    @Slot(str)
    def _on_up_to_date(self, version: str) -> None:
        if self._manual_update_check:
            self.window.set_status("AURIX atualizado.")
            QMessageBox.information(
                self.window,
                "AURIX AI — atualizado",
                f"Você já está usando a versão mais recente detectada ({version}).",
            )
        self._manual_update_check = False

    @Slot(str)
    def _on_update_check_failed(self, message: str) -> None:
        logging.info("A atualização não pôde ser consultada: %s", message)
        if self._manual_update_check:
            QMessageBox.information(
                self.window,
                "Não foi possível verificar",
                "Não consegui consultar as atualizações agora. Confira a conexão com a internet "
                "e tente novamente mais tarde.\n\nDetalhe: " + message,
            )
        self._manual_update_check = False

    @Slot(str, str, str, str, str)
    def _on_update_available(self, version: str, release_name: str, notes: str, url: str, digest: str) -> None:
        if getattr(self, "_shutdown_started", False) or self._update_prompt_visible:
            return
        self._update_prompt_visible = True
        box = QMessageBox(self.window)
        box.setWindowTitle("Atualização do AURIX AI")
        box.setIcon(QMessageBox.Icon.Information)
        box.setText(f"Uma nova versão do AURIX está disponível: {version}")
        box.setInformativeText(
            f"Versão instalada: {APP_VERSION}\nNova versão: {version}\n\n"
            "Posso baixar o instalador oficial e abri-lo para você atualizar."
        )
        if notes:
            box.setDetailedText(notes[:3500])
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        box.setDefaultButton(QMessageBox.StandardButton.Yes)
        box.button(QMessageBox.StandardButton.Yes).setText("Baixar e instalar")
        box.button(QMessageBox.StandardButton.No).setText("Agora não")
        answer = box.exec()
        self._update_prompt_visible = False
        self._manual_update_check = False
        if answer == QMessageBox.StandardButton.Yes:
            self._start_update_download(url, digest, version)

    def _start_update_download(self, url: str, digest: str, version: str) -> None:
        if self._update_downloader is not None and self._update_downloader.isRunning():
            return
        progress = QProgressDialog(
            f"Baixando atualização {version}…",
            "Cancelar",
            0,
            100,
            self.window,
        )
        progress.setWindowTitle("Atualização do AURIX AI")
        progress.setWindowModality(Qt.WindowModality.ApplicationModal)
        progress.setMinimumDuration(0)
        progress.setAutoClose(False)
        progress.setValue(0)
        self._update_progress = progress

        worker = UpdateDownloadWorker(url, digest, self)
        self._update_downloader = worker
        worker.progress_changed.connect(self._on_update_download_progress)
        worker.download_ready.connect(self._on_update_download_ready)
        worker.download_failed.connect(self._on_update_download_failed)
        worker.download_cancelled.connect(self._on_update_download_cancelled)
        progress.canceled.connect(worker.requestInterruption)
        worker.start()

    @Slot(int)
    def _on_update_download_progress(self, value: int) -> None:
        if self._update_progress is not None:
            self._update_progress.setValue(max(0, min(100, value)))

    def _close_update_progress(self) -> None:
        if self._update_progress is not None:
            self._update_progress.close()
            self._update_progress.deleteLater()
            self._update_progress = None

    @Slot(str)
    def _on_update_download_ready(self, installer_path: str) -> None:
        self._close_update_progress()
        try:
            subprocess.Popen([installer_path], close_fds=True)
        except OSError as exc:
            QMessageBox.warning(
                self.window,
                "Não foi possível iniciar o instalador",
                f"O download terminou, mas não consegui abrir o instalador.\n\n{exc}",
            )
            return
        QMessageBox.information(
            self.window,
            "Atualização pronta",
            "O instalador foi aberto. Siga as etapas na tela; o AURIX será fechado para permitir a atualização.",
        )
        self.shutdown()

    @Slot(str)
    def _on_update_download_failed(self, message: str) -> None:
        self._close_update_progress()
        QMessageBox.warning(
            self.window,
            "Falha no download",
            "Não consegui baixar ou verificar o instalador. Nenhum arquivo foi executado.\n\n" + message,
        )

    @Slot()
    def _on_update_download_cancelled(self) -> None:
        self._close_update_progress()
        self.window.set_status("Download da atualização cancelado.")

    @Slot()
    def shutdown(self) -> None:
        if getattr(self, "_shutdown_started", False):
            return
        self._shutdown_started = True
        logging.info("Shutting down AURIX")
        # Cancel in-flight tasks first. Network operations in the brain use bounded
        # timeouts and check this event between model/tool steps.
        active_worker = self._active_worker
        if active_worker is not None:
            active_worker.cancel()
        self.thread_pool.clear()
        self.voice.stop()
        self.hotkey.stop()
        checker = self._update_checker
        if checker is not None and checker.isRunning():
            checker.requestInterruption()
        downloader = self._update_downloader
        if downloader is not None and downloader.isRunning():
            downloader.requestInterruption()

        # All workers are asked to stop before waiting, so their timeouts overlap.
        if checker is not None:
            checker.wait(7000)
        if downloader is not None:
            downloader.wait(16000)
        voice_stopped = self.voice.wait(12000)
        hotkey_stopped = self.hotkey.wait(4000)
        requests_stopped = self.thread_pool.waitForDone(16000)
        if not requests_stopped:
            logging.error("AI request worker did not stop before application shutdown")
        if not voice_stopped:
            logging.error("Voice worker did not stop within the shutdown window")
        if not hotkey_stopped:
            logging.error("Global hotkey worker did not stop within the shutdown window")
        self.tray.hide()
        self.window.permit_close()
        self.window.close()
        self.app.quit()


def _run_package_smoke_test() -> None:
    """Verify runtime imports from the frozen executable without opening the UI."""
    import numpy
    import onnxruntime
    import sounddevice
    import vosk
    import speech_recognition
    import pyttsx3.drivers.sapi5
    import keyring.backends.Windows
    from openwakeword import utils as wakeword_utils
    from openwakeword.model import Model
    from tugaphone import TugaPhonemizer

    if not onnxruntime.get_available_providers():
        raise RuntimeError("Nenhum provider ONNX está disponível no pacote.")
    phonemizer = TugaPhonemizer(postag_engine="dummy")
    if not phonemizer.phonemize_sentence("Olá, AURIX.", "pt-BR").strip():
        raise RuntimeError("TugaPhone não conseguiu carregar os recursos pt-BR.")


def main() -> None:
    if "--package-smoke-test" in sys.argv[1:]:
        _run_package_smoke_test()
        return

    _configure_logging()
    app = QApplication(sys.argv)
    app.setApplicationName("AURIX AI")
    app.setOrganizationName("AURIX")
    app.setQuitOnLastWindowClosed(False)

    instance_server, instance_name = _create_instance_server(app)
    if instance_server is None:
        return

    instance_state: dict[str, object] = {"controller": None, "pending_show": False}

    def handle_connection() -> None:
        while instance_server.hasPendingConnections():
            client = instance_server.nextPendingConnection()

            def show_existing(socket=client) -> None:
                try:
                    socket.readAll()
                    controller = instance_state.get("controller")
                    if controller is not None:
                        controller.window.show_hud()
                    else:
                        instance_state["pending_show"] = True
                except Exception:
                    logging.exception("Failed to handle activation request")
                finally:
                    socket.disconnectFromServer()

            client.readyRead.connect(show_existing)
            client.disconnected.connect(client.deleteLater)
            if client.bytesAvailable():
                show_existing()

    instance_server.newConnection.connect(handle_connection)

    first_launch = not Settings.load().first_run_complete
    initial_settings = Settings.load()
    background_start = "--background" in sys.argv[1:]
    if first_launch:
        SetupDialog(initial_settings).exec()
        initial_settings = Settings.load()
    configure_runtime_settings(initial_settings)
    if is_packaged_app():
        initial_settings.start_with_windows = False
        initial_settings.save()
    elif initial_settings.start_with_windows:
        ok, message = set_start_with_windows(True)
        if not ok:
            logging.warning(message)
    controller = AurixController(app)
    instance_state["controller"] = controller

    if first_launch or not background_start:
        controller.window.show_hud()
    if instance_state["pending_show"]:
        controller.window.show_hud()

    if first_launch:
        if initial_settings.first_run_complete:
            controller.window.set_response(
                "AURIX iniciado. Clique em FALAR para ditar um pedido, diga “Hey Jarvis” "
                "se a ativação contínua estiver ligada, ou escreva no campo de conversa."
            )
        else:
            controller.window.set_response(
                "AURIX iniciado sem concluir a configuração. Abra o menu da bandeja e selecione "
                "Configurar IA e voz para começar."
            )

    app.aboutToQuit.connect(controller.shutdown)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
