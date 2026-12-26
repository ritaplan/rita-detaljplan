"""AI-assistentens verktyg för det runt planen: kartan, andra lager, ångra, planens uppgifter och fönstren.

Verktygen som ritar finns i ``core.ai_tools``. De här behöver QGIS fönster, som de når genom ``host`` (se
``gui.assistant_host``)."""
from __future__ import annotations

from typing import Callable, Optional

from qgis.core import QgsCoordinateTransform, QgsCsException, QgsFeatureRequest, QgsGeometry, QgsVectorLayer

from . import rules

WINDOWS = {"ny_plan": "Ny detaljplan", "oppna_plan": "Öppna detaljplan", "databas": "Databashanteraren",
           "checka_ut": "Checka ut", "planens_uppgifter": "Planens uppgifter", "kontroll": "Kontrollera planen",
           "leverans": "Leverans och export", "planbeskrivning": "Tagga planbeskrivning",
           "importera_geometrier": "Importera geometrier"}
MAX_FEATURES, MAX_VALUE = 100, 80
SYFTE_MAX = 4000


class ToolError(RuntimeError):
    """Verktyget kunde inte köras. Texten går till AI:n, som får försöka på ett annat sätt."""


class WindowTools:
    """Del av ``ai_tools.PlanTools``."""

    def _need_host(self):
        if self.host is None:
            raise ToolError("Verktyget behöver QGIS fönster.")
        return self.host

    # -- kartan ---------------------------------------------------------------------------------
    def _markera(self, ytor: list, zooma: str = "nej") -> Callable[[], str]:
        found = [self._find(str(reference)) for reference in ytor]
        self.controller.clear_selection()
        by_table: dict[str, list[int]] = {}
        for table, feature in found:
            by_table.setdefault(table, []).append(feature.id())
        for table, fids in by_table.items():
            self.controller.layer(table).selectByIds(fids)
        if zooma == "ja" and found:
            box = found[0][1].geometry().boundingBox()
            for _, feature in found[1:]:
                box.combineExtentWith(feature.geometry().boundingBox())
            self._need_host().zoom(box, self.controller.layer(found[0][0]).crs())
        self.did = f"Markerade {len(found)} objekt" if found else "Avmarkerade allt"
        return lambda: self.did + "."

    def _layers(self) -> dict:
        return self.controller.project.mapLayers()

    def _visa_lager(self, lager: str, synligt: str) -> Callable[[], str]:
        on = synligt == "ja"
        if lager == "texter":
            self._need_host().show_labels(on)
            name = "planens texter"
        else:
            layer = self._layers().get(lager)
            node = self.controller.project.layerTreeRoot().findLayer(lager) if layer is not None else None
            if node is None:
                raise ToolError("Lagret finns inte. Lista lagren med las_lager.")
            if on:
                node.setItemVisibilityCheckedParentRecursive(True)
            else:
                node.setItemVisibilityChecked(False)
            name = layer.name()
        self.did = f"{'Tände' if on else 'Släckte'} {name[:MAX_VALUE]}"
        return lambda: self.did + "."

    def _las_lager(self, lager: Optional[str] = None, avstand: float = 50) -> Callable[[], str]:
        if lager is None:
            root = self.controller.project.layerTreeRoot()
            lines = []
            for layer_id, layer in self._layers().items():
                node = root.findLayer(layer_id)
                kind = f"vektor, {layer.featureCount()} objekt" if isinstance(layer, QgsVectorLayer) else "bakgrund, kan inte läsas"
                lines.append(f"{layer_id} | {layer.name()} | {kind} | {'tänt' if node is not None and node.isVisible() else 'släckt'}")
            self.did = "Läste listan över lager"
            return lambda: "\n".join(lines) or "Projektet har inga lager."
        layer = self._layers().get(lager)
        if not isinstance(layer, QgsVectorLayer) or not layer.isValid():
            raise ToolError("Lagret finns inte, eller är inget vektorlager. Lista lagren med las_lager.")
        plan_layer = self.controller.layer("detaljplan")
        plan = rules.plan_geometry(plan_layer) if plan_layer is not None else None
        if plan is None:
            raise ToolError("Rita planområdet först: bara det som ligger vid planen läses.")
        near = plan.buffer(max(float(avstand), 0.0), 4)
        lines, more = [], False
        if layer.isSpatial():
            transform = QgsCoordinateTransform(layer.crs(), plan_layer.crs(), self.controller.project)
            try:
                box = transform.transformBoundingBox(near.boundingBox(), QgsCoordinateTransform.ReverseTransform)
            except QgsCsException as exc:
                raise ToolError("Lagrets koordinatsystem går inte att räkna om till planens.") from exc
            for feature in layer.getFeatures(QgsFeatureRequest().setFilterRect(box)):
                geometry = QgsGeometry(feature.geometry())
                try:
                    if geometry.isNull() or geometry.transform(transform) != 0 or not geometry.intersects(near):
                        continue
                except QgsCsException:
                    continue
                if len(lines) == MAX_FEATURES:
                    more = True
                    break
                facts = "; ".join(f"{field.name()}: {str(value)[:MAX_VALUE]}" for field, value in
                                  zip(layer.fields(), feature.attributes()) if value is not None and str(value) not in ("", "NULL"))
                lines.append(f"{facts or '(inga uppgifter)'} | {self._coordinates(geometry)}")
        self.did = f"Läste lagret {layer.name()[:MAX_VALUE]}"
        if more:
            lines.append(f"(Fler än {MAX_FEATURES} objekt: välj ett mindre avstånd)")
        return lambda: "\n".join(lines) or "Lagret har inget vid planen."

    # -- redigeringen ----------------------------------------------------------------------------
    def _step(self, action: Callable[[], bool], count: float, word: str) -> Callable[[], str]:
        self._editing()
        if count != int(count) or not 1 <= count <= 50:
            raise ToolError("antal ska vara ett heltal mellan 1 och 50.")
        done = 0
        while done < count and action():
            done += 1
        if not done:
            raise ToolError("Det finns inget att göra, eller så håller användaren på att rita.")
        self.did = f"{word} {done} {'ändring' if done == 1 else 'ändringar'}"
        return lambda: self.did + ". Id:n kan ha ändrats: läs planen igen."

    def _angra(self, antal: float = 1) -> Callable[[], str]:
        return self._step(self._need_host().undo, antal, "Ångrade")

    def _gor_om(self, antal: float = 1) -> Callable[[], str]:
        return self._step(self._need_host().redo, antal, "Gjorde om")

    def _borja_rita(self) -> Callable[[], str]:
        if self.controller.layer("detaljplan") is None:
            raise ToolError("Ingen detaljplan är öppen.")
        if not self.controller.editing:
            problem = self._need_host().start_editing()
            if problem or not self.controller.editing:
                raise ToolError(problem or "Planen gick inte att öppna för redigering.")
        self.did = "Började rita"
        return lambda: "Planen är öppen för redigering."

    def _spara(self) -> Callable[[], str]:
        self._editing()
        errors = self.controller.stop_editing(True)
        if errors:
            raise ToolError("Planen kunde inte sparas: " + " ".join(errors))
        self.controller.start_editing()
        self.did = "Sparade planen"
        return lambda: " ".join(["Sparad. Id:n har ändrats: läs planen igen.", *self._notes])

    def _planens_uppgifter(self, **values: str) -> Callable[[], str]:
        if self.controller.plan_feature() is None:
            raise ToolError("Planområdet är inte ritat än.")
        if len(values.get("syfte", "")) > SYFTE_MAX:
            raise ToolError(f"Syftet får vara högst {SYFTE_MAX} tecken.")
        if values:
            self._editing()
            self.controller.set_plan_values({name: value.strip() for name, value in values.items()})
        self.did = f"Ändrade planens uppgifter: {', '.join(values)}" if values else "Läste planens uppgifter"

        def finish() -> str:
            now = [f"{name}: {value or 'inte ifyllt'}" for name, value in self.controller.plan_values().items()]
            left = [f"- {item.text}" for item in self.controller.requirements() if not item.ok]
            return "\n".join([*now, "Återstår före leverans:", *(left or ["Inget."])])

        return finish

    def _ratta_granser(self) -> Callable[[], str]:
        self._editing()
        done, skipped = self.controller.apply_topology(self.controller.topology_changes())
        empty = self.controller.remove_empty_areas()
        self.did = f"Rättade gränser: {done} ställen" if done or empty else "Kontrollerade gränserna"
        return lambda: (f"Rättade {done} ställen, hoppade över {skipped} och tog bort {empty} tomma ytor. "
                        "Kör kontrollera för att se glapp och överlapp som återstår.")

    # -- fönstren --------------------------------------------------------------------------------
    def _oppna_fonster(self, fonster: str) -> Callable[[], str]:
        problem = self._need_host().open_window(fonster)
        if problem:
            raise ToolError(problem)
        self.did = f"Öppnade {WINDOWS[fonster]}"
        return lambda: f"{WINDOWS[fonster]} öppnas i QGIS. Be användaren fylla i och bekräfta där."
