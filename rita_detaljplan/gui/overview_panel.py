"""Panelen med en översikt över planen: varje bestämmelse eller innehållstyp på en rad, med antalet objekt. Klickar man på en
rad markeras alla objekt som har den och kartan zoomar till dem. Panelen följer med när planen ändras.

Filen är gemensam för Rita Detaljplan och Rita Översiktsplan."""
from __future__ import annotations

from typing import Callable, Hashable, Iterable, Optional

from qgis.core import QgsRectangle, QgsVectorLayer
from qgis.PyQt.QtCore import QSize, Qt, QTimer
from qgis.PyQt.QtWidgets import (QAbstractItemView, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QTreeWidget,
                                 QTreeWidgetItem, QVBoxLayout, QWidget)

from ..core.overview import Entry
from .richtext import as_text

WAIT_MS = 300  # så länge väntar panelen efter en ändring, så att en åtgärd i flera steg bara läses en gång
MARGIN = 1.3  # luft runt objekten när kartan zoomar till dem
MIN_EXTENT = 20.0  # kartenheter: en ensam punkt har ingen storlek att zooma till
KEY = Qt.ItemDataRole.UserRole


def zoom_to_selected(canvas, layers: Iterable[QgsVectorLayer]) -> None:
    """Zoomar till det som är markerat i lagren, även när kartan visas i ett annat koordinatsystem."""
    extent = QgsRectangle()
    for layer in layers:
        box = layer.boundingBoxOfSelected() if layer.selectedFeatureCount() else QgsRectangle()
        if not box.isNull():
            box = canvas.mapSettings().layerExtentToOutputExtent(layer, box)
            extent = QgsRectangle(box) if extent.isNull() else QgsRectangle(extent)
            extent.combineExtentWith(box)
    if extent.isNull():
        return
    extent.scale(MARGIN)
    if max(extent.width(), extent.height()) < MIN_EXTENT:
        extent = extent.buffered(MIN_EXTENT / 2)
    canvas.setExtent(extent)
    canvas.refresh()


class _Tree(QTreeWidget):
    def sizeHint(self) -> QSize:  # noqa: N802 - Qt-namn: låg från början, så att kartan syns
        return QSize(320, 110)


class OverviewPanel(QWidget):
    """``read()`` ger raderna och ``show(key)`` markerar objekten i kartan. ``words`` är rubrikerna för kolumnerna namn och
    beskrivning, och ``empty`` det som står när planen inte har något."""

    def __init__(self, read: Callable[[], list[Entry]], show: Callable[[Hashable], object], words: tuple[str, str], empty: str,
                 parent=None):
        super().__init__(parent)
        self._read, self._show, self._empty = read, show, empty
        self.entries: list[Entry] = []
        self.search = QLineEdit()
        self.search.setPlaceholderText("Sök")
        self.search.setClearButtonEnabled(True)
        self.search.setMaximumWidth(260)
        self.summary = QLabel()
        self.tree = _Tree()
        self.tree.setHeaderLabels([*words, "Antal"])
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tree.setAllColumnsShowFocus(True)
        header = self.tree.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        top = QHBoxLayout()
        top.addWidget(self.search)
        top.addWidget(self.summary, 1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 2, 4, 2)
        layout.setSpacing(2)
        layout.addLayout(top)
        layout.addWidget(self.tree, 1)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(WAIT_MS)
        self._timer.timeout.connect(self.reload)
        self.search.textChanged.connect(self._fill)
        self.tree.itemClicked.connect(self._chosen)
        self.tree.itemActivated.connect(self._activated)
        self.reload()

    def showEvent(self, event) -> None:  # noqa: N802 - Qt-namn
        """Planen kan ha ändrats medan panelen var stängd eller låg bakom en annan flik."""
        super().showEvent(event)
        self._timer.start()

    def plan_changed(self) -> None:
        if self.isVisible():
            self._timer.start()

    def reload(self) -> None:
        self._timer.stop()
        entries = self._read()
        if entries != self.entries or not self.summary.text():
            self.entries = entries
            self._fill()

    def _fill(self, *_) -> None:
        current = self.selected_key()
        words = self.search.text().casefold().split()
        found = [e for e in self.entries if all(w in f"{e.group} {e.name} {e.detail}".casefold() for w in words)]
        self.tree.clear()
        groups: dict[str, QTreeWidgetItem] = {}
        for entry in found:
            parent = groups.get(entry.group)
            if parent is None:
                parent = groups[entry.group] = QTreeWidgetItem([entry.group])
                parent.setFlags(Qt.ItemFlag.ItemIsEnabled)  # en rubrik går att fälla ihop men inte välja
                self.tree.addTopLevelItem(parent)
                parent.setFirstColumnSpanned(True)
                font = parent.font(0)
                font.setBold(True)
                parent.setFont(0, font)
                parent.setExpanded(True)
            item = QTreeWidgetItem(parent, [entry.name, " ".join(entry.detail.split()), str(entry.count)])
            item.setData(0, KEY, entry.key)
            item.setTextAlignment(2, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            if entry.detail:
                item.setToolTip(1, as_text(entry.detail))
            if entry.key == current:
                self.tree.setCurrentItem(item)
        self.summary.setText(self._empty if not self.entries else "Inget matchar sökningen." if not found
                             else "Klicka på en rad för att visa var den finns i kartan.")

    def selected_key(self) -> Optional[Hashable]:
        item = self.tree.currentItem()
        return item.data(0, KEY) if item is not None else None

    def _chosen(self, item: QTreeWidgetItem, *_) -> None:
        key = item.data(0, KEY)
        if key is not None:
            self._show(key)

    def _activated(self, item: QTreeWidgetItem, *_) -> None:
        if self.tree.hasFocus():  # Retur; ett klick har redan visat raden
            self._chosen(item)
