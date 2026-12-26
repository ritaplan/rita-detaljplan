"""Det AI-assistentens verktyg når i QGIS fönster: kartan, ångra och Rita Detaljplans egna fönster."""
from __future__ import annotations

from qgis.core import QgsCoordinateTransform, QgsProject, QgsRectangle
from qgis.PyQt.QtCore import QTimer

from ..core import checkout as co
from ..core.project import plan_groups

OPEN_MS = 300  # svaret till AI:n skickas innan fönstret öppnas, som annars kan låsa QGIS


class AssistantHost:
    def __init__(self, toolbar):
        self._toolbar = toolbar
        self.undo, self.redo = toolbar.undo_actions.undo, toolbar.undo_actions.redo

    def zoom(self, box: QgsRectangle, crs) -> None:
        canvas = self._toolbar.iface.mapCanvas()
        box = QgsRectangle(box)
        box.grow(max(box.width(), box.height(), 10.0) * 0.15)
        target = canvas.mapSettings().destinationCrs()
        if target.isValid() and crs.isValid() and target != crs:
            box = QgsCoordinateTransform(crs, target, QgsProject.instance()).transformBoundingBox(box)
        canvas.setExtent(box)
        canvas.refresh()

    def show_labels(self, on: bool) -> None:
        self._toolbar.act_hide_labels.setChecked(not on)

    def start_editing(self) -> str:
        """Som pennan. Returnerar varför det inte gick, eller en tom text. Frågor besvaras av användaren, inte av AI:n."""
        project = self._toolbar.controller.project
        if len(plan_groups(project)) > 1:
            return "Flera planer är öppna. Be användaren klicka på pennan och välja plan."
        if co.state(project) == co.DATABASE:
            return "Planen ligger i en databas och måste checkas ut. Be användaren klicka på pennan."
        self._toolbar.start()
        return ""

    def open_window(self, name: str) -> str:
        bar = self._toolbar
        bar.refresh()  # det AI:n nyss gjort kan ha tänt eller släckt knappen
        action = {"ny_plan": bar.act_new, "oppna_plan": bar.act_open, "databas": bar.act_database, "checka_ut": bar.act_checkout,
                  "planens_uppgifter": bar.act_info, "kontroll": bar.act_validate, "leverans": bar.act_deliver,
                  "planbeskrivning": bar.act_planbeskrivning, "importera_geometrier": bar.act_import}[name]
        if not action.isEnabled():
            return f"Går inte just nu. {action.toolTip()}"
        QTimer.singleShot(OPEN_MS, action.trigger)
        return ""
