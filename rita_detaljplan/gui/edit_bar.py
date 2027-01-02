"""Ritverktygen: en flytande rad längst ned i kartan, med få knappar. Verktyg som hör ihop delar knapp, och menyn ovanför
knappen visar dem med namn och kortkommando. Kortkommandot går att ändra direkt i menyn.

Raden är barn till kartduken, inte ett verktygsfält i QGIS: den tar ingen plats från kartan. ``PlanToolBar`` fyller den och
visar den medan planen redigeras."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Optional

from qgis.core import QgsSettings
from qgis.PyQt.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, pyqtSignal
from qgis.PyQt.QtGui import QColor, QKeySequence, QPainter, QPolygonF
from qgis.PyQt.QtWidgets import (QAction, QApplication, QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout,
                                 QWidget)

from . import theme
from .dialog_window import RADIUS, STYLE, fill
from .recent_menu import EDGE, GAP, ICON
from .tool_groups import ToolButton
from .tool_shortcuts import ToolShortcuts

VISIBLE = "detaljplan_ngp/edit_bar_visible"
MARGIN = 14  # från radens nederkant till kartans
SHADOW = 10  # plats för skuggan runt raden och menyn
ARROW = 13  # så bred är den del av knappen som öppnar menyn
HOLD_MS = 350  # så länge man håller ned knappen för att öppna menyn
NOT_KEYS = (Qt.Key.Key_Control, Qt.Key.Key_Shift, Qt.Key.Key_Alt, Qt.Key.Key_Meta, Qt.Key.Key_AltGr, Qt.Key.Key_CapsLock,
            Qt.Key.Key_unknown)
RESERVED = (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Tab, Qt.Key.Key_Backtab, Qt.Key.Key_Space, Qt.Key.Key_Delete)

# Samma stil som pluginets dialoger (färger, knappar, rundning) och som menyn Öppna (radernas mått och markering).
BAR_STYLE = """
QToolButton { border: none; border-radius: 6px; background: transparent; padding: 0; }
QToolButton:hover { background-color: @HOVER; }
QToolButton:checked, QToolButton:pressed { background-color: @SELECTED; }
QToolButton::menu-button { width: 0; border: none; }
QToolButton::menu-arrow, QToolButton::menu-indicator { image: none; }
QFrame#line { background-color: @LINE; border: none; }
"""
MENU_STYLE = """
QLabel#name:disabled { color: @FAINT; }
QFrame#row { border: none; border-radius: 4px; background: transparent; }
QFrame#row[marked="true"] { background-color: @SELECTED; }
QLabel#key { background-color: @WINDOW; border: 1px solid @LINE; border-radius: 4px; padding: 0 5px; }
QLabel#listen, QLabel#taken { background-color: @FIELD; border: 1px solid @FOCUS; border-radius: 5px; padding: 1px 6px; }
QLabel#key, QLabel#fixed, QLabel#note { color: %(muted)s; }
QLabel#add, QLabel#listen { color: %(link)s; }
QLabel#taken { color: %(warning)s; border-color: %(warning)s; font-weight: bold; }
"""


@dataclass(frozen=True)
class Tool:
    """Ett verktyg i raden. ``once``: gör något direkt i stället för att vara på, så knappen byter inte till det.
    ``fixed``: en tangent som alltid gäller och inte går att ändra."""
    action: QAction
    name: str
    once: bool = False
    fixed: str = ""


class Card(QWidget):
    """En yta med rundade hörn och mjuk skugga."""

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt-namn
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        body = QRectF(self.rect()).adjusted(SHADOW, SHADOW, -SHADOW, -SHADOW)
        painter.setBrush(QColor(0, 0, 0, 7))
        for spread in range(SHADOW - 2, 0, -1):
            painter.drawRoundedRect(body.adjusted(-spread, 2 - spread, spread, 2 + spread), RADIUS + spread, RADIUS + spread)
        painter.setBrush(QColor(fill("@CARD")))
        painter.drawRoundedRect(body, RADIUS, RADIUS)


class BarButton(ToolButton):
    """En knapp i raden. Hörnet till höger öppnar menyn, liksom högerklick och att hålla ned knappen."""

    menu_wanted = pyqtSignal()

    def __init__(self, tools: list[Tool], parent=None):
        self.entries = tools
        super().__init__([t.action for t in tools], sticky=[t.action for t in tools if not t.once], menu=False, parent=parent)
        self._held = False
        self._hold = QTimer(self)
        self._hold.setSingleShot(True)
        self._hold.setInterval(HOLD_MS)
        self._hold.timeout.connect(self._open_held)
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.setMouseTracking(True)

    def _on_arrow(self, position: QPoint) -> bool:
        return position.x() >= self.width() - ARROW

    def _open_held(self) -> None:
        self._held = True
        self.setDown(False)
        self.menu_wanted.emit()

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt-namn
        self._held = False
        if event.button() == Qt.MouseButton.RightButton or self._on_arrow(event.position().toPoint()) or not self.isEnabled():
            self._held = True
            self.menu_wanted.emit()
            return
        self._hold.start()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 - Qt-namn
        self._hold.stop()
        if not self._held:
            super().mouseReleaseEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt-namn
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.colour("muted")))
        x, y = self.width() - 4.0, self.height() - 4.0
        painter.drawPolygon(QPolygonF([QPointF(x, y - 5), QPointF(x, y), QPointF(x - 5, y)]))


class KeyArea(QFrame):
    """Radens högra del: kortkommandot, eller erbjudandet att lägga till ett. Ett klick börjar lyssna på tangenterna."""

    clicked = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._shown: tuple[list[str], str] = ([], "")
        self._line = QHBoxLayout(self)
        self._line.setContentsMargins(12, 0, 0, 0)
        self._line.setSpacing(4)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)

    def show_labels(self, texts: list[str], kind: str) -> None:
        if (texts, kind) == self._shown:  # nya etiketter blinkar till när musen rör sig över menyn
            return
        self._shown = (texts, kind)
        while self._line.count():
            old = self._line.takeAt(0).widget()
            old.hide()
            old.deleteLater()
        for text in texts:
            label = QLabel(text, self)
            label.setObjectName(kind)
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            self._line.addWidget(label)

    def texts(self) -> list[str]:
        return [self._line.itemAt(i).widget().text() for i in range(self._line.count())]

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 - Qt-namn
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()


class Row(QFrame):
    """Ett verktyg i menyn: ikon, namn och kortkommando."""

    chosen = pyqtSignal()

    def __init__(self, tool: Tool, parent=None):
        super().__init__(parent)
        self.tool = tool
        self.setObjectName("row")
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        picture, self.label, self.keys = QLabel(self), QLabel(tool.name, self), KeyArea(self)
        picture.setPixmap(tool.action.icon().pixmap(QSize(ICON, ICON)))
        picture.setEnabled(tool.action.isEnabled())
        self.label.setEnabled(tool.action.isEnabled())
        self.label.setObjectName("name")
        line = QHBoxLayout(self)
        line.setContentsMargins(EDGE - 3, 6, EDGE - 3, 6)
        line.setSpacing(GAP)
        line.addWidget(picture)
        line.addWidget(self.label, 1)
        line.addWidget(self.keys)
        if not tool.action.isEnabled():
            self.setToolTip("Går inte att använda just nu. Kortkommandot går ändå att ändra.")

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 - Qt-namn
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.chosen.emit()


class ToolMenu(Card):
    """Menyn ovanför en knapp. Ett klick på namnet väljer verktyget, ett klick på kortkommandot ändrar det."""

    def __init__(self, tools: list[Tool], shortcuts: Optional[ToolShortcuts], parent=None):
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint | Qt.WindowType.NoDropShadowWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._shortcuts = shortcuts
        self._listening: Optional[Row] = None  # raden som väntar på tangenter
        self._taken: Optional[QKeySequence] = None  # tangenterna som något annat använder, tills man har svarat
        self._pointed: Optional[Row] = None  # raden under musen
        column = QVBoxLayout(self)
        column.setContentsMargins(SHADOW + 4, SHADOW + 4, SHADOW + 4, SHADOW + 4)
        column.setSpacing(1)
        self.rows = [Row(tool, self) for tool in tools]
        for row in self.rows:
            column.addWidget(row)
            row.chosen.connect(lambda r=row: self._choose(r))
            row.keys.clicked.connect(lambda r=row: self.listen(r))
            row.installEventFilter(self)
        self._rule = QFrame(self)
        self._rule.setObjectName("windowLine")
        self._rule.setFixedHeight(1)
        self.note = QLabel(self)
        self.note.setObjectName("note")
        self.note.setWordWrap(True)
        self.move_button, self.cancel_button = QPushButton("Flytta hit", self), QPushButton("Avbryt", self)
        self.move_button.setProperty("primary", "true")
        self.move_button.clicked.connect(self._take)
        self.cancel_button.clicked.connect(self.stop_listening)
        self._answers = QWidget(self)
        answers = QHBoxLayout(self._answers)
        answers.setContentsMargins(EDGE - 3, 0, EDGE - 3, 6)
        for button in (self.move_button, self.cancel_button):
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # tangenterna ska gå till menyn
            answers.addWidget(button)
        answers.addStretch(1)
        self.note.setContentsMargins(EDGE - 3, 5, EDGE - 3, 5)
        column.addSpacing(3)
        column.addWidget(self._rule)
        column.addWidget(self.note)
        column.addWidget(self._answers)
        self.setMinimumWidth(300 + 2 * SHADOW)
        self.setStyleSheet(fill(STYLE + MENU_STYLE % {kind: theme.colour(kind) for kind in ("muted", "link", "warning")}))
        self._say("")
        self._show_keys()

    def open_above(self, button: QWidget) -> None:
        """Mitt över knappen, men alltid inom skärmen."""
        self.adjustSize()
        middle = button.mapToGlobal(QPoint(button.width() // 2, 0))
        screen = (button.screen() or QApplication.primaryScreen()).availableGeometry()
        left = min(max(middle.x() - self.width() // 2, screen.left()), screen.right() - self.width())
        self._bottom = middle.y() + SHADOW - 12  # luft mellan menyn och raden
        self.move(left, max(self._bottom - self.height(), screen.top()))
        self.show()
        self.setFocus()

    def _fit(self) -> None:
        """Menyn växer uppåt: den nedre kanten ligger kvar vid raden."""
        self.layout().activate()
        self.adjustSize()
        if hasattr(self, "_bottom"):
            self.move(self.x(), self._bottom - self.height())

    # -- verktygen -------------------------------------------------------------------------
    def _choose(self, row: Row) -> None:
        if self._listening is not None:  # ett klick bredvid avbryter bara
            self.stop_listening()
        elif row.tool.action.isEnabled():
            self.close()
            row.tool.action.trigger()

    # -- kortkommandona ----------------------------------------------------------------------
    def _editable(self, row: Row) -> bool:
        return self._shortcuts is not None and not row.tool.fixed and self._shortcuts.can_set(row.tool.action)

    def _show_keys(self) -> None:
        for row in self.rows:
            listening = row is self._listening
            marked = listening or (row is self._pointed and self._listening is None)
            if (row.property("marked") == "true") != marked:
                row.setProperty("marked", "true" if marked else "false")
                row.style().unpolish(row)
                row.style().polish(row)
            sequence = self._shortcuts.sequence(row.tool.action) if self._shortcuts is not None else QKeySequence()
            native = QKeySequence.SequenceFormat.NativeText
            if listening and self._taken is not None:
                row.keys.show_labels([self._taken.toString(native)], "taken")
            elif listening:
                row.keys.show_labels(["Tryck tangenter…"], "listen")
            elif row.tool.fixed:
                row.keys.show_labels([row.tool.fixed], "fixed")
            elif not sequence.isEmpty():
                row.keys.show_labels(sequence.toString(native).split("+"), "key")
            elif self._editable(row) and row is self._pointed and self._listening is None:
                row.keys.show_labels(["+ Kortkommando"], "add")
            else:
                row.keys.show_labels([], "add")
            row.keys.setToolTip("Klicka för att ändra kortkommandot" if self._editable(row) else "")

    def _say(self, text: str, ask: bool = False) -> None:
        self.note.setText(text)
        self.note.setVisible(bool(text))
        self._rule.setVisible(bool(text))
        self._answers.setVisible(ask)
        self._fit()

    def listen(self, row: Row) -> None:
        if not self._editable(row):
            return
        self._listening, self._taken = row, None
        self._show_keys()
        self._say("Esc avbryter. Backsteg tar bort.")
        self.setFocus()

    def stop_listening(self) -> None:
        self._listening = self._taken = None
        self._show_keys()
        self._say("")

    def _take(self) -> None:
        """Kortkommandot flyttas hit från det som hade det."""
        self._save(self._taken)

    def _save(self, sequence: QKeySequence) -> None:
        row = self._listening
        saved = self._shortcuts.set(row.tool.action, sequence)
        self.stop_listening()
        if not saved:
            self._say("QGIS kunde inte spara kortkommandot.")

    def _pressed(self, event) -> None:
        key = event.key()
        if key == Qt.Key.Key_Escape:
            self.stop_listening()
        elif key == Qt.Key.Key_Backspace:
            self._save(QKeySequence())
        elif key in NOT_KEYS or self._taken is not None:
            return
        elif key in RESERVED:
            self._say("Den tangenten används redan när du ritar. Välj en annan.")
        else:
            sequence = QKeySequence(event.keyCombination())
            holder = self._shortcuts.holder(sequence, but=self._listening.tool.action)
            if holder is None:
                self._save(sequence)
                return
            self._taken = sequence
            self._show_keys()
            keys = sequence.toString(QKeySequence.SequenceFormat.NativeText)
            self._say(f"{keys} används av {self._shortcuts.name_of(holder)}.", ask=True)

    # -- Qt ----------------------------------------------------------------------------------
    def event(self, event) -> bool:
        # annars kör QGIS det kortkommando som man just försöker tilldela
        if event.type() == QEvent.Type.ShortcutOverride and self._listening is not None:
            event.accept()
            return True
        return super().event(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt-namn
        if self._listening is not None:
            self._pressed(event)
        else:
            super().keyPressEvent(event)  # Esc stänger menyn

    def focusNextPrevChild(self, _forward: bool) -> bool:  # noqa: N802 - Qt-namn
        return False  # tabb kommer till keyPressEvent

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 - Qt-namn
        # raden släcks först när en annan tänds: med :hover blinkar menyn till mellan raderna
        if event.type() == QEvent.Type.Enter:
            self._point(obj)
        return False

    def leaveEvent(self, event) -> None:  # noqa: N802 - Qt-namn
        self._point(None)
        super().leaveEvent(event)

    def _point(self, row: Optional[Row]) -> None:
        if row is not self._pointed:
            self._pointed = row
            self._show_keys()


class EditBar(Card):
    """Raden. Syns medan planen redigeras, om man inte har stängt av den i menyn Rita Detaljplan."""

    def __init__(self, canvas, icon_size: QSize):
        super().__init__(canvas)
        self._canvas = canvas
        self._icon_size = QSize(icon_size)
        self.setObjectName("DetaljplanEditBar")
        self.setCursor(Qt.CursorShape.ArrowCursor)  # annars ärvs ritverktygets hårkors från kartan
        self.shortcuts: Optional[ToolShortcuts] = None
        self.menu: Optional[ToolMenu] = None
        self.buttons: list[BarButton] = []
        self._lines: list[QFrame] = []
        self._editing = False
        self._line = QHBoxLayout(self)
        self._line.setContentsMargins(SHADOW + 7, SHADOW + 6, SHADOW + 7, SHADOW + 6)
        self._line.setSpacing(3)
        self.act_visible = QAction("Ritverktyg", self)
        self.act_visible.setCheckable(True)
        self.act_visible.setChecked(str(QgsSettings().value(VISIBLE, "true")).lower() == "true")
        self.act_visible.setToolTip("Visa ritverktygen längst ned i kartan medan planen redigeras.")
        self.act_visible.toggled.connect(self._set_wanted)
        self.follow_theme()
        canvas.installEventFilter(self)
        self.hide()

    # -- innehåll ------------------------------------------------------------------------------
    def add_group(self, *buttons: Iterable[Optional[Tool]]) -> None:
        """Lägger till en grupp knappar, med ett streck före. En knapp är en lista med verktyg. ``None`` (ett av QGIS verktyg
        som inte hittades) hoppas över, och en knapp utan verktyg visas inte."""
        found = [tools for tools in ([t for t in tools if t is not None] for tools in buttons) if tools]
        if not found:
            return
        if self.buttons:
            line = QFrame(self)
            line.setObjectName("line")
            line.setFixedSize(1, self._icon_size.height())
            self._lines.append(line)
            self._line.addSpacing(5)
            self._line.addWidget(line)
            self._line.addSpacing(5)
        for tools in found:
            button = BarButton(tools, self)
            button.menu_wanted.connect(lambda b=button: self.open_menu(b))
            self.buttons.append(button)
            self._line.addWidget(button)
        self._size_buttons()

    @property
    def tools(self) -> list[Tool]:
        return [tool for button in self.buttons for tool in button.entries]

    def button_for(self, action: QAction) -> Optional[BarButton]:
        return next((button for button in self.buttons if action in button.tools), None)

    def open_menu(self, button: BarButton) -> ToolMenu:
        menu = ToolMenu(button.entries, self.shortcuts, self.window())
        self.menu = menu
        menu.destroyed.connect(self._menu_gone)
        menu.open_above(button)
        return menu

    def _menu_gone(self) -> None:
        self.menu = None

    # -- utseende --------------------------------------------------------------------------------
    def set_icon_size(self, size: QSize) -> None:
        if size != self._icon_size:
            self._icon_size = QSize(size)
            self._size_buttons()

    def _size_buttons(self) -> None:
        for button in self.buttons:
            button.setIconSize(self._icon_size)
            button.setFixedSize(self._icon_size.width() + 16, self._icon_size.height() + 14)
        for line in self._lines:
            line.setFixedHeight(self._icon_size.height())
        self.reposition()

    def follow_theme(self) -> None:
        self.setStyleSheet(fill(BAR_STYLE))
        self.update()

    # -- plats och synlighet -----------------------------------------------------------------------
    def reposition(self) -> None:
        """Mitt i kartans nederkant."""
        self._line.activate()
        size = self.sizeHint()
        left = max((self._canvas.width() - size.width()) // 2, 0)
        top = max(self._canvas.height() - size.height() + SHADOW - MARGIN, 0)
        self.setGeometry(QRect(QPoint(left, top), size))
        self.raise_()

    def follow_editing(self, editing: bool) -> None:
        self._editing = editing
        self.setVisible(editing and self.act_visible.isChecked())

    def _set_wanted(self, wanted: bool) -> None:
        QgsSettings().setValue(VISIBLE, "true" if wanted else "false")
        self.follow_editing(self._editing)

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 - Qt-namn
        if event.type() == QEvent.Type.Resize and obj is getattr(self, "_canvas", None):  # None: raden är på väg att tas bort
            self.reposition()
        return False

    # klick i raden ska inte hamna i kartan under den
    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt-namn
        event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 - Qt-namn
        event.accept()

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802 - Qt-namn
        event.accept()

    def wheelEvent(self, event) -> None:  # noqa: N802 - Qt-namn
        event.accept()
