"""Det AI-assistentens verktyg når i QGIS fönster: kartan, ångra och Rita Detaljplans egna fönster."""
from __future__ import annotations

from typing import Callable, Optional

from qgis.core import QgsApplication, QgsCoordinateTransform, QgsProject, QgsRectangle

from ..controller import Candidate
from ..core.ai_window_tools import ToolError
from . import file_choice, notices
from .legend_settings_dialog import LegendSettingsDialog
from .window_driver import DriverError, WindowDriver


class AssistantHost:
    def __init__(self, toolbar):
        self._toolbar = toolbar
        self.undo, self.redo = toolbar.undo_actions.undo, toolbar.undo_actions.redo
        self.driver = WindowDriver(toolbar.panels)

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

    def start_editing(self) -> None:
        """Som pennan, men alltid med den aktiva planen: en annan väljs med verktyget byt_plan."""
        self._toolbar.start_active()

    def refresh(self) -> None:
        self._toolbar.refresh()

    # -- fönstren --------------------------------------------------------------------------------
    def command(self, name: str) -> Callable:
        """Kommandona i menyn Rita Detaljplan (se ``DetaljplanPlugin.initGui``)."""
        return self._toolbar.commands[name]

    def window_action(self, name: str) -> tuple[Optional[Callable], str]:
        """(det som öppnar fönstret, varför det inte går just nu)."""
        bar = self._toolbar
        bar.refresh()  # det AI:n nyss gjort kan ha tänt eller släckt knappen
        action = {"ny_plan": bar.act_new, "databas": bar.act_database, "checka_ut": bar.act_checkout,
                  "planens_uppgifter": bar.act_info, "kontroll": bar.act_validate, "leverans": bar.act_deliver,
                  "planbeskrivning": bar.act_planbeskrivning, "importera_geometrier": bar.act_import}.get(name)
        if action is not None:
            return action.trigger, "" if action.isEnabled() else f"Går inte just nu. {action.toolTip()}"
        if name == "avsluta_redigering":
            return bar.stop, "" if bar.controller.editing else "Planen är inte öppen för redigering."
        if name == "teckenforklaring_installningar":
            return lambda: LegendSettingsDialog(parent=bar.iface.mainWindow()).exec(), ""
        return bar.commands.get(name), "" if name in bar.commands else "Kommandot finns inte."

    def assign(self, table: str, fid: int) -> Callable:
        bar = self._toolbar
        candidate = Candidate(table, fid, bar.controller.describe_area(table, fid))
        return lambda: bar.open_assign_window([candidate])

    def show_pdf_list(self) -> None:
        self._toolbar.open_pdf_list()

    def choose_pdf(self, picked: Callable[[list[str]], None]) -> None:
        paths, _ = file_choice.FileDialog.getOpenFileNames(self._toolbar.iface.mainWindow(), "Välj pdf:erna som AI-assistenten ska läsa",
                                                           "", "Pdf och inskannade kartor (*.pdf *.tif *.tiff *.png *.jpg *.jpeg)")
        picked(paths)

    def window_text(self, title: str = "", rows_of: str = "", first: int = 1, strict: bool = False) -> str:
        """Det öppna fönstret som text. ``strict``: det är ett fel om inget är öppet."""
        try:
            return self.driver.read(title, rows_of, first)
        except DriverError as exc:
            if strict:
                raise ToolError(str(exc)) from exc
            return "Inget fönster är öppet." if self.driver.blocking() is None else str(exc)

    # -- filer och meddelanden -------------------------------------------------------------------
    @staticmethod
    def answer_file(path: str) -> None:
        file_choice.answer(path)

    @staticmethod
    def file_waiting() -> bool:
        return file_choice.waiting()

    @staticmethod
    def file_problem() -> str:
        return file_choice.problem

    @staticmethod
    def message_count() -> int:
        return notices.last()

    @staticmethod
    def messages(after: int) -> list[str]:
        return notices.since(after)

    def all_messages(self) -> str:
        lines = [f"{clock} {kind}: {text}" for _, clock, kind, text in notices.recent] or ["Rita Detaljplan har inte sagt något än."]
        for item in self._toolbar.iface.messageBar().items():
            if item.title() != notices.TITLE:
                lines.append(f"QGIS: {item.title()} {item.text()}".strip()[:400])
        for task in QgsApplication.taskManager().activeTasks():
            lines.append(f"Pågår: {task.description()} ({task.progress():.0f} %)")
        return "\n".join(lines)
