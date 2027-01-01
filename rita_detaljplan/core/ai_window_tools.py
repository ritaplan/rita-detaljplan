"""AI-assistentens verktyg för det runt planen: kartan, andra lager, ångra, planens uppgifter och fönstren.

Verktygen som ritar finns i ``core.ai_tools``. De här behöver QGIS fönster, som de når genom ``host`` (se
``gui.assistant_host``)."""
from __future__ import annotations

import math
from typing import Callable, Optional

from qgis.core import QgsCoordinateTransform, QgsCsException, QgsFeatureRequest, QgsGeometry, QgsPointXY, QgsVectorLayer

from qgis.PyQt.QtCore import QTimer

from ..controller import ASSIGN_TARGETS
from . import rules
from .project import find_plan_group, plan_groups

WINDOWS = {"ny_plan": "Ny detaljplan", "oppna_plan": "Öppna detaljplan", "databas": "Databashanteraren",
           "importera_leverans": "Importera leverans", "checka_ut": "Checka ut", "tilldela": "Tilldela bestämmelser",
           "planens_uppgifter": "Planens uppgifter", "kontroll": "Kontrollera planen", "leverans": "Leverans och export",
           "arkivpaket": "Skapa arkivpaket", "kontrollera_arkivpaket": "Kontrollera arkivpaket",
           "planbeskrivning": "Tagga planbeskrivning", "importera_geometrier": "Importera geometrier",
           "planmosaik": "Öppna planmosaik", "exportera_dxf": "Exportera plankartan till DXF", "teckenforklaring_installningar": "Inställningar för teckenförklaring",
           "ngp_installningar": "Inställning anslutning NGP", "uppdatera_katalogen": "Uppdatera planbestämmelsekatalogen",
           "avsluta_redigering": "Avsluta redigering", "stang_plan": "Stäng aktiv plan", "om": "Om Rita Detaljplan"}
MAX_FEATURES, MAX_SHORT, MAX_VALUE = 100, 400, 80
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

    def _las_lager(self, lager: Optional[str] = None, avstand: float = 50, mitt: Optional[list] = None, sok: str = "",
                   kort: str = "nej") -> Callable[[], str]:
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
        if plan_layer is None:
            raise ToolError("Ingen detaljplan är öppen.")
        if mitt is not None:
            if len(mitt) != 2 or not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in mitt):
                raise ToolError("mitt ska vara [x, y].")
            plan = QgsGeometry.fromPointXY(QgsPointXY(*mitt))
        else:
            plan = rules.plan_geometry(plan_layer)
        wanted = " ".join(sok.casefold().split())
        if plan is None and not wanted:
            raise ToolError("Planområdet är inte ritat: ange mitt eller sok, så läses det som ligger där.")
        near = plan.buffer(max(float(avstand), 0.0), 8) if plan is not None and not wanted else None
        most = MAX_SHORT if kort == "ja" else MAX_FEATURES
        lines, more = [], False
        if layer.isSpatial():
            transform = QgsCoordinateTransform(layer.crs(), plan_layer.crs(), self.controller.project)
            request = QgsFeatureRequest()
            if near is not None:
                try:
                    request.setFilterRect(transform.transformBoundingBox(near.boundingBox(), QgsCoordinateTransform.ReverseTransform))
                except QgsCsException as exc:
                    raise ToolError("Lagrets koordinatsystem går inte att räkna om till planens.") from exc
            for feature in layer.getFeatures(request):
                if wanted and not any(wanted in " ".join(str(value).casefold().split()) for value in feature.attributes() if value is not None):
                    continue
                geometry = QgsGeometry(feature.geometry())
                try:
                    if geometry.isNull() or geometry.transform(transform) != 0 or (near is not None and not geometry.intersects(near)):
                        continue
                except QgsCsException:
                    continue
                if len(lines) == most:
                    more = True
                    break
                facts = "; ".join(f"{field.name()}: {str(value)[:MAX_VALUE]}" for field, value in
                                  zip(layer.fields(), feature.attributes()) if value is not None and str(value) not in ("", "NULL"))
                lines.append(self._coordinates(geometry) if kort == "ja" else f"{facts or '(inga uppgifter)'} | {self._coordinates(geometry)}")
        self.did = f"Läste lagret {layer.name()[:MAX_VALUE]}"
        if more:
            lines.append(f"(Fler än {most} objekt: {'sök efter något mer bestämt' if wanted else 'välj ett mindre avstånd'})")
        return lambda: "\n".join(lines) or ("Inga träffar i lagret." if wanted else "Lagret har inget där.")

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
        self.did = "Började rita"
        if self.controller.editing:
            return lambda: "Planen är öppen för redigering."
        finish = self._later(self._need_host().start_editing)

        def result() -> str:
            text = finish()
            return ("Planen är öppen för redigering.\n" if self.controller.editing else "Planen är inte öppen för redigering än.\n") + text

        return result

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
    def _later(self, action: Callable[[], object], file: str = "", answer: Optional[Callable[[], str]] = None) -> Callable[[], str]:
        """Kör ``action`` strax efter att verktyget startat, och svarar med fönstret som då är öppet. En dialogruta väntar
        på svar inne i ``action``: svaret till AI:n får inte vänta på den. ``answer``: svaret, i stället för fönstrets text."""
        host, failure, answered = self._need_host(), [], []
        before = host.message_count()

        def run() -> None:
            try:
                action()
            except Exception as exc:  # noqa: BLE001 - felet ska bli ett svar till AI:n
                if answered:
                    raise  # svaret är redan skickat: visa felet i QGIS
                failure.append(str(exc))

        host.answer_file(file)
        QTimer.singleShot(0, run)

        def finish() -> str:
            answered.append(True)
            problem = host.file_problem()
            unused = file and host.file_waiting()
            host.answer_file("")
            said = list(dict.fromkeys([*self._notes, *host.messages(before)]))
            if failure or problem:
                raise ToolError(" ".join([*failure, *filter(None, [problem]), *said]))
            if unused:
                said.append("Ingen filruta har öppnats än, så fil användes inte. Ange fil igen i nästa steg om det behövs.")
            return "\n".join([*said, host.window_text() if answer is None else answer()])

        return finish

    def _oppna_fonster(self, fonster: str, yta: str = "", fil: str = "") -> Callable[[], str]:
        if fonster == "tilldela":
            self._editing()
            if not yta:
                raise ToolError("Ange yta: den som ska få bestämmelser.")
            table, feature = self._find(yta)
            if table not in ASSIGN_TARGETS:
                raise ToolError("Ytan kan inte få bestämmelser.")
            action = self._need_host().assign(table, feature.id())
        else:
            action, problem = self._need_host().window_action(fonster)
            if problem:
                raise ToolError(problem)
        self.did = f"Öppnade {WINDOWS[fonster]}"
        return self._later(action, fil)

    def _las_fonster(self, fonster: str = "", rader_i: str = "", fran_rad: float = 1) -> Callable[[], str]:
        self.did = "Läste fönstret"
        return lambda: self._need_host().window_text(fonster, rader_i, int(fran_rad), strict=True)

    def _styr_fonster(self, flik: str = "", falt: Optional[list] = None, tryck: str = "", fil: str = "") -> Callable[[], str]:
        falt = falt or []
        for item in falt:
            if not isinstance(item, dict) or set(item) != {"kontroll", "varde"} or not all(isinstance(v, str) for v in item.values()):
                raise ToolError("Varje fält ska ha kontroll och varde, båda som text.")
        if not (flik or falt or tryck):
            raise ToolError("Ange flik, falt eller tryck.")
        self.did = "Styrde fönstret"
        return self._later(lambda: self._steer(flik, falt, tryck), fil)

    def _steer(self, tab: str, fields: list, press: str) -> None:
        done = []

        def tell() -> None:
            self.did = "; ".join(done)[:200] or self.did

        driver = self._need_host().driver
        try:
            if tab:
                done.append(f"Valde fliken {driver.choose_tab(tab)}")
            for item in fields:
                done.append(f"Fyllde i {driver.fill(item['kontroll'], item['varde'])}")
            if press:
                name, click = driver.button(press)
                done.append(f"Tryckte på {name}")
                tell()  # knappen kan öppna ett fönster som väntar på svar
                click()
        except driver.Error as exc:
            raise ToolError(f"{exc}" + (f" Det här blev gjort: {'; '.join(done)}." if done else "")) from exc
        finally:
            tell()

    def _las_meddelanden(self) -> Callable[[], str]:
        self.did = "Läste meddelanden"
        return lambda: self._need_host().all_messages()

    def _byt_plan(self, plan: str = "") -> Callable[[], str]:
        groups = {group.name(): group for group in plan_groups(self.controller.project)}
        if plan not in groups:
            self.did = "Läste listan över planer"
            if plan or not groups:
                raise ToolError(f"Planen finns inte. Öppna planer: {', '.join(groups) or 'inga'}.")
            active = find_plan_group(self.controller.project)
            return lambda: "Öppna planer: " + ", ".join(n + (" (aktiv)" if g is active else "") for n, g in groups.items())
        if self.controller.editing:
            raise ToolError("Avsluta redigeringen först, med oppna_fonster avsluta_redigering.")
        self.controller.activate_plan(groups[plan])
        self._need_host().refresh()
        self.did = f"Bytte till planen {plan}"
        return lambda: self.did + "."
