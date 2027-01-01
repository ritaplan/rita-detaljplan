"""Dialogen där man ser och ändrar vilket beslut planens bestämmelser hör till, när planen har ändrats."""
from __future__ import annotations

from typing import Optional

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import (QAbstractItemView, QComboBox, QDialogButtonBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
                                 QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout)

from ..core import decisions as decisions_module
from . import theme
from .dialog_window import DialogWindow
from .motive_tab import KIND_TITLES

UNLINKED = "Inget beslut"


def describe_area(kind: Optional[str], size) -> str:
    """Ytlagret och ytans storlek, t.ex. "Egenskapsyta, 1 200 m²" (linjer och punkter har ingen storlek)."""
    title = KIND_TITLES.get(kind, "")
    return title if size is None else title + ", " + f"{size:,.0f} m²".replace(",", " ")


class ProvisionDecisionsDialog(DialogWindow):
    """``rows`` = ``controller.provision_rows()``, ``choices`` = [(nummer, beslutet i ord)]. ``links()`` ger de ändrade
    kopplingarna som {radens fid: nummer}."""

    def __init__(self, rows: list[dict], choices: list[tuple[str, str]], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Bestämmelsernas beslut")
        self._titles = dict(choices)
        self._original = {row["fid"]: row["beslut"] for row in rows}
        self._links = dict(self._original)

        hint = QLabel("Markera bestämmelserna som ska byta beslut, välj beslutet under listan och klicka på Koppla. "
                      "Bestämmelser som du lägger till eller ändrar kopplas till det senaste beslutet av sig själva.")
        hint.setWordWrap(True)
        theme.mute(hint)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Sök bland bestämmelserna")
        self.filter.setClearButtonEnabled(True)
        self.list = QTreeWidget()
        self.list.setAccessibleName("Bestämmelser")
        self.list.setHeaderLabels(["Bestämmelse", "Yta", "Beslut"])
        self.list.setRootIsDecorated(False)
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.list.setMinimumHeight(260)
        for row in rows:
            label = f"{row['label']}  " if row["label"] else ""
            item = QTreeWidgetItem([label + row["text"], describe_area(row["kind"], row["size"]), ""])
            item.setData(0, Qt.ItemDataRole.UserRole, row["fid"])
            item.setToolTip(0, row["text"])
            self.list.addTopLevelItem(item)
        header = self.list.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column in (1, 2):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)

        self.target = QComboBox()
        self.target.setAccessibleName("Beslut att koppla till")
        for number, title in choices:
            self.target.addItem(title, number)
        self.target.setCurrentIndex(self.target.count() - 1)
        self.btn_link = QPushButton("Koppla")
        row_layout = QHBoxLayout()
        row_layout.addWidget(QLabel("Koppla de markerade till"))
        row_layout.addWidget(self.target, 1)
        row_layout.addWidget(self.btn_link)

        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Avbryt")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        for widget in (hint, self.filter, self.list):
            layout.addWidget(widget)
        layout.addLayout(row_layout)
        layout.addWidget(self.buttons)

        self.filter.textChanged.connect(self._filter)
        self.list.itemSelectionChanged.connect(self._update)
        self.btn_link.clicked.connect(self.link_selected)
        self._update()

    def _filter(self, text: str) -> None:
        for index in range(self.list.topLevelItemCount()):
            item = self.list.topLevelItem(index)
            hidden = text.strip().lower() not in item.text(0).lower()
            item.setHidden(hidden)
            if hidden:
                item.setSelected(False)  # en rad som inte syns ska inte kopplas om

    def _describe(self, numbers: Optional[str]) -> str:
        parts = decisions_module.split(numbers)
        return " + ".join(self._titles.get(part, part) for part in parts) or UNLINKED

    def _update(self) -> None:
        for index in range(self.list.topLevelItemCount()):
            item = self.list.topLevelItem(index)
            item.setText(2, self._describe(self._links[item.data(0, Qt.ItemDataRole.UserRole)]))
        self.btn_link.setEnabled(bool(self.list.selectedItems()))

    def link_selected(self) -> None:
        for item in self.list.selectedItems():
            self._links[item.data(0, Qt.ItemDataRole.UserRole)] = self.target.currentData()
        self._update()

    def links(self) -> dict[int, Optional[str]]:
        return {fid: numbers for fid, numbers in self._links.items() if numbers != self._original[fid]}
