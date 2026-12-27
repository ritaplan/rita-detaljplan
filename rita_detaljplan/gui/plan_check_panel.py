"""Panelen "Kontrollera planen" i nederkant av QGIS, med två rutor: NGP-kontrollen (``ValidationPanel``) och
topologikontrollen (``TopologyPanel``). De har en gemensam knapp för att kontrollera igen och en gemensam rad för att byta aktiv
plan. Panelen kan vara öppen medan man redigerar. Den läser inte om sig själv medan man ritar, så att raden man arbetar med
inte försvinner, men knappen säger till när planen har ändrats."""
from __future__ import annotations

from typing import Optional

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import QGroupBox, QHBoxLayout, QPushButton, QSplitter, QVBoxLayout, QWidget

from ..controller import PlanController
from .check_panel import AGAIN_TEXT, dress_panel, set_stale
from .plan_switcher import build_plan_switcher
from .topology_panel import TopologyPanel
from .validation_panel import ValidationPanel


def _box(title: str, content: QWidget) -> QGroupBox:
    box = QGroupBox(title)
    box.setProperty("card", "none")  # listorna är egna rutor
    layout = QVBoxLayout(box)
    layout.setContentsMargins(2, 2, 2, 2)
    layout.addWidget(content)
    return box


class PlanCheckPanel(QWidget):
    def __init__(self, validation: ValidationPanel, topology: TopologyPanel, controller: PlanController, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Kontrollera planen")
        self.validation, self.topology, self._controller = validation, topology, controller
        self._switcher: Optional[QWidget] = None
        self.btn_again = QPushButton(AGAIN_TEXT)
        self.btn_again.setToolTip("Kör båda kontrollerna igen.")
        self.btn_again.clicked.connect(self.reload)
        validation.btn_again.setVisible(False)  # den gemensamma knappen gäller båda rutorna

        self._top_row = QHBoxLayout()
        self._top_row.addStretch(1)
        self._top_row.addWidget(self.btn_again)
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.addWidget(_box("NGP-kontroll", validation))
        self.splitter.addWidget(_box("Topologikontroll", topology))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 2, 4, 2)
        layout.setSpacing(2)
        layout.addLayout(self._top_row)
        layout.addWidget(self.splitter, 1)
        self.rebuild_switcher()
        dress_panel(self)

        topology.fixed.connect(validation.reload)  # en rättad gräns kan ha varit ett fel också i NGP-kontrollen
        controller.changed.connect(self._mark_stale)

    def docked_at(self, area) -> None:
        """Rutorna ligger bredvid varandra i nederkant, och under varandra när panelen flyttas till sidan."""
        beside = area in (Qt.DockWidgetArea.LeftDockWidgetArea, Qt.DockWidgetArea.RightDockWidgetArea)
        self.splitter.setOrientation(Qt.Orientation.Vertical if beside else Qt.Orientation.Horizontal)

    def rebuild_switcher(self) -> None:
        """Raden för att byta aktiv plan (bara när fler än en plan är laddad). Byggs om varje gång panelen öppnas, eftersom
        planer kan ha lagts till eller tagits bort sedan sist."""
        if self._switcher is not None:
            self._top_row.removeWidget(self._switcher)
            self._switcher.deleteLater()
        self._switcher = build_plan_switcher(self._controller, self.reload, self)
        if self._switcher is not None:
            self._switcher.layout().setContentsMargins(0, 0, 0, 0)
            self._top_row.insertWidget(0, self._switcher)

    def _mark_stale(self) -> None:
        """Planen har ändrats efter kontrollen, av något annat än panelens egna knappar."""
        if self.isVisible() and not (self.validation.busy or self.topology.busy):
            set_stale(self.btn_again, True)
            self.topology.clear_preview()  # ringarna visar var brytpunkterna låg före ändringen

    def reload(self) -> None:
        """Kör båda kontrollerna igen."""
        set_stale(self.btn_again, False)
        self.validation.reload()
        self.topology.reload()
