"""Panelen Ritverktyg vid kartans vänsterkant, som verktygspaletten i ett CAD-program: QGIS egna verktyg i grupper som går
att fälla ihop. De vanligaste i varje grupp har stora knappar och resten små.

Regeln: uppe i verktygsfältet ligger det som hör till planen och bestämmelserna, här det som ändrar formen på något ritat.
Knapparna är QGIS egna ``QAction``, så att de visar samma läge här som i QGIS verktygsfält."""
from __future__ import annotations

from typing import Iterable, Optional

from qgis.core import QgsSettings
from qgis.PyQt.QtCore import QSize, Qt
from qgis.PyQt.QtWidgets import (QAction, QDockWidget, QFrame, QGridLayout, QScrollArea, QSizePolicy, QToolButton, QVBoxLayout,
                                 QWidget)

TITLE = "Ritverktyg"
KEY = "detaljplan_ngp/draw_panel/"
LARGE = 1.4  # de vanligaste verktygens ikoner, jämfört med QGIS ikonstorlek
PADDING = 10  # knappens kant runt ikonen


def _stored(name: str, default: bool) -> bool:
    return str(QgsSettings().value(KEY + name, default)).lower() in ("true", "1")


class ButtonGrid(QWidget):
    """Lika stora knappar som fyller raderna från vänster och bryts efter panelens bredd."""

    def __init__(self, actions: Iterable[QAction], icon_size: QSize, parent=None):
        super().__init__(parent)
        self.buttons: list[QToolButton] = []
        self._columns = 0
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(1)
        self._grid.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        for action in actions:
            button = QToolButton(self)
            button.setDefaultAction(action)
            button.setAutoRaise(True)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # som knapparna i ett vanligt verktygsfält
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
            self.buttons.append(button)
        # smalare än alla knappar på en rad: annars går panelen inte att göra smal
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.set_icon_size(icon_size)

    def set_icon_size(self, size: QSize) -> None:
        self._cell = size.width() + PADDING
        for button in self.buttons:
            button.setIconSize(size)
            button.setFixedSize(self._cell, size.height() + PADDING)
        self._columns = 0
        self._arrange()

    def _arrange(self) -> None:
        columns = max(1, (self.width() + 1) // (self._cell + 1))
        if columns == self._columns:
            return
        self._columns = columns
        for index, button in enumerate(self.buttons):
            self._grid.addWidget(button, index // columns, index % columns)

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt-namn
        super().resizeEvent(event)
        self._arrange()


class Section(QWidget):
    """En grupp med rubrik. Ett klick på rubriken fäller ihop gruppen, och panelen minns det."""

    def __init__(self, title: str, large: Iterable[QAction], small: Iterable[QAction], icon_size: QSize, parent=None):
        super().__init__(parent)
        self.title = title
        self.header = QToolButton(self)
        self.header.setText(title)
        self.header.setCheckable(True)
        self.header.setAutoRaise(True)
        self.header.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.header.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.header.setStyleSheet("QToolButton { border: none; padding: 3px; }")
        self.large, self.small = ButtonGrid(large, icon_size, self), ButtonGrid(small, icon_size, self)
        line = QFrame(self)
        line.setFrameShape(QFrame.Shape.HLine)
        line.setFrameShadow(QFrame.Shadow.Sunken)
        column = QVBoxLayout(self)
        column.setContentsMargins(4, 0, 4, 0)
        column.setSpacing(2)
        for widget in (self.header, self.large, self.small, line):
            column.addWidget(widget)
        self.set_icon_size(icon_size)
        self.header.setChecked(_stored(f"open/{title}", True))
        self.header.toggled.connect(self._toggled)
        self._show_open(self.header.isChecked())

    @property
    def actions_shown(self) -> list[QAction]:
        return [button.defaultAction() for grid in (self.large, self.small) for button in grid.buttons]

    def set_icon_size(self, size: QSize) -> None:
        self.large.set_icon_size(QSize(round(size.width() * LARGE), round(size.height() * LARGE)))
        self.small.set_icon_size(size)

    def _toggled(self, opened: bool) -> None:
        QgsSettings().setValue(f"{KEY}open/{self.title}", opened)
        self._show_open(opened)

    def _show_open(self, opened: bool) -> None:
        self.header.setArrowType(Qt.ArrowType.DownArrow if opened else Qt.ArrowType.RightArrow)
        for grid in (self.large, self.small):
            grid.setVisible(opened and bool(grid.buttons))


class DrawPanel(QDockWidget):
    """Panelen. Den syns så länge en plan är öppen, om man inte har stängt den (se ``follow_plan``)."""

    def __init__(self, icon_size: QSize, parent=None):
        super().__init__(TITLE, parent)
        self.setObjectName("DetaljplanDrawPanel")  # QGIS minns panelens plats under namnet
        self._icon_size = QSize(icon_size)
        self.new_place = False  # första gången: se attach och follow_plan
        self.sections: list[Section] = []
        content = QWidget()
        self._column = QVBoxLayout(content)
        self._column.setContentsMargins(0, 2, 0, 2)
        self._column.setSpacing(4)
        self._column.addStretch(1)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        area.setWidget(content)
        self._area = area
        self.setWidget(area)
        self._fit_width()
        self.toggleViewAction().triggered.connect(self._remember)
        self.hide()

    def add_section(self, title: str, large: Iterable[Optional[QAction]], small: Iterable[Optional[QAction]] = ()) -> None:
        """Lägger till en grupp. ``None`` (ett av QGIS verktyg som inte hittades) hoppas över, och en tom grupp visas inte."""
        large, small = ([a for a in tools if a is not None] for tools in (large, small))
        if not large and not small:
            return
        section = Section(title, large, small, self._icon_size)
        self.sections.append(section)
        self._column.insertWidget(self._column.count() - 1, section)

    @property
    def tools(self) -> list[QAction]:
        return [action for section in self.sections for action in section.actions_shown]

    def button_for(self, action: QAction) -> Optional[QToolButton]:
        grids = [grid for section in self.sections for grid in (section.large, section.small)]
        return next((button for grid in grids for button in grid.buttons if button.defaultAction() is action), None)

    def set_icon_size(self, size: QSize) -> None:
        if size == self._icon_size:
            return
        self._icon_size = QSize(size)
        for section in self.sections:
            section.set_icon_size(size)
        self._fit_width()

    def _fit_width(self) -> None:
        """Plats för fyra stora knappar i bredd, och för rullisten."""
        self._area.setMinimumWidth(2 * (round(self._icon_size.width() * LARGE) + PADDING) + 30)
        self._preferred = 4 * (round(self._icon_size.width() * LARGE) + PADDING + 1) + 30

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt-namn
        return QSize(self._preferred, super().sizeHint().height())

    # -- synlig eller inte ---------------------------------------------------------------
    def follow_plan(self, has_plan: bool) -> None:
        show = has_plan and _stored("visible", True)
        if show != self.isHidden():
            return
        window = self.parent()
        beside = [d for d in window.findChildren(QDockWidget) if d.isVisible() and not d.isFloating()
                  and window.dockWidgetArea(d) == Qt.DockWidgetArea.LeftDockWidgetArea] if window is not None else []
        widths = [dock.width() for dock in beside]
        self.setVisible(show)
        if show and self.new_place:
            # Första gången: panelen får sin egen bredd av kartan. Annars tar QGIS den från panelerna bredvid (Lager).
            self.new_place = False
            window.resizeDocks([*beside, self], [*widths, self.sizeHint().width()], Qt.Orientation.Horizontal)

    def _remember(self, visible: bool) -> None:
        QgsSettings().setValue(KEY + "visible", bool(visible))

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt-namn
        """Krysset på panelen (eller menyn): den ska förbli stängd tills man öppnar den igen."""
        self._remember(False)
        super().closeEvent(event)


def attach(iface, panel: DrawPanel) -> None:
    """Sätter panelen på sin plats från förra gången, annars som en egen kolumn mellan QGIS paneler och kartan."""
    window = iface.mainWindow()
    if window is None:
        return
    if not window.restoreDockWidget(panel):
        window.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, panel, Qt.Orientation.Horizontal)
        panel.new_place = True
