"""AI-assistenten: en liten panel som flyter ovanpå kartan. Samtalet förs i Claude eller ChatGPT; panelen öppnar kopplingen, visar
vad som görs i planen och kan ångra och göra om det. Apparna når planen bara medan panelen är öppen."""
from __future__ import annotations

import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Hashable, Optional

from qgis.core import QgsApplication
from qgis.PyQt.QtCore import QEvent, QRect, QSignalBlocker, QSize, QStandardPaths, Qt, QTimer, QUrl, pyqtSignal
from qgis.PyQt.QtGui import QBrush, QColor, QDesktopServices, QFont, QFontMetrics, QGuiApplication, QPainter, QPalette
from qgis.PyQt.QtWidgets import (QAbstractItemView, QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMenu, QStyle,
                                 QStyledItemDelegate, QToolButton, QVBoxLayout, QWidget)

from ..core import chatgpt_app, claude_app, mcp_bundle
from ..core.ai_tools import PlanTools
from ..core.mcp_server import CHATGPT, CLAUDE, ToolServer
from ..core.undo import Step, UndoHistory
from . import icons, theme
from .icons import icon
from .richtext import plain

WIDTH, HEIGHT, MARGIN = 340, 340, 14
TOP, BOTTOM = 60, 62  # plats för QGIS meddelanderad ovanför panelen och verktygsraden i nederkant under den
LAMP, SCROLL_WIDTH = 8, 8
PAD, TIME_WIDTH = 8, 42  # luft runt texten i en rad, och bredden för klockslaget
CLOCK = Qt.ItemDataRole.UserRole
BOXED = Qt.ItemDataRole.UserRole + 1  # raden ritas som en inforuta, med kant och ett i
BOX_INSET, INFO_SIZE = 4, 16
GREY = "#f5f5f5"  # samma ljusgrå som verktygsfältet i nederkant
OPACITY = 0.85  # kartan skymtar igenom, men texten går att läsa
STYLE = """
#DetaljplanAssistantPanel { background-color: BACKGROUND; border: 1px solid rgba(0, 0, 0, 60); border-radius: 10px; }
#DetaljplanAssistantPanel QListWidget { border: none; background: transparent; }
#DetaljplanAssistantPanel QToolButton { border: none; border-radius: 6px; padding: 4px; }
#DetaljplanAssistantPanel QToolButton::menu-indicator { image: none; }
#DetaljplanAssistantPanel QToolButton:hover { background-color: rgba(128, 128, 128, 50); }
#DetaljplanAssistantPanel QToolButton:pressed { background-color: rgba(128, 128, 128, 90); }
#DetaljplanAssistantPanel QScrollBar:vertical { width: 8px; background: transparent; margin: 0; }
#DetaljplanAssistantPanel QScrollBar::handle:vertical { background: rgba(128, 128, 128, 120); border-radius: 4px; min-height: 24px; }
#DetaljplanAssistantPanel QScrollBar::add-line:vertical, #DetaljplanAssistantPanel QScrollBar::sub-line:vertical { height: 0; }
#DetaljplanAssistantPanel QScrollBar::add-page:vertical, #DetaljplanAssistantPanel QScrollBar::sub-page:vertical { background: none; }
#AssistantLine { background-color: rgba(128, 128, 128, 70); }
"""
WAITING = "Inte ansluten"
START_APP = "Starta Claude eller ChatGPT"
INSTALL_TIP = "Installera kopplingen i Claude eller ChatGPT. Behövs en gång för varje app, och igen när panelen ber om det."
NOT_FOUND = "Claude-appen hittades inte. Finns den inte på datorn hämtar du den från claude.com/download."
HELP = ("Skriv i Claude eller ChatGPT vad som ska ritas, till exempel \"Läs planen i QGIS och lägg prickmark 4,5 meter från "
        "gränsen på den markerade ytan\". Klicka först på pennan. Första gången: klicka på Installera (kugghjulet). Sedan "
        "ansluter appen själv när den är igång och panelen är öppen.")
PRIVACY = ("Planens ytor och bestämmelser, även hjälplagren, skickas till Anthropic (Claude) eller OpenAI (ChatGPT) när appen "
           "läser planen.")
DISCLAIMER = ("AI kan göra fel, även när svaret låter säkert. Du ansvarar för planen: gå igenom allt AI:n gjort innan planen "
              "används eller levereras. AI-assistenten används på egen risk.")
OTHER_VERSION = "Kopplingen i AI-appen behöver uppdateras. Klicka på Installera (kugghjulet)."
MANUAL = ("Kommer ingen fråga? Öppna Inställningar, Tillägg (Settings, Extensions) i Claude-appen och dra dit filen {name}, som "
          "ligger i Hämtade filer. Eller välj Avancerade inställningar, Installera tillägg.")
CHATGPT_DONE = ("Rita Detaljplan är inlagt i ChatGPT-appens inställningar. Avsluta ChatGPT helt om den är igång och starta "
                "den igen. Skriv sedan i en Codex-chatt på den här datorn: vanliga chattar når kanske inte QGIS.")
ACTIVITY = {"las_planen": "Läste planen", "sok_bestammelse": "Sökte i katalogen", "rita": "Ritade",
            "rita_indragen": "Ritade med avstånd till gränsen", "fyll_resten": "Fyllde resten",
            "tilldela": "Tilldelade en bestämmelse", "andra_form": "Ändrade formen", "sla_ihop": "Slog ihop ytor",
            "dela": "Delade en yta", "placera_text": "Ändrade en text", "kopiera_bestammelser": "Kopierade bestämmelser",
            "ta_bort_bestammelse": "Tog bort en bestämmelse", "ta_bort": "Tog bort en yta", "flytta": "Flyttade",
            "utvidga": "Utvidgade en yta", "satt_sekundar": "Ändrade egenskapsgränsen", "satt_hojd": "Satte höjd",
            "planens_uppgifter": "Planens uppgifter", "ratta_granser": "Rättade gränser", "markera": "Markerade",
            "angra": "Ångrade", "gor_om": "Gjorde om", "borja_rita": "Började rita", "spara": "Sparade planen",
            "las_lager": "Läste ett lager", "visa_lager": "Tände eller släckte ett lager", "oppna_fonster": "Öppnade ett fönster",
            "las_fonster": "Läste ett fönster", "styr_fonster": "Styrde ett fönster", "las_meddelanden": "Läste meddelanden",
            "byt_plan": "Bytte plan", "skapa_plankarta": "Skapade en plankarta", "teckenforklaring": "Skapade en teckenförklaring",
            "exportera_pdf": "Exporterade en PDF",
            "kontrollera": "Kontrollerade planen"}

CHANGE_TIP = "Klicka för att markera. Ändringar som bygger på varandra markeras tillsammans."
UNDO_TIP = "Ångra den senaste ändringen. Markera en ändring i listan för att ångra den och de som gjorts efter den."
REDO_TIP = "Gör om det som ångrades senast. Markera en överstruken ändring i listan för att göra om allt till och med den."
TELL_APP = "AI:n ser inte att du ångrat eller gjort om. Be den läsa planen igen."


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
        inset = BOX_INSET if index.data(BOXED) else 0
        if inset:
            left += INFO_SIZE + PAD
        room = QRect(0, 0, max(width - left - PAD - inset, 40), 10000)
        text = QFontMetrics(font).boundingRect(room, Qt.TextFlag.TextWordWrap, index.data())
        return font, QRect(left, PAD // 2 + 1 + inset, room.width(), text.height())

    def sizeHint(self, option, index) -> QSize:  # noqa: N802 - Qt-namn
        _font, area = self._layout(option, index)
        return QSize(area.right() + PAD, area.height() + 2 * area.top())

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
        if index.data(BOXED):
            self._paint_box(painter, option, area)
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

    @staticmethod
    def _paint_box(painter, option, area: QRect) -> None:
        edge = QColor(theme.colour("link"))
        fill = QColor(edge)
        fill.setAlpha(28)
        painter.setPen(edge)
        painter.setBrush(fill)
        painter.drawRoundedRect(option.rect.adjusted(1, 1, -1, -1), 6, 6)
        mark = QRect(option.rect.left() + PAD, area.top(), INFO_SIZE, INFO_SIZE)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(edge)
        painter.drawEllipse(mark)
        font = QFont(option.font)
        font.setBold(True)
        font.setPixelSize(INFO_SIZE - 5)
        painter.setFont(font)
        painter.setPen(QColor("black" if theme.is_dark() else "white"))
        painter.drawText(mark, Qt.AlignmentFlag.AlignCenter, "i")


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
    connected = pyqtSignal(bool)  # en app är ansluten: knappen i verktygsfältet säger det i sitt tips

    def __init__(self, canvas, tools: PlanTools, history: UndoHistory, plan_key: Callable[[], Optional[str]],
                 undo: Callable[[], bool], redo: Callable[[], bool], channel: str = ""):
        super().__init__(canvas)
        self._canvas, self._history, self._plan_key, self._undo, self._redo = canvas, history, plan_key, undo, redo
        self._tools = tools
        self._changes: list[Change] = []
        self._seen: list[Step] = []  # steg som redan står i listan, eller som gjordes innan panelen fanns
        self._calling = False  # ett verktyg körs: ändringarna är AI:ns
        self._told = False
        self._apps: list[str] = []  # apparna som är anslutna
        self._warned = False
        self.setObjectName("DetaljplanAssistantPanel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._set_background()
        self.setCursor(Qt.CursorShape.ArrowCursor)  # annars ärvs kartans hand eller hårkors
        self.close_button = QToolButton()
        self.close_button.setText("✕")
        self.close_button.setAutoRaise(True)
        self.close_button.setToolTip("Stäng panelen och kopplingen.")
        self.close_button.clicked.connect(lambda _checked=False: self.stop())
        self.minimize_button = QToolButton()
        self.minimize_button.setText("–")
        self.minimize_button.setAccessibleName("Minimera")
        self.minimize_button.setToolTip("Minimera panelen till bara stjärnorna. Kopplingen är fortfarande öppen.")
        self.minimize_button.clicked.connect(lambda _checked=False: self.minimize(True))
        self.stars = QLabel()  # samma stjärnor som knappen i verktygsfältet
        self.stars.setPixmap(icon("ai.svg").pixmap(QSize(22, 22)))
        title = QLabel("AI-assistent")
        font = title.font()
        font.setBold(True)
        if font.pointSizeF() > 0:
            font.setPointSizeF(font.pointSizeF() * 1.15)
        title.setFont(font)
        self.status = plain(QLabel())
        self.lamp = QLabel()  # en rund punkt, grön när en app är ansluten; texten bredvid säger vilken
        self.lamp.setFixedSize(LAMP, LAMP)
        top = QHBoxLayout()
        top.setSpacing(6)
        top.addWidget(self.stars)
        top.addWidget(title)
        title.setContentsMargins(0, 0, 6, 0)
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
        self.install_button = self._app_button("install.svg", "Installera", INSTALL_TIP, self.install)
        self.undo_button = self._button("undo.svg", "Ångra", self.undo)
        self.redo_button = self._button("redo.svg", "Gör om", self.redo)
        bottom = QHBoxLayout()
        bottom.addWidget(self.install_button)
        self.hint = QLabel(START_APP)  # bara när ingen app är ansluten
        self.hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        bottom.addWidget(self.hint, 1)
        bottom.addWidget(self.undo_button)
        bottom.addWidget(self.redo_button)
        layout = QVBoxLayout(self)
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
        self._hidden_when_small = (title, self.lamp, self.status, self.minimize_button, self.close_button, self.body)
        self.minimize(False)
        self._note(DISCLAIMER, "")
        self.log.item(0).setData(BOXED, True)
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
        """Gömmer allt utom stjärnorna, eller tar fram det igen. Kopplingen är öppen hela tiden."""
        self.minimized = small
        for widget in self._hidden_when_small:
            widget.setVisible(not small)
        self.layout().setContentsMargins(*((8, 8, 8, 8) if small else (12, 10, 10, 8)))
        self._show_tip()
        self.reposition()

    def _app_button(self, icon_name: str, name: str, tip: str, action: Callable[[str], None]) -> QToolButton:
        """En knapp som frågar vilken app det gäller."""
        button = self._button(icon_name, name)
        button.setToolTip(tip)
        menu = QMenu(button)
        for app in (CLAUDE, CHATGPT):
            menu.addAction(app).triggered.connect(lambda _checked=False, a=app: action(a))
        button.setMenu(menu)
        button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        return button

    def _button(self, icon_name: str, name: str, action: Optional[Callable[[], None]] = None) -> QToolButton:
        button = QToolButton()
        button.setIcon(icon(icon_name))
        button.setIconSize(QSize(22, 22))
        button.setAccessibleName(name)
        if action is not None:
            button.clicked.connect(lambda _checked=False: action())
        return button

    # -- kopplingen ---------------------------------------------------------------------------
    def start(self) -> None:
        self._set_background()  # temat kan ha bytts
        self._show_apps([])
        if self._open() and chatgpt_app.needs_update():
            self._warn_version()
        self._refresh()  # planen kan ha sparats eller bytts medan panelen var stängd
        self.show()
        self.reposition()
        QTimer.singleShot(0, self.log.scrollToTop)  # ansvarstexten ligger överst; raderna får sin höjd först när panelen syns

    def stop(self) -> None:
        self.server.close()
        self._show_apps([])
        self.hide()

    def _open(self) -> bool:
        problem = self.server.open()
        if problem:
            self._set_status(WAITING, "error", problem)
            self._note(problem, "error")
        return not problem

    def install(self, app: str) -> None:
        if app == CLAUDE:
            self._install_claude()
            return
        try:
            chatgpt_app.install(Path(QgsApplication.qgisSettingsDirPath()) / "rita_detaljplan_ai", self.server.address)
        except chatgpt_app.ConfigError as exc:
            self._note(str(exc), "error")
        else:
            self._note(CHATGPT_DONE)

    def _install_claude(self) -> None:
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

    def _show_presence(self, clients: str, other_version: bool) -> None:
        if other_version:
            self._warn_version()
        self._show_apps(clients.split(", ") if clients else [])

    def _show_apps(self, apps: list[str]) -> None:
        self._apps = apps
        if apps:
            names = " och ".join(apps)
            self._set_status(names, "good", f"{names} är {'anslutna' if len(apps) > 1 else 'ansluten'}.")
        else:
            self._set_status(WAITING, "muted", f"{START_APP}.")

    def _warn_version(self) -> None:
        if not self._warned:
            self._warned = True
            self._note(OTHER_VERSION, "warning")

    def _before_call(self) -> None:
        self._history.flush()  # det användaren gjort sedan sist blir ett eget steg
        self._calling = True

    def _after_call(self, client: str, tool: str, failed: bool, other_version: bool) -> None:
        self._history.flush()
        self._calling = False
        clock = time.strftime("%H:%M")
        if other_version:
            self._warn_version()
        if client not in self._apps:  # ett äldre tillägg, som inte hälsar
            self._show_apps([*self._apps, client])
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
        # en rad som avmarkeras eller tas bort här skulle annars starta en ny uppdatering mitt i den här
        blocker = QSignalBlocker(self.log)
        try:
            self._show_changes()
        finally:
            blocker.unblock()

    def _show_changes(self) -> None:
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
            self._note(TELL_APP)
        self._refresh()

    # -- rutan --------------------------------------------------------------------------------
    def _show_tip(self) -> None:
        """Minimerad visar panelen bara stjärnorna: då säger tipset om en app är ansluten."""
        state = self.status.toolTip() or f"{self.status.text()}."
        self.stars.setToolTip(f"{state} Klicka för att visa panelen." if self.minimized else "")

    def follow_theme(self) -> None:
        self._set_background()
        icons.refresh(self)
        self.stars.setPixmap(icon("ai.svg").pixmap(QSize(22, 22)))

    def _set_background(self) -> None:
        colour = QGuiApplication.palette().color(QPalette.ColorRole.Window) if theme.is_dark() else QColor(GREY)
        rgba = f"rgba({colour.red()}, {colour.green()}, {colour.blue()}, {round(OPACITY * 255)})"
        self.setStyleSheet(STYLE.replace("BACKGROUND", rgba))

    def _set_status(self, text: str, kind: str, detail: str = "") -> None:
        self.status.setText(text)
        self.status.setToolTip(detail)
        self.status.setStyleSheet(theme.text_style(kind))
        self.lamp.setStyleSheet(f"background-color: {theme.colour(kind)}; border-radius: {LAMP // 2}px;")
        self.hint.setText("" if kind == "good" else START_APP)
        self.hint.setStyleSheet(theme.text_style("muted"))
        self._show_tip()
        self.connected.emit(kind == "good")

    def _note(self, text: str, kind: str = "muted", clock: str = "") -> None:
        item = QListWidgetItem(text)
        item.setFlags(Qt.ItemFlag.ItemIsEnabled)
        if kind:
            item.setForeground(theme.brush(kind))
        item.setFont(_smaller(self.log.font()))
        item.setData(CLOCK, clock)
        self._add(item)

    def _add(self, item: QListWidgetItem) -> None:
        self.log.addItem(item)
        self.log.scrollToBottom()

    def reposition(self) -> None:
        size = QSize(WIDTH, HEIGHT)
        if self.minimized:  # bara stjärnorna
            self.layout().activate()
            size = self.layout().sizeHint()
        width = min(size.width(), max(self._canvas.width() - 2 * MARGIN, 0))
        height = min(size.height(), max(self._canvas.height() - TOP - BOTTOM, 0))
        self.setGeometry(self._canvas.width() - width - MARGIN, TOP, width, height)
        self.raise_()

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 - Qt-namn
        if event.type() == QEvent.Type.Resize and obj is getattr(self, "_canvas", None):  # None: panelen är på väg att tas bort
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
