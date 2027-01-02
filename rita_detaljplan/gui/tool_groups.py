"""Grupper i pluginets verktygsfält, och knappar som delas av verktyg som hör ihop.

En knapp visar ett av sina verktyg, och pilen bredvid ger de andra. Filen är gemensam för Rita Detaljplan och Rita
Översiktsplan."""
from __future__ import annotations

from typing import Iterable, Optional

from qgis.PyQt.QtCore import QSize, Qt
from qgis.PyQt.QtWidgets import QAction, QBoxLayout, QMenu, QSizePolicy, QToolBar, QToolButton, QWidget


class ToolButton(QToolButton):
    """En knapp för ett eller flera verktyg. Den visar i första hand ett verktyg som är på, sedan det man valde sist och annars
    det första som går att använda. Då går knappen (och dess pil) att använda så länge något av verktygen gör det.

    ``menu=False``: verktygen byter av varandra utan meny, som pennan och disketten."""

    def __init__(self, actions: Iterable[QAction], sticky: Iterable[QAction] = (), menu: bool = True, parent=None):
        super().__init__(parent)
        self.tools = list(actions)
        self._chosen = self.tools[0]
        self.setAutoRaise(True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # som knapparna i ett vanligt verktygsfält
        if menu and len(self.tools) > 1:
            choices = QMenu(self)
            choices.setToolTipsVisible(True)  # en grå rad säger varför den är grå
            choices.addActions(self.tools)
            self.set_arrow_menu(choices)
        for action in self.tools:
            action.changed.connect(self._show)
        for action in sticky:  # verktyg som knappen fortsätter att visa när man har valt dem
            # Metod, inte lambda: kopplas bort när knappen tas bort. QGIS egna verktyg finns kvar när pluginet uppdateras.
            action.triggered.connect(self._picked)
        self._show()

    def set_arrow_menu(self, menu: QMenu) -> None:
        """Menyn under pilen bredvid knappen. Själva knappen gör som förut."""
        self.setMenu(menu)
        self.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)

    def set_whole_menu(self, menu: QMenu) -> None:
        """Hela knappen öppnar menyn, så att den inte behöver letas upp under pilen."""
        self.setMenu(menu)
        self.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)

    def _picked(self, _checked: bool = False) -> None:
        self._chosen = self.sender()
        self._show()

    def _show(self) -> None:
        usable = [a for a in self.tools if a.isEnabled()]
        shown = next((a for a in usable if a.isChecked()), None)
        if shown is None:
            shown = self._chosen if self._chosen in usable or not usable else usable[0]
        if self.defaultAction() is not shown:
            self.setDefaultAction(shown)


class ToolGroup(QWidget):
    """Knappar som hör ihop. Namnet syns inte, men läses upp av hjälpmedel."""

    def __init__(self, title: str, buttons: Iterable[ToolButton], parent=None):
        super().__init__(parent)
        self.title, self.buttons = title, list(buttons)
        self.setAccessibleName(title)
        self._row = QBoxLayout(QBoxLayout.Direction.LeftToRight, self)
        self._row.setContentsMargins(0, 0, 0, 0)
        self._row.setSpacing(0)
        for button in self.buttons:
            self._row.addWidget(button)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def set_orientation(self, orientation: Qt.Orientation) -> None:
        """Längs QGIS sida står knapparna i en kolumn."""
        upright = orientation == Qt.Orientation.Vertical
        self._row.setDirection(QBoxLayout.Direction.TopToBottom if upright else QBoxLayout.Direction.LeftToRight)

    def set_icon_size(self, size: QSize) -> None:
        for button in self.buttons:
            button.setIconSize(size)


class ToolGroups:
    """Verktygsfältets grupper. ``tools`` är alla verktyg i ordning, också de som ligger bakom en pil."""

    def __init__(self, toolbar: QToolBar):
        self._toolbar = toolbar
        self.groups: list[ToolGroup] = []
        toolbar.iconSizeChanged.connect(self._set_icon_size)
        toolbar.orientationChanged.connect(self._set_orientation)

    def add(self, title: str, *buttons) -> ToolGroup:
        """Lägger till en grupp. En knapp är en ``QAction`` eller en färdig ``ToolButton``."""
        if self.groups:
            self._toolbar.addSeparator()
        group = ToolGroup(title, [b if isinstance(b, ToolButton) else ToolButton([b]) for b in buttons], self._toolbar)
        group.set_icon_size(self._toolbar.iconSize())
        group.set_orientation(self._toolbar.orientation())
        self._toolbar.addWidget(group)
        self.groups.append(group)
        return group

    @property
    def tools(self) -> list[QAction]:
        return [action for group in self.groups for button in group.buttons for action in button.tools]

    def button_for(self, action: QAction) -> Optional[ToolButton]:
        return next((button for group in self.groups for button in group.buttons if action in button.tools), None)

    def _set_icon_size(self, size: QSize) -> None:
        for group in self.groups:
            group.set_icon_size(size)

    def _set_orientation(self, orientation: Qt.Orientation) -> None:
        for group in self.groups:
            group.set_orientation(orientation)
