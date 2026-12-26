"""AI-assistenten: en liten panel som flyter ovanpå kartan. Samtalet förs i Claude-appen; panelen öppnar kopplingen dit, visar
vad som görs i planen och kan ångra det. Claude når planen bara medan panelen är öppen."""
from __future__ import annotations

import sys
import time
from pathlib import Path
from typing import Callable, Optional

from qgis.PyQt.QtCore import QEvent, QStandardPaths, Qt, QTimer, QUrl, pyqtSignal
from qgis.PyQt.QtGui import QDesktopServices
from qgis.PyQt.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QTextBrowser, QToolButton, QVBoxLayout

from ..core import claude_app, mcp_bundle
from ..core.ai_tools import PlanTools
from ..core.mcp_server import ToolServer
from ..core.undo import UndoHistory
from . import theme
from .richtext import esc, plain

WIDTH, HEIGHT, MARGIN = 320, 260, 14
PAUSE = 120  # sekunder utan anrop innan nästa ändring räknas som en ny omgång, som ångras för sig
WAITING = "Inte ansluten till Claude."
CONNECTING = "Kopplar upp …"
CONNECT_MS = 20000  # så länge får Claude-appen på sig att starta
NO_ANSWER = ("Claude svarade inte. Är tillägget installerat? Klicka annars på Installera. Är det redan gjort: avsluta Claude-appen "
             "helt och klicka på Koppla upp igen.")
NOT_FOUND = "Claude-appen hittades inte. Finns den inte på datorn hämtar du den från claude.com/download."
HELP = ("Skriv i Claude-appen vad som ska ritas, till exempel \"Läs planen i QGIS och lägg prickmark 4,5 meter från gränsen på den "
        "markerade ytan\". Klicka först på pennan. Första gången: klicka på Installera. Sedan räcker det med Koppla upp.")
PRIVACY = "Planens ytor och bestämmelser, även hjälplagren, skickas till Claude när Claude läser planen."
OTHER_VERSION = "Tillägget i Claude behöver uppdateras. Klicka på Installera."
MANUAL = ("Kommer ingen fråga? Öppna Inställningar, Tillägg (Settings, Extensions) i Claude-appen och dra dit filen {name}, som "
          "ligger i Hämtade filer. Eller välj Avancerade inställningar, Installera tillägg.")
ACTIVITY = {"las_planen": "Läste planen", "sok_bestammelse": "Sökte i katalogen", "rita": "Ritade",
            "rita_indragen": "Ritade med avstånd till gränsen", "fyll_resten": "Fyllde resten",
            "tilldela": "Tilldelade en bestämmelse", "ta_bort": "Tog bort en egen yta", "kontrollera": "Kontrollerade planen"}


class AssistantPanel(QFrame):
    connected = pyqtSignal(bool)  # Claude är ansluten: knappen i verktygsfältet byter färg

    def __init__(self, canvas, tools: PlanTools, history: UndoHistory, plan_key: Callable[[], Optional[str]],
                 undo: Callable[[], bool], channel: str = ""):
        super().__init__(canvas)
        self._canvas, self._history, self._plan_key, self._undo = canvas, history, plan_key, undo
        self._round: tuple = (None, 0, 0)  # plan, antal ångrasteg före omgången och efter det senaste anropet
        self._last_call = 0.0
        self._warned = False
        self.setObjectName("DetaljplanAssistantPanel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setAutoFillBackground(True)
        self.setStyleSheet("#DetaljplanAssistantPanel { background-color: palette(window); "
                           "border: 1px solid rgba(0, 0, 0, 90); border-radius: 6px; }")
        self.setCursor(Qt.CursorShape.ArrowCursor)  # annars ärvs kartans hand eller hårkors
        self.close_button = QToolButton()
        self.close_button.setText("✕")
        self.close_button.setAutoRaise(True)
        self.close_button.setToolTip("Stäng panelen och kopplingen till Claude.")
        self.close_button.clicked.connect(lambda _checked=False: self.stop())
        top = QHBoxLayout()
        top.addWidget(QLabel("<b>AI-assistent</b>"), 1)
        top.addWidget(self.close_button)
        self.status = plain(QLabel())
        self.status.setWordWrap(True)
        self.lamp = QLabel("●")  # grön när Claude är ansluten; texten bredvid säger samma sak
        font = self.lamp.font()
        font.setPointSizeF(font.pointSizeF() * 1.5)
        self.lamp.setFont(font)
        self.lamp.setFixedHeight(self.status.fontMetrics().height())  # i höjd med textens första rad
        state = QHBoxLayout()
        state.addWidget(self.lamp, 0, Qt.AlignmentFlag.AlignTop)
        state.addWidget(self.status, 1)
        self.log = QTextBrowser()
        self.log.setOpenLinks(False)
        self.log.viewport().setCursor(Qt.CursorShape.ArrowCursor)
        self.connect_button = QPushButton("Koppla upp")
        self.connect_button.setToolTip("Startar Claude-appen. Den ansluter sedan själv om tillägget är installerat.")
        self.connect_button.clicked.connect(lambda _checked=False: self.connect_up())
        self.install_button = QPushButton("Installera")
        self.install_button.setToolTip("Installerar tillägget i Claude-appen. Filen läggs i Hämtade filer. Behövs en gång, och igen "
                                       "när panelen ber om det.")
        self.install_button.clicked.connect(lambda _checked=False: self.install())
        self.undo_button = QPushButton()
        self.undo_button.setToolTip("Tar tillbaka det Claude gjort i den senaste omgången. Knappen Ångra i verktygsfältet tar ett "
                                    "steg i taget.")
        self.undo_button.clicked.connect(lambda _checked=False: self.undo_round())
        bottom = QHBoxLayout()
        bottom.addWidget(self.connect_button)
        bottom.addWidget(self.install_button)
        bottom.addStretch(1)
        bottom.addWidget(self.undo_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 10)
        layout.addLayout(top)
        layout.addLayout(state)
        layout.addWidget(self.log, 1)
        layout.addLayout(bottom)
        self._outdated = False  # tillägget i Claude är en annan version
        self._patience = QTimer(self)
        self._patience.setSingleShot(True)
        self._patience.setInterval(CONNECT_MS)
        self._patience.timeout.connect(self._no_answer)
        self._note(HELP)
        self._note(PRIVACY)

        self.server = ToolServer(tools, channel, self)
        self.server.present.connect(self._show_presence)
        self.server.starting.connect(self._before_call)
        self.server.done.connect(self._after_call)
        history.changed.connect(self._refresh)
        canvas.installEventFilter(self)
        self.hide()
        self._refresh()

    # -- kopplingen ---------------------------------------------------------------------------
    def start(self) -> None:
        problem = self.server.open()
        self._set_status(problem or WAITING, "error" if problem else "muted")
        self.show()
        self.reposition()

    def stop(self) -> None:
        self.server.close()
        self._set_status(WAITING, "muted")
        self.hide()

    def connect_up(self) -> None:
        problem = self.server.open()
        if problem:
            self._set_status(problem, "error")
        elif not claude_app.start():
            self._note(NOT_FOUND, "warning")
        else:
            self._set_status(CONNECTING, "muted")
            self._patience.start()

    def _no_answer(self) -> None:
        self._set_status(WAITING, "muted")
        self._note(NO_ANSWER, "warning")

    def install(self) -> None:
        folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
        try:
            Path(folder).mkdir(parents=True, exist_ok=True)
            bundle = mcp_bundle.build(Path(folder))
        except OSError as exc:
            self._note(f"Tillägget kunde inte skapas: {exc}", "error")
            return
        if sys.platform == "win32":
            opened = claude_app.open_bundle(bundle)
        else:
            opened = QDesktopServices.openUrl(QUrl.fromLocalFile(str(bundle)))
        if opened:
            self._note("Claude-appen öppnas. Frågar den om Rita Detaljplan ska installeras: svara ja.")
        else:
            self._note(NOT_FOUND, "warning")
        self._note(MANUAL.format(name=bundle.name))

    def _show_presence(self, client: str, other_version: bool) -> None:
        self._check_version(other_version)
        self._set_status(f"{client} är ansluten." if client else WAITING, "good" if client else "muted")

    def _check_version(self, other_version: bool) -> None:
        self._outdated = other_version
        if other_version and not self._warned:
            self._warned = True
            self._note(OTHER_VERSION, "warning")

    def _before_call(self) -> None:
        self._history.flush()
        plan = self._plan_key()
        steps = self._steps(plan)
        if (plan, steps) != (self._round[0], self._round[2]) or time.monotonic() - self._last_call > PAUSE:
            self._round = (plan, steps, steps)  # användaren har gjort något emellan, sparat eller bytt plan: en ny omgång

    def _after_call(self, client: str, tool: str, failed: bool, other_version: bool) -> None:
        self._history.flush()
        self._last_call = time.monotonic()
        self._round = (*self._round[:2], self._steps(self._round[0]))
        clock = time.strftime("%H:%M")
        self._check_version(other_version)
        self._set_status(f"{client} är ansluten. Senast {clock}.", "good")
        text = ACTIVITY.get(tool, "Okänt verktyg")
        self._note(f"{clock}  {text}{': gick inte' if failed else ''}", "warning" if failed else "muted")
        self._refresh()

    # -- ångra omgången -------------------------------------------------------------------------
    def _steps(self, plan) -> int:
        return len(self._history._undo.get(plan, []))

    def _undoable(self) -> int:
        """Antalet steg i omgången, om det senaste i planen är Claudes. Annars 0: då skulle användarens egna steg ångras."""
        plan, before, after = self._round
        return after - before if plan is not None and plan == self._plan_key() and self._steps(plan) == after else 0

    def undo_round(self) -> None:
        plan, before, _ = self._round
        for _ in range(self._undoable()):
            if not self._undo():
                break
        self._round = (plan, before, self._steps(plan))
        self._note("Ångrat i kartan. Säg till Claude att läsa planen igen.")
        self._refresh()

    def _refresh(self) -> None:
        count = self._undoable()
        self.undo_button.setEnabled(count > 0)
        self.undo_button.setText("Ångra" if not count else f"Ångra {count} ändring{'ar' if count > 1 else ''}")

    # -- rutan --------------------------------------------------------------------------------
    def _set_status(self, text: str, kind: str) -> None:
        self.status.setText(text)
        for label in (self.status, self.lamp):
            label.setStyleSheet(theme.text_style(kind))
        connected = kind == "good"
        if text != CONNECTING:
            self._patience.stop()
        self.connect_button.setVisible(not connected)
        self.connect_button.setEnabled(text != CONNECTING)
        self.install_button.setVisible(not connected or self._outdated)
        self.connected.emit(connected)

    def _note(self, text: str, kind: str = "muted") -> None:
        self.log.append(f'<span style="{theme.text_style(kind)}">{esc(text)}</span>')

    def reposition(self) -> None:
        width = min(WIDTH, max(self._canvas.width() - 2 * MARGIN, 0))
        height = min(HEIGHT, max(self._canvas.height() - 2 * MARGIN, 0))
        self.setGeometry(self._canvas.width() - width - MARGIN, MARGIN, width, height)
        self.raise_()

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 - Qt-namn
        if obj is self._canvas and event.type() == QEvent.Type.Resize:
            self.reposition()
        return False

    # klick och rullning i rutan ska inte nå kartan under den
    def mousePressEvent(self, event):  # noqa: N802 - Qt-namn
        event.accept()

    mouseReleaseEvent = mouseMoveEvent = mouseDoubleClickEvent = wheelEvent = mousePressEvent

    def close_down(self) -> None:
        """När pluginet stängs av: stäng kopplingen och släpp kartduken."""
        self.server.close()
        self._history.changed.disconnect(self._refresh)
        self._canvas.removeEventFilter(self)
