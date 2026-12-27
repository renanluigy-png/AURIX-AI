"""First-run onboarding: provider choice, voice consent, and local preferences."""

from __future__ import annotations

import os
import shutil

from PySide6.QtCore import QProcess, QUrl, Qt
from PySide6.QtGui import QDesktopServices, QFont
from aurix.branding import app_icon, brand_pixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from aurix.config import Settings, is_packaged_app


class SetupDialog(QDialog):
    """Configure the generative AI provider and microphone behavior."""

    def __init__(self, settings: Settings, parent=None) -> None:
        super().__init__(parent)
        self.settings = settings
        self._ollama_process: QProcess | None = None
        self._ollama_output = ""
        self.setWindowTitle("Configurações · AURIX AI")
        self.setWindowIcon(app_icon())
        self.setMinimumSize(650, 700)
        self.resize(740, 780)
        self.setModal(True)

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(15)

        heading = QHBoxLayout()
        heading.setSpacing(14)
        mark = QLabel()
        mark.setPixmap(brand_pixmap(62))
        mark.setFixedSize(64, 64)
        heading.addWidget(mark)
        title_stack = QVBoxLayout()
        title_stack.setSpacing(3)
        eyebrow = QLabel("AURIX AI  /  CONTROL CENTER")
        eyebrow.setObjectName("setupEyebrow")
        title = QLabel("Configure sua assistente")
        title.setObjectName("setupTitle")
        title.setFont(QFont("Segoe UI", 20, QFont.Weight.DemiBold))
        title_stack.addWidget(eyebrow)
        title_stack.addWidget(title)
        heading.addLayout(title_stack, 1)
        root.addLayout(heading)

        divider = QLabel()
        divider.setFixedHeight(1)
        divider.setObjectName("setupDivider")
        root.addWidget(divider)

        intro = QLabel(
            "O AURIX usa um modelo de IA generativa real para conversar e selecionar ferramentas. "
            "Para uso local, o Qwen 2.5 3B é o perfil recomendado para responder com mais agilidade "
            "e usar menos recursos que um modelo 7B. O modelo escolhido é baixado na primeira conversa. "
            "As respostas também podem ser faladas por uma voz neural local em português brasileiro "
            "(download único de aproximadamente 192 MB)."
        )
        intro.setWordWrap(True)
        intro.setObjectName("setupIntro")
        root.addWidget(intro)

        form = QFormLayout()
        form.setSpacing(13)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.provider = QComboBox()
        self.provider.addItem("Ollama · IA local no computador", "ollama")
        self.provider.addItem("OpenAI API · IA online", "openai")
        self.provider.addItem("Configurar depois · ações simples apenas", "none")
        index = self.provider.findData(settings.llm_provider)
        self.provider.setCurrentIndex(index if index >= 0 else 0)
        self.provider.currentIndexChanged.connect(self._update_provider_ui)
        form.addRow("Inteligência", self.provider)

        self.api_key = QLineEdit()
        self.api_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key.setPlaceholderText("Cole sua chave da OpenAI API")
        form.addRow("Chave da API", self.api_key)

        self.key_help = QPushButton("Como obter uma chave")
        self.key_help.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl("https://platform.openai.com/api-keys"))
        )
        form.addRow("", self.key_help)

        self.ollama_model = QLineEdit(settings.ollama_model or "qwen2.5:3b")
        self.ollama_model.setPlaceholderText("Recomendado: qwen2.5:3b · opção avançada: qwen2.5:7b")
        form.addRow("Modelo local", self.ollama_model)

        self.ollama_install = QPushButton("Instalar Ollama neste computador")
        self.ollama_install.clicked.connect(self._install_ollama)
        form.addRow("", self.ollama_install)

        self.ollama_status = QLabel("")
        self.ollama_status.setWordWrap(True)
        self.ollama_status.setStyleSheet("color: #84c3d9;")
        form.addRow("", self.ollama_status)

        self.speech_provider = QComboBox()
        self.speech_provider.addItem("Local · baixar modelo de português (~31 MB)", "vosk")
        self.speech_provider.addItem("Online · Google transcreve o pedido de voz", "google")
        speech_index = self.speech_provider.findData(settings.speech_provider)
        self.speech_provider.setCurrentIndex(speech_index if speech_index >= 0 else 0)
        form.addRow("Reconhecimento de voz", self.speech_provider)
        root.addLayout(form)

        self.tts_enabled = QCheckBox(
            "Falar as respostas em voz alta · voz neural local pt-BR"
        )
        self.tts_enabled.setChecked(settings.tts_enabled)
        root.addWidget(self.tts_enabled)

        self.wake_word = QCheckBox("Concordo em deixar o AURIX ouvir “Hey Jarvis” em segundo plano")
        self.wake_word.setChecked(settings.wake_word_enabled)
        root.addWidget(self.wake_word)

        self.start_windows = QCheckBox("Iniciar o AURIX automaticamente com o Windows")
        self.start_windows.setChecked(settings.start_with_windows)
        self.start_windows.setVisible(not is_packaged_app())
        root.addWidget(self.start_windows)

        privacy = QLabel(
            "Privacidade: a ativação por voz começa desativada. Ao habilitá-la, o detector "
            "processa o áudio localmente; com transcrição local, o pedido não é enviado a um "
            "serviço de reconhecimento. Se escolher Google, o áudio do pedido é enviado ao "
            "serviço para transcrição. A chave da OpenAI é guardada no armazenamento de credenciais "
            "do Windows. O acesso ao microfone depende das configurações do Windows."
        )
        privacy.setWordWrap(True)
        privacy.setObjectName("privacyCard")
        root.addWidget(privacy)

        permissions = QPushButton("Abrir configurações de privacidade do microfone do Windows")
        permissions.clicked.connect(self._open_microphone_settings)
        root.addWidget(permissions)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        later = QPushButton("Continuar sem IA")
        later.clicked.connect(self._continue_without_ai)
        buttons.addWidget(later)
        save = QPushButton("Salvar e iniciar AURIX")
        save.setObjectName("saveButton")
        save.setDefault(True)
        save.clicked.connect(self._save)
        buttons.addWidget(save)
        root.addLayout(buttons)

        self.setStyleSheet(
            """
            QDialog { background: #080d19; color: #e9f3ff; }
            QLabel { color: #d7e4f4; background: transparent; }
            QLabel#setupEyebrow { color: #86dce7; font-size: 8px; font-weight: 800; letter-spacing: 2px; }
            QLabel#setupTitle { color: #f2f7ff; font-size: 21px; font-weight: 700; }
            QLabel#setupDivider { background: #243653; }
            QLabel#setupIntro { color: #aebed2; font-size: 11px; }
            QLabel#privacyCard {
                color: #a8bad2; background: #111d31; border: 1px solid #304463;
                border-radius: 10px; padding: 12px; font-size: 10px;
            }
            QFormLayout QLabel { color: #a2b4cd; font-size: 11px; font-weight: 700; }
            QComboBox, QLineEdit {
                background: #101b2e; color: #edf5ff; border: 1px solid #314666;
                border-radius: 8px; padding: 10px 11px; min-height: 24px; font-size: 11px;
                selection-background-color: #355c82;
            }
            QComboBox:hover, QLineEdit:focus { border-color: #6b98b9; }
            QComboBox::drop-down { border: 0; width: 24px; }
            QComboBox QAbstractItemView {
                background: #111e32; color: #edf5ff; selection-background-color: #294b70;
                border: 1px solid #344b6c;
            }
            QPushButton {
                background: #15243a; color: #c7d8ed; border: 1px solid #344867;
                border-radius: 8px; padding: 10px 13px; font-size: 11px; font-weight: 700;
            }
            QPushButton:hover { background: #213854; border-color: #6385ad; color: #ffffff; }
            QPushButton#saveButton {
                color: #07222a; background: #78e0e7; border: 1px solid #b2faff;
                border-radius: 9px; padding: 10px 16px; font-size: 11px; font-weight: 900;
            }
            QPushButton#saveButton:hover { background: #a5f4f5; }
            QPushButton:disabled { color: #677894; background: #111a2a; border-color: #27354c; }
            QCheckBox { spacing: 10px; color: #d5e1f0; font-size: 10px; }
            QCheckBox::indicator {
                width: 17px; height: 17px; background: #101c2e;
                border: 1px solid #4b607f; border-radius: 5px;
            }
            QCheckBox::indicator:checked { background: #55cbd6; border-color: #8aeaf0; }
            """
        )
        self._update_provider_ui()

    @staticmethod
    def _ollama_locations() -> list[str]:
        local = os.getenv("LOCALAPPDATA", "")
        program_files = os.getenv("PROGRAMFILES", r"C:\Program Files")
        candidates = [
            shutil.which("ollama") or "",
            os.path.join(local, "Programs", "Ollama", "ollama.exe") if local else "",
            os.path.join(program_files, "Ollama", "ollama.exe"),
        ]
        return [path for path in candidates if path and os.path.isfile(path)]

    def _is_ollama_installed(self) -> bool:
        return bool(self._ollama_locations())

    def _update_provider_ui(self, *_args) -> None:
        provider = self.provider.currentData()
        self.api_key.setVisible(provider == "openai")
        self.key_help.setVisible(provider == "openai")
        self.ollama_model.setVisible(provider == "ollama")
        self.ollama_install.setVisible(provider == "ollama")
        self.ollama_status.setVisible(provider == "ollama")
        if provider == "ollama":
            self.ollama_status.setText(
                "Ollama detectado. Na primeira conversa, o AURIX verificará e baixará o modelo selecionado."
                if self._is_ollama_installed()
                else "O runtime Ollama precisa ser instalado uma vez. Depois, o AURIX baixa o modelo selecionado quando você iniciar a primeira conversa."
            )

    def _install_ollama(self) -> None:
        if self._is_ollama_installed():
            QMessageBox.information(
                self, "Ollama encontrado",
                "O Ollama já está instalado. O AURIX verificará o modelo selecionado na primeira conversa."
            )
            self.ollama_status.setText("Ollama detectado neste PC.")
            return

        winget = shutil.which("winget")
        if not winget:
            self.ollama_status.setText(
                "O gerenciador winget não está disponível. Vou abrir o site oficial para você instalar."
            )
            QDesktopServices.openUrl(QUrl("https://ollama.com/download/windows"))
            QMessageBox.information(
                self, "Instalação do Ollama",
                "Não encontrei o winget neste Windows. O site oficial foi aberto; instale o Ollama "
                "e volte a esta janela. O AURIX não instala softwares externos sem sua autorização."
            )
            return

        answer = QMessageBox.question(
            self,
            "Autorizar instalação do Ollama",
            "O AURIX vai executar o gerenciador de pacotes do Windows para instalar "
            "Ollama.Ollama, necessário para usar uma IA local. O instalador oficial poderá "
            "mostrar permissões adicionais. Deseja continuar?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        self._ollama_process = QProcess(self)
        self._ollama_process.setProgram(winget)
        self._ollama_process.setArguments([
            "install", "--id", "Ollama.Ollama", "--exact",
            "--accept-package-agreements", "--accept-source-agreements",
        ])
        self._ollama_process.readyReadStandardOutput.connect(self._read_ollama_output)
        self._ollama_process.readyReadStandardError.connect(self._read_ollama_output)
        self._ollama_process.finished.connect(self._ollama_finished)
        self.ollama_install.setEnabled(False)
        self.ollama_status.setText("Instalando Ollama pelo winget… Você pode acompanhar por aqui.")
        self._ollama_process.start()

    def _read_ollama_output(self) -> None:
        if not self._ollama_process:
            return
        output = bytes(self._ollama_process.readAllStandardOutput()).decode("utf-8", "replace")
        output += bytes(self._ollama_process.readAllStandardError()).decode("utf-8", "replace")
        if output.strip():
            self._ollama_output = (self._ollama_output + "\n" + output.strip())[-5000:]

    def _ollama_finished(self, exit_code: int, _exit_status) -> None:
        self.ollama_install.setEnabled(True)
        if exit_code == 0 and self._is_ollama_installed():
            self.ollama_status.setText("Instalação concluída. O modelo será verificado na primeira conversa.")
            QMessageBox.information(
                self, "Ollama instalado",
                "O runtime Ollama foi instalado. O AURIX baixará o modelo escolhido caso ainda não exista."
            )
        else:
            self.ollama_status.setText("A instalação não foi confirmada. Confira a conexão e tente novamente.")
            QMessageBox.warning(
                self, "Instalação do Ollama",
                "Não consegui confirmar que o Ollama foi instalado. Se o instalador do Ollama abriu "
                "uma janela do Windows, conclua-a e clique em Instalar novamente.\n\n"
                + self._ollama_output[-1200:]
            )

    def _open_microphone_settings(self) -> None:
        if not QDesktopServices.openUrl(QUrl("ms-settings:privacy-microphone")):
            QMessageBox.information(
                self,
                "Permissão de microfone",
                "Abra Configurações do Windows → Privacidade e segurança → Microfone e "
                "permita o acesso para aplicativos da área de trabalho.",
            )

    def _persist(self, provider: str) -> bool:
        if provider == "openai":
            api_key = self.api_key.text().strip()
            if not api_key:
                try:
                    import keyring
                    api_key = keyring.get_password("AURIX AI", "openai_api_key") or ""
                except Exception:
                    api_key = ""
            if not api_key:
                QMessageBox.warning(
                    self, "Chave necessária",
                    "Cole uma chave da OpenAI API ou escolha Ollama para usar um modelo local. "
                    "A API pode gerar custos conforme o seu uso.",
                )
                return False
            try:
                import keyring
                keyring.set_password("AURIX AI", "openai_api_key", api_key)
            except Exception as exc:
                QMessageBox.critical(
                    self, "Não foi possível proteger a chave",
                    "O AURIX não vai gravar sua chave em texto puro. Verifique o Gerenciador "
                    f"de Credenciais do Windows e tente novamente.\n\nDetalhe: {exc}",
                )
                return False

        if provider == "ollama" and not self._is_ollama_installed():
            QMessageBox.warning(
                self, "Ollama não instalado",
                "Clique em “Instalar Ollama neste computador” e conclua a instalação antes de salvar."
            )
            return False

        self.settings.llm_provider = provider
        self.settings.ollama_model = self.ollama_model.text().strip() or "qwen2.5:3b"
        self.settings.performance_migrated = True
        self.settings.speech_provider = str(self.speech_provider.currentData())
        self.settings.tts_enabled = self.tts_enabled.isChecked()
        self.settings.wake_word_enabled = self.wake_word.isChecked()
        self.settings.start_with_windows = self.start_windows.isChecked() if not is_packaged_app() else False
        self.settings.first_run_complete = True
        self.settings.save()
        self.accept()
        return True

    def _save(self) -> None:
        self._persist(str(self.provider.currentData()))

    def _continue_without_ai(self) -> None:
        self.settings.wake_word_enabled = self.wake_word.isChecked()
        self.settings.start_with_windows = self.start_windows.isChecked() if not is_packaged_app() else False
        self.settings.speech_provider = str(self.speech_provider.currentData())
        self.settings.tts_enabled = self.tts_enabled.isChecked()
        self.settings.llm_provider = "none"
        self.settings.first_run_complete = True
        self.settings.performance_migrated = True
        self.settings.save()
        self.accept()
