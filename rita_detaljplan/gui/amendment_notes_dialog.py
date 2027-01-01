"""Dialogen som visar vad en ändring av detaljplanen har tagit bort och ändrat."""
from __future__ import annotations

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QGuiApplication
from qgis.PyQt.QtWidgets import (QDialogButtonBox, QHeaderView, QLabel, QPushButton, QTreeWidget, QTreeWidgetItem,
                                 QVBoxLayout)

from . import theme
from .dialog_window import DialogWindow
from .provision_decisions_dialog import describe_area

TITLES = {"borttagen": "Borttagen", "ändrad": "Ändrad", "ny form": "Ny form på ytan"}
ORDER = list(TITLES)


class AmendmentNotesDialog(DialogWindow):
    """``notes`` = ``controller.amendment_notes(nummer)``."""

    def __init__(self, notes: list[dict], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Borttaget och ändrat")
        self.notes = sorted(notes, key=lambda n: (ORDER.index(n["vad"]) if n.get("vad") in ORDER else 9, n.get("text") or ""))
        hint = QLabel("Bestämmelser som fanns före ändringen och som du har tagit bort eller ändrat sedan den lades till, med "
                      "texten som den var. Listan levereras inte till NGP: använd den till planbeskrivningen."
                      if notes else "Inget av det som fanns före ändringen har tagits bort eller ändrats sedan den lades till. "
                      "Det som gjorts före dess, eller i ett annat program, syns inte här.")
        hint.setWordWrap(True)
        theme.mute(hint)
        self.list = QTreeWidget()
        self.list.setAccessibleName("Borttaget och ändrat")
        self.list.setHeaderLabels(["Vad", "Bestämmelse före ändringen", "Yta"])
        self.list.setRootIsDecorated(False)
        self.list.setMinimumHeight(220)
        for row in self._rows():
            item = QTreeWidgetItem(list(row))
            item.setToolTip(1, row[1])
            self.list.addTopLevelItem(item)
        header = self.list.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.list.setVisible(bool(notes))

        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        self.buttons.button(QDialogButtonBox.StandardButton.Close).setText("Stäng")
        self.btn_copy = QPushButton("Kopiera listan")
        self.btn_copy.setEnabled(bool(notes))
        self.buttons.addButton(self.btn_copy, QDialogButtonBox.ButtonRole.ActionRole)
        self.btn_copy.clicked.connect(lambda: QGuiApplication.clipboard().setText(self.text()))
        self.buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(hint)
        layout.addWidget(self.list, 1)
        layout.addWidget(self.buttons)
        layout.setAlignment(hint, Qt.AlignmentFlag.AlignTop)

    def _rows(self) -> list[tuple[str, str, str]]:
        return [(TITLES.get(note.get("vad"), ""), "  ".join(part for part in (note.get("beteckning"), note.get("text")) if part),
                 describe_area(note.get("lager"), note.get("area"))) for note in self.notes]

    def text(self) -> str:
        """Listan som text, en bestämmelse per rad, att klistra in i planbeskrivningen."""
        return "\n".join(f"{what}: {provision} ({area})" for what, provision, area in self._rows())
