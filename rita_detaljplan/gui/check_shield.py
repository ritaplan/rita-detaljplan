"""Skölden på knappen Kontrollera planen visar resultatet av den senaste kontrollen: röd med fel, gul med bara varningar, grön
utan anmärkningar och grå när planen inte är kontrollerad eller har ändrats sedan dess. Skölden kontrollerar aldrig planen
själv, så den gör inte ritandet långsammare. Filen är gemensam för Rita Detaljplan och Rita Översiktsplan."""
from __future__ import annotations

from pathlib import Path
from typing import Hashable, Iterable, Optional

from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QAction

ICONS = Path(__file__).resolve().parent.parent / "icons"
UNCHECKED = "Inte kontrollerad än."
CHANGED = "Planen har ändrats sedan den kontrollerades."


def shield_icon(result: Optional[tuple[int, int]]) -> QIcon:
    """Skölden för (antal fel, antal varningar), eller den grå för None."""
    if result is None:
        name = "validate-unknown.svg"
    else:
        name = "validate-error.svg" if result[0] else "validate-warning.svg" if result[1] else "validate.svg"
    return QIcon(str(ICONS / name))


class CheckShield:
    """``actions`` är knappen och menyvalet som får skölden. ``tip`` är läget i ord, till knappens tips."""

    def __init__(self, actions: Iterable[QAction]):
        self._actions = list(actions)
        self._plan: Hashable = None
        self.result: Optional[tuple[int, int]] = None  # (fel, varningar) i den senaste kontrollen, None när den inte gäller
        self.tip = UNCHECKED
        self._show()

    def add(self, action: QAction) -> None:
        self._actions.append(action)
        self._show()

    def checked(self, plan: Hashable, errors: int, warnings: int) -> None:
        """Planen är kontrollerad."""
        self._plan, self.result = plan, (errors, warnings)
        self.tip = (f"Senaste kontrollen: {errors} fel och {warnings} {'varning' if warnings == 1 else 'varningar'}."
                    if errors or warnings else "Senaste kontrollen: inga fel eller varningar.")
        self._show()

    def changed(self) -> bool:
        """Planen har ändrats: resultatet gäller inte längre. Returnerar om skölden bytte utseende."""
        if self.result is None:
            return False
        self.result, self.tip = None, CHANGED
        self._show()
        return True

    def follow(self, plan: Hashable) -> None:
        """Den aktiva planen: resultatet för en annan plan visas inte."""
        if plan != self._plan:
            self._plan, self.result, self.tip = plan, None, UNCHECKED
            self._show()

    def _show(self) -> None:
        for action in self._actions:
            action.setIcon(shield_icon(self.result))
