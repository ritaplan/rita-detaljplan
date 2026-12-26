"""AI-assistenten: en liten panel som flyter ovanpå kartan. Samtalet förs i Claude-appen; panelen öppnar kopplingen dit, visar
vad som görs i planen och kan ångra och göra om det. Claude når planen bara medan panelen är öppen."""
from __future__ import annotations

import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Hashable, Optional

from qgis.PyQt.QtCore import QEvent, QRect, QSize, QStandardPaths, Qt, QTimer, QUrl, pyqtSignal
from qgis.PyQt.QtGui import QBrush, QColor, QDesktopServices, QFont, QFontMetrics, QGuiApplication, QIcon, QPainter, QPalette
from qgis.PyQt.QtWidgets import (QAbstractItemView, QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QStyle,
                                 QStyledItemDelegate, QToolButton, QVBoxLayout, QWidget)

from ..core import claude_app, mcp_bundle
from ..core.ai_tools import PlanTools
from ..core.mcp_server import ToolServer
from ..core.undo import Step, UndoHistory
from . import theme
from .richtext import plain

WIDTH, HEIGHT, MARGIN = 340, 340, 14
LAMP, SCROLL_WIDTH = 8, 8
PAD, TIME_WIDTH = 8, 42  # luft runt texten i en rad, och bredden för klockslaget
CLOCK = Qt.ItemDataRole.UserRole
OPACITY = 0.88  # kartan skymtar igenom, men texten går att läsa
STYLE = """
#DetaljplanAssistantPanel { background-color: BACKGROUND; border: 1px solid rgba(128, 128, 128, 110); border-radius: 10px; }
#DetaljplanAssistantPanel QListWidget { border: none; background: transparent; }
#DetaljplanAssistantPanel QToolButton { border: none; border-radius: 6px; padding: 4px; }
#DetaljplanAssistantPanel QToolButton:hover { background-color: rgba(128, 128, 128, 50); }
#DetaljplanAssistantPanel QToolButton:pressed { background-color: rgba(128, 128, 128, 90); }
#DetaljplanAssistantPanel QScrollBar:vertical { width: 8px; background: transparent; margin: 0; }
#DetaljplanAssistantPanel QScrollBar::handle:vertical { background: rgba(128, 128, 128, 120); border-radius: 4px; min-height: 24px; }
#DetaljplanAssistantPanel QScrollBar::add-line:vertical, #DetaljplanAssistantPanel QScrollBar::sub-line:vertical { height: 0; }
#DetaljplanAssistantPanel QScrollBar::add-page:vertical, #DetaljplanAssistantPanel QScrollBar::sub-page:vertical { background: none; }
#AssistantLine { background-color: rgba(128, 128, 128, 70); }
"""
ICONS = Path(__file__).resolve().parent.parent / "icons"
CONNECTED = "Ansluten"
WAITING = "Inte ansluten"
CONNECTING = "Kopplar upp …"
CONNECT_TIP = "Koppla upp: startar Claude-appen. Den ansluter sedan själv om tillägget är installerat."
CONNECT_MS = 20000  # så länge får Claude-appen på sig att starta
NO_ANSWER = ("Claude svarade inte. Är tillägget installerat? Klicka annars på Installera (pilen). Är det redan gjort: avsluta "
             "Claude-appen helt och klicka på Koppla upp (kontakten) igen.")
NOT_FOUND = "Claude-appen hittades inte. Finns den inte på datorn hämtar du den från claude.com/download."
HELP = ("Skriv i Claude-appen vad som ska ritas, till exempel \"Läs planen i QGIS och lägg prickmark 4,5 meter från gränsen på den "
        "markerade ytan\". Klicka först på pennan. Första gången: klicka på Installera (pilen). Sedan "
        "räcker det med Koppla upp (kontakten).")
PRIVACY = "Planens ytor och bestämmelser, även hjälplagren, skickas till Claude när Claude läser planen."
OTHER_VERSION = "Tillägget i Claude behöver uppdateras. Klicka på Installera (pilen)."
MANUAL = ("Kommer ingen fråga? Öppna Inställningar, Tillägg (Settings, Extensions) i Claude-appen och dra dit filen {name}, som "
          "ligger i Hämtade filer. Eller välj Avancerade inställningar, Installera tillägg.")
ACTIVITY = {"las_planen": "Läste planen", "sok_bestammelse": "Sökte i katalogen", "rita": "Ritade",
            "rita_indragen": "Ritade med avstånd till gränsen", "fyll_resten": "Fyllde resten",
            "tilldela": "Tilldelade en bestämmelse", "ta_bort": "Tog bort en egen yta", "kontrollera": "Kontrollerade planen"}

CHANGE_TIP = "Klicka för att markera. Ändringar som bygger på varandra markeras tillsammans."
UNDO_TIP = "Ångra den senaste ändringen. Markera en ändring i listan för att ångra den och de som gjorts efter den."
REDO_TIP = "Gör om det som ångrades senast. Markera en överstruken ändring i listan för att göra om allt till och med den."
TELL_CLAUDE = "Claude ser inte att du ångrat eller gjort om. Säg till Claude att läsa planen igen."


@dataclass(eq=False)
class Change:
    """En rad i listan som hör till ett steg i planens ångrahistorik."""
    item: QListWidgetItem
    plan: Hashable
    step: Step
    undone: bool = False


class RowDelegate(QStyledItemDelegate):
    """Ritar en rad: klockslaget smått till vänster, texten till höger och en rundad bakgrund när raden är markerad."""

    def _layout(self, option, index) -> tuple[QFont, QRect]:
        # rullningslisten räknas alltid bort, så att raderna inte bryts om när den dyker upp
        width = option.widget.width() - SCROLL_WIDTH if option.widget is not None else WIDTH
        font = index.data(Qt.ItemDataRole.FontRole) or option.font
        left = PAD + (TIME_WIDTH if index.data(CLOCK) else 0)
        room = QRect(0, 0, max(width - left - PAD, 40), 10000)
        text = QFontMetrics(font).boundingRect(room, Qt.TextFlag.TextWordWrap, index.data())
        return font, QRect(left, PAD // 2 + 1, room.width(), text.height())

    def sizeHint(self, option, index) -> QSize:  # noqa: N802 - Qt-namn
        _font, area = self._layout(option, index)
        return QSize(area.right() + PAD, area.height() + PAD + 2)

    def paint(self, painter, option, index) -> None:
        font, area = self._layout(option, index)
        area.translate(option.rect.topLeft())
        selectable = bool(index.flags() & Qt.ItemFlag.ItemIsSelectable)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        follows = index.data(Qt.ItemDataRole.BackgroundRole)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        fill = QColor(option.palette.color(QPalette.ColorRole.Highlight))
        fill.setAlpha(100 if selected else 50 if follows is not None and follows.style() != Qt.BrushStyle.NoBrush else
                      25 if selectable and option.state & QStyle.StateFlag.State_MouseOver else 0)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill)
        painter.drawRoundedRect(option.rect.adjusted(1, 1, -1, -1), 6, 6)
        clock = index.data(CLOCK)
        if clock:
            small = _smaller(option.font)
            painter.setFont(small)
            painter.setPen(QColor(theme.colour("muted")))
            top = area.top() + QFontMetrics(font).ascent() - QFontMetrics(small).ascent()  # samma grundlinje som texten
            painter.drawText(QRect(option.rect.left() + PAD, top, TIME_WIDTH, area.height()), Qt.AlignmentFlag.AlignTop, clock)
        colour = index.data(Qt.ItemDataRole.ForegroundRole)
        painter.setFont(font)
        painter.setPen(colour.color() if colour is not None and colour.style() != Qt.BrushStyle.NoBrush
                       else option.palette.color(QPalette.ColorRole.Text))
        painter.drawText(area, Qt.TextFlag.TextWordWrap, index.data())
        painter.restore()


def _smaller(font: QFont) -> QFont:
    small = QFont(font)
    small.setBold(False)
    if font.pointSizeF() > 0:
        small.setPointSizeF(font.pointSizeF() * 0.88)
    return small


def _place(steps: list, step: Step) -> int:
    """Stegets plats i listan, eller -1. Jämför själva steget: två steg kan ha samma innehåll."""
    return next((i for i, other in enumerate(steps) if other is step), -1)


class AssistantPanel(QFrame):
    connected = pyqtSignal(bool)  # Claude är ansluten: knappen i verktygsfältet byter färg

    def __init__(self, canvas, tools: PlanTools, history: UndoHistory, plan_key: Callable[[], Optional[str]],
                 undo: Callable[[], bool], redo: Callable[[], bool], channel: str = ""):
        super().__init__(canvas)
        self._canvas, self._history, self._plan_key, self._undo, self._redo = canvas, history, plan_key, undo, redo
        self._tools = tools
        self._changes: list[Change] = []
        self._seen: list[Step] = []  # steg som redan står i listan, eller som gjordes innan panelen fanns
        self._calling = False  # ett verktyg körs: ändringarna är Claudes
        self._told = False
        self._warned = False
        self.setObjectName("DetaljplanAssistantPanel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._set_background()
        self.setCursor(Qt.CursorShape.ArrowCursor)  # annars ärvs kartans hand eller hårkors
        self.close_button = QToolButton()
        self.close_button.setText("✕")
        self.close_button.setAutoRaise(True)
        self.close_button.setToolTip("Stäng panelen och kopplingen till Claude.")
        self.close_button.clicked.connect(lambda _checked=False: self.stop())
        self.minimize_button = QToolButton()
        self.minimize_button.clicked.connect(lambda _checked=False: self.minimize(not self.minimized))
        self.stars = QLabel()  # samma stjärnor som knappen i verktygsfältet, gröna när Claude är ansluten
        title = QLabel("AI-assistent")
        font = title.font()
        font.setBold(True)
        if font.pointSizeF() > 0:
            font.setPointSizeF(font.pointSizeF() * 1.15)
        title.setFont(font)
        self.status = plain(QLabel())
        self.lamp = QLabel()  # en rund punkt, grön när Claude är ansluten; texten bredvid säger samma sak
        self.lamp.setFixedSize(LAMP, LAMP)
        top = QHBoxLayout()
        top.setSpacing(6)
        top.addWidget(self.stars)
        top.addWidget(title)
        top.addSpacing(6)
        top.addWidget(self.lamp)
        top.addWidget(self.status, 1)
        top.addWidget(self.minimize_button)
        top.addWidget(self.close_button)
        self.log = QListWidget()
        self.log.setItemDelegate(RowDelegate(self.log))
        self.log.setMouseTracking(True)
        self.log.setWordWrap(True)
        self.log.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.log.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.log.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.log.viewport().setCursor(Qt.CursorShape.ArrowCursor)
        self.log.itemSelectionChanged.connect(self._refresh)
        self.connect_button = self._button("connect.svg", "Koppla upp", self.connect_up)
        self.install_button = self._button("install.svg", "Installera", self.install)
        self.install_button.setToolTip("Installera tillägget i Claude-appen. Filen läggs i Hämtade filer. Behövs en gång, och igen "
                                       "när panelen ber om det.")
        self.undo_button = self._button("undo.svg", "Ångra", self.undo)
        self.redo_button = self._button("redo.svg", "Gör om", self.redo)
        bottom = QHBoxLayout()
        bottom.addWidget(self.connect_button)
        bottom.addWidget(self.install_button)
        bottom.addStretch(1)
        bottom.addWidget(self.undo_button)
        bottom.addWidget(self.redo_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 10, 8)
        layout.setSpacing(8)
        layout.addLayout(top)
        self.body = QWidget()  # allt som göms när panelen minimeras
        inner = QVBoxLayout(self.body)
        inner.setContentsMargins(0, 0, 0, 0)
        inner.setSpacing(8)
        inner.addWidget(self._line())
        inner.addWidget(self.log, 1)
        inner.addWidget(self._line())
        inner.addLayout(bottom)
        layout.addWidget(self.body, 1)
        self.minimized = False
        self.minimize(False)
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
        history.flush()
        self._seen = [step for steps in self._steps(plan_key()) for step in steps]
        history.changed.connect(self._history_changed)
        canvas.installEventFilter(self)
        self.hide()
        self._refresh()

    @staticmethod
    def _line() -> QFrame:
        line = QFrame()
        line.setObjectName("AssistantLine")
        line.setFixedHeight(1)
        return line

    def minimize(self, small: bool) -> None:
        """Gömmer allt utom rubriken, eller tar fram det igen. Kopplingen till Claude är öppen hela tiden."""
        self.minimized = small
        self.body.setVisible(not small)
        self.minimize_button.setText("▢" if small else "–")
        name = "Visa hela panelen" if small else "Minimera"
        self.minimize_button.setAccessibleName(name)
        self.minimize_button.setToolTip(f"{name}." if small else "Minimera panelen. Claude är fortfarande ansluten.")
        self.reposition()

    def _button(self, icon: str, name: str, action: Callable[[], None]) -> QToolButton:
        button = QToolButton()
        button.setIcon(QIcon(str(ICONS / icon)))
        button.setIconSize(QSize(22, 22))
        button.setAccessibleName(name)
        button.clicked.connect(lambda _checked=False: action())
        return button

    # -- kopplingen ---------------------------------------------------------------------------
    def start(self) -> None:
        self._set_background()  # temat kan ha bytts
        self._set_status(WAITING, "muted")
        self._open()
        self._refresh()  # planen kan ha sparats eller bytts medan panelen var stängd
        self.show()
        self.reposition()

    def stop(self) -> None:
        self.server.close()
        self._set_status(WAITING, "muted")
        self.hide()

    def connect_up(self) -> None:
        if not self._open():
            return
        if not claude_app.start():
            self._note(NOT_FOUND, "warning")
        else:
            self._set_status(CONNECTING, "muted")
            self._patience.start()

    def _open(self) -> bool:
        problem = self.server.open()
        if problem:
            self._set_status(WAITING, "error", problem)
            self._note(problem, "error")
        return not problem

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
        if client:
            self._set_status(CONNECTED, "good", f"{client} är ansluten.")
        else:
            self._set_status(WAITING, "muted")

    def _check_version(self, other_version: bool) -> None:
        if other_version and not self._warned:
            self._warned = True
            self._note(OTHER_VERSION, "warning")

    def _before_call(self) -> None:
        self._history.flush()  # det användaren gjort sedan sist blir ett eget steg
        self._calling = True

    def _after_call(self, client: str, tool: str, failed: bool, other_version: bool) -> None:
        self._history.flush()
        self._calling = False
        clock = time.strftime("%H:%M")
        self._check_version(other_version)
        self._set_status(CONNECTED, "good", f"{client} är ansluten.")
        text = ACTIVITY.get(tool, "Okänt verktyg") + ": gick inte" if failed else self._tools.did or ACTIVITY.get(tool, "")
        if not self._add_new_changes(text):
            self._note(text, "warning" if failed else "muted", clock)
        self._refresh()

    # -- ändringarna i listan -------------------------------------------------------------------
    def _steps(self, plan) -> tuple[list, list]:
        """Planens steg som går att ångra och göra om. Det som står sist i listorna är närmast på tur."""
        return self._history._undo.get(plan, []), self._history._redo.get(plan, [])

    def _history_changed(self) -> None:
        if not self._calling:
            self._add_new_changes()
            self._refresh()

    def _add_new_changes(self, text: str = "") -> bool:
        """En rad i fetstil för varje nytt steg. Utan text är ändringen användarens egen."""
        plan = self._plan_key()
        done, _ = self._steps(plan)
        new = [step for step in done if _place(self._seen, step) < 0]
        for step in new:
            item = QListWidgetItem(text or self._tools.own_change(step))
            item.setToolTip(CHANGE_TIP)
            item.setData(CLOCK, time.strftime("%H:%M"))
            font = self.log.font()
            font.setBold(True)
            item.setFont(font)
            self._changes.append(Change(item, plan, step))
            self._add(item)
        self._seen += new
        return bool(new)

    def _refresh(self) -> None:
        """Visar vad som är gjort, ångrat och markerat, och vad knapparna gör."""
        plan = self._plan_key()
        done, undone = self._steps(plan)
        for change in list(self._changes):
            if change.plan != plan:
                self._show_change(change, usable=False)
            elif _place(undone, change.step) >= 0:
                change.undone = True
                self._show_change(change, usable=True)
            elif _place(done, change.step) >= 0:
                change.undone = False
                self._show_change(change, usable=True)
            else:  # sparad, eller ångrad och sedan ersatt av en ny ändring
                self._changes.remove(change)
                if change.undone:
                    self.log.takeItem(self.log.row(change.item))
                else:
                    self._show_change(change, usable=False)
        undo, redo = self._counts()
        highlight = self.palette().color(QPalette.ColorRole.Highlight)
        highlight.setAlpha(70)
        marked = self._marked()
        for change in self._changes:
            steps, count = (undone, redo) if change.undone else (done, undo)
            place = _place(steps, change.step) if change.plan == plan else -1
            follows = marked is not None and marked.undone == change.undone and place >= len(steps) - count >= 0 and place >= 0
            change.item.setBackground(QBrush(highlight) if follows else QBrush())
        for button, count, tip, name in ((self.undo_button, undo, UNDO_TIP, "Ångra"), (self.redo_button, redo, REDO_TIP, "Gör om")):
            button.setEnabled(count > 0)
            button.setToolTip(f"{name} {count} ändringar." if count > 1 else tip)

    def _show_change(self, change: Change, usable: bool) -> None:
        item = change.item
        flags = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable if usable else Qt.ItemFlag.ItemIsEnabled
        if item.flags() != flags:
            if not usable:
                item.setSelected(False)
                item.setBackground(QBrush())
            item.setFlags(flags)
        font = item.font()
        if font.strikeOut() != change.undone:
            font.setStrikeOut(change.undone)
            item.setFont(font)
        item.setForeground(theme.brush("muted") if change.undone else QBrush())

    def _marked(self) -> Optional[Change]:
        return next((change for change in self._changes if change.item.isSelected()), None)

    def _counts(self) -> tuple[int, int]:
        """Hur många steg Ångra och Gör om tar. Stegen bygger på varandra: för att ångra ett måste de senare ångras först."""
        plan, marked = self._plan_key(), self._marked()
        done, undone = self._steps(plan)
        if marked is None:
            return int(plan is not None and self._history.can_undo(plan)), int(plan is not None and self._history.can_redo(plan))
        if marked.undone:
            return 0, len(undone) - _place(undone, marked.step)
        return len(done) - _place(done, marked.step), 0

    def undo(self) -> None:
        self._run(self._undo, 0)

    def redo(self) -> None:
        self._run(self._redo, 1)

    def _run(self, action: Callable[[], bool], which: int) -> None:
        self._history.flush()
        count = self._counts()[which]
        self.log.clearSelection()
        moved = 0
        while moved < count and action():
            moved += 1
        if moved and not self._told:
            self._told = True
            self._note(TELL_CLAUDE)
        self._refresh()

    # -- rutan --------------------------------------------------------------------------------
    def _set_background(self) -> None:
        colour = QGuiApplication.palette().color(QPalette.ColorRole.Base)
        rgba = f"rgba({colour.red()}, {colour.green()}, {colour.blue()}, {round(OPACITY * 255)})"
        self.setStyleSheet(STYLE.replace("BACKGROUND", rgba))

    def _set_status(self, text: str, kind: str, detail: str = "") -> None:
        self.status.setText(text)
        self.status.setToolTip(detail)
        self.status.setStyleSheet(theme.text_style(kind))
        self.lamp.setStyleSheet(f"background-color: {theme.colour(kind)}; border-radius: {LAMP // 2}px;")
        connected = kind == "good"
        self.stars.setPixmap(QIcon(str(ICONS / ("ai-on.svg" if connected else "ai.svg"))).pixmap(QSize(22, 22)))
        if text != CONNECTING:
            self._patience.stop()
        self.connect_button.setEnabled(text == WAITING)
        self.connect_button.setToolTip("Claude är redan ansluten." if connected else CONNECT_TIP)
        if self.minimized:
            self.reposition()  # texten kan ha blivit längre
        self.connected.emit(connected)

    def _note(self, text: str, kind: str = "muted", clock: str = "") -> None:
        item = QListWidgetItem(text)
        item.setFlags(Qt.ItemFlag.ItemIsEnabled)
        item.setForeground(theme.brush(kind))
        item.setFont(_smaller(self.log.font()))
        item.setData(CLOCK, clock)
        self._add(item)

    def _add(self, item: QListWidgetItem) -> None:
        self.log.addItem(item)
        self.log.scrollToBottom()

    def reposition(self) -> None:
        size = QSize(WIDTH, HEIGHT)
        if self.minimized:  # bara rubriken med stjärnorna och läget
            self.layout().activate()
            size = self.layout().sizeHint()
        width = min(size.width(), max(self._canvas.width() - 2 * MARGIN, 0))
        height = min(size.height(), max(self._canvas.height() - 2 * MARGIN, 0))
        self.setGeometry(self._canvas.width() - width - MARGIN, MARGIN, width, height)
        self.raise_()

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 - Qt-namn
        if obj is self._canvas and event.type() == QEvent.Type.Resize:
            self.reposition()
        return False

    # klick och rullning i rutan ska inte nå kartan under den
    def mousePressEvent(self, event):  # noqa: N802 - Qt-namn
        event.accept()

    mouseMoveEvent = mouseDoubleClickEvent = wheelEvent = mousePressEvent

    def mouseReleaseEvent(self, event):  # noqa: N802 - Qt-namn
        event.accept()
        if self.minimized:
            self.minimize(False)

    def close_down(self) -> None:
        """När pluginet stängs av: stäng kopplingen och släpp kartduken."""
        self.server.close()
        self._history.changed.disconnect(self._history_changed)
        self._canvas.removeEventFilter(self)
