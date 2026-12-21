"""Dialogen "Kontrollera planen": avvikelser mot Lantmäteriets regler, med val att visa dem i kartan."""
from __future__ import annotations

from typing import Callable, Optional

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QBrush, QColor
from qgis.PyQt.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QListWidget,
                                 QListWidgetItem, QMessageBox, QPushButton, QVBoxLayout)

from ..controller import PlanController
from ..core import validation
from ..core.assignments import AssignmentError
from ..core.validation import ERROR, INFO, WARNING, WRONG_FORM_KIND, Issue
from ..core.variants import Swap
from .plan_switcher import build_plan_switcher

MARKS = {ERROR: "✘", WARNING: "▲", INFO: "•"}
COLORS = {ERROR: QColor(179, 38, 30), WARNING: QColor(176, 110, 0), INFO: QColor(90, 90, 90)}
NOTE = ("Fel stoppar leveransen till NGP. Varningar ger en varning hos NGP eller bör ses över. "
        "Dubbelklicka på en rad för att visa ytan i kartan.")
MAX_LINES = 15  # så många bestämmelser räknas upp innan man byter alla


def _short(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= 60 else text[:57].rstrip() + "…"


class ValidationDialog(QDialog):
    def __init__(self, run: Callable[[], list[Issue]], show: Callable[[Issue], None], parent=None, *,
                 controller: Optional[PlanController] = None, find_swaps: Optional[Callable[[], list[Swap]]] = None,
                 apply_swaps: Optional[Callable[[list[Swap]], tuple[int, list[str]]]] = None):
        """``find_swaps`` och ``apply_swaps``: bestämmelser för fel användningsform som har en exakt motsvarighet för rätt
        form, och det som byter dem (se ``core.variants``). Utan dem visas inte knapparna."""
        super().__init__(parent)
        self.setWindowTitle("Kontrollera planen")
        self.setMinimumSize(560, 420)
        self._run = run
        self._show = show
        self._find_swaps, self._apply_swaps = find_swaps, apply_swaps
        self.issues: list[Issue] = []
        self.swaps: dict[tuple, list[Swap]] = {}  # (tabell, yta) -> byten som går att göra
        self._switcher = build_plan_switcher(controller, self.reload, self) if controller is not None else None

        self.summary = QLabel()
        self.summary.setStyleSheet("font-weight: bold;")
        note = QLabel(NOTE)
        note.setWordWrap(True)
        note.setEnabled(False)
        self.filters = {}
        filter_row = QHBoxLayout()
        for severity, label in ((ERROR, "Fel"), (WARNING, "Varningar"), (INFO, "Att fylla i")):
            box = QCheckBox(label)
            box.setChecked(True)
            box.toggled.connect(self._fill)
            self.filters[severity] = box
            filter_row.addWidget(box)
        filter_row.addStretch(1)
        self.list = QListWidget()
        self.list.setWordWrap(True)
        self.list.itemDoubleClicked.connect(lambda *_: self.show_selected())
        self.list.itemSelectionChanged.connect(self._update_buttons)
        self.btn_show = QPushButton("Visa i kartan")
        self.btn_show.clicked.connect(self.show_selected)
        self.btn_again = QPushButton("Kontrollera igen")
        self.btn_again.clicked.connect(self.reload)
        self.btn_swap = QPushButton("Byt till rätt variant")
        self.btn_swap.clicked.connect(self.swap_selected)
        self.btn_swap_all = QPushButton()
        self.btn_swap_all.clicked.connect(self.swap_all)
        self.swap_note = QLabel()
        self.swap_note.setWordWrap(True)
        swap_row = QHBoxLayout()
        swap_row.addWidget(self.btn_swap)
        swap_row.addWidget(self.btn_swap_all)
        swap_row.addWidget(self.swap_note, 1)
        buttons = QHBoxLayout()
        buttons.addWidget(self.btn_show)
        buttons.addWidget(self.btn_again)
        buttons.addStretch(1)
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close.button(QDialogButtonBox.StandardButton.Close).setText("Stäng")
        close.rejected.connect(self.reject)
        buttons.addWidget(close)

        layout = QVBoxLayout(self)
        if self._switcher is not None:
            layout.addWidget(self._switcher)
        layout.addWidget(self.summary)
        layout.addWidget(note)
        layout.addLayout(filter_row)
        layout.addWidget(self.list, 1)
        layout.addLayout(swap_row)
        layout.addLayout(buttons)
        self.reload()

    def reload(self) -> None:
        self.issues = self._run()
        self.swaps = {}
        self.swap_note.clear()
        if self._find_swaps is not None and any(i.kind == WRONG_FORM_KIND for i in self.issues):
            for swap in self._find_swaps():
                self.swaps.setdefault((swap.table, swap.fid), []).append(swap)
        self._fill()

    def _fill(self, *_) -> None:
        self.list.clear()
        self.summary.setText(validation.summary(self.issues))
        for issue in self.issues:
            if not self.filters[issue.severity].isChecked():
                continue
            code = f"[{issue.code}] " if issue.code else ""
            item = QListWidgetItem(f"{MARKS[issue.severity]}  {issue.where}: {code}{issue.text}{self._swap_text(issue)}")
            item.setForeground(QBrush(COLORS[issue.severity]))
            item.setData(Qt.ItemDataRole.UserRole, issue)
            self.list.addItem(item)
        self._update_buttons()

    def selected_issue(self) -> Optional[Issue]:
        item = self.list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item is not None else None

    def _update_buttons(self) -> None:
        issue = self.selected_issue()
        self.btn_show.setEnabled(issue is not None and issue.locatable)
        count = sum(len(found) for found in self.swaps.values())
        self.btn_swap.setVisible(count > 0)
        self.btn_swap.setEnabled(bool(self._swaps_for(issue)))
        self.btn_swap_all.setVisible(count > 1)
        self.btn_swap_all.setText(f"Byt alla ({count})…")

    # -- byt till rätt variant --------------------------------------------------------------
    def _swaps_for(self, issue: Optional[Issue]) -> list[Swap]:
        if issue is None or issue.kind != WRONG_FORM_KIND:
            return []
        return self.swaps.get((issue.table, issue.fid), [])

    def _swap_text(self, issue: Issue) -> str:
        found = self._swaps_for(issue)
        if not found:
            return ""
        texts = list(dict.fromkeys(f"”{_short(s.text)}”" for s in found))
        forms = sorted({s.new.anvandningsform.lower() for s in found})
        return f" {', '.join(texts)} finns också för {' och '.join(forms)} och kan bytas."

    def swap_selected(self) -> None:
        self._swap(self._swaps_for(self.selected_issue()))

    def swap_all(self) -> None:
        found = [swap for group in self.swaps.values() for swap in group]
        if found and self._confirm(found):
            self._swap(found)

    def _confirm(self, found: list[Swap]) -> bool:
        counts: dict[tuple, int] = {}
        for swap in found:
            key = (_short(swap.text), swap.old.anvandningsform.lower(), swap.new.anvandningsform.lower())
            counts[key] = counts.get(key, 0) + 1
        lines = [f"• {text}: från {old} till {new} ({count} st)" for (text, old, new), count in counts.items()]
        if len(lines) > MAX_LINES:
            lines = lines[:MAX_LINES] + [f"… och {len(lines) - MAX_LINES} bestämmelser till"]
        box = QMessageBox(self)
        box.setTextFormat(Qt.TextFormat.PlainText)  # formuleringarna kan komma från en fil
        box.setWindowTitle("Byt alla till rätt variant")
        box.setText(f"Byt {len(found)} bestämmelser till den användningsform de ligger på? Ibland är det i stället "
                    "användningen som är fel, så titta igenom listan först.")
        box.setInformativeText("\n".join(lines))
        yes = box.addButton("Byt alla", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Avbryt", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        return box.clickedButton() is yes

    def _swap(self, found: list[Swap]) -> None:
        if not found or self._apply_swaps is None:
            return
        try:
            done, problems = self._apply_swaps(found)
        except AssignmentError as exc:
            self.swap_note.setText(str(exc))
            return
        self.reload()
        text = f"{done} {'bestämmelse bytt' if done == 1 else 'bestämmelser bytta'}. Avsluta redigeringen för att spara."
        if problems:
            text += f" {len(problems)} kunde inte bytas: {problems[0]}"
        self.swap_note.setText(text)

    def show_selected(self) -> None:
        issue = self.selected_issue()
        if issue is not None and issue.locatable:
            self._show(issue)
