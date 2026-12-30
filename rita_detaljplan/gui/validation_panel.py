"""Rutan "NGP-kontroll" i panelen Kontrollera planen (se ``plan_check_panel``): avvikelser mot Lantmäteriets regler, med
val att visa dem i kartan och att byta en bestämmelse till rätt variant."""
from __future__ import annotations

from typing import Callable, Optional

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import QPushButton

from ..core import validation
from ..core.assignments import AssignmentError
from ..core.validation import ERROR, INFO, WARNING, WHOLE_USE_KIND, WRONG_FORM_KIND, Issue
from ..core.variants import Swap
from .check_panel import CheckPanel
from .dialog_window import MessageBox as QMessageBox

MARKS = {ERROR: "✘", WARNING: "▲", INFO: "•"}
COLORS = {ERROR: "error", WARNING: "warning", INFO: "muted"}
MAX_LINES = 15  # så många bestämmelser räknas upp innan man byter alla


def _short(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= 60 else text[:57].rstrip() + "…"


class ValidationPanel(CheckPanel):
    FILTERS = ((ERROR, "Fel"), (WARNING, "Varningar"), (INFO, "Att fylla i"))

    def __init__(self, run: Callable[[], list[Issue]], show: Callable[[Issue], None], parent=None, *,
                 find_swaps: Optional[Callable[[], list[Swap]]] = None,
                 apply_swaps: Optional[Callable[[list[Swap]], tuple[int, list[str]]]] = None,
                 divide: Optional[Callable[[Optional[list[int]]], int]] = None):
        """``find_swaps`` och ``apply_swaps``: bestämmelser för fel användningsform som har en exakt motsvarighet för rätt
        form, och det som byter dem (se ``core.variants``). Utan dem visas inte knapparna. ``divide``: delar
        upp egenskapsytor som gäller hela användningsområdet på delarna där det går att bygga (se ``core.whole_use``)."""
        super().__init__(run, show, parent)
        self._find_swaps, self._apply_swaps = find_swaps, apply_swaps
        self._divide = divide
        self.swaps: dict[tuple, list[Swap]] = {}  # (tabell, yta) -> byten som går att göra
        self.filters[ERROR].setToolTip("Fel stoppar leveransen till NGP.")
        self.filters[WARNING].setToolTip("Varningar ger en varning hos NGP eller bör ses över.")
        self.btn_swap = QPushButton("Byt till rätt variant")
        self.btn_swap.clicked.connect(self.swap_selected)
        self.btn_swap_all = QPushButton()
        self.btn_swap_all.clicked.connect(self.swap_all)
        self.column.insertWidget(2, self.btn_swap)
        self.column.insertWidget(3, self.btn_swap_all)
        self.btn_divide = QPushButton("Dela upp på delarna")
        self.btn_divide.clicked.connect(self.divide_selected)
        self.column.insertWidget(4, self.btn_divide)
        self.reload()

    def reload(self) -> None:
        self.swaps = {}
        super().reload()
        if self._find_swaps is not None and any(i.kind == WRONG_FORM_KIND for i in self.issues):
            for swap in self._find_swaps():
                self.swaps.setdefault((swap.table, swap.fid), []).append(swap)
            self._fill()

    def summary_text(self) -> str:
        return validation.summary(self.issues)

    def severity(self, issue: Issue) -> str:
        return issue.severity

    def text(self, issue: Issue) -> str:
        code = f"[{issue.code}] " if issue.code else ""
        return f"{MARKS[issue.severity]}  {issue.where}: {code}{issue.text}{self._swap_text(issue)}"

    def colour(self, issue: Issue) -> str:
        return COLORS[issue.severity]

    def locatable(self, issue: Issue) -> bool:
        return issue.locatable

    def _update_buttons(self) -> None:
        super()._update_buttons()
        issue = self.selected_issue()
        self.btn_divide.setVisible(self._divide is not None and any(i.kind == WHOLE_USE_KIND for i in self.issues))
        self.btn_divide.setEnabled(issue is not None and issue.kind == WHOLE_USE_KIND)
        count = sum(len(found) for found in self.swaps.values())
        self.btn_swap.setVisible(count > 0)
        self.btn_swap.setEnabled(bool(self._swaps_for(self.selected_issue())))
        self.btn_swap_all.setVisible(count > 1)
        self.btn_swap_all.setText(f"Byt alla ({count})…")

    def divide_selected(self) -> None:
        """Delar upp den valda egenskapsytan och kontrollerar planen igen."""
        issue = self.selected_issue()
        if issue is None or issue.kind != WHOLE_USE_KIND or self._divide is None:
            return
        self.busy = True
        try:
            self._divide([issue.fid])
        except AssignmentError as exc:
            self.result.setText(str(exc))
            return
        finally:
            self.busy = False
        self.reload()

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
        self.busy = True
        try:
            done, problems = self._apply_swaps(found)
        except AssignmentError as exc:
            self.result.setText(str(exc))
            return
        finally:
            self.busy = False
        self.reload()
        text = f"{done} {'bestämmelse bytt' if done == 1 else 'bestämmelser bytta'}. Avsluta redigeringen för att spara."
        if problems:
            text += f" {len(problems)} kunde inte bytas: {problems[0]}"
        self.result.setText(text)
