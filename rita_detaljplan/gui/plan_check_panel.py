"""Panelen "Kontrollera planen" i nederkant av QGIS, med två rutor: NGP-kontrollen (``ValidationPanel``) och
topologikontrollen (``TopologyPanel``). De har en gemensam knapp för att kontrollera igen och en gemensam rad för att byta aktiv
plan. Panelen kan vara öppen medan man redigerar. Den läser inte om sig själv medan man ritar, så att raden man arbetar med
inte försvinner, men knappen säger till när planen har ändrats."""
from __future__ import annotations

from typing import Optional

from qgis.PyQt.QtCore import QEvent, QSize, Qt
from qgis.PyQt.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSplitter, QVBoxLayout, QWidget

from ..controller import PlanController
from .check_panel import again_button, dress_panel, set_stale
from .flow_layout import FlowLayout
from .plan_switcher import build_plan_switcher
from .topology_panel import TopologyPanel
from .validation_panel import ValidationPanel


class CheckArea(QWidget):
    """En av rutorna: namnet, antalet fel och varningar med det som visas på raden under, listan, och knapparna under den."""

    def __init__(self, text: str, content, buttons: list[QPushButton]):
        super().__init__()
        self.list = content.list
        title = QLabel(text)
        title.setStyleSheet("font-weight: bold;")
        content.summary.setStyleSheet("font-weight: normal;")
        self.counts = QHBoxLayout()
        self.counts.setSpacing(8)
        for widget in (content.summary, *content.filters.values()):
            content.top_row.removeWidget(widget)
            self.counts.addWidget(widget, 1 if widget is content.summary else 0)
        content.top_row.insertWidget(0, title, 1)
        self.buttons = QWidget()
        flow = FlowLayout(self.buttons)
        grid = content.layout().itemAt(0).layout()  # se check_grid: rubrikraden, hörnet, listan och knapparnas spalt
        beside = [grid.itemAtPosition(0, 1).widget(), grid.itemAtPosition(1, 1).widget()]
        for button in buttons:
            flow.addWidget(button)
        for widget in beside:
            if widget not in buttons:
                grid.removeWidget(widget)
                widget.hide()
        grid.removeWidget(content.list)
        grid.addLayout(self.counts, 1, 0)
        grid.addWidget(content.list, 2, 0)
        grid.addWidget(self.buttons, 3, 0)
        grid.setHorizontalSpacing(0)
        grid.setRowStretch(1, 0)
        grid.setRowStretch(2, 1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(content)


class EvenSplitter(QSplitter):
    """Delar lika mellan rutorna tills användaren själv drar i strecket mellan dem."""

    def __init__(self, orientation):
        super().__init__(orientation)
        self._dragged = False
        self.splitterMoved.connect(lambda _place, _index: self._moved())

    def _moved(self) -> None:
        self._dragged = True
        self.share()

    def event(self, event) -> bool:
        done = super().event(event)
        if event.type() in (QEvent.Type.Resize, QEvent.Type.LayoutRequest, QEvent.Type.Show):
            self.share()
        return done

    def share(self) -> None:
        if not self.isVisible():
            return
        if not self._dragged:
            self.setSizes([max(self.width(), self.height())] * self.count())
        # lika mycket plats för knapparna, så att listorna slutar på samma höjd när den ena rutans knappar tar två rader
        rows = [self.widget(place).buttons for place in range(self.count())]
        beside = self.orientation() == Qt.Orientation.Horizontal
        height = max(row.layout().heightForWidth(row.width()) for row in rows) if beside else 0
        for row in rows:
            row.setMinimumHeight(height)


class PlanCheckPanel(QWidget):
    def __init__(self, validation: ValidationPanel, topology: TopologyPanel, controller: PlanController, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Kontrollera planen")
        self.validation, self.topology, self._controller = validation, topology, controller
        self._switcher: Optional[QWidget] = None
        self.btn_again = again_button()
        self.btn_again.setIconSize(QSize(14, 14))  # lika hög som de andra knapparna
        self.btn_again.setToolTip("Kör båda kontrollerna igen.")
        self.btn_again.clicked.connect(self.reload)
        validation.btn_again.setVisible(False)  # den gemensamma knappen gäller båda rutorna

        self._top_row = QHBoxLayout()
        boxes = [CheckArea("NGP-kontroll", validation, [validation.btn_next, validation.btn_show, validation.btn_swap,
                                                        validation.btn_swap_all]),
                 CheckArea("Topologikontroll", topology, [topology.btn_apply, topology.btn_show, topology.btn_all,
                                                         topology.btn_none, topology.btn_fill, topology.btn_remove])]
        self.splitter = EvenSplitter(Qt.Orientation.Horizontal)
        self.splitter.setChildrenCollapsible(False)
        for box in boxes:
            self.splitter.addWidget(box)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(2, 0, 2, 0)
        layout.setSpacing(2)
        layout.addLayout(self._top_row)
        layout.addWidget(self.splitter, 1)
        layout.addWidget(self._line())
        shared = QHBoxLayout()  # mitt under båda rutorna, eftersom den gäller båda
        shared.setContentsMargins(6, 4, 6, 6)
        shared.addWidget(self.btn_again, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addLayout(shared)
        self.rebuild_switcher()
        dress_panel(self)
        for content, box in zip((validation, topology), boxes):  # lika höga rader, så att listorna börjar på samma höjd
            content.top_row.addStrut(topology.tolerance.sizeHint().height())
            box.counts.addStrut(max(choice.sizeHint().height() for choice in topology.filters.values()))

        topology.fixed.connect(validation.reload)  # en rättad gräns kan ha varit ett fel också i NGP-kontrollen
        controller.changed.connect(self._mark_stale)

    @staticmethod
    def _line() -> QFrame:
        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setStyleSheet("color: palette(mid);")
        return line

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt-namn
        """Panelen öppnas så låg att kartan syns, med ungefär sex rader i listorna. Den går att dra högre och lägre."""
        return QSize(super().sizeHint().width(), self.minimumSizeHint().height() + 80)

    def docked_at(self, area) -> None:
        """Rutorna ligger bredvid varandra i nederkant, och under varandra när panelen flyttas till sidan."""
        beside = area in (Qt.DockWidgetArea.LeftDockWidgetArea, Qt.DockWidgetArea.RightDockWidgetArea)
        self.splitter.setOrientation(Qt.Orientation.Vertical if beside else Qt.Orientation.Horizontal)
        self.splitter.share()

    def rebuild_switcher(self) -> None:
        """Raden för att byta aktiv plan (bara när fler än en plan är laddad). Byggs om varje gång panelen öppnas, eftersom
        planer kan ha lagts till eller tagits bort sedan sist."""
        if self._switcher is not None:
            self._top_row.removeWidget(self._switcher)
            self._switcher.deleteLater()
        self._switcher = build_plan_switcher(self._controller, self.reload, self)
        if self._switcher is not None:
            self._switcher.layout().setContentsMargins(6, 4, 6, 0)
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
