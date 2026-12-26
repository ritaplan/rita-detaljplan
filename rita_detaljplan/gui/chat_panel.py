"""AI-assistenten (prototyp): en chattruta som flyter ovanpå kartan, till höger, som verktygsraden i nederkant gör.

Rutan visar bara text. Det som ritas görs av ``core.ai_client`` och ``core.ai_tools``."""
from __future__ import annotations

from typing import Callable, Optional

from qgis.PyQt.QtCore import QEvent, Qt
from qgis.PyQt.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFrame, QHBoxLayout, QLabel, QPlainTextEdit,
                                 QPushButton, QTextBrowser, QToolButton, QVBoxLayout)

from ..core import ai_client, settings
from ..core.ai_tools import PlanTools
from ..core.undo import UndoHistory
from . import theme
from .richtext import esc, plain

WIDTH, HEIGHT, MARGIN = 360, 460, 14
INTRO = ("Beskriv vad du vill rita, till exempel: \"Dela kvarteret i bostäder och en lokalgata på 8 meter längs norra "
         "gränsen\" eller \"Lägg prickmark 4,5 meter från gränsen på den markerade ytan\".")
PRIVACY = ("Det du skriver och planens ytor, koordinater och bestämmelser (även hjälplagren) skickas till Anthropic, som driver "
           "Claude, när du trycker på Skicka. Använd inte assistenten för uppgifter som inte får lämna kommunen. Varje fråga "
           "kostar pengar på nyckelns konto.")
KEY_HELP = ("Skapa en nyckel på platform.claude.com. Spara den i QGIS under Inställningar → Alternativ → Autentisering, som "
            "Grundläggande autentisering med nyckeln i fältet Lösenord. Välj den sedan här. Ett vanligt Claude-abonnemang "
            "räcker inte: nyckeln betalas för sig.")


class KeyDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("AI-assistentens inställningar")
        self.setMinimumWidth(460)
        layout = QVBoxLayout(self)
        for text in (PRIVACY, KEY_HELP):
            label = plain(QLabel(text))
            label.setWordWrap(True)
            layout.addWidget(label)
        self.combo = QComboBox()
        self.combo.addItem("(ingen vald)", "")
        for cid, name in settings.auth_configs():
            self.combo.addItem(f"{name} ({cid})", cid)
        self.combo.setCurrentIndex(max(0, self.combo.findData(settings.ai_authcfg())))
        layout.addWidget(self.combo)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def accept(self):
        settings.set_ai_authcfg(self.combo.currentData() or "")
        super().accept()


class ChatPanel(QFrame):
    def __init__(self, canvas, tools: PlanTools, history: UndoHistory, plan_key: Callable[[], Optional[str]],
                 undo: Callable[[], bool], url: str = ai_client.URL, key: Optional[Callable[[], str]] = None):
        super().__init__(canvas)
        self._canvas, self._history, self._plan_key, self._undo = canvas, history, plan_key, undo
        self._steps_before: tuple = (None, 0)
        self._key = key or (lambda: ai_client.read_key(settings.ai_authcfg()))
        self.setObjectName("DetaljplanChatPanel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setAutoFillBackground(True)
        self.setStyleSheet("#DetaljplanChatPanel { background-color: palette(window); border: 1px solid rgba(0, 0, 0, 90);"
                           " border-radius: 6px; }")

        title = QLabel("<b>AI-assistent</b> · prototyp")
        self.settings_button = self._tool_button("Inställningar", self.open_settings)
        self.close_button = self._tool_button("✕", self.hide)
        self.close_button.setToolTip("Stäng rutan. Samtalet finns kvar.")
        top = QHBoxLayout()
        top.addWidget(title, 1)
        top.addWidget(self.settings_button)
        top.addWidget(self.close_button)

        self.log = QTextBrowser()
        self.log.setOpenLinks(False)
        self.status = theme.mute(plain(QLabel()))
        self.input = QPlainTextEdit()
        self.input.setPlaceholderText("Vad ska ritas? Enter skickar, Skift+Enter ger ny rad.")
        self.input.setFixedHeight(64)
        self.input.installEventFilter(self)
        self.undo_button = QPushButton("Ångra svaret")
        self.undo_button.setToolTip("Tar tillbaka allt som ritats och tilldelats sedan du skickade din senaste fråga.")
        self.undo_button.clicked.connect(lambda _checked=False: self.undo_answer())
        self.send_button = QPushButton("Skicka")
        self.send_button.clicked.connect(lambda _checked=False: self.send_or_stop())
        bottom = QHBoxLayout()
        bottom.addWidget(self.undo_button)
        bottom.addStretch(1)
        bottom.addWidget(self.send_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 10)
        layout.addLayout(top)
        layout.addWidget(self.log, 1)
        layout.addWidget(self.status)
        layout.addWidget(self.input)
        layout.addLayout(bottom)

        self.conversation = ai_client.Conversation(tools, self._key, url, self)
        self.conversation.said.connect(lambda text: self._write("Claude", text))
        self.conversation.working.connect(lambda text: self.status.setText(text + " …"))
        self.conversation.ended.connect(self._ended)
        history.changed.connect(self._refresh)
        self._note(INTRO)
        canvas.installEventFilter(self)
        self.hide()
        self.reposition()
        self._refresh()

    def _tool_button(self, text: str, callback) -> QToolButton:
        button = QToolButton()
        button.setText(text)
        button.setAutoRaise(True)
        button.clicked.connect(lambda _checked=False: callback())
        return button

    # -- samtalet -----------------------------------------------------------------------------
    def _write(self, who: str, text: str) -> None:
        self.log.append(f"<p><b>{esc(who)}</b><br>{esc(text).replace(chr(10), '<br>')}</p>")

    def _note(self, text: str, kind: str = "muted") -> None:
        self.log.append(f'<p><span style="{theme.text_style(kind)}">{esc(text)}</span></p>')

    def send_or_stop(self) -> None:
        if self.conversation.busy:
            self.conversation.stop()
            return
        text = self.input.toPlainText().strip()
        if not text:
            return
        if not self._key():
            self._note("Välj en API-nyckel under Inställningar först.", "warning")
            return
        self._history.flush()
        plan = self._plan_key()
        self._steps_before = (plan, self._steps(plan))
        self.input.clear()
        self._write("Du", text)
        self.conversation.ask(text)
        self._refresh()

    def _ended(self, problem: str) -> None:
        self._history.flush()
        self.status.clear()
        if problem:
            self._note(problem, "warning")
        self._refresh()

    def open_settings(self) -> None:
        KeyDialog(self.window()).exec()

    # -- ångra hela svaret ----------------------------------------------------------------------
    def _steps(self, plan) -> int:
        return len(self._history._undo.get(plan, []))

    def _can_undo_answer(self) -> bool:
        plan, before = self._steps_before
        return not self.conversation.busy and plan is not None and plan == self._plan_key() and self._steps(plan) > before

    def undo_answer(self) -> None:
        plan, before = self._steps_before
        while self._can_undo_answer() and self._undo():
            pass
        if self._steps(plan) <= before:
            self._note("Svaret är ångrat i kartan.")
        self._refresh()

    def _refresh(self) -> None:
        self.send_button.setText("Stoppa" if self.conversation.busy else "Skicka")
        self.undo_button.setEnabled(self._can_undo_answer())

    # -- rutan --------------------------------------------------------------------------------
    def reposition(self) -> None:
        width = min(WIDTH, max(self._canvas.width() - 2 * MARGIN, 0))
        height = min(HEIGHT, max(self._canvas.height() - 2 * MARGIN, 0))
        self.setGeometry(self._canvas.width() - width - MARGIN, MARGIN, width, height)
        self.raise_()

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 - Qt-namn
        if obj is self._canvas and event.type() == QEvent.Type.Resize:
            self.reposition()
        elif obj is self.input and event.type() == QEvent.Type.KeyPress \
                and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) \
                and not event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            if not self.conversation.busy:
                self.send_or_stop()
            return True
        return False

    # klick och rullning i rutan ska inte nå kartan under den
    def mousePressEvent(self, event):  # noqa: N802 - Qt-namn
        event.accept()

    mouseReleaseEvent = mouseMoveEvent = mouseDoubleClickEvent = wheelEvent = mousePressEvent

    def close_down(self) -> None:
        """När pluginet stängs av: avbryt en pågående fråga och släpp kartduken."""
        self.conversation.blockSignals(True)
        self.conversation.stop()
        self._history.changed.disconnect(self._refresh)
        self._canvas.removeEventFilter(self)
