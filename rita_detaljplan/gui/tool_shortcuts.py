"""Kortkommandon för ritverktygen: läser och sparar dem i QGIS egna inställningar (Inställningar → Kortkommandon).

QGIS verktyg bär sina egna kortkommandon. Pluginets egna, och de av QGIS knappar som saknas i kortkommandodialogen (formerna,
Parallell och Vinkelrätt), har ett ombud där (se ``PlanToolBar.register_shortcuts``)."""
from __future__ import annotations

from typing import Callable, Iterable, Optional

from qgis.core import QgsSettings
from qgis.PyQt.QtGui import QKeySequence
from qgis.PyQt.QtWidgets import QAction

GIVEN = "detaljplan_ngp/shortcuts_given/"  # förvalen som redan har satts: den som tar bort ett ska slippa få tillbaka det


class ToolShortcuts:
    """``proxies``: ger verktyg → ombud, för verktygen som har ett. ``names``: ger verktyg → namnet i menyn."""

    def __init__(self, manager, proxies: Callable[[], dict], names: Callable[[], dict] = dict):
        self._manager, self._proxies, self._names = manager, proxies, names

    def _carrier(self, action: QAction) -> QAction:
        return self._proxies().get(action, action)

    def sequence(self, action: QAction) -> QKeySequence:
        return self._carrier(action).shortcut()

    def can_set(self, action: QAction) -> bool:
        return self._carrier(action) in self._manager.listActions()

    def holder(self, sequence: QKeySequence, but: Optional[QAction] = None):
        """Det (``QAction`` eller ``QShortcut``) som redan använder kortkommandot, eller None."""
        found = self._manager.objectForSequence(sequence)
        return None if but is not None and found is self._carrier(but) else found

    def name_of(self, holder) -> str:
        """Namnet att visa för något som ``holder`` har gett."""
        for action, name in self._names().items():
            if self._carrier(action) is holder:
                return name
        text = holder.text() if isinstance(holder, QAction) else holder.whatsThis()
        return text.replace("&", "").rstrip("…") or "ett annat verktyg i QGIS"

    def set(self, action: QAction, sequence: QKeySequence) -> bool:
        """Sätter kortkommandot (tomt tar bort det). Den som hade det förut blir av med det."""
        if not sequence.isEmpty():
            holder = self.holder(sequence, but=action)
            if holder is not None:
                self._manager.setObjectKeySequence(holder, "")
        return self._manager.setObjectKeySequence(self._carrier(action), sequence.toString())

    def give_defaults(self, defaults: Iterable[tuple[str, Optional[QAction], str]]) -> None:
        """Förval (namn, verktyg, tangenter), en gång per verktyg. Ett verktyg som redan har ett kortkommando behåller det, och
        tangenter som något annat använder lämnas i fred."""
        settings = QgsSettings()
        for name, action, keys in defaults:
            if action is None or settings.value(GIVEN + name) is not None or not self.can_set(action):
                continue
            settings.setValue(GIVEN + name, keys)
            sequence = QKeySequence(keys)
            if self.sequence(action).isEmpty() and self.holder(sequence) is None:
                self.set(action, sequence)
