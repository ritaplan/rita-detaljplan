"""AI-assistentens verktyg för plankartan som layout: exempellayout, teckenförklaring och PDF."""
from __future__ import annotations

from pathlib import Path
from typing import Callable

from . import example_sheet, layout_export, legend_layout
from .ai_window_tools import ToolError

SHEETS = {example_sheet.format_label(*choice): choice for choice in example_sheet.formats()}


class LayoutTools:
    """Del av ``ai_tools.PlanTools``."""

    def _layout(self, name: str):
        manager = self.controller.project.layoutManager()
        names = [layout.name() for layout in manager.printLayouts()]
        if not names:
            raise ToolError("Projektet har ingen layout. Skapa en med skapa_plankarta.")
        if name not in names and (name or len(names) > 1):
            raise ToolError(f"Välj en layout: {', '.join(names)}.")
        return manager.layoutByName(name or names[0])

    def _need_area(self) -> None:
        if self.controller.plan_feature() is None:
            raise ToolError("Planområdet är inte ritat än.")

    def _skapa_plankarta(self, format: str = "") -> Callable[[], str]:  # noqa: A002 - verktygets svenska namn på uppgiften
        self._need_area()
        if format:
            chosen = SHEETS[format]
        else:
            data = self.controller.sheet_data()
            chosen = example_sheet.suggested_format(data["bounds"], data["scale"])
        self.did = f"Skapade plankartan i {example_sheet.format_label(*chosen)}"
        return self._later(lambda: self._need_host().command("exempellayout")(chosen=chosen))

    def _teckenforklaring(self, layout: str = "") -> Callable[[], str]:
        self._need_area()
        found = self._layout(layout)
        rows, decision = self.controller.legend_data()
        try:
            result = legend_layout.add_legend(found, rows, self._catalog(), decision)
        except legend_layout.LegendError as exc:
            raise ToolError(str(exc)) from exc
        self.did = f"Skapade teckenförklaringen i {found.name()}"
        return lambda: " ".join([self.did + ".", *result.warnings])

    def _exportera_pdf(self, fil: str, layout: str = "") -> Callable[[], str]:
        found = self._layout(layout)
        path = Path(fil).expanduser()
        if path.suffix.lower() != ".pdf" or not path.is_absolute() or not path.parent.is_dir():
            raise ToolError("fil ska vara hela sökvägen till en ny .pdf i en mapp som finns.")
        if path.exists():
            raise ToolError(f"{path.name} finns redan. Välj ett annat namn.")
        try:
            report = layout_export.export_pdf(found, str(path))
        except layout_export.ExportError as exc:
            raise ToolError(str(exc)) from exc
        self.did = f"Exporterade {path.name}"
        return report.text
