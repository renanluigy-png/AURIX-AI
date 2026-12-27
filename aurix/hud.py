"""A polished floating workspace for the AURIX desktop assistant."""

from __future__ import annotations

import html
from datetime import datetime

from PySide6.QtCore import Qt, QTimer, Signal, QRectF, QPoint
from PySide6.QtGui import QColor, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import (
    QApplication, QFrame, QHBoxLayout, QLabel, QLineEdit, QMainWindow,
    QPushButton, QTextBrowser, QVBoxLayout, QWidget,
)

from aurix.branding import app_icon, brand_pixmap
from aurix.build_info import APP_VERSION


class CoreWidget(QWidget):
    """Animated orbital core used as the assistant's visual anchor."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._angle = 0.0
        self._mode = "idle"
        self.setFixedSize(158, 158)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._timer = QTimer(self)
        self._timer.setInterval(120)
        self._timer.timeout.connect(self._advance)

    def set_mode(self, mode: str) -> None:
        if mode not in {"idle", "listening", "thinking", "warning", "speaking"}:
            mode = "idle"
        if self._mode != mode:
            self._mode = mode
            self._timer.setInterval(58 if mode != "idle" else 120)
            self.update()

    def _advance(self) -> None:
        self._angle = (self._angle + (1.1 if self._mode == "idle" else 2.4)) % 360
        self.update()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._timer.isActive():
            self._timer.start()

    def hideEvent(self, event) -> None:
        self._timer.stop()
        super().hideEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        cx, cy = self.width() / 2, self.height() / 2
        if self._mode == "warning":
            accent = QColor("#ffb36f")
        elif self._mode == "thinking":
            accent = QColor("#ad9aff")
        elif self._mode in {"listening", "speaking"}:
            accent = QColor("#79f2dd")
        else:
            accent = QColor("#64dff2")

        glow = QRadialGradient(cx, cy, 116)
        glow.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), 52))
        glow.setColorAt(0.55, QColor(67, 130, 200, 20))
        glow.setColorAt(1.0, QColor(5, 13, 27, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(glow)
        painter.drawEllipse(QRectF(cx - 116, cy - 116, 232, 232))

        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(83, 171, 205, 100), 1.0))
        painter.drawEllipse(QRectF(cx - 74, cy - 74, 148, 148))
        painter.setPen(QPen(QColor(104, 143, 198, 75), 1.0, Qt.PenStyle.DashLine))
        painter.drawEllipse(QRectF(cx - 59, cy - 59, 118, 118))

        painter.save()
        painter.translate(cx, cy)
        painter.rotate(self._angle)
        painter.setPen(QPen(accent, 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawArc(QRectF(-81, -81, 162, 162), 15 * 16, 94 * 16)
        painter.drawArc(QRectF(-81, -81, 162, 162), 210 * 16, 58 * 16)
        painter.setPen(QPen(QColor(150, 221, 239, 160), 1.2))
        for index in range(24):
            length = 8 if index % 6 == 0 else 4
            painter.drawLine(0, -89, 0, -89 + length)
            painter.rotate(15)
        painter.restore()

        painter.save()
        painter.translate(cx, cy)
        painter.rotate(-self._angle * 0.62)
        painter.setPen(QPen(QColor(151, 128, 255, 195), 1.8))
        painter.drawArc(QRectF(-69, -31, 138, 62), 20 * 16, 130 * 16)
        painter.drawArc(QRectF(-69, -31, 138, 62), 205 * 16, 92 * 16)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#a993ff"))
        painter.drawEllipse(QRectF(56, -4, 8, 8))
        painter.restore()

        lens = QRadialGradient(cx - 12, cy - 16, 62)
        lens.setColorAt(0.0, QColor("#d9fcff"))
        lens.setColorAt(0.23, QColor("#74d9f0"))
        lens.setColorAt(0.65, QColor("#174c70"))
        lens.setColorAt(1.0, QColor("#0b1a32"))
        painter.setPen(QPen(QColor(accent.red(), accent.green(), accent.blue(), 220), 1.5))
        painter.setBrush(lens)
        painter.drawEllipse(QRectF(cx - 47, cy - 47, 94, 94))
        painter.setPen(QPen(QColor("#efffff"), 4.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.drawLine(int(cx - 21), int(cy + 19), int(cx), int(cy - 22))
        painter.drawLine(int(cx), int(cy - 22), int(cx + 21), int(cy + 19))
        painter.setPen(QPen(QColor("#a9f1ff"), 3.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(int(cx - 12), int(cy + 5), int(cx + 12), int(cy + 5))
        painter.end()


class HUDWindow(QMainWindow):
    """Frameless assistant workspace with a consistent AURIX visual identity."""

    command_submitted = Signal(str, bool)
    settings_requested = Signal()
    voice_toggle_requested = Signal()
    listen_once_requested = Signal()
    exit_requested = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("AURIX AI")
        self.setWindowIcon(app_icon())
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMinimumSize(920, 660)
        self.resize(1080, 760)
        self._drag_position: QPoint | None = None
        self._voice_enabled = False
        self._close_permitted = False
        self._message_count = 0
        self.status_label_text = "Pronto para ajudar."
        self._quick_buttons: list[QPushButton] = []

        shell = QFrame()
        shell.setObjectName("shell")
        root = QVBoxLayout(shell)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(11)

        # Header and window controls.
        self.top_bar = QFrame()
        header = QHBoxLayout(self.top_bar)
        header.setContentsMargins(7, 2, 4, 4)
        header.setSpacing(11)
        self.brand_mark = QLabel()
        self.brand_mark.setObjectName("brandMark")
        self.brand_mark.setPixmap(brand_pixmap(46))
        self.brand_mark.setFixedSize(48, 48)
        header.addWidget(self.brand_mark)
        brand_stack = QVBoxLayout()
        brand_stack.setContentsMargins(0, 4, 0, 2)
        brand_stack.setSpacing(1)
        brand = QLabel("AURIX")
        brand.setObjectName("brand")
        tagline = QLabel(f"PERSONAL INTELLIGENCE  ·  v{APP_VERSION}")
        tagline.setObjectName("tagline")
        brand_stack.addWidget(brand)
        brand_stack.addWidget(tagline)
        header.addLayout(brand_stack)
        header.addStretch(1)

        self.status_pill = QLabel("●  PRONTO")
        self.status_pill.setObjectName("statusPill")
        self.status_pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header.addWidget(self.status_pill)

        self.settings_button = QPushButton("⚙")
        self.settings_button.setObjectName("windowButton")
        self.settings_button.setToolTip("Configurar inteligência e voz")
        self.settings_button.setAccessibleName("Configurações do AURIX")
        self.settings_button.clicked.connect(self.settings_requested.emit)
        header.addWidget(self.settings_button)

        self.hide_button = QPushButton("—")
        self.hide_button.setObjectName("windowButton")
        self.hide_button.setToolTip("Ocultar o AURIX na bandeja")
        self.hide_button.setAccessibleName("Ocultar AURIX")
        self.hide_button.clicked.connect(self.hide)
        header.addWidget(self.hide_button)

        self.exit_button = QPushButton("×")
        self.exit_button.setObjectName("exitButton")
        self.exit_button.setToolTip("Encerrar completamente")
        self.exit_button.setAccessibleName("Encerrar AURIX")
        self.exit_button.clicked.connect(self.exit_requested.emit)
        header.addWidget(self.exit_button)
        root.addWidget(self.top_bar)

        divider = QFrame()
        divider.setObjectName("topDivider")
        divider.setFixedHeight(1)
        root.addWidget(divider)

        # Sidebar and main assistant canvas.
        workspace = QHBoxLayout()
        workspace.setSpacing(12)

        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(174)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(13, 17, 13, 15)
        side.setSpacing(12)
        side_caption = QLabel("WORKSPACE")
        side_caption.setObjectName("sideCaption")
        side.addWidget(side_caption)

        active_item = QFrame()
        active_item.setObjectName("activeNavItem")
        active_layout = QHBoxLayout(active_item)
        active_layout.setContentsMargins(10, 10, 8, 10)
        active_layout.setSpacing(9)
        active_glyph = QLabel("◈")
        active_glyph.setObjectName("activeNavGlyph")
        active_layout.addWidget(active_glyph)
        active_text = QLabel("Assistente")
        active_text.setObjectName("activeNavText")
        active_layout.addWidget(active_text, 1)
        side.addWidget(active_item)

        side_setting = QPushButton("⚙  Configurações")
        side_setting.setObjectName("sideSetting")
        side_setting.setCursor(Qt.CursorShape.PointingHandCursor)
        side_setting.clicked.connect(self.settings_requested.emit)
        side.addWidget(side_setting)

        side.addSpacing(8)
        system_caption = QLabel("SISTEMA")
        system_caption.setObjectName("sideCaption")
        side.addWidget(system_caption)
        self.sidebar_core_state = QLabel("●  ONLINE")
        self.sidebar_core_state.setObjectName("sideSystemState")
        side.addWidget(self.sidebar_core_state)

        voice_card = QFrame()
        voice_card.setObjectName("sideInfoCard")
        voice_layout = QVBoxLayout(voice_card)
        voice_layout.setContentsMargins(11, 11, 11, 11)
        voice_layout.setSpacing(5)
        voice_caption = QLabel("MODO DE VOZ")
        voice_caption.setObjectName("sideInfoCaption")
        self.sidebar_voice_status = QLabel("DESATIVADO")
        self.sidebar_voice_status.setObjectName("sideInfoValue")
        self.sidebar_voice_hint = QLabel("Ative o Hey Jarvis quando quiser.")
        self.sidebar_voice_hint.setObjectName("sideInfoHint")
        self.sidebar_voice_hint.setWordWrap(True)
        voice_layout.addWidget(voice_caption)
        voice_layout.addWidget(self.sidebar_voice_status)
        voice_layout.addWidget(self.sidebar_voice_hint)
        side.addWidget(voice_card)
        side.addStretch(1)
        side_footer = QLabel("AURIX CORE\nCONTROLE LOCAL VALIDADO")
        side_footer.setObjectName("sideFooter")
        side.addWidget(side_footer)
        workspace.addWidget(sidebar)

        content = QWidget()
        main = QVBoxLayout(content)
        main.setContentsMargins(0, 0, 0, 0)
        main.setSpacing(10)

        hero_panel = QFrame()
        hero_panel.setObjectName("heroPanel")
        hero = QHBoxLayout(hero_panel)
        hero.setContentsMargins(18, 11, 19, 11)
        hero.setSpacing(17)
        self.core = CoreWidget()
        hero.addWidget(self.core, 0, Qt.AlignmentFlag.AlignVCenter)
        hero_copy = QVBoxLayout()
        hero_copy.setContentsMargins(0, 4, 0, 4)
        hero_copy.setSpacing(7)
        eyebrow = QLabel("SEU ESPAÇO DE INTELIGÊNCIA")
        eyebrow.setObjectName("eyebrow")
        hero_copy.addWidget(eyebrow)
        self.hero_title = QLabel("Em que posso ajudar?")
        self.hero_title.setObjectName("heroTitle")
        self.hero_title.setWordWrap(True)
        hero_copy.addWidget(self.hero_title)
        self.hero_description = QLabel(
            "Converse, peça uma ação ou dite uma tarefa. Eu explico o que consigo fazer "
            "e mostro o resultado nesta janela."
        )
        self.hero_description.setObjectName("heroDescription")
        self.hero_description.setWordWrap(True)
        self.hero_description.setMaximumWidth(510)
        hero_copy.addWidget(self.hero_description)
        chip_row = QHBoxLayout()
        chip_row.setSpacing(7)
        for caption in ("IA CONVERSACIONAL", "AÇÕES CONTROLADAS", "VOZ INTEGRADA"):
            chip = QLabel(caption)
            chip.setObjectName("capabilityChip")
            chip_row.addWidget(chip)
        chip_row.addStretch(1)
        hero_copy.addLayout(chip_row)
        self.engine_value = QLabel("CONFIGURE UM PROVEDOR EM AJUSTES PARA COMEÇAR")
        self.engine_value.setObjectName("engineLabel")
        hero_copy.addWidget(self.engine_value)
        hero.addLayout(hero_copy, 1)

        hero_mode = QFrame()
        hero_mode.setObjectName("heroMode")
        mode_layout = QVBoxLayout(hero_mode)
        mode_layout.setContentsMargins(12, 12, 12, 12)
        mode_layout.setSpacing(5)
        mode_caption = QLabel("AURIX / CORE")
        mode_caption.setObjectName("modeCaption")
        mode_value = QLabel("READY")
        mode_value.setObjectName("modeValue")
        mode_hint = QLabel("Desktop assistant")
        mode_hint.setObjectName("modeHint")
        mode_layout.addWidget(mode_caption)
        mode_layout.addWidget(mode_value)
        mode_layout.addWidget(mode_hint)
        mode_layout.addStretch(1)
        hero.addWidget(hero_mode, 0)
        main.addWidget(hero_panel)

        quick_header = QHBoxLayout()
        quick_title = QLabel("ACESSO RÁPIDO")
        quick_title.setObjectName("sectionTitle")
        quick_header.addWidget(quick_title)
        quick_header.addStretch(1)
        quick_hint = QLabel("COMANDOS DIRETOS")
        quick_hint.setObjectName("sectionHint")
        quick_header.addWidget(quick_hint)
        main.addLayout(quick_header)

        quick_actions = QHBoxLayout()
        quick_actions.setSpacing(8)
        for glyph, caption, request in (
            ("♫", "Spotify", "Abra o Spotify"),
            ("⌕", "Pesquisar na web", "Pesquise na web por assuntos atuais"),
            ("▤", "Downloads", "Abra minha pasta de downloads"),
        ):
            button = QPushButton(f"{glyph}   {caption}")
            button.setObjectName("quickButton")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(
                lambda checked=False, prompt=request: self.command_submitted.emit(prompt, False)
            )
            quick_actions.addWidget(button, 1)
            self._quick_buttons.append(button)
        main.addLayout(quick_actions)

        conversation_header = QHBoxLayout()
        conversation_title = QLabel("CONVERSA")
        conversation_title.setObjectName("sectionTitle")
        conversation_header.addWidget(conversation_title)
        conversation_header.addStretch(1)
        self.session_label = QLabel("0 MENSAGENS")
        self.session_label.setObjectName("sessionLabel")
        conversation_header.addWidget(self.session_label)
        main.addLayout(conversation_header)

        self.chat = QTextBrowser()
        self.chat.setObjectName("chatHistory")
        self.chat.setOpenExternalLinks(False)
        self.chat.setFrameShape(QFrame.Shape.NoFrame)
        self.chat.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.chat.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.chat.document().setMaximumBlockCount(500)
        self.chat.setMinimumHeight(150)
        main.addWidget(self.chat, 1)

        composer_frame = QFrame()
        composer_frame.setObjectName("composerFrame")
        composer = QHBoxLayout(composer_frame)
        composer.setContentsMargins(8, 7, 8, 7)
        composer.setSpacing(7)
        self.input_field = QLineEdit()
        self.input_field.setObjectName("commandInput")
        self.input_field.setPlaceholderText("Digite sua mensagem para a AURIX…")
        self.input_field.setClearButtonEnabled(True)
        self.input_field.returnPressed.connect(self._submit_typed)
        composer.addWidget(self.input_field, 1)

        self.voice_button = QPushButton("◉  FALAR")
        self.voice_button.setObjectName("listenButton")
        self.voice_button.setToolTip("Ditar um pedido agora, sem precisar dizer Hey Jarvis")
        self.voice_button.clicked.connect(self.listen_once_requested.emit)
        composer.addWidget(self.voice_button)

        self.wake_button = QPushButton("HEY JARVIS · OFF")
        self.wake_button.setObjectName("voiceButton")
        self.wake_button.setToolTip("Ativar ou pausar a palavra de ativação em segundo plano")
        self.wake_button.clicked.connect(self.voice_toggle_requested.emit)
        composer.addWidget(self.wake_button)

        self.send_button = QPushButton("ENVIAR  ↗")
        self.send_button.setObjectName("sendButton")
        self.send_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.send_button.clicked.connect(self._submit_typed)
        composer.addWidget(self.send_button)
        main.addWidget(composer_frame)

        footer_layout = QHBoxLayout()
        footer_text = QLabel("PRONTO PARA RECEBER SEU PEDIDO")
        footer_text.setObjectName("footer")
        shortcut = QLabel("CTRL  +  ALT  +  ESPAÇO")
        shortcut.setObjectName("footer")
        footer_layout.addWidget(footer_text)
        footer_layout.addStretch(1)
        footer_layout.addWidget(shortcut)
        main.addLayout(footer_layout)

        workspace.addWidget(content, 1)
        root.addLayout(workspace, 1)
        self.setCentralWidget(shell)
        self.top_bar.mousePressEvent = self._shell_mouse_press
        self.top_bar.mouseMoveEvent = self._shell_mouse_move
        self.top_bar.mouseReleaseEvent = self._shell_mouse_release

        self.setStyleSheet(
            """
            QWidget { color: #e9f3ff; font-family: "Segoe UI"; }
            QFrame#shell { background: #080d19; border: 1px solid #2a3b5b; border-radius: 21px; }
            QFrame#topBar { background: transparent; }
            QLabel { background: transparent; }
            QLabel#brandMark { background: transparent; }
            QLabel#brand { color: #eff7ff; font-size: 20px; font-weight: 800; letter-spacing: 5px; }
            QLabel#tagline { color: #7586a8; font-size: 9px; font-weight: 700; letter-spacing: 1.8px; }
            QFrame#topDivider { background: #1e2e49; border: 0; }
            QLabel#statusPill {
                color: #a5f0ee; background: #102a32; border: 1px solid #285768;
                border-radius: 10px; padding: 7px 12px; font-size: 10px; font-weight: 800; letter-spacing: 1px;
            }
            QLabel#statusPill[state="listening"] { color: #a9f8df; background: #102f2d; border-color: #32786d; }
            QLabel#statusPill[state="thinking"] { color: #d1c6ff; background: #211d3d; border-color: #594c8a; }
            QLabel#statusPill[state="warning"] { color: #ffd2a4; background: #352417; border-color: #765339; }
            QPushButton#windowButton, QPushButton#exitButton {
                min-width: 35px; max-width: 35px; min-height: 34px; max-height: 34px;
                color: #9aacc5; background: #111a2c; border: 1px solid #263653; border-radius: 10px;
                font-size: 15px; font-weight: 700;
            }
            QPushButton#windowButton:hover { color: #effaff; background: #1b3150; border-color: #5579a5; }
            QPushButton#exitButton:hover { color: #fff; background: #7d3545; border-color: #c25b70; }
            QFrame#sidebar { background: #0d1525; border: 1px solid #202d48; border-radius: 16px; }
            QLabel#sideCaption { color: #667895; font-size: 10px; font-weight: 800; letter-spacing: 1.6px; }
            QFrame#activeNavItem { background: #142641; border: 1px solid #2b5275; border-radius: 10px; }
            QLabel#activeNavGlyph { color: #79e9ef; font-size: 16px; }
            QLabel#activeNavText { color: #e5f5ff; font-size: 11px; font-weight: 700; }
            QPushButton#sideSetting {
                color: #9eacc6; background: transparent; border: 1px solid transparent;
                border-radius: 9px; padding: 10px 7px; text-align: left; font-size: 10px;
            }
            QPushButton#sideSetting:hover { color: #f0f6ff; background: #18243b; border-color: #293a59; }
            QLabel#sideSystemState { color: #7ce3d1; font-size: 11px; font-weight: 700; }
            QFrame#sideInfoCard { background: #111d31; border: 1px solid #273957; border-radius: 11px; }
            QLabel#sideInfoCaption { color: #7284a1; font-size: 9px; font-weight: 800; letter-spacing: 1px; }
            QLabel#sideInfoValue { color: #7be4ef; font-size: 10px; font-weight: 800; }
            QLabel#sideInfoHint { color: #8494ae; font-size: 9px; }
            QLabel#sideFooter { color: #62728e; font-size: 8px; font-weight: 700; letter-spacing: 1px; }
            QFrame#heroPanel {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #132943, stop:0.54 #17243d, stop:1 #211d40);
                border: 1px solid #314d70; border-radius: 17px;
            }
            QLabel#eyebrow { color: #87dce7; font-size: 9px; font-weight: 800; letter-spacing: 2px; }
            QLabel#heroTitle { color: #f3f7ff; font-size: 27px; font-weight: 700; letter-spacing: -0.6px; }
            QLabel#heroDescription { color: #b4c2d8; font-size: 12px; }
            QLabel#capabilityChip {
                color: #9dc8df; background: #182c48; border: 1px solid #355274;
                border-radius: 6px; padding: 5px 7px; font-size: 8px; font-weight: 800; letter-spacing: .6px;
            }
            QLabel#engineLabel { color: #839bb8; font-size: 9px; font-weight: 700; letter-spacing: .8px; }
            QFrame#heroMode { min-width: 112px; max-width: 112px; background: #111c32; border: 1px solid #3a4266; border-radius: 12px; }
            QLabel#modeCaption { color: #7f8cac; font-size: 8px; font-weight: 800; letter-spacing: 1px; }
            QLabel#modeValue { color: #a8e9ef; font-size: 19px; font-weight: 800; letter-spacing: 1px; }
            QLabel#modeHint { color: #8693ad; font-size: 9px; }
            QLabel#sectionTitle { color: #d5e4f7; font-size: 9px; font-weight: 800; letter-spacing: 1.8px; }
            QLabel#sectionHint, QLabel#sessionLabel { color: #7184a1; font-size: 8px; font-weight: 700; letter-spacing: 1px; }
            QPushButton#quickButton {
                color: #c3d4e9; background: #111d31; border: 1px solid #293b5a;
                border-radius: 9px; padding: 10px 12px; text-align: left; font-size: 10px; font-weight: 700;
            }
            QPushButton#quickButton:hover { color: #f2fbff; background: #1a304c; border-color: #5b87a7; }
            QPushButton#quickButton:disabled { color: #5e6e89; background: #0e1727; border-color: #202c43; }
            QTextBrowser#chatHistory {
                background: #0b1424; color: #e1ebfa; border: 1px solid #23334e;
                border-radius: 12px; padding: 9px; selection-background-color: #345d84;
                font-family: "Segoe UI"; font-size: 11px;
            }
            QScrollBar:vertical { background: #0c1728; width: 8px; margin: 5px 2px; }
            QScrollBar::handle:vertical { background: #334663; min-height: 28px; border-radius: 4px; }
            QScrollBar::handle:vertical:hover { background: #52749b; }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
            QFrame#composerFrame { background: #101a2c; border: 1px solid #33496b; border-radius: 12px; }
            QLineEdit#commandInput {
                min-height: 27px; background: transparent; color: #f0f6ff; border: 0;
                padding: 8px 10px; selection-background-color: #315c82; font-size: 11px;
            }
            QPushButton#listenButton {
                color: #062027; background: #82e7e8; border: 1px solid #b8ffff;
                border-radius: 8px; padding: 10px 12px; font-size: 10px; font-weight: 900;
            }
            QPushButton#listenButton:hover { background: #b0ffff; }
            QPushButton#listenButton:disabled { color: #5d7d83; background: #203744; border-color: #304d58; }
            QPushButton#voiceButton {
                color: #aabbd4; background: #17243a; border: 1px solid #3a4b68;
                border-radius: 8px; padding: 10px 10px; font-size: 8px; font-weight: 800;
            }
            QPushButton#voiceButton[enabled="true"] { color: #a8f6de; background: #12352f; border-color: #34786a; }
            QPushButton#sendButton {
                color: #f2f8ff; background: #304c77; border: 1px solid #6685b2;
                border-radius: 8px; padding: 10px 13px; font-size: 9px; font-weight: 800;
            }
            QPushButton#sendButton:hover { background: #416591; border-color: #91b6df; }
            QPushButton#sendButton:disabled { color: #73839c; background: #1a2940; border-color: #2a3b57; }
            QLabel#footer { color: #667995; font-size: 9px; font-weight: 700; letter-spacing: .8px; }
            """
        )
        self.set_status("Pronto para ajudar.")
        self.set_voice_enabled(False)
        self.append_message(
            "AURIX",
            "Olá. Sou a AURIX. Escreva seu pedido ou use FALAR para ditar. "
            "Vou mostrar o que consegui executar e explicar quando algo não estiver disponível.",
        )

    def _shell_mouse_press(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_position = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
        else:
            event.ignore()

    def _shell_mouse_move(self, event) -> None:
        if self._drag_position is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_position)
            event.accept()
        else:
            event.ignore()

    def _shell_mouse_release(self, event) -> None:
        self._drag_position = None
        event.accept()

    def show_hud(self) -> None:
        screen = QApplication.primaryScreen()
        if screen and not self.isVisible():
            area = screen.availableGeometry()
            self.move(area.center().x() - self.width() // 2, area.center().y() - self.height() // 2)
        self.show()
        self.raise_()
        self.activateWindow()
        self.input_field.setFocus()

    def set_status(self, text: str) -> None:
        self.status_label_text = str(text)
        lower = self.status_label_text.casefold()
        if any(word in lower for word in ("ouvindo", "ativado", "transcrevendo", "capturando")):
            state, label, mode, title = "listening", "●  OUVINDO", "listening", "Estou ouvindo você."
        elif any(word in lower for word in ("processando", "pensando", "baixando", "verificando modelo", "preparando ia", "modelo pronto")):
            state, label, mode, title = "thinking", "◌  PROCESSANDO", "thinking", "Estou trabalhando nisso."
        elif any(word in lower for word in ("erro", "falha", "não consegui", "nao consegui", "recusada", "não foi possível")):
            state, label, mode, title = "warning", "●  ATENÇÃO", "warning", "Preciso verificar algo."
        else:
            state, label, mode, title = "ready", "●  PRONTO", "idle", "Em que posso ajudar?"
        self.status_pill.setText(label)
        self.status_pill.setProperty("state", state)
        self.status_pill.style().unpolish(self.status_pill)
        self.status_pill.style().polish(self.status_pill)
        self.core.set_mode(mode)
        self.hero_title.setText(title)
        self.engine_value.setText(self.status_label_text.upper()[:110])
        self.sidebar_core_state.setText("●  " + ("ATIVO" if state != "warning" else "ATENÇÃO"))

    def set_response(self, text: str) -> None:
        self.append_message("AURIX", text)

    def append_message(self, speaker: str, text: str) -> None:
        safe_text = html.escape(str(text)).replace("\n", "<br>")
        is_user = speaker.casefold() == "você"
        bubble_color = "#1a2d48" if is_user else "#111f33"
        border_color = "#385b80" if is_user else "#2b3d5b"
        title_color = "#9adfe9" if is_user else "#af9dff"
        alignment = "right" if is_user else "left"
        label = "VOCÊ" if is_user else (speaker.upper() if speaker else "AURIX")
        timestamp = datetime.now().strftime("%H:%M")
        self.chat.append(
            f'<div style="margin:8px 3px 13px 3px; text-align:{alignment};">'
            f'<div style="color:{title_color}; font-size:9px; font-weight:800; letter-spacing:1px; margin-bottom:5px;">'
            f'{html.escape(label)} <span style="color:#7085a4; font-weight:400;">· {timestamp}</span></div>'
            f'<div style="display:inline-block; max-width:94%; background:{bubble_color}; border:1px solid {border_color}; '
            f'border-radius:12px; padding:10px 13px; color:#e0eafa; font-size:11px; line-height:1.55;">'
            f'{safe_text}</div></div>'
        )
        self._message_count += 1
        self.session_label.setText(f"{self._message_count:02d} MENSAGENS")
        bar = self.chat.verticalScrollBar()
        bar.setValue(bar.maximum())

    def set_voice_enabled(self, enabled: bool) -> None:
        self._voice_enabled = bool(enabled)
        self.wake_button.setText("HEY JARVIS · ON" if enabled else "HEY JARVIS · OFF")
        self.wake_button.setProperty("enabled", "true" if enabled else "false")
        self.wake_button.style().unpolish(self.wake_button)
        self.wake_button.style().polish(self.wake_button)
        self.wake_button.setToolTip(
            "Pausar a palavra de ativação em segundo plano"
            if enabled else "Ativar a palavra de ativação em segundo plano"
        )
        self.sidebar_voice_status.setText("ATIVO" if enabled else "DESATIVADO")
        self.sidebar_voice_hint.setText(
            "Hey Jarvis está habilitado." if enabled else "Ative o Hey Jarvis quando quiser."
        )

    def set_busy(self, busy: bool) -> None:
        self.send_button.setEnabled(not busy)
        self.input_field.setEnabled(not busy)
        self.voice_button.setEnabled(not busy)
        for button in self._quick_buttons:
            button.setEnabled(not busy)
        self.send_button.setText("AGUARDE…" if busy else "ENVIAR  ↗")
        if busy:
            self.set_status("Processando solicitação…")

    def _submit_typed(self) -> None:
        text = self.input_field.text().strip()
        if not text:
            return
        self.input_field.clear()
        self.command_submitted.emit(text, False)

    def permit_close(self) -> None:
        self._close_permitted = True

    def closeEvent(self, event) -> None:
        if self._close_permitted:
            event.accept()
            return
        event.ignore()
        self.exit_requested.emit()
