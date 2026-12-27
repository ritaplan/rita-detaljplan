"""Grunden för panelen Kontrollera planen: en lista med det kontrollen hittade, som ligger i nederkant av QGIS och kan vara
öppen medan man rättar. Den säger till när planen ändrats efter kontrollen men läser inte om sig själv, så att raden man
arbetar med inte försvinner. Efter en ny kontroll står man kvar på samma ställe i listan.

Varje plugin har sin egen underklass med hur en avvikelse skrivs. Filen är gemensam för Rita Detaljplan och Rita
Översiktsplan."""
from __future__ import annotations

from typing import Callable, Optional

from qgis.PyQt.QtCore import QSize, Qt
from qgis.PyQt.QtWidgets import (QCheckBox, QGridLayout, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton, QVBoxLayout,
                                 QWidget)

from . import theme
from .dialog_window import panel_style
from .icons import icon
from .richtext import plain

AGAIN_TEXT = "Kontrollera igen"
STALE_TEXT = "Kontrollera igen (planen har ändrats)"
LIST_HINT = QSize(320, 54)  # listans önskade storlek: låg, så att panelen öppnas tajt (man kan dra den högre)


class CompactList(QListWidget):
    """En lista som inte ber om mer plats än den behöver för några rader: QListWidget vill annars vara nästan 200
    bildpunkter hög, vilket gör panelen onödigt hög från början. Den växer ändå när panelen dras högre."""

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt-namn
        return LIST_HINT

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(120, 40)


class Notice(QLabel):
    """Resultatraden: syns bara när den har text, så att den inte tar plats i en tajt panel."""

    def __init__(self):
        super().__init__()
        plain(self)
        self.setWordWrap(True)
        self.setVisible(False)

    def setText(self, text: str) -> None:  # noqa: N802 - Qt-namn
        super().setText(text)
        self.setVisible(bool(text))


def again_button() -> QPushButton:
    button = QPushButton(icon("refresh.svg"), AGAIN_TEXT)
    button.setIconSize(QSize(18, 18))
    return button


def check_grid(header: QHBoxLayout, items: QWidget, corner: QWidget, buttons: QWidget) -> QGridLayout:
    """Resultatet och filtren rakt ovanför listan, och knapparna i en kolumn bredvid den."""
    grid = QGridLayout()
    grid.setContentsMargins(0, 0, 0, 0)
    grid.setHorizontalSpacing(8)
    grid.setVerticalSpacing(4)
    grid.addLayout(header, 0, 0)
    grid.addWidget(corner, 0, 1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    grid.addWidget(items, 1, 0)
    grid.addWidget(buttons, 1, 1, Qt.AlignmentFlag.AlignTop)
    grid.setColumnStretch(0, 1)
    grid.setRowStretch(1, 1)
    return grid


def dress_panel(panel: QWidget) -> None:
    """Ger en fast panel samma stil som dialogerna, i temat som gäller nu."""
    panel.setObjectName("ritaPanel")
    panel.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
    panel.setStyleSheet(panel_style())


def set_stale(button: QPushButton, stale: bool) -> None:
    """Knappen Kontrollera igen säger till när planen ändrats efter kontrollen."""
    button.setText(STALE_TEXT if stale else AGAIN_TEXT)
    button.setStyleSheet("font-weight: bold; " + theme.text_style("warning") if stale else "")


class CheckPanel(QWidget):
    """``run()`` kör kontrollen och ger avvikelserna, ``show(avvikelse)`` visar en av dem i kartan. Underklassen anger
    ``FILTERS`` (allvarlighet, etikett) och hur en avvikelse ser ut i listan."""

    FILTERS: tuple[tuple[str, str], ...] = ()

    def __init__(self, run: Callable[[], list], show: Callable[[object], None], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Kontrollera planen")
        self._run, self._show = run, show
        self.issues: list = []
        self.busy = False  # något panelen gör själv pågår: det räknas inte som att planen ändrats
        self._unseen = False  # raden man står på byttes av en ny kontroll och har inte visats än

        self.summary = QLabel()
        self.summary.setStyleSheet("font-weight: bold;")
        self.filters: dict[str, QCheckBox] = {}
        self.list = CompactList()
        self.list.setWordWrap(True)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setToolTip("Dubbelklicka på en rad för att visa den i kartan.")
        self.btn_next = QPushButton("Visa nästa")
        self.btn_next.setToolTip("Går till nästa rad som finns i kartan och visar den. Rätta den och klicka igen.")
        self.btn_show = QPushButton("Visa i kartan")
        self.btn_again = again_button()
        self.result = Notice()

        self.top_row = QHBoxLayout()
        self.top_row.setSpacing(8)
        self.top_row.addWidget(self.summary, 1)
        for severity, label in self.FILTERS:
            box = QCheckBox(label)
            box.setChecked(True)
            box.toggled.connect(self._fill)
            self.filters[severity] = box
            self.top_row.addWidget(box)
        side = QWidget()
        self.column = QVBoxLayout(side)
        self.column.setContentsMargins(0, 0, 0, 0)
        self.column.setSpacing(4)
        self.column.addWidget(self.btn_next)
        self.column.addWidget(self.btn_show)
        self.panel_layout = QVBoxLayout(self)
        self.panel_layout.setContentsMargins(6, 4, 6, 6)
        self.panel_layout.setSpacing(4)
        self.panel_layout.addLayout(check_grid(self.top_row, self.list, self.btn_again, side), 1)
        self.panel_layout.addWidget(self.result)

        self.btn_again.clicked.connect(self.reload)
        self.btn_show.clicked.connect(self.show_selected)
        self.btn_next.clicked.connect(self.show_next)
        self.list.itemDoubleClicked.connect(lambda *_: self.show_selected())
        self.list.itemClicked.connect(self._clicked)
        self.list.itemSelectionChanged.connect(self._update_buttons)

    # -- det underklassen anger -----------------------------------------------------------
    def summary_text(self) -> str:
        raise NotImplementedError

    def severity(self, issue) -> str:
        raise NotImplementedError

    def text(self, issue) -> str:
        raise NotImplementedError

    def colour(self, issue) -> str:
        """Namnet på radens färg i ``theme``."""
        raise NotImplementedError

    def locatable(self, issue) -> bool:
        raise NotImplementedError

    # -- kontrollen -----------------------------------------------------------------------
    def mark_stale(self) -> None:
        """Planen har ändrats efter kontrollen (man ritar eller redigerar medan panelen är öppen)."""
        if not self.busy and self.isVisible():
            set_stale(self.btn_again, True)

    def reload(self) -> None:
        """Kör kontrollen igen."""
        self.busy = True
        try:
            self.issues = self._run()
        finally:
            self.busy = False
        set_stale(self.btn_again, False)
        self.result.setText("")
        self._fill()

    def _fill(self, *_) -> None:
        """Fyller listan och ställer sig på samma rad som förut, eller på den som nu ligger på dess plats."""
        row, current = self.list.currentRow(), self.list.currentItem()
        before = current.text() if current is not None else None
        self.list.blockSignals(True)
        self.list.clear()
        for issue in self.issues:
            if not self.filters[self.severity(issue)].isChecked():
                continue
            item = QListWidgetItem(self.text(issue))
            item.setForeground(theme.brush(self.colour(issue)))
            item.setData(Qt.ItemDataRole.UserRole, issue)
            self.list.addItem(item)
        if before is not None and self.list.count():
            same = next((i for i in range(self.list.count()) if self.list.item(i).text() == before), None)
            self.list.setCurrentRow(min(row, self.list.count() - 1) if same is None else same)
            self._unseen = self._unseen or same is None
        self.list.blockSignals(False)
        self.summary.setText(self.summary_text())
        self._update_buttons()

    # -- raden man står på ----------------------------------------------------------------
    def selected_issue(self) -> Optional[object]:
        item = self.list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item is not None else None

    def _clicked(self, *_) -> None:
        self._unseen = False

    def _update_buttons(self) -> None:
        issue = self.selected_issue()
        self.btn_show.setEnabled(issue is not None and self.locatable(issue))
        self.btn_next.setEnabled(any(self._locatable_row(i) for i in range(self.list.count())))

    def _locatable_row(self, row: int) -> bool:
        return self.locatable(self.list.item(row).data(Qt.ItemDataRole.UserRole))

    def show_selected(self) -> None:
        issue = self.selected_issue()
        if issue is not None and self.locatable(issue):
            self._unseen = False
            self._show(issue)

    def show_next(self) -> None:
        """Visar nästa rad som finns i kartan. Efter den sista börjar det om från början."""
        count = self.list.count()
        start = self.list.currentRow() + (0 if self._unseen else 1)
        for step in range(count):
            row = (start + step) % count
            if self._locatable_row(row):
                self.list.setCurrentRow(row)
                self.show_selected()
                return
