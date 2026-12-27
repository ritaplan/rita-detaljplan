"""Menyn som Öppna visar: öppna från fil eller databas, och de planer man senast arbetade med.

Filen är gemensam för Rita Detaljplan och Rita Översiktsplan."""
from __future__ import annotations

from functools import partial
from typing import Callable, Iterable

from qgis.PyQt.QtCore import QRectF, QSize, Qt
from qgis.PyQt.QtGui import QColor, QFont, QFontMetrics, QIcon, QPainter
from qgis.PyQt.QtWidgets import QAbstractButton, QLabel, QMenu, QWidgetAction

from ..core.recent_plans import RecentPlan, RecentPlans, missing_files, when
from .icons import icon
from .theme import colour, is_dark

HEADING = "Senaste planer"
EMPTY = "Planer du öppnar visas här"
GONE, NO_CONNECTION = "hittas inte", "anslutningen saknas"
ICON, EDGE, GAP, SPACE = 18, 10, 9, 24
WIDEST = 560  # ett längre namn kortas av
TEXT = ("#1f1f1f", "#f0f0f0")  # ljust och mörkt tema
CHOSEN = ("#dbe8f8", "#3d5878")


class Row(QAbstractButton):
    """En rad i menyn: ikon, namn, uppgifter om planen, och till höger en anteckning. Alla rader ritas här, så att de ligger
    i linje oavsett tema."""

    def __init__(self, name: str, file: str = "", details: str = "", note: str = "", bold: bool = False, parent=None):
        super().__init__(parent)
        self.name, self.details, self.note = name, details, note
        if file:
            self.setIcon(icon(file))
        self.setText(", ".join(text for text in (name, details, note) if text))
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._bold = bold

    def _name_font(self) -> QFont:
        font = QFont(self.font())
        font.setBold(self._bold)
        return font

    def _widths(self) -> tuple[int, int, int]:
        plain = QFontMetrics(self.font())
        return (QFontMetrics(self._name_font()).horizontalAdvance(self.name) + 2, plain.horizontalAdvance(self.details),
                plain.horizontalAdvance(self.note))

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt
        wanted = 2 * EDGE + ICON + GAP + sum(self._widths()) + GAP + SPACE
        return QSize(min(wanted, WIDEST), max(ICON, self.fontMetrics().height()) + 12)

    def enterEvent(self, event) -> None:  # noqa: N802 - Qt
        self.setFocus()
        super().enterEvent(event)

    def focusInEvent(self, event) -> None:  # noqa: N802 - Qt
        self.update()
        super().focusInEvent(event)

    def focusOutEvent(self, event) -> None:  # noqa: N802 - Qt
        self.update()
        super().focusOutEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.click()
        elif event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_Escape):
            event.ignore()  # menyn byter rad eller stängs
        else:
            super().keyPressEvent(event)

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt
        dark, usable = is_dark(), self.isEnabled()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if usable and self.hasFocus():
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(CHOSEN[dark]))
            painter.drawRoundedRect(QRectF(self.rect()).adjusted(3, 1, -3, -1), 4, 4)
        if not usable:
            painter.setOpacity(0.55)
        self.icon().paint(painter, EDGE, (self.height() - ICON) // 2, ICON, ICON,
                          mode=QIcon.Mode.Normal if usable else QIcon.Mode.Disabled)
        name, details, note = self._widths()
        plain = QFontMetrics(self.font())
        left, right = EDGE + ICON + GAP, self.width() - EDGE
        middle = int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
        painter.setPen(QColor(colour("muted")))
        painter.drawText(right - note, 0, note + 1, self.height(), middle, self.note)
        room = right - note - SPACE - left
        name = min(name, room)
        rest = room - name - GAP
        if self.details and rest > 40:
            text = plain.elidedText(self.details, Qt.TextElideMode.ElideRight, rest)
            painter.drawText(left + name + GAP, 0, rest, self.height(), middle, text)
        painter.setPen(QColor(TEXT[dark]))
        painter.setFont(self._name_font())
        text = QFontMetrics(self._name_font()).elidedText(self.name, Qt.TextElideMode.ElideRight, name)
        painter.drawText(left, 0, name + 1, self.height(), middle, text)


class PlanRow(Row):
    """En av de senaste planerna."""

    def __init__(self, plan: RecentPlan, note: str, parent=None):
        super().__init__(plan.name, "database.svg" if plan.in_database else "open.svg", plan.details, note, True, parent)
        self.plan = plan
        self.setToolTip(plan.where)


class Heading(QLabel):
    def __init__(self, text: str, parent=None):
        super().__init__(text, parent)
        self.setContentsMargins(EDGE, 5, EDGE, 3)
        self.setStyleSheet(f"color: {colour('muted')}; font-weight: 600; background: transparent;")


class RecentMenu(QMenu):
    """``connections`` ger namnen på de sparade databasanslutningarna. ``open_recent`` får planen man valde."""

    def __init__(self, plans: RecentPlans, connections: Callable[[], Iterable[str]], open_file: Callable[[], object],
                 open_database: Callable[[], object], open_recent: Callable[[RecentPlan], object], parent=None):
        super().__init__(parent)
        self._plans, self._connections = plans, connections
        self._open_file, self._open_database, self._open_recent = open_file, open_database, open_recent
        self.setToolTipsVisible(True)
        self.aboutToShow.connect(self.fill)
        self.fill()

    def fill(self) -> None:
        """Ställer i ordning raderna. Görs varje gång menyn öppnas, så att den stämmer med filerna och anslutningarna."""
        self.clear()
        self._add(Row("Öppna fil…", "open.svg", parent=self), self._open_file)
        connections = set(self._connections())
        if connections:
            self._add(Row("Öppna från databasen…", "database.svg", parent=self), self._open_database)
        plans = self._plans.plans()
        self.addSeparator()
        heading = QWidgetAction(self)
        heading.setDefaultWidget(Heading(HEADING, self))
        heading.setEnabled(False)
        self.addAction(heading)
        if not plans:
            self._add(Row(EMPTY, parent=self), lambda: None, False)
            return
        gone = missing_files(plans)
        for plan in plans:
            problem = (GONE if plan.path in gone and not plan.in_database else
                       NO_CONNECTION if plan.in_database and plan.connection not in connections else "")
            self._add(PlanRow(plan, problem or when(plan.opened), self), partial(self._open_recent, plan), not problem)
        self.addSeparator()
        self._add(Row("Rensa listan", parent=self), self._plans.clear)

    def _add(self, row: Row, run: Callable[[], object], usable: bool = True) -> None:
        action = QWidgetAction(self)
        action.setDefaultWidget(row)
        action.setText(row.text().replace("&", "&&"))  # till hjälpmedel: raden ritar sig själv
        action.setEnabled(usable)
        action.triggered.connect(lambda _checked=False: self._run(run))
        row.clicked.connect(action.trigger)
        self.addAction(action)

    def _run(self, run: Callable[[], object]) -> None:
        self.close()
        run()
