"""Knapparna Ångra och Gör om: tar tillbaka en hel åtgärd i alla lager den ändrade (se ``core.undo``).

Kortkommandona för QGIS egen Ångra och Gör om (Ctrl+Z och Ctrl+Skift+Z) gör samma sak när ett av planens lager är aktivt.
QGIS egna knappar och menyval är orörda. Filen är gemensam för Rita Detaljplan och Rita Översiktsplan."""
from __future__ import annotations

from pathlib import Path
from typing import Callable, Hashable, Optional

from qgis.gui import QgsMapToolCapture
from qgis.PyQt import sip
from qgis.PyQt.QtCore import QEvent, QObject
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QAction, QWidget

from ..core.undo import UndoHistory

ICONS = Path(__file__).resolve().parent.parent / "icons"
UNDO_TIP = ("Ångra: tar tillbaka det senaste du gjorde i planen, i alla lager det ändrade. Går att använda flera gånger, "
            "tills planen sparas.")
REDO_TIP = "Gör om: gör det du nyss ångrade igen."
NOTHING_TO_UNDO = "Det finns inget att ångra. Det som är sparat går inte att ångra."
NOTHING_TO_REDO = "Det finns inget att göra om."
DRAWING = "Du håller på att rita. Backsteg tar bort den senaste punkten och Esc avbryter; ångra sedan."


class UndoActions(QObject):
    """``plan`` ger den aktiva planens nyckel i historiken (eller None) och ``report`` visar ett meddelande."""

    def __init__(self, iface, history: UndoHistory, plan: Callable[[], Optional[Hashable]],
                 report: Callable[[str], None], parent=None):
        super().__init__(parent)
        self._iface, self._history, self._plan, self._report = iface, history, plan, report
        self.act_undo = QAction(QIcon(str(ICONS / "undo.svg")), "Ångra", self)
        self.act_redo = QAction(QIcon(str(ICONS / "redo.svg")), "Gör om", self)
        self.act_undo.triggered.connect(lambda _checked=False: self.undo())
        self.act_redo.triggered.connect(lambda _checked=False: self.redo())
        history.changed.connect(self.refresh)
        self._native = self._find_native()
        for action in self._native:
            action.installEventFilter(self)
        self.refresh()

    def _find_native(self) -> dict:
        """QGIS egna åtgärder och vad deras kortkommando ska göra i planen."""
        window = self._iface.mainWindow()
        if not isinstance(window, QWidget):
            return {}
        found = {window.findChild(QAction, "mActionUndo"): self.undo, window.findChild(QAction, "mActionRedo"): self.redo}
        found.pop(None, None)
        return found

    def close(self) -> None:
        """Släpper QGIS kortkommandon och lagren (när pluginet stängs av)."""
        for action in self._native:
            if not sip.isdeleted(action):
                action.removeEventFilter(self)
        self._native = {}
        self._history.close()

    def refresh(self, *_) -> None:
        plan = self._plan()
        for action, usable, tip, nothing in (
                (self.act_undo, plan is not None and self._history.can_undo(plan), UNDO_TIP, NOTHING_TO_UNDO),
                (self.act_redo, plan is not None and self._history.can_redo(plan), REDO_TIP, NOTHING_TO_REDO)):
            action.setEnabled(usable)
            action.setToolTip(tip if usable else nothing)

    def _is_drawing(self) -> bool:
        tool = self._iface.mapCanvas().mapTool()
        return isinstance(tool, QgsMapToolCapture) and tool.size() > 0

    def undo(self) -> bool:
        return self._run(self._history.undo)

    def redo(self) -> bool:
        return self._run(self._history.redo)

    def _run(self, action: Callable[[Hashable], bool]) -> bool:
        if self._is_drawing():
            self._report(DRAWING)
            return False
        plan = self._plan()
        done = plan is not None and action(plan)
        if done:
            self._iface.mapCanvas().refresh()
        self.refresh()
        return done

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 - Qt
        """Ctrl+Z i QGIS: är ett av planens lager aktivt ångras hela åtgärden. Annars, eller när det inte finns något steg
        att ångra och medan man ritar, gör QGIS som vanligt."""
        if event.type() != QEvent.Type.Shortcut or watched not in self._native or self._is_drawing():
            return False
        layer = self._iface.activeLayer()
        plan = self._plan()
        if layer is None or plan is None or self._history.plan_of(layer) != plan:
            return False
        return self._native[watched]()
