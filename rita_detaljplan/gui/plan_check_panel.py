"""Panelen "Kontrollera planen" i nederkant av QGIS, med två rutor: NGP-kontrollen (``ValidationPanel``) och
topologikontrollen (``TopologyPanel``). De har en gemensam knapp för att kontrollera igen och en gemensam rad för att byta aktiv
plan. Panelen kan vara öppen medan man redigerar. Den läser inte om sig själv medan man ritar, så att raden man arbetar med
inte försvinner, men knappen säger till när planen har ändrats."""
from __future__ import annotations

from typing import Optional

from qgis.PyQt.QtCore import QEvent, QSize, Qt
from qgis.PyQt.QtWidgets import QDockWidget, QHBoxLayout, QLabel, QPushButton, QSplitter, QToolButton, QVBoxLayout, QWidget

from ..controller import PlanController
from .check_panel import again_button, dress_panel, set_stale
from .flow_layout import FlowLayout
from .plan_switcher import build_plan_switcher
from .topology_panel import TopologyPanel
from .validation_panel import ValidationPanel


class CheckArea(QWidget):
    """En av rutorna. Namnet, antalet fel och varningar och det som visas står på en rad över listan, och knapparna på en rad
    under den. En rad som inte får plats fortsätter på nästa."""

    def __init__(self, text: str, content, buttons: list[QPushButton], extra: tuple = ()):
        super().__init__()
        self.list = content.list
        title = QLabel(text)
        title.setStyleSheet("font-weight: bold;")
        content.summary.setStyleSheet("font-weight: normal;")
        self.header, self.buttons = QWidget(), QWidget()
        above, below = FlowLayout(self.header, 12), FlowLayout(self.buttons)
        for widget in (title, content.summary, *extra, *content.filters.values()):
            above.addWidget(widget)
        for button in buttons:
            below.addWidget(button)
        grid = content.layout().itemAt(0).layout()  # se check_grid: rubrikraden, hörnet, listan och knapparnas spalt
        for widget in (grid.itemAtPosition(0, 1).widget(), grid.itemAtPosition(1, 1).widget()):
            grid.removeWidget(widget)
            widget.hide()
        grid.removeWidget(content.list)
        for row, widget in enumerate((self.header, content.list, self.buttons), 1):  # rubrikraden är tom
            grid.addWidget(widget, row, 0)
            grid.setRowStretch(row, int(widget is content.list))
        grid.setHorizontalSpacing(0)
        content.layout().setContentsMargins(6, 0, 6, 6)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(content)


class TitleBar(QWidget):
    """Panelens titelrad, med knappen som gäller båda rutorna. Den ligger här för att inte ta en egen rad av höjden. Det går
    att dra panelen i raden, som i QGIS egna."""

    def __init__(self, dock: QDockWidget, button: QPushButton):
        super().__init__(dock)
        row = QHBoxLayout(self)
        row.setContentsMargins(8, 4, 6, 2)
        row.setSpacing(4)
        row.addWidget(QLabel(dock.windowTitle()))
        row.addSpacing(8)
        row.addWidget(button)
        row.addStretch(1)
        for text, name, tip, action in (
                ("❐", "Lossa panelen", "Lossar panelen från fönstret, eller sätter tillbaka den.",
                 lambda: dock.setFloating(not dock.isFloating())),
                ("✕", "Stäng", "Stäng panelen.", dock.close)):
            tool = QToolButton()
            tool.setText(text)
            tool.setAccessibleName(name)
            tool.setToolTip(tip)
            tool.setAutoRaise(True)
            tool.clicked.connect(lambda _checked=False, a=action: a())
            row.addWidget(tool)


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
        # lika höga rader, så att listorna börjar och slutar på samma höjd när den ena rutans rad fortsätter på nästa
        areas = [self.widget(place) for place in range(self.count())]
        beside = self.orientation() == Qt.Orientation.Horizontal
        for rows in ([area.header for area in areas], [area.buttons for area in areas]):
            height = max(row.layout().heightForWidth(row.width()) for row in rows) if beside else 0
            for row in rows:
                row.setMinimumHeight(height)


class PlanCheckPanel(QWidget):
    def __init__(self, validation: ValidationPanel, topology: TopologyPanel, controller: PlanController, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Kontrollera planen")
        self.validation, self.topology, self._controller = validation, topology, controller
        self._switcher: Optional[QWidget] = None
        self._title_bar: Optional[TitleBar] = None
        self.btn_again = again_button()
        self.btn_again.setIconSize(QSize(14, 14))  # lika hög som de andra knapparna
        self.btn_again.setToolTip("Kör båda kontrollerna igen.")
        self.btn_again.clicked.connect(self.reload)
        validation.btn_again.setVisible(False)  # den gemensamma knappen gäller båda rutorna

        self._top_row = QHBoxLayout()
        boxes = [CheckArea("NGP-kontroll", validation, [validation.btn_next, validation.btn_show, validation.btn_swap,
                                                        validation.btn_swap_all, validation.btn_divide]),
                 CheckArea("Topologikontroll", topology, [topology.btn_apply, topology.btn_show, topology.btn_all,
                                                         topology.btn_none, topology.btn_fill, topology.btn_remove],
                           (topology.tolerance_label, topology.tolerance))]
        self.splitter = EvenSplitter(Qt.Orientation.Horizontal)
        self.splitter.setChildrenCollapsible(False)
        for box in boxes:
            self.splitter.addWidget(box)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(2, 0, 2, 0)
        layout.setSpacing(2)
        layout.addLayout(self._top_row)
        layout.addWidget(self.splitter, 1)
        self.rebuild_switcher()
        self.dress()
        height = topology.tolerance.sizeHint().height()
        for box in boxes:  # allt i raden står mitt för varandra
            for place in range(box.header.layout().count()):
                box.header.layout().itemAt(place).widget().setMinimumHeight(height)

        topology.fixed.connect(validation.reload)  # en rättad gräns kan ha varit ett fel också i NGP-kontrollen

    def set_title_bar(self, dock: QDockWidget) -> None:
        self._title_bar = TitleBar(dock, self.btn_again)
        dock.setTitleBarWidget(self._title_bar)
        self.dress()

    def dress(self) -> None:
        """Stilen i temat som gäller nu."""
        for widget in (self, self._title_bar):
            if widget is not None:
                dress_panel(widget)

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt-namn
        """Panelen öppnas så låg att kartan syns, med ungefär sex rader i listorna. Den går att dra högre och lägre."""
        return QSize(super().sizeHint().width(), self.minimumSizeHint().height() + 100)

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

    def mark_stale(self) -> None:
        """Planen har ändrats efter kontrollen, av något annat än panelens egna knappar. Verktygsfältet säger till när skölden
        blir grå, så att knappen och skölden säger samma sak: att börja redigera eller spara är inte att ändra planen."""
        if self.isVisible() and not (self.validation.busy or self.topology.busy):
            set_stale(self.btn_again, True)
            self.topology.clear_preview()  # ringarna visar var brytpunkterna låg före ändringen

    def reload(self) -> None:
        """Kör båda kontrollerna igen."""
        set_stale(self.btn_again, False)
        self.validation.reload()
        self.topology.reload()
