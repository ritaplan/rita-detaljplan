"""Fönstret Bestämmelser från pdf: listan som AI-assistenten har lämnat. Användaren granskar varje rad, ändrar det som blev fel
och importerar de ikryssade. Upplägget är importrapportens. Kartan är inte låst, så att man kan fortsätta samtalet med AI:n."""
from __future__ import annotations

from typing import Callable, Optional

from qgis.PyQt.QtCore import QEvent, QSignalBlocker, Qt, QTimer
from qgis.PyQt.QtGui import QPixmap
from qgis.PyQt.QtWidgets import (QAbstractItemView, QCheckBox, QDialogButtonBox, QHBoxLayout, QHeaderView, QLabel, QPushButton,
                                 QStyle, QStyledItemDelegate, QTableWidget, QTableWidgetItem, QVBoxLayout)

from ..controller import PlanController
from ..core import catalog as cat
from ..core import corrections, pdf_page
from ..core.pdf_list import CHECK, FOUND, FREE, UNTRANSLATED, Item
from . import theme
from .bestammelse_dialog import BestammelseDialog
from .dialog_window import DialogWindow, MessageBox
from .icons import icon
from .richtext import as_text, plain
from .window_driver import users_choice

# utfall -> (namn, förklaring, färg)
OUTCOMES = {
    CHECK: ("Kontrollera", "AI:n är osäker, eller så saknas något. Dubbelklicka för att ändra raden, eller kryssa i den om den "
                           "stämmer.", "warning"),
    FOUND: ("Fanns i katalogen", "Boverkets katalog har en egen bestämmelse för det här.", None),
    FREE: ("Fritext", "Katalogen har ingen färdig formulering. Pdf:ens text läggs under rätt rubrik.", None),
    UNTRANSLATED: ("Har inte tolkats", "Pdf:ens text behålls ordagrant med en av Boverkets tolkningsbestämmelser, för äldre "
                                       "planer.", None),
}
TICK, OUTCOME, SOURCE, RESULT, LABEL, NOTE = range(6)
COLUMNS = ("Ta med", "Utfall", "I pdf:en", "Blir", "Beteckning", "Att kontrollera")
WIDTHS = {SOURCE: 3, RESULT: 3, NOTE: 2}  # hur bredden som blir över delas


def label_text(row: dict, label: str) -> str:
    """Beteckningen på kartan, och pdf:ens om den är en annan."""
    own = (row.get("beteckning") or "").strip()
    return own + (f" ({label} i pdf:en)" if label and label != own else "")


class RowDelegate(QStyledItemDelegate):
    """Utan fokusram runt en enskild cell: det är hela raden som är markerad."""

    def initStyleOption(self, option, index) -> None:  # noqa: N802 - Qt-namn
        super().initStyleOption(option, index)
        option.state &= ~QStyle.StateFlag.State_HasFocus


class Clip(QLabel):
    """Biten av pdf:en där den markerade raden står. Den ritas när raden markeras."""
    HEIGHT = 170

    def __init__(self):
        super().__init__()
        self._pictures: dict[tuple, QPixmap] = {}
        self.setAccessibleName("Utklipp ur pdf:en")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumWidth(1)  # bilden skalas till fönstret, inte tvärtom
        self.setFixedHeight(self.HEIGHT)
        self.setFrameShape(QLabel.Shape.StyledPanel)
        self.hide()

    def show_place(self, place: Optional[tuple]) -> None:
        self.setVisible(place is not None)
        if place is None:
            return
        if place not in self._pictures:
            path, page, part = place
            picture = QPixmap()
            try:
                picture.loadFromData(pdf_page.render(path, page, pdf_page.around(part))[0])
            except pdf_page.PdfError as exc:
                self.setText(str(exc))
                return
            self._pictures[place] = picture
        self._place = place
        self._scale()
        self.setToolTip(f"Sida {place[1]} i pdf:en")

    def _scale(self) -> None:
        picture = self._pictures[self._place]
        ratio = self.devicePixelRatioF()
        scaled = picture.scaled(self.contentsRect().size() * ratio, Qt.AspectRatioMode.KeepAspectRatio,
                                Qt.TransformationMode.SmoothTransformation)
        scaled.setDevicePixelRatio(ratio)
        self.setPixmap(scaled)

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt-namn
        super().resizeEvent(event)
        if not self.pixmap().isNull():
            self._scale()


class PdfListWindow(DialogWindow):
    def __init__(self, controller: PlanController, catalog_provider: Callable[[], cat.Catalog], parent=None):
        super().__init__(parent)
        self.controller, self._catalog = controller, catalog_provider
        self._plan: Optional[str] = None  # planen som listan hör till
        self._items: list[Item] = []
        self.setWindowTitle("Bestämmelser från pdf")
        self.setWindowIcon(icon("import_plan.svg"))
        self.resize(1100, 640)
        self.setMinimumSize(720, 420)
        self.heading = plain(QLabel())
        self.heading.setWordWrap(True)
        self.heading.setStyleSheet("font-weight: bold;")
        help_text = QLabel("Jämför varje rad med pdf:en och dubbelklicka på en rad för att ändra den. Rader som inte är ikryssade "
                           "tas inte med. De importerade bestämmelserna finns i fönstret Tilldela bestämmelser, tills du har lagt "
                           "dem på en yta.")
        help_text.setWordWrap(True)
        theme.mute(help_text)
        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setAccessibleName("Bestämmelser")
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setWordWrap(True)
        self.table.setItemDelegate(RowDelegate(self.table))
        self.table.verticalHeader().setVisible(False)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.table.viewport().installEventFilter(self)
        self.clip = Clip()
        self.months = QCheckBox()
        self.problem = plain(QLabel())
        self.problem.setWordWrap(True)
        self.problem.setStyleSheet(theme.text_style("error"))
        self.btn_edit = QPushButton("Ändra…")
        self.btn_forget = QPushButton()
        self.btn_forget.setToolTip("När du byter bestämmelse på en rad och importerar den föreslår AI:n samma bestämmelse nästa gång "
                                   "formuleringen dyker upp. Valen sparas på den här datorn.")
        users_choice(self.btn_forget)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.btn_import = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Stäng")
        users_choice(self.btn_import)  # det är användaren som godkänner listan
        bottom = QHBoxLayout()
        bottom.addWidget(self.btn_edit)
        bottom.addWidget(self.btn_forget)
        bottom.addStretch(1)
        bottom.addWidget(self.buttons)
        layout = QVBoxLayout(self)
        layout.addWidget(self.heading)
        layout.addWidget(help_text)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.clip)
        layout.addWidget(self.months)
        layout.addWidget(self.problem)
        layout.addLayout(bottom)
        self._fit_timer = QTimer(self)
        self._fit_timer.setSingleShot(True)
        self._fit_timer.timeout.connect(self._fit_columns)
        self.table.itemChanged.connect(self._ticked)
        self.table.itemSelectionChanged.connect(self._refresh_buttons)
        self.table.itemDoubleClicked.connect(lambda cell: self.edit() if cell.column() != TICK else None)
        self.btn_edit.clicked.connect(lambda _checked=False: self.edit())
        self.btn_forget.clicked.connect(lambda _checked=False: self.forget_choices())
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)

    def catalog(self) -> cat.Catalog:
        return self.controller.versioned(self._catalog())

    def reload(self) -> None:
        """Visar den aktiva planens lista, som den är nu."""
        plans = self.controller.pdf_list
        self._plan, self._items = plans.plan, plans.items(self.catalog())
        new = sum(not item.saved for item in self._items)
        old = len(self._items) - new
        parts = [("1 ny bestämmelse" if new == 1 else f"{new} nya bestämmelser") + (f" från {plans.source}" if plans.source else "")] if new else []
        parts += [f"{old} importerad{'' if old == 1 else 'e'} sedan tidigare"] if old else []
        self.heading.setText((", ".join(parts) or "Listan är tom") + ".")
        self._show_months()
        self.problem.setText("")
        self.problem.hide()
        self._show_choices()
        self._fill()

    def _show_choices(self) -> None:
        count = corrections.count()
        self.btn_forget.setText(f"Glöm mina val ({count})…")
        self.btn_forget.setVisible(count > 0)

    def forget_choices(self) -> None:
        """AI:n slutar föreslå det som användaren har valt tidigare. Listan och planen ändras inte."""
        yes = MessageBox.StandardButton.Yes
        if MessageBox.question(self, "Glöm mina val", "Ska AI:n glömma bestämmelserna som du har valt för formuleringar i äldre "
                                                      "planer? Listan och planen ändras inte.") == yes:
            corrections.forget()
            self._show_choices()

    def _show_months(self) -> None:
        months = self.controller.pdf_list.months
        self.months.setVisible(months is not None)
        if months is None:
            return
        now = self.controller.implementation_months()
        length = f"{months // 12} år" if months % 12 == 0 else f"{months} månader"
        free = now is None and self.controller.editing
        self.months.setText(f"Genomförandetid {length}: lägg i Planens uppgifter" + (
            "" if free else f" (där står redan {now} månader)" if now is not None else " (klicka på pennan först)"))
        self.months.setEnabled(free)
        self.months.setChecked(free)

    def _fill(self) -> None:
        built = self.controller.pdf_list.rows(self.catalog())
        chosen = self.table.currentRow()
        blocker = QSignalBlocker(self.table)
        self.table.setRowCount(len(self._items))
        for place, item in enumerate(self._items):
            name, explanation, colour = OUTCOMES[item.outcome]
            problems = item.problems()
            row = built.get(item)
            source = f"{item.label}  {item.text}".strip()
            texts = ("", name, source, item.display(), label_text(row, item.label) if row else item.label,
                     " ".join([*problems, *([item.note] if item.note else [])]))
            for column, text in enumerate(texts):
                cell = QTableWidgetItem(text)
                cell.setToolTip(as_text(explanation if column == OUTCOME else text))
                cell.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
                cell.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
                if column == TICK:
                    if not problems:
                        cell.setFlags(cell.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                    cell.setCheckState(Qt.CheckState.Checked if item.chosen and not problems else Qt.CheckState.Unchecked)
                elif colour is not None and column in (OUTCOME, NOTE):
                    cell.setForeground(theme.brush(colour))
                self.table.setItem(place, column, cell)
        if 0 <= chosen < len(self._items):
            self.table.selectRow(chosen)
        blocker.unblock()
        self._fit_columns()
        self._refresh_buttons()

    def _fit_columns(self) -> None:
        """Texterna delar på bredden, så att hela raden syns utan att rulla i sidled."""
        for column in (TICK, OUTCOME, LABEL):
            self.table.resizeColumnToContents(column)
        self.table.setColumnWidth(LABEL, min(self.table.columnWidth(LABEL), 150))
        room = self.table.viewport().width() - sum(self.table.columnWidth(c) for c in (TICK, OUTCOME, LABEL))
        for column, share in WIDTHS.items():
            self.table.setColumnWidth(column, max(room * share // sum(WIDTHS.values()), 80))
        self.table.resizeRowsToContents()

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 - Qt-namn
        if event.type() == QEvent.Type.Resize:
            self._fit_timer.start(0)
        return super().eventFilter(obj, event)

    def _ticked(self, cell: QTableWidgetItem) -> None:
        if cell.column() == TICK:
            self._items[cell.row()].chosen = cell.checkState() == Qt.CheckState.Checked
            self._refresh_buttons()

    def _refresh_buttons(self) -> None:
        place = self.table.currentRow()
        self.clip.show_place(self._items[place].place if 0 <= place < len(self._items) and self.table.selectedItems() else None)
        self.btn_edit.setEnabled(0 <= self.table.currentRow() < len(self._items) and bool(self.table.selectedItems()))
        count = sum(item.chosen and not item.problems() for item in self._items)
        new = any(not item.saved for item in self._items)
        self.btn_import.setText(f"Importera {count} bestämmelse{'' if count == 1 else 'r'}" if new else "Spara listan")
        self.btn_import.setEnabled(bool(self._items) and (count > 0 or not new))

    def edit(self) -> None:
        """Byter bestämmelse, eller ändrar värden, formulering och beteckning, i den vanliga dialogen."""
        place = self.table.currentRow()
        if not 0 <= place < len(self._items):
            return
        item = self._items[place]
        dialog = BestammelseDialog(self.catalog(), None, item.entry, item.values if item.entry is not None else None,
                                   item.formulation, self, label=item.own_label)
        dialog.setWindowTitle("Ändra bestämmelsen från pdf")
        if item.entry is None and self.controller.digitising:
            dialog.chk_interp.setChecked(True)
        if dialog.exec():
            entry = dialog.selected_entry()
            if item.entry is None or entry.id != item.entry.id:
                item.index, item.corrected = None, True
            item.entry, item.values, item.formulation = entry, dialog.values(), dialog.custom_formulation()
            item.own_label = dialog.label() or item.own_label
            item.check, item.note, item.chosen = False, "", True
            self._fill()
        dialog.deleteLater()

    def reject(self) -> None:
        self.controller.pdf_list.forget_edits()
        super().reject()

    def accept(self) -> None:
        plans = self.controller.pdf_list
        if plans.plan is None or plans.plan != self._plan or plans.items(self.catalog()) is not self._items:
            self.problem.setText("En annan plan är aktiv, eller så har listan ändrats. Stäng fönstret och öppna det igen.")
            self.problem.show()
            return
        months = plans.months if self.months.isEnabled() and self.months.isChecked() else None
        plans.accept(self.catalog())
        if months is not None and self.controller.editing and self.controller.implementation_months() is None:
            self.controller.set_decision({**self.controller.decision_values(), "genomforandetid": months})
        super().accept()
