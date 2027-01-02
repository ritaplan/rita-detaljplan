"""Styrenhet för planarbetet: hierarki, redigeringssession och tilldelning av bestämmelser.

Hierarkin är planområde → användning → egenskap:
  * Användningsytor får bara ligga inom planområdet (det som ligger utanför beskärs) och får inte överlappa
    varandra (överlappet klipps bort).
  * Egenskaper får bara ligga inom användningsytorna (beskärs annars).
  * Man kan inte börja rita en användning innan planområdet finns, eller en egenskap innan en användning finns.

Man ritar först geometrin och tilldelar sedan bestämmelser till ytorna (``add_bestammelse`` m.fl.): en yta kan ha
flera bestämmelser, och beteckningen på kartan sätts utifrån dem.
"""
from __future__ import annotations

import json
import sqlite3
import uuid
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Callable, Optional

from qgis.core import (NULL, Qgis, QgsExpressionContext, QgsExpressionContextUtils, QgsGeometry,
                       QgsGeometryParameters, QgsPointXY, QgsProject,
                       QgsProviderRegistry, QgsRectangle, QgsVectorLayer, QgsVectorLayerUtils)
from qgis.PyQt.QtCore import QObject, QTimer, pyqtSignal

from .core import (assignments, export_ngp, geopackage, model, requirements, rows, rules, settings, storage,
                   symbology, topology, validation, variants, versions, vertical, whole_use)
from .core import catalog as cat
from .core import bestammelse as bm
from .core import decisions as decisions_module
from .core import import_ngp as import_ngp_module
from .core import successor as successor_module
from .core.pdf_list import PdfList, saved_rows
from .core.project import (activate_plan_group, apply_attributes, find_layer, is_digitising, set_digitising,
                           set_plan_name, table_of, upgrade_symbology)
from .core.project import catalog_version as project_catalog_version
from .core.project import set_catalog_version as project_set_catalog_version

Notify = Callable[[str], None]
PLAN_LAYER = "detaljplan"
AREA_TABLES = (PLAN_LAYER, cat.USE_LAYER, *cat.PROPERTY_LAYERS)
HELPER_LAYER = "hjalplinje"  # hjälplinjer: ritas fritt och ingår aldrig i leveransen
HELPER_AREA, HELPER_POINT = "hjalpyta", "hjalppunkt"  # hjälpytor och hjälppunkter, på samma sätt
DECISION_TABLE = "beslutsinformation"
DOCUMENT_TABLE = "dokument"
DECISION_FIELDS = ("instansInomKommunen", "diarienummerKommun", "diarienummerFullmaktige", "beslutstyp", "datumPaborjat",
                   "datumAntagande", "datumLagakraft", "genomforandetid", "genomforandetidStartar",
                   "arkividentitetKommun", "foregaendePlansBeteckning", "berordDomsMalnummer")
DOCUMENT_FIELDS = ("roll", "innehall", "huvudomrade", "underlagstyp", "namn", "kortnamn", "datum", "handelse", "lank",
                   "referensIdentitet", "specifikReferens", "beslut")
HELPER_TABLES = (HELPER_POINT, HELPER_LAYER, HELPER_AREA)  # hjälplagren, översta först
EDIT_TABLES = (*AREA_TABLES, *HELPER_TABLES, assignments.ROWS_TABLE, DECISION_TABLE, DOCUMENT_TABLE)
SPLIT_BELOW = {PLAN_LAYER: (cat.USE_LAYER, "egenskap_yta", "egenskap_linje"),  # delas en yta delas dessa också
               cat.USE_LAYER: ("egenskap_yta", "egenskap_linje")}
_SPLIT_NAMES = {cat.USE_LAYER: ("användningsyta", "användningsytor"), "egenskap_yta": ("egenskapsyta", "egenskapsytor"),
                "egenskap_linje": ("egenskapslinje", "egenskapslinjer")}
TITLES = {cat.USE_LAYER: "Användningsområde", "egenskap_yta": "Egenskapsområde", "egenskap_linje": "Egenskapslinje",
          "egenskap_punkt": "Egenskapspunkt", PLAN_LAYER: "Planområde", HELPER_LAYER: "Hjälplinje",
          HELPER_AREA: "Hjälpyta", HELPER_POINT: "Hjälppunkt"}
LABEL_TABLES = ("anvandning_yta", "egenskap_yta", "egenskap_linje")  # objekt vars text kan flyttas (egenskapspunktens står alltid intill punkten)
ASSIGNABLE = ("egenskap_punkt", "egenskap_linje", "egenskap_yta", cat.USE_LAYER)  # det som kan få bestämmelser
# hjälpobjekt som kan få en bestämmelse (och då blir planobjekt)
HELPER_ASSIGNABLE = (HELPER_POINT, HELPER_LAYER, HELPER_AREA)
ASSIGN_TARGETS = (*HELPER_ASSIGNABLE, *ASSIGNABLE)  # det man kan klicka på med verktyget Planbestämmelser
SELECTABLE = (*HELPER_TABLES, *ASSIGNABLE, PLAN_LAYER)  # det som kan markeras, det översta först


def _describe_counts(counts: dict) -> str:
    parts = [f"{n} {_SPLIT_NAMES[table][0 if n == 1 else 1]}" for table, n in counts.items()]
    return ", ".join(parts[:-1]) + (" och " if len(parts) > 1 else "") + parts[-1]


def _creation_order(fid: int) -> tuple:
    """Sorteringsnyckel i den ordning ytorna skapades: sparade objekt (positiva id) först, sedan osparade, vars
    tillfälliga id räknas nedåt (-3 skapades före -4). Den först ritade ytan är den andra ytor anpassar sig till."""
    return (0, fid) if fid >= 0 else (1, -fid)


def _clean(value):
    """Fältvärde utan QGIS NULL; ett datum (QDate, som GeoPackage ger efter sparande) blir ÅÅÅÅ-MM-DD."""
    if value == NULL or value is None:
        return None
    if hasattr(value, "toString") and hasattr(value, "isValid") and not hasattr(value, "toUTC"):
        return value.toString("yyyy-MM-dd") if value.isValid() else None
    return value


@dataclass(frozen=True)
class Summary:
    """Läget i planen: vad som är ritat och vad som återstår."""
    editing: bool = False
    plans: int = 0
    plan_area: float = 0.0
    uses: int = 0
    use_area: float = 0.0
    coverage: float = 0.0  # andel av planområdet som har en användningsyta (0–1)
    properties: int = 0
    unassigned: int = 0  # ytor och linjer som ännu saknar bestämmelse

    @property
    def has_plan(self) -> bool:
        return self.plans > 0

    @property
    def has_use(self) -> bool:
        return self.uses > 0


@dataclass(frozen=True)
class FillResult:
    """Utfallet av "fyll resten": om en yta skapades, en förklaring och den nya ytans id."""
    ok: bool
    message: str
    fid: Optional[int] = None


# Utfallen i importrapporten (``ReportLine.outcome``)
UNCHANGED, TRANSLATED, KEPT, ADMINISTRATIVE, FOLDED, SKIPPED = ("oförändrad", "efterträdare", "behölls",
                                                                "administrativ", "ingår i planens uppgifter",
                                                                "hoppades över")


@dataclass(frozen=True)
class ReportLine:
    """En rad i importrapporten: vad som hände med bestämmelsen i filen, och vad den blev. Likadana bestämmelser på flera
    ytor slås ihop till en rad med ``count``."""
    outcome: str  # UNCHANGED | TRANSLATED | KEPT | ADMINISTRATIVE | FOLDED | SKIPPED
    table: str
    old_code: str  # katalogkoden (eller referensen, om katalogen inte har den) i filen
    old_text: str  # bestämmelsens text i filen
    new_code: str = ""  # katalogkoden bestämmelsen har i planen
    label: str = ""  # beteckningen på plankartan
    note: str = ""  # hur den gjordes, eller varför den inte kunde översättas
    count: int = 1


@dataclass(frozen=True)
class ImportSummary:
    """Resultatet av att importera en leverans (se ``import_ngp``)."""
    areas: int
    provisions: int
    skipped: int
    warnings: tuple = ()
    old: int = 0  # av provisions: bestämmelser från en äldre katalog som behölls som de är
    administrative: int = 0  # av provisions: administrativa bestämmelser, som behölls som de är
    translated: int = 0  # av provisions: bestämmelser från en äldre katalog som fick sin efterträdare i dagens katalog
    notes: tuple = ()  # vad som följde med utan översättning (rapporten efter importen)
    report: tuple = ()  # ``ReportLine`` per bestämmelse (importrapportens tabell)
    unchanged: int = 0  # av provisions: bestämmelser som redan fanns i dagens katalog
    folded: int = 0  # bestämmelser som gick upp i planens egna uppgifter (genomförandetiden) och inte blev egna rader
    kept: int = 0  # av provisions: bestämmelser ur dagens katalog som inte följer pluginets regler och behölls som de står
    epsg: Optional[int] = None  # koordinatsystemet planen lades in i
    epsg_from: tuple = ()  # koordinatsystem i filen som räknades om till ``epsg``


def _counted(texts: dict) -> list[str]:
    """"text (3 st)" per text, kortade, de vanligaste först: raderna i rapporten efter en import."""
    shown = [f"”{text if len(text) <= 60 else text[:57].rstrip() + '…'}”" + (f" ({count} st)" if count > 1 else "")
             for text, count in sorted(texts.items(), key=lambda kv: -kv[1])]
    return shown[:8] + ([f"och {len(shown) - 8} till"] if len(shown) > 8 else [])


def _implementation_months(entry, provision) -> Optional[int]:
    """Genomförandetiden i månader om bestämmelsen är den äldre administrativa genomförandetiden (``…Ad_Genomforande``:
    ”Genomförandetiden är [antal] år …”), annars None. Planens genomförandetid står redan i beslutsinformationen; som
    egen bestämmelse skulle den visas två gånger."""
    if entry is None or not entry.is_administrative or "genomforande" not in (entry.kod or "").lower():
        return None
    for value in provision.values:
        if (value.get("beskrivning") or "").strip().lower() != "antal":
            continue
        try:
            amount = float(str(value.get("variabelvarde")).replace(",", "."))
        except ValueError:
            return None
        unit = (value.get("enhet") or "år").strip().lower()
        months = amount * (12 if unit.startswith("år") else 1)
        return int(months) if months == int(months) and months > 0 else None
    return None


def _shorten(text: str, limit: int = 70) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def _how_filled(translation) -> str:
    """Hur värdena i efterträdaren fylldes i, för importrapporten."""
    filled = [f"{value.variable.name} = ”{_shorten(value.value, 60)}”" for value in translation.values
              if value.value.strip()]
    return "Ifyllt: " + "; ".join(filled) + "." if filled else "Samma text, inget att fylla i."


def _why_kept(catalog: cat.Catalog, entry, table: str, provision, assignment_error: str = "") -> str:
    """Varför en gammal bestämmelse inte fick någon efterträdare, för importrapporten."""
    found = [e for e in successor_module.current_successors(catalog, entry) if e.deliverable]
    if not found:
        return "Katalogen anger ingen efterträdare i dagens katalog."
    if len(found) > 1:
        names = ", ".join(e.kod for e in found[:3]) + (" …" if len(found) > 3 else "")
        return f"{len(found)} tänkbara efterträdare ({names}): ingen vald, eftersom det vore en gissning."
    if not found[0].fits_layer(table):
        return f"Efterträdaren ({found[0].kod}) hör till en annan typ av yta."
    if successor_module.values_for(found[0], provision.values, provision.formulering) is None:
        return f"Efterträdarens ({found[0].kod}) värden går inte att fylla i ur filen utan att gissa."
    return f"Efterträdaren ({found[0].kod}) kunde inte läggas på ytan" + (f": {assignment_error}." if assignment_error
                                                                           else ".")


def _aggregate(lines: list) -> tuple:
    """Slår ihop likadana rader (samma utfall, yta, bestämmelse, resultat och beteckning) till en med antal."""
    merged: dict[tuple, ReportLine] = {}
    for line in lines:
        key = (line.outcome, line.table, line.old_code, line.old_text, line.new_code, line.label, line.note)
        previous = merged.get(key)
        merged[key] = line if previous is None else ReportLine(**{**previous.__dict__, "count": previous.count + 1})
    return tuple(merged.values())


@dataclass(frozen=True)
class Candidate:
    """En yta (eller linje) under en klickad punkt."""
    table: str
    fid: int
    title: str  # t.ex. "Användningsområde · BC · 4 500 m²"


def _stored(feature, name: str):
    """Fältets värde, eller None om kolumnen saknas: ett äldre projekt (.qgz) som öppnas direkt i QGIS uppgraderas inte,
    och en plan i en databas uppgraderas bara av den som får ändra tabellerna."""
    return _clean(feature[name]) if feature.fields().indexOf(name) >= 0 else None


class PlanController(QObject):
    changed = pyqtSignal()  # något som påverkar knapparnas läge har ändrats

    def __init__(self, notify_error: Notify, notify_warning: Notify, project: Optional[QgsProject] = None,
                 open_form: Optional[Callable[[QgsVectorLayer, object], None]] = None):
        super().__init__()
        self._error = notify_error
        self._warn = notify_warning
        self._open_form = open_form
        self.project = project or QgsProject.instance()
        self._layers: dict[str, QgsVectorLayer] = {}
        self._busy = False  # true medan vi själva ändrar objekt, så att vi inte reagerar på oss själva
        self._detached = False  # sant efter detach(): väntande händelser från den här styrenheten ska då ignoreras
        self.secondary_mode = False  # sant medan sekundära egenskapsområden ritas: nya egenskapsytor blir sekundära
        self._changed_now: dict[str, set[int]] = {}  # lager -> ytor vars form ändrats i det här varvet
        self._pending_rechecks: dict[str, set[int]] = {}  # lager -> ytor vars form ska kontrolleras när varvet är slut
        self._split_parts: dict[tuple[str, int], int] = {}  # (lager, id) för nya ytor som uppstått genom en delning
        # -> id för ytan som delades (den som bestämmelserna kopieras från)
        self._notify_pending = False
        self._checkpoint_pending = False
        self.pdf_list = PdfList(self)  # bestämmelser från en pdf, se ``core.pdf_list``
        self.project.layersAdded.connect(self.attach)
        # när ett sparat projekt öppnas avfyras layersAdded innan lagerträdet (och planens grupp) är återställt, så
        # find_layer hittar inget då: koppla om när projektet är färdigläst
        self.project.readProject.connect(self.attach)
        self.project.readProject.connect(self._upgrade_symbology)
        self.project.layerWillBeRemoved.connect(self._forget)
        self.attach()
        self._upgrade_symbology()

    def _upgrade_symbology(self, *_):
        """Ett projekt som sparats av en äldre version ritas om med nuvarande symbologi (se ``upgrade_symbology``).
        Görs bara när ett projekt öppnas, aldrig medan en plan skapas eller läses in."""
        upgrade_symbology(self.project)

    # -- anslutning till lagren -------------------------------------------------------
    def attach(self, *_):
        """Kopplar på den aktiva planens lager (även sådana som läses in senare), och kopplar loss lager som inte
        längre hör till den aktiva planen – t.ex. efter ett planbyte när flera planer är laddade samtidigt (se
        ``core.project.activate_plan_group``): annars skulle redigeringssessionen/reglerna råka spänna över två
        planer på en gång."""
        wanted: dict[str, QgsVectorLayer] = {}
        for table in EDIT_TABLES:
            layer = find_layer(self.project, table)
            if layer is not None:
                wanted[layer.id()] = layer
        for layer_id in [i for i in self._layers if i not in wanted]:
            self._unbind(self._layers.pop(layer_id))
        for layer_id, layer in wanted.items():
            if layer_id in self._layers:
                continue
            self._layers[layer_id] = layer
            table = table_of(layer)
            if table in AREA_TABLES:
                layer.featureAdded.connect(partial(self._on_added, layer))
                layer.geometryChanged.connect(partial(self._on_geometry_changed, layer))
                layer.featureDeleted.connect(lambda *_, t=table: self._on_deleted(t))
            layer.editingStarted.connect(lambda *_: self._changed())
            layer.editingStopped.connect(lambda *_: self._changed())
            layer.afterCommitChanges.connect(lambda *_: self._changed())
            layer.afterCommitChanges.connect(lambda *_: self._checkpoint_soon())
        self._changed()

    @staticmethod
    def _unbind(layer: QgsVectorLayer) -> None:
        for signal in (layer.featureAdded, layer.geometryChanged, layer.featureDeleted, layer.editingStarted,
                      layer.editingStopped, layer.afterCommitChanges):
            try:
                signal.disconnect()
            except (TypeError, RuntimeError):
                pass

    def _forget(self, layer_id: str):
        if self._layers.pop(layer_id, None) is not None:
            self._changed()

    def detach(self):
        try:
            self.project.layersAdded.disconnect(self.attach)
            self.project.readProject.disconnect(self.attach)
            self.project.readProject.disconnect(self._upgrade_symbology)
            self.project.layerWillBeRemoved.disconnect(self._forget)
        except (TypeError, RuntimeError):
            pass
        self._layers.clear()
        self._detached = True

    def _changed(self):
        """Talar om att läget ändrats – en gång per varv i händelseslingan, så att många ändringar blir en uppdatering."""
        if not self._notify_pending:
            self._notify_pending = True
            QTimer.singleShot(0, self._emit_changed)

    def _emit_changed(self):
        self._notify_pending = False
        self.changed.emit()

    def _checkpoint_soon(self):
        """Efter sparade ändringar: skriver in GeoPackage-filens WAL-fil i själva filen, så att en kopia av bara
        ``.gpkg``-filen blir komplett. En gång per varv i händelseslingan, eftersom ett sparande ger en incheckning per lager."""
        if not self._checkpoint_pending:
            self._checkpoint_pending = True
            QTimer.singleShot(0, self._checkpoint)

    def _checkpoint(self):
        self._checkpoint_pending = False
        if self._detached:
            return
        path = self.plan_file()
        if path is not None:
            geopackage.checkpoint(path)

    def layer(self, table: str) -> Optional[QgsVectorLayer]:
        return find_layer(self.project, table)

    def activate_plan(self, group) -> None:
        """Byter aktiv plan när flera är laddade samtidigt (se ``core.project.plan_groups``): kopplar loss den
        tidigare aktiva planens lager och kopplar på den nya, så att redigering och alla regler bara gäller den."""
        activate_plan_group(self.project, group)
        self.attach()

    # -- redigeringssession -----------------------------------------------------------
    @property
    def editing(self) -> bool:
        return any(layer.isEditable() for layer in self._layers.values() if layer.isValid())

    def has_edits(self) -> bool:
        return any(layer.isModified() for layer in self._layers.values() if layer.isValid())

    def start_editing(self) -> bool:
        """Sätter alla planlager i redigeringsläge på en gång, så att reglerna kan jämföra mellan dem."""
        ok = True
        for table in EDIT_TABLES:
            layer = self.layer(table)
            if layer is not None and not layer.isEditable():
                ok = layer.startEditing() and ok
        self._changed()
        return ok

    def stop_editing(self, save: bool) -> list[str]:
        """Avslutar redigeringen och sparar eller kastar ändringarna. Returnerar felmeddelanden (tom = klart)."""
        errors: list[str] = []
        if save:
            swept = self.remove_empty_areas(start=False)  # skräp (area 0) ska aldrig sparas i planen
            if swept:
                self._warn(f"Tog bort {swept} {'yta' if swept == 1 else 'ytor'} utan utbredning innan planen sparades.")
            self._modify(lambda: assignments.remove_orphans(self.project))
            self._modify(lambda: assignments.fix_duplicate_labels(self.project))
        for table in reversed(EDIT_TABLES):
            layer = self.layer(table)
            if layer is None or not layer.isEditable():
                continue
            if save:
                if not layer.commitChanges():
                    errors.append(f"{layer.name()}: " + "; ".join(layer.commitErrors()))
            else:
                layer.rollBack()
        self._changed()
        return errors

    # -- hierarki ---------------------------------------------------------------------
    def light_summary(self) -> Summary:
        """Bara det som behövs för att veta om knappar ska vara tillgängliga: om planområde och användningsytor finns.
        Räknar objekt i stället för att läsa och slå ihop alla ytor som ``summary``, vilket över en databas tar sekunder."""
        plan_layer, use_layer = self.layer(PLAN_LAYER), self.layer(cat.USE_LAYER)
        if plan_layer is None or use_layer is None:
            return Summary(editing=self.editing)
        return Summary(editing=self.editing, plans=plan_layer.featureCount(), uses=use_layer.featureCount())

    def summary(self) -> Summary:
        plan_layer, use_layer = self.layer(PLAN_LAYER), self.layer(cat.USE_LAYER)
        if plan_layer is None or use_layer is None:
            return Summary(editing=self.editing)
        plan = rules.plan_geometry(plan_layer)
        uses = rules.use_geometry(use_layer)
        properties = unassigned = 0
        for table in (cat.USE_LAYER, *cat.PROPERTY_LAYERS):
            layer = self.layer(table)
            if layer is None:
                continue
            for feature in layer.getFeatures():
                properties += table != cat.USE_LAYER
                unassigned += not (_clean(feature["bestammelser"]) or 0)
        return Summary(
            editing=self.editing,
            plans=plan_layer.featureCount(),
            plan_area=plan.area() if plan else 0.0,
            uses=use_layer.featureCount(),
            use_area=uses.area() if uses else 0.0,
            coverage=rules.coverage(uses, plan),
            properties=properties,
            unassigned=unassigned,
        )

    # -- planens uppgifter och krav ------------------------------------------------------
    PLAN_FIELDS = ("kommun", "beteckning", "namn", "syfte", "status", "typ")

    def plan_feature(self):
        """Planens objekt (planen har ett planområde), eller None om det inte är ritat än."""
        layer = self.layer(PLAN_LAYER)
        if layer is None:
            return None
        return min(layer.getFeatures(), key=lambda f: _creation_order(f.id()), default=None)  # det först ritade

    def plan_file(self) -> Optional[Path]:
        """GeoPackage-filen planen ligger i, eller None när planen ligger i en databas (PostGIS)."""
        layer = self.layer(PLAN_LAYER)
        if layer is None or layer.providerType() != "ogr":
            return None
        path = QgsProviderRegistry.instance().decodeUri("ogr", layer.source()).get("path")
        found = Path(path) if path else None
        return found if found is not None and found.suffix.lower() == ".gpkg" and found.is_file() else None

    def plan_values(self) -> dict:
        """Planens uppgifter (kommun, namn, syfte, status, typ, beteckning). Tomma värden är None."""
        feature = self.plan_feature()
        if feature is None:
            return {name: None for name in self.PLAN_FIELDS}
        return {name: _clean(feature[name]) for name in self.PLAN_FIELDS}

    def set_plan_values(self, values: dict) -> None:
        """Sparar planens uppgifter i planlagret (i redigeringsbufferten) och döper gruppen i lagerpanelen efter planen."""
        feature = self.plan_feature()
        if feature is None:
            raise RuntimeError("Planområdet är inte ritat än.")
        layer = self.layer(PLAN_LAYER)
        changed = {name: (values[name] or None) for name in self.PLAN_FIELDS if name in values}
        old_status = _clean(feature["status"])
        if old_status and changed.get("status") and changed["status"] != old_status:
            from datetime import date
            changed["datumStatusforandring"] = date.today().isoformat()  # ska bara anges när status ändras
        ids = [f.id() for f in layer.getFeatures()]  # alla planområden bär samma uppgifter
        self._modify(lambda: apply_attributes(layer, ids, changed))
        set_plan_name(self.project, changed.get("namn") or "")
        self._changed()

    QUALITY_FIELDS = model.QUALITY_FIELDS

    def quality_values(self) -> dict:
        """Planens kvalitetsbeskrivning (digitaliseringsnivå, korrigerade gränser m.m.) och användbarhet – krävs
        vid laga kraft (se ``core.validation.check_laga_kraft``), men fylls i här eftersom de hör till planen som
        helhet, inte till en enskild bestämmelse (jämför ``assignments.quality_values`` för bestämmelser)."""
        feature = self.plan_feature()
        if feature is None:
            return {name: None for name in self.QUALITY_FIELDS}
        return {name: _clean(feature[name]) for name in self.QUALITY_FIELDS}

    def set_quality(self, values: dict) -> None:
        """Sparar planens kvalitetsbeskrivning och användbarhet i planlagret (i redigeringsbufferten)."""
        feature = self.plan_feature()
        if feature is None:
            raise RuntimeError("Planområdet är inte ritat än.")
        layer = self.layer(PLAN_LAYER)
        changed = {name: (values[name] if values.get(name) not in ("", None) else None)
                  for name in self.QUALITY_FIELDS if name in values}
        ids = [f.id() for f in layer.getFeatures()]
        self._modify(lambda: apply_attributes(layer, ids, changed))
        self._changed()

    def implementation_months(self) -> Optional[int]:
        """Planens genomförandetid i månader (ur beslutsinformationen), eller None om den inte är angiven."""
        try:
            months = int(self.decision_values().get("genomforandetid"))
        except (TypeError, ValueError):
            return None
        return months if months > 0 else None

    @property
    def digitising(self) -> bool:
        """Om den aktiva planen är i digitaliseringsläge (en äldre plan som digitaliseras)."""
        return is_digitising(self.project)

    def set_digitising(self, on: bool) -> None:
        if set_digitising(self.project, on):
            self.project.setDirty(True)
            self._changed()

    @property
    def catalog_version(self) -> str:
        """Katalogversionen den aktiva planen ritas med (ett datum, se ``catalog.VERSIONS``), "" = den senaste."""
        return project_catalog_version(self.project)

    def set_catalog_version(self, version: str) -> None:
        if project_set_catalog_version(self.project, version):
            self.project.setDirty(True)
            self._changed()

    def versioned(self, catalog: cat.Catalog) -> cat.Catalog:
        """Katalogen sedd som den version planen ritas med: bara bestämmelser som gällde då kan väljas."""
        return catalog.at(self.catalog_version or None)

    def requirements(self, values: Optional[dict] = None, months: Optional[int] = None,
                     datum_paborjat: Optional[str] = None,
                     documents: Optional[list] = None, quality: Optional[dict] = None,
                     motives: Optional[tuple] = None,
                     digitising: Optional[bool] = None) -> list[requirements.Requirement]:
        """Vad som återstår före leverans (se ``core.requirements``). ``values``, ``months`` (genomförandetiden),
        ``datum_paborjat``, ``documents`` (handlingarna), ``quality`` (kvalitetsbeskrivningen) och ``motives`` (antal
        bestämmelser som kräver motiv och hur många som saknar det) är uppgifter som inte sparats än."""
        state = self.summary()
        if digitising is None:
            digitising = self.digitising
        if digitising:
            motives = None  # digitaliseringsläge: motiv krävs inte, raden tas inte med
        elif motives is None:
            needed = [p for p in self.provisions() if not p["technical"]]
            motives = (len(needed), sum(1 for p in needed if not (p["motiv"] or "").strip()))
        if datum_paborjat is None:
            datum_paborjat = self.decision_values().get("datumPaborjat")
        return requirements.plan_requirements(values if values is not None else self.plan_values(),
                                              has_plan_area=state.has_plan, uses=state.uses,
                                              coverage=state.coverage, unassigned=state.unassigned,
                                              implementation_months=months if months is not None
                                              else self.implementation_months(),
                                              datum_paborjat=datum_paborjat,
                                              documents=documents if documents is not None else self.documents(),
                                              quality=quality if quality is not None else self.quality_values(),
                                              motives=motives)

    def validate(self, catalog: Optional[cat.Catalog] = None) -> list[validation.Issue]:
        """Kontrollerar planen mot Lantmäteriets regler (se ``core.validation``). Ändrar ingenting. Hittas inga fel
        kontrolleras också leveransfilen mot Lantmäteriets JSON-schema (``validation.check_schema``); med fel görs det
        inte, eftersom samma fel (till exempel en uppgift som saknas) då skulle visas två gånger."""
        data = validation.collect(self.project)
        issues = validation.validate(data, catalog)
        if any(i.severity == validation.ERROR for i in issues):
            return issues
        try:
            collection = export_ngp.export_plan(data, catalog)
        except ValueError:
            return issues  # exporten säger själv vad som saknas när planen sparas eller levereras
        return validation.check_schema(collection) + issues

    def variant_swaps(self, catalog: cat.Catalog) -> list[variants.Swap]:
        """Bestämmelser för fel användningsform som har en exakt motsvarighet för rätt form (se ``core.variants``)."""
        return variants.find(validation.collect(self.project), self.versioned(catalog))

    def apply_variant_swaps(self, swaps: list[variants.Swap]) -> tuple[int, list[str]]:
        """Byter bestämmelserna till rätt variant, i redigeringsbufferten. Returnerar (antal bytta, varför de andra inte
        kunde bytas). Kastar ``AssignmentError`` om planen inte går att redigera."""
        if not self.editing and not self.start_editing():
            raise assignments.AssignmentError("Planen går inte att redigera just nu.")
        done, problems, failed = 0, [], []
        waiting = {swap.row_fid for swap in swaps}
        layer = assignments.rows_layer(self.project)
        layer.beginEditCommand("Byt till rätt variant")
        for swap in swaps:
            try:
                self._modify(lambda swap=swap: assignments.change_variant(self.project, swap.row_fid, swap.new, waiting))
                done += 1
            except assignments.AssignmentError as exc:
                problems.append(f"{swap.text[:70]}: {exc}")
                failed.append(swap.row_fid)
            waiting.discard(swap.row_fid)
        for row_fid in failed:  # ligger kvar med sin gamla beteckning, som en bytt bestämmelse kan ha fått
            self._modify(lambda row_fid=row_fid: assignments.keep_label_unique(self.project, row_fid))
        layer.endEditCommand()
        self._changed()
        return done, problems

    def show_issue(self, issue: validation.Issue) -> None:
        """Markerar ytan som en avvikelse gäller (så att den kan visas i kartan)."""
        if issue.locatable:
            self.select(Candidate(issue.table, issue.fid, ""))

    # -- beslut och handlingar (tabellerna beslutsinformation och dokument) ----------------------
    def decision_values(self) -> dict:
        """Beslutet då planen antogs: fältvärden, tomma är None. Bara None om inget är ifyllt. En plan som ändrats har
        fler beslut, se ``decisions``."""
        decisions = self.decisions()
        return {name: decisions[0][name] if decisions else None for name in DECISION_FIELDS}

    def _decision_features(self) -> list:
        """Besluten i ordning, det då planen antogs först."""
        layer = self.layer(DECISION_TABLE)
        features = list(layer.getFeatures()) if layer is not None else []
        return sorted(features, key=lambda f: _stored(f, "nummer") or 0)

    def decisions(self) -> list[dict]:
        """Planens alla beslut, det då planen antogs först. ``nummer`` är det som bestämmelser och handlingar pekar på,
        och tomt om planen har ett beslut."""
        return [{**{name: _stored(feature, name) for name in (*DECISION_FIELDS, "nummer")}, "_fid": feature.id()}
                for feature in self._decision_features()]

    def set_decisions(self, decisions: list[dict], links: dict[int, Optional[str]]) -> None:
        """Sparar planens alla beslut i redigeringsbufferten. Ett beslut utan ``_fid`` är nytt, och ett sparat som inte är
        med tas bort. ``links``: bestämmelser som ska byta beslut ({radens fid: nummer})."""
        layer = self.layer(DECISION_TABLE)
        if layer is None:
            raise RuntimeError("Tabellen för beslutsinformation saknas.")

        def write():
            if not layer.isEditable():
                layer.startEditing()
            kept = {decision.get("_fid") for decision in decisions}
            layer.deleteFeatures([f.id() for f in layer.getFeatures() if f.id() not in kept])
            for decision in decisions:
                values = {name: None if decision.get(name) in ("", None) else decision[name] for name in DECISION_FIELDS}
                values["nummer"] = decision.get("nummer") if len(decisions) > 1 else None
                if decision.get("_fid") is None:
                    layer.addFeature(assignments.new_feature(layer, values))
                else:
                    apply_attributes(layer, [decision["_fid"]], values)
            decisions_module.link(self.project, links)

        self._modify(write)
        self._changed()

    def amendment_notes(self, number: int) -> list[dict]:
        """Det ändringen har tagit bort och ändrat, se ``core.decisions.notes``."""
        return decisions_module.notes(self.project, number)

    def supports_amendments(self) -> bool:
        """Om planens tabeller kan ha flera beslut (se ``core.decisions.supported``)."""
        return decisions_module.supported(self.project)

    def provision_rows(self) -> list[dict]:
        """Planens bestämmelser, en per yta, med nycklarna ``fid``, ``text``, ``label``, ``kind`` (ytlager), ``size`` (ytans
        storlek i kvadratmeter, None för linjer och punkter) och ``beslut``. I samma ordning som ``provisions``."""
        order = {cat.USE_LAYER: 0, "egenskap_yta": 1, "egenskap_linje": 2, "egenskap_punkt": 3}
        sizes = {(table, _clean(f["objektidentitet"])): f.geometry().area() for table in (cat.USE_LAYER, "egenskap_yta")
                 if (layer := self.layer(table)) is not None for f in layer.getFeatures()}
        found = [{"fid": row["_fid"], "text": rows.display_text_with_units(row), "label": row.get("beteckning") or "",
                  "kind": row.get("tabell"), "size": sizes.get((row.get("tabell"), row.get("yta"))),
                  "beslut": row.get("beslut")} for row in assignments.read_rows(self.project)]
        return sorted(found, key=lambda p: (order.get(p["kind"], 9), p["label"].lower(), p["text"].lower()))

    def set_decision(self, values: dict) -> None:
        """Sparar beslutet då planen antogs i redigeringsbufferten, utan att röra planens övriga. Tomma värden blir NULL."""
        layer = self.layer(DECISION_TABLE)
        if layer is None:
            raise RuntimeError("Tabellen för beslutsinformation saknas.")
        clean = {name: (values.get(name) if values.get(name) not in ("", None) else None) for name in DECISION_FIELDS}

        def write():
            if not layer.isEditable():
                layer.startEditing()
            existing = self._decision_features()
            if existing:
                apply_attributes(layer, [existing[0].id()], clean)
            elif any(value is not None for value in clean.values()):
                layer.addFeature(assignments.new_feature(layer, clean))

        self._modify(write)
        self._changed()

    def _add_decisions(self, decisions: list[dict]) -> None:
        """Lägger till besluten ur en importerad plan. Har planen flera har de redan sina nummer."""
        layer = self.layer(DECISION_TABLE)

        def write():
            if not layer.isEditable():
                layer.startEditing()
            for values in decisions:
                layer.addFeature(assignments.new_feature(
                    layer, {name: None if values.get(name) in ("", None) else values[name]
                            for name in (*DECISION_FIELDS, "nummer")}))

        self._modify(write)

    def documents(self) -> list[dict]:
        """Handlingar och underlag (tabellen dokument), med nyckeln ``_fid``."""
        layer = self.layer(DOCUMENT_TABLE)
        result = []
        for feature in (layer.getFeatures() if layer is not None else []):
            row = {name: _stored(feature, name) for name in DOCUMENT_FIELDS}
            row["_fid"] = feature.id()
            result.append(row)
        return result

    def set_documents(self, documents: list[dict]) -> None:
        """Ersätter alla handlingar med ``documents`` (rader utan ``roll`` hoppas över)."""
        layer = self.layer(DOCUMENT_TABLE)
        if layer is None:
            raise RuntimeError("Tabellen för dokument saknas.")

        def write():
            if not layer.isEditable():
                layer.startEditing()
            layer.deleteFeatures([f.id() for f in layer.getFeatures()])
            for document in documents:
                if document.get("roll"):
                    attrs = {name: (document.get(name) if document.get(name) not in ("", None) else None)
                             for name in DOCUMENT_FIELDS}
                    layer.addFeature(assignments.new_feature(layer, attrs))

        self._modify(write)
        self._changed()

    # -- teckenförklaring -----------------------------------------------------------------------
    def plan_bounds(self):
        """Planområdets omgivande rektangel, eller None om planområdet inte är ritat."""
        layer = self.layer(PLAN_LAYER)
        geometry = rules.plan_geometry(layer) if layer is not None else None
        return geometry.boundingBox() if geometry is not None and not geometry.isEmpty() else None

    def legend_data(self) -> tuple:
        """(rader, beslut) som teckenförklaringen byggs av: planens bestämmelser och beslutsinformationen."""
        decisions = self.decisions()
        return validation.collect(self.project).rows, {**self.decision_values(), "senare": decisions[1:]}

    def sheet_data(self) -> dict:
        """Det exempellayouten för plankartan behöver (se ``core.example_sheet_layout.create``): planens uppgifter,
        beslutet, bestämmelserna, planområdets utbredning och koordinatsystem och skalan (planens referensskala)."""
        rows, decision = self.legend_data()
        plan = rules.plan_geometry(self.layer(PLAN_LAYER))
        if plan is None or plan.isEmpty():
            raise RuntimeError("Planområdet är inte ritat än.")
        box = plan.boundingBox()
        use_layer = self.layer(cat.USE_LAYER)
        renderer = use_layer.renderer() if use_layer is not None else None
        scale = (renderer.referenceScale() if renderer is not None else 0) or settings.reference_scale()
        return {"plan": self.plan_values(), "decision": decision, "rows": rows,
                "bounds": (box.xMinimum(), box.yMinimum(), box.xMaximum(), box.yMaximum()), "scale": float(scale),
                "crs": self.layer(PLAN_LAYER).crs()}

    # -- topologikontroll ----------------------------------------------------------------------
    def topology_changes(self, tolerance: float = topology.DEFAULT_TOLERANCE) -> list[topology.Change]:
        """Föreslagna ändringar av brytpunkter och små glapp (se ``core.topology``). Ändrar ingenting."""
        plan_layer, use_layer, prop_layer = (self.layer(PLAN_LAYER), self.layer(cat.USE_LAYER), self.layer("egenskap_yta"))
        if plan_layer is None or use_layer is None:
            return []
        plan = rules.plan_geometry(plan_layer)
        uses = sorted(((f.id(), f.geometry()) for f in use_layer.getFeatures()), key=lambda item: _creation_order(item[0]))
        properties = sorted(((f.id(), f.geometry()) for f in prop_layer.getFeatures()),
                            key=lambda item: _creation_order(item[0])) \
            if prop_layer is not None else []
        return topology.analyze(plan, uses, properties, tolerance)

    def topology_findings(self) -> list[validation.Issue]:
        """Täckning och överlapp, som topologikontrollen visar men inte rättar själv: planområde utan användning
        (en post per skild del som saknar användning, så att "Visa i kartan" pekar på rätt del), användning utanför
        planområdet, överlapp och glapp mellan ytor, egenskap utanför användningen, ogiltiga gränser och ytor utan
        utbredning (de kan tas bort, se ``remove_empty_areas``). Det är samma kontroller och regler som i *Kontrollera
        planen* (``validation.check_geometry``), inte en egen kopia. Saknade bestämmelser hör dit och visas inte här.
        Ändrar ingenting."""
        return validation.check_geometry(validation.collect(self.project))

    def area_label(self, table: str, fid: int) -> str:
        """Hur en yta pekas ut i en lista: användningsform eller beteckning om den har någon, storlek och objektnummer,
        till exempel "Kvartersmark, 3 803 m², nr 35". Tom om ytan inte finns."""
        layer = self.layer(table)
        feature = layer.getFeature(fid) if layer is not None else None
        if feature is None or not feature.isValid():
            return ""
        names = {field.name() for field in feature.fields()}
        name = next((_clean(feature[key]) for key in ("anvandningsform", "beteckning") if key in names
                     and _clean(feature[key])), None)
        geometry = feature.geometry()
        parts = [str(name)] if name else []
        if geometry.type() == Qgis.GeometryType.Polygon:
            parts.append(f"{geometry.area():,.0f} m²".replace(",", " "))
        parts.append(f"nr {fid}")
        return ", ".join(parts)

    def remove_empty_areas(self, start: bool = True) -> int:
        """Tar bort ytor utan utbredning (area 0: spetsar och rester som en ritning lämnat efter sig) i användnings- och
        egenskapslagren, i redigeringsbufferten som ett ångra-steg per lager. Bestämmelser som hörde till dem städas bort
        när redigeringen sparas. Lager som inte redigeras startas bara om ``start`` är sant (annars hoppas de över).
        Returnerar antalet borttagna ytor."""
        removed = 0
        for table in (cat.USE_LAYER, "egenskap_yta"):
            layer = self.layer(table)
            if layer is None or (not layer.isEditable() and not start):
                continue
            ids = [f.id() for f in layer.getFeatures() if topology.is_degenerate(f.geometry())]
            if not ids:
                continue
            if not layer.isEditable():
                layer.startEditing()
            layer.beginEditCommand("Ta bort tomma ytor")
            self._modify(lambda: layer.deleteFeatures(ids))
            layer.endEditCommand()
            removed += len(ids)
        self._changed()
        return removed

    def missing_use_area(self) -> float:
        """Areal (m²) av planområdet som ännu saknar användning. 0 om planområdet saknas eller redan är täckt."""
        plan_layer, use_layer = self.layer(PLAN_LAYER), self.layer(cat.USE_LAYER)
        if plan_layer is None:
            return 0.0
        uses = rules.use_geometry(use_layer) if use_layer is not None else None
        rest = rules.uncovered(rules.plan_geometry(plan_layer), uses)
        return rest.area() if not rest.isEmpty() and rest.area() > rules.MIN_OVERLAP else 0.0

    def apply_topology(self, changes: list[topology.Change]) -> tuple[int, int]:
        """Genomför valda ändringar automatiskt (i redigeringsbufferten, som ett ångra-steg per lager).
        Returnerar (antal gjorda, antal som hoppades över för att de skulle ge en ogiltig geometri)."""
        done = skipped = 0
        by_area: dict[tuple, list] = {}
        for change in changes:
            by_area.setdefault((change.table, change.fid), []).append(change)
        touched: dict[str, QgsVectorLayer] = {}
        for (table, fid), group in by_area.items():
            layer = self.layer(table)
            feature = layer.getFeature(fid) if layer is not None else None
            if feature is None or not feature.isValid():
                skipped += len(group)
                continue
            if not layer.isEditable():
                layer.startEditing()
            if table not in touched:
                layer.beginEditCommand("Topologikontroll")
                touched[table] = layer
            geometry, ok, bad = topology.apply_to_geometry(feature.geometry(), group)
            if ok:
                self._modify(lambda: layer.changeGeometry(fid, geometry))
            done += ok
            skipped += bad
        for layer in touched.values():
            layer.endEditCommand()
        self._changed()
        return done, skipped

    # -- leverans till NGP ---------------------------------------------------------------------
    NGP_SCOPE = "detaljplan_ngp"

    def last_delivery(self) -> dict:
        """Senaste leveransen av planen (mottagningsid, planens id, miljö), eller tom dict."""
        read = lambda key: self.project.readEntry(self.NGP_SCOPE, key)[0]  # noqa: E731
        reception = read("ngp_mottagning")
        return {"mottagning": reception, "plan": read("ngp_plan"), "miljo": read("ngp_miljo")} if reception else {}

    def unfinished_delivery(self, environment: str) -> Optional[str]:
        """Mottagningen som planen ska laddas upp på igen: den senaste leveransen av den här planen till miljön gick inte
        igenom. None om den gick igenom, eller gällde en annan plan (projektet kan ha flera)."""
        last = self.last_delivery()
        status = self.project.readEntry(self.NGP_SCOPE, "ngp_status")[0]
        again = (last and last["miljo"] == environment and last["plan"] == self.plan_identity()
                 and status not in ("validerad", "publicerad"))
        return last["mottagning"] if again else None

    def remember_delivery(self, reception: str, plan: str, environment: str, status: str = "") -> None:
        self.project.writeEntry(self.NGP_SCOPE, "ngp_status", status)
        self.project.writeEntry(self.NGP_SCOPE, "ngp_mottagning", reception)
        self.project.writeEntry(self.NGP_SCOPE, "ngp_plan", plan)
        self.project.writeEntry(self.NGP_SCOPE, "ngp_miljo", environment)

    # -- export -----------------------------------------------------------------------------
    def export_ngp(self, catalog: Optional[cat.Catalog] = None) -> dict:
        """Planen som en leverans till NGP (se ``core.export_ngp``). Ändrar ingenting. ``catalog``: avgör vilka
        bestämmelser som är administrativa (annars katalogen som följer med pluginet)."""
        return self.export_version(catalog)[0]

    def export_version(self, catalog: Optional[cat.Catalog] = None) -> tuple[dict, versions.Changes]:
        """Leveransen, med version och datum satta efter vad som har ändrats sedan planen senast levererades, och vad det var
        (se ``core.versions``)."""
        collection = export_ngp.export_plan(validation.collect(self.project), catalog)
        return collection, versions.apply(collection, versions.read(versions.place_of(self.project)))

    def mark_delivered(self, collection: dict, place=None, differs=None) -> str:
        """Kommer ihåg leveransen, så att nästa ändring av planen blir en ny version. ``place``: var planen ligger, om en
        annan plan kan ha blivit aktiv sedan dess (se ``versions.place_of``). Returnerar varför det inte gick, annars en tom
        text."""
        try:
            versions.write(place or versions.place_of(self.project), versions.snapshot(collection, differs))
        except (storage.PostgisError, sqlite3.Error) as exc:
            return str(exc)
        return ""

    def import_ngp(self, collection: dict, catalog: cat.Catalog, new_plan: bool = False) -> "ImportSummary":
        """Importerar en leverans i Lantmäteriets JSON-format (samma form som ``export_ngp`` skriver, se
        ``core.import_ngp``) till den här (tomma) planen: planområdet, ytorna och deras bestämmelser,
        beslutsinformationen och handlingarna. Bestämmelser vars katalogreferens inte finns i ``catalog`` hoppas över
        (ytan skapas ändå, utan den bestämmelsen) – se resultatets varningar. Startar en redigeringssession om ingen
        redan pågår; importen sparas som vanligt med disketten.

        Planen och bestämmelserna behåller filens identitet, så att planen är samma plan i NGP när den levereras igen.
        ``new_plan``: filen är underlag till en annan plan, och allt får nya identiteter."""
        if self.summary().plans:
            raise RuntimeError("Planen har redan ett planområde. Importera till en ny, tom detaljplan.")
        target = self.layer(PLAN_LAYER).crs().postgisSrid() or None
        plan = import_ngp_module.parse(collection, target)
        if new_plan:
            plan.identity = {}
            for area in plan.areas:
                for provision in area.provisions:
                    provision.identity = {}
        if not self.editing:
            self.start_editing()
        warnings = list(plan.warnings)
        plan_layer = self.layer(PLAN_LAYER)
        plan_attrs = {key: value for key, value in {**plan.attrs, **plan.identity}.items() if value is not None}
        plan_fid = self._modify(lambda: self._add_area(PLAN_LAYER, plan.geometry))
        self._modify(lambda: apply_attributes(plan_layer, [plan_fid], plan_attrs))
        # Ytorna skapas i ett eget varv, innan några bestämmelser tilldelas: en egenskap kräver att dess användning
        # redan finns (se assignments._check/rules.link_property), men leveransens ordning på objekten är inte
        # nödvändigtvis hierarkisk (bestämmelser sorteras per yta, inte globalt, och andra verktyg kan ha en helt
        # annan ordning).
        report: list[ReportLine] = []
        folded = 0
        for area in list(plan.areas):
            had_fold = False
            for provision in list(area.provisions):
                entry = catalog.get(provision.catalog_id)
                months = _implementation_months(entry, provision)
                if months is None or provision.regulates_plan not in (None, plan.source_identity):
                    continue
                area.provisions.remove(provision)
                had_fold = True
                folded += 1
                if not plan.decisions:
                    plan.decisions.append({})
                decision = plan.decision
                if decision.get("genomforandetid") in (None, ""):
                    decision["genomforandetid"] = months
                    note = (f"Genomförandetiden ({months} månader) fanns inte i planens uppgifter och fördes dit i "
                            "stället för att läggas som egen bestämmelse.")
                elif any(other.get("genomforandetid") == months for other in plan.decisions):
                    note = (f"Genomförandetiden ({months} månader) står redan i planens uppgifter och läggs därför "
                            "inte som egen bestämmelse, så att den inte visas två gånger.")
                else:
                    note = (f"Planens uppgifter anger {decision['genomforandetid']} månader och bestämmelsen "
                            f"{months} månader; planens uppgift gäller och bestämmelsen läggs inte som egen rad.")
                    warnings.append(f"Genomförandetiden i planens uppgifter ({decision['genomforandetid']} månader) "
                                    f"skiljer sig från den administrativa bestämmelsen ({months} månader). "
                                    "Kontrollera den.")
                report.append(ReportLine(FOLDED, area.table, entry.kod, provision.formulering, note=note))
            if had_fold and not area.provisions:
                plan.areas.remove(area)  # ytan fanns bara för genomförandetiden: ingen tom yta utan bestämmelse
        differs: set[str] = set()  # identiteter på det som inte blir likadant som i filen (se versions.snapshot)
        fids = []
        for area in plan.areas:
            fid = self._modify(lambda area=area: self._add_area(area.table, area.geometry))
            if area.sekundar:
                layer = self.layer(area.table)
                self._modify(lambda layer=layer, fid=fid: apply_attributes(layer, [fid], {"sekundar": 1}))
            fids.append(fid)
        provisions = skipped = old = administrative = translated = 0
        old_texts: dict[str, int] = {}  # äldre katalogposter som följde med: text -> antal
        moved: dict[str, int] = {}  # gammal post -> efterträdare i dagens katalog: antal
        admin_texts: dict[str, int] = {}
        kept = 0  # bestämmelser ur dagens katalog som inte följer pluginets regler och behölls som de står i filen
        kept_texts: dict[str, int] = {}
        identities: set[str] = set()  # bestämmelsernas identiteter ur filen: samma två gånger blir en ny andra gången
        plan_identity = self.layer(PLAN_LAYER).getFeature(plan_fid)["objektidentitet"]
        # användningarna först: en egenskap kräver att användningen under den redan har sin bestämmelse
        for area, fid in sorted(zip(plan.areas, fids), key=lambda pair: pair[0].table != cat.USE_LAYER):
            for provision in area.provisions:
                entry = catalog.get(provision.catalog_id)
                if entry is None:
                    warnings.append(f"{TITLES[area.table]}: bestämmelsen {provision.formulering[:60]!r} "
                                    f"(katalogreferens {provision.catalog_id or 'saknas'}) finns inte i katalogen "
                                    "och hoppades över.")
                    report.append(ReportLine(SKIPPED, area.table, provision.catalog_id or "saknas",
                                             provision.formulering, note="Katalogreferensen finns inte i katalogen."))
                    skipped += 1
                    continue
                # En äldre eller administrativ post kan inte väljas i dagens listor: den behålls som den är (den gamla
                # referensen och filens egen text), på den yta den ligger på. Ingen översättning till dagens katalog.
                carried = entry.carried or provision.administrative
                # Har den gamla posten en entydig efterträdare i dagens katalog (Boverkets egen hänvisning) får
                # bestämmelsen den, så att den visas som en vanlig bestämmelse. Annars behålls den som den är.
                moved_to = None
                failed = ""  # varför efterträdaren inte kunde läggas på ytan
                kept_reason = ""  # varför en bestämmelse ur dagens katalog behölls som den står i filen
                if entry.carried and not provision.administrative:
                    moved_to = successor_module.translate(catalog, entry, area.table, provision.values,
                                                          provision.formulering)
                    if moved_to is not None:
                        try:
                            row = assignments.add(self.project, area.table, fid, moved_to.entry, moved_to.values,
                                                  provision.motiv, None, moved_to.label, from_file=True, extent=provision.extent)
                        except assignments.AssignmentError as exc:
                            moved_to = None  # t.ex. användningen under saknas: då behålls den gamla posten
                            failed = str(exc)
                try:
                    if moved_to is not None:
                        pass
                    elif carried:
                        if provision.administrative and not entry.is_administrative:
                            raise assignments.AssignmentError("filen anger en administrativ bestämmelse men katalogens "
                                                              "post är en annan typ")
                        if provision.administrative and area.table != "egenskap_yta":
                            raise assignments.AssignmentError("en administrativ bestämmelse kan bara ligga på en yta")
                        row = assignments.add_carried(self.project, area.table, fid, entry, provision.formulering,
                                                      json.dumps(provision.values, ensure_ascii=False)
                                                      if provision.values else None, provision.motiv)
                    else:
                        values = bm.values_from_attributes(entry, json.dumps(provision.values, ensure_ascii=False))
                        formulation = provision.formulering if provision.formulering != entry.formulering else None
                        row = assignments.add(self.project, area.table, fid, entry, values, provision.motiv,
                                              formulation, from_file=True, extent=provision.extent)
                except assignments.AssignmentError as exc:
                    # Pluginets regler för att rita (rätt användningsform under, ifyllda värden …) är strängare än
                    # vad en antagen plan i NGP kan innehålla. Hellre behålla bestämmelsen som den står i filen och
                    # låta kontrollen visa felet än tappa den, också på en annan sorts geometri än katalogens (t.ex.
                    # en lutning som punkt). Bara en dubblett, eller en användning i ett egenskapslager, hoppas över.
                    kept_row = None
                    if not carried and moved_to is None and str(exc) != assignments.ALREADY_THERE:
                        try:
                            kept_row = assignments.add_carried(
                                self.project, area.table, fid, entry, provision.formulering,
                                json.dumps(provision.values, ensure_ascii=False) if provision.values else None,
                                provision.motiv, any_geometry=True)
                        except assignments.AssignmentError:
                            kept_row = None
                    if kept_row is not None:
                        row, kept_reason = kept_row, str(exc).rstrip(".")
                    else:
                        warnings.append(f"{TITLES[area.table]}: bestämmelsen {provision.formulering[:60]!r} hoppades "
                                        f"över: {exc}")
                        report.append(ReportLine(SKIPPED, area.table, entry.kod or provision.catalog_id,
                                                 provision.formulering, note=str(exc)))
                        skipped += 1
                        continue
                provisions += 1
                code = entry.kod or provision.catalog_id
                label = row.get("beteckning") or ""
                if kept_reason:
                    kept += 1
                    shown = provision.formulering.strip() or entry.formulering
                    kept_texts[shown] = kept_texts.get(shown, 0) + 1
                    report.append(ReportLine(KEPT, area.table, code, provision.formulering, code, label,
                                             f"Följer inte pluginets regler ({kept_reason}). Behölls som den står i "
                                             "filen: kontrollera den."))
                elif moved_to is not None:
                    translated += 1
                    key = f"{entry.kod} → {moved_to.entry.kod}"
                    moved[key] = moved.get(key, 0) + 1
                    report.append(ReportLine(TRANSLATED, area.table, code, provision.formulering, moved_to.entry.kod,
                                             label, _how_filled(moved_to)))
                elif carried:
                    shown = provision.formulering.strip() or entry.formulering
                    if entry.is_administrative:
                        administrative += 1
                        admin_texts[shown] = admin_texts.get(shown, 0) + 1
                        report.append(ReportLine(ADMINISTRATIVE, area.table, code, provision.formulering, code, label,
                                                 "Behölls som den är på en egen egenskapsyta och levereras tillbaka "
                                                 "som administrativ bestämmelse."))
                    else:
                        old += 1
                        old_texts[shown] = old_texts.get(shown, 0) + 1
                        report.append(ReportLine(KEPT, area.table, code, provision.formulering, code, label,
                                                 _why_kept(catalog, entry, area.table, provision, failed)))
                else:
                    report.append(ReportLine(UNCHANGED, area.table, code, provision.formulering, code, label,
                                             "Formuleringen avviker från katalogens." if row.get("avviker") else ""))
                plan_ref = provision.regulates_plan
                if plan_ref and plan_ref == plan.source_identity:
                    plan_ref = plan_identity  # bestämmelsen reglerar planen själv: den nya planens identitet
                extra = {name: value for name, value in (("giltighetstid", provision.giltighetstid),
                                                          ("borjarGallaEfter", provision.borjar_galla_efter),
                                                          ("hojdUnderkant", provision.extent.lower),
                                                          ("hojdOverkant", provision.extent.upper),
                                                          ("vertikalAvgransning", provision.vertikal_avgransning),
                                                          ("reglerarDetaljplan", plan_ref
                                                           if area.table in cat.PROPERTY_LAYERS else None))
                        if value is not None}
                if provision.beslut:
                    extra["beslut"] = provision.beslut
                if provision.identity and provision.identity["objektidentitet"] not in identities:
                    identities.add(provision.identity["objektidentitet"])
                    extra.update(provision.identity)
                    if moved_to is not None:
                        differs.add(provision.identity["objektidentitet"])
                if extra:
                    row_fid = row["_fid"]
                    self._modify(lambda extra=extra, row_fid=row_fid: apply_attributes(
                        assignments.rows_layer(self.project), [row_fid], extra))
        if plan.decisions:
            self._add_decisions(plan.decisions)
        if plan.documents:
            self.set_documents(plan.documents)
        self._changed()
        notes = []
        if plan.identity:  # samma plan som i filen: det som ändras härifrån blir en ny version av den
            delivered = export_ngp.export_plan(validation.collect(self.project))
            if plan.reprojected:
                differs.update(f["properties"]["objektidentitet"] for f in delivered["features"])
            if skipped or folded or translated:
                differs.add(plan.identity["objektidentitet"])
            problem = self.mark_delivered(delivered, differs=differs)
            if problem:
                warnings.append(f"Planens version kunde inte sparas, så pluginet vet inte att planen är levererad: {problem}")
        if len(plan.decisions) > 1:
            notes.append(f"Planen har {len(plan.decisions)} beslut. Alla finns under Planens uppgifter → Beslut, och "
                         "varje bestämmelse hör till samma beslut som i filen.")
        if plan.reprojected:
            names = ", ".join(f"EPSG:{code}" for code in sorted(plan.reprojected))
            notes.append(f"Geometrin i filen ligger i {names} och räknades om till planens koordinatsystem "
                         f"(EPSG:{target}).")
        if translated:
            notes.append((f"{translated} bestämmelser" if translated > 1 else "1 bestämmelse")
                         + " från en äldre planbestämmelsekatalog fick sin efterträdare i dagens katalog, enligt "
                         "Boverkets egen hänvisning (filens text och värden behölls): "
                         + "; ".join(f"{name} ({count} st)" if count > 1 else name
                                     for name, count in sorted(moved.items(), key=lambda kv: -kv[1])) + ".")
        if old:
            notes.append((f"{old} bestämmelser från en äldre planbestämmelsekatalog behölls" if old > 1 else
                          "1 bestämmelse från en äldre planbestämmelsekatalog behölls")
                         + " som de är (den gamla katalogreferensen och filens egen text), utan översättning till "
                         "dagens katalog: " + "; ".join(_counted(old_texts)) + ".")
        if administrative:
            notes.append((f"{administrative} administrativa bestämmelser behölls" if administrative > 1 else
                          "1 administrativ bestämmelse behölls")
                         + " som de är, på egna egenskapsytor (levereras tillbaka som administrativa bestämmelser): "
                         + "; ".join(_counted(admin_texts)) + ".")
        if kept:
            notes.append((f"{kept} bestämmelser följer inte pluginets regler och behölls" if kept > 1 else
                          "1 bestämmelse följer inte pluginets regler och behölls")
                         + " som de står i filen (se importrapporten och kontrollen): " + "; ".join(_counted(kept_texts))
                         + ".")
        return ImportSummary(areas=len(plan.areas), provisions=provisions, skipped=skipped, warnings=tuple(warnings),
                             old=old, administrative=administrative, translated=translated,
                             notes=tuple(notes), report=_aggregate(report),
                             unchanged=provisions - translated - old - administrative - kept, folded=folded,
                             kept=kept, epsg=target,
                             epsg_from=tuple(sorted(plan.reprojected)))

    def can_draw(self, table: str) -> tuple[bool, str]:
        """Om man får börja rita i ett lager nu, och annars varför inte."""
        if not self.editing:
            return False, "Börja rita planbestämmelser först."
        if self.layer(table) is None:  # t.ex. ett projekt sparat av en äldre version, innan lagret fanns
            return False, ("Lagret saknas i projektet. Öppna planen med Rita Detaljplan → Öppna detaljplan, så läggs "
                           "det till.")
        if table in HELPER_TABLES:
            return True, ""
        state = self.summary()
        if table == cat.USE_LAYER and not state.has_plan:
            return False, "Rita planområdet först: användningsytor får bara ligga inom planområdet."
        if table in cat.PROPERTY_LAYERS and not state.has_use:
            return False, "Rita en användningsyta först: egenskaper hör alltid till en användning."
        return True, ""

    # -- fyll resten ------------------------------------------------------------------
    def _add_area(self, table: str, geometry: QgsGeometry) -> int:
        layer = self.layer(table)
        geometry = QgsGeometry(geometry)
        geometry.convertToMultiType()
        context = QgsExpressionContext()
        context.appendScopes(QgsExpressionContextUtils.globalProjectLayerScopes(layer))
        feature = QgsVectorLayerUtils.createFeature(layer, geometry, {}, context)
        if not layer.addFeature(feature):
            raise RuntimeError("Kunde inte lägga till ytan.")
        return feature.id()

    def fill_use(self) -> FillResult:
        """Fyller det som ännu saknar användning i planområdet med en ny användningsyta."""
        ok, reason = self.can_draw(cat.USE_LAYER)
        if not ok:
            return FillResult(False, reason)
        rest = rules.uncovered(rules.plan_geometry(self.layer(PLAN_LAYER)), rules.use_geometry(self.layer(cat.USE_LAYER)))
        if rest.isEmpty():
            return FillResult(False, "Hela planområdet har redan en användning: det finns inget att fylla.")
        fid = self._add_area(cat.USE_LAYER, rest)
        return FillResult(True, f"Fyllde {rest.area():,.0f} m² med en ny användningsyta. Tilldela den en bestämmelse."
                          .replace(",", " "), fid)

    def fill_use_at(self, point: QgsPointXY) -> FillResult:
        """Fyller den sammanhängande delen av planområdet som saknar användning under punkten med en ny
        användningsyta. Är det som saknas uppdelat i flera bitar (t.ex. av redan ritade användningsytor) fylls bara
        den bit man klickar i, inte nödvändigtvis hela planområdet; klicka i övriga bitar för att fylla dem också."""
        ok, reason = self.can_draw(cat.USE_LAYER)
        if not ok:
            return FillResult(False, reason)
        rest = rules.uncovered(rules.plan_geometry(self.layer(PLAN_LAYER)), rules.use_geometry(self.layer(cat.USE_LAYER)))
        if rest.isEmpty():
            return FillResult(False, "Hela planområdet har redan en användning: det finns inget att fylla.")
        part = rules.part_at(rest, point)
        if part.isEmpty():
            return FillResult(False, "Klicka i den del av planområdet som saknar användning.")
        fid = self._add_area(cat.USE_LAYER, part)
        return FillResult(True, f"Fyllde {part.area():,.0f} m² med en ny användningsyta. Tilldela den en bestämmelse."
                          .replace(",", " "), fid)

    def fill_property(self, point: QgsPointXY) -> FillResult:
        """Fyller det som ännu saknar egenskapsyta i användningsområdet under punkten med en ny egenskapsyta."""
        ok, reason = self.can_draw("egenskap_yta")
        if not ok:
            return FillResult(False, reason)
        target = QgsGeometry.fromPointXY(point)
        use = next((f for f in self.layer(cat.USE_LAYER).getFeatures() if f.geometry().contains(target)), None)
        if use is None:
            return FillResult(False, "Klicka inne i ett användningsområde.")
        rest = rules.remainder(use.geometry(), rules.use_geometry(self.layer("egenskap_yta")))
        if rest.isEmpty():
            return FillResult(False, "Hela användningsområdet har redan en egenskapsyta: det finns inget att fylla.")
        fid = self._add_area("egenskap_yta", rest)
        return FillResult(True, f"Fyllde {rest.area():,.0f} m² med en ny egenskapsyta. Tilldela den en bestämmelse."
                          .replace(",", " "), fid)

    # -- egenskapernas texter ---------------------------------------------------------
    PROPERTY_TEXT_GAP_MM = 0.8  # luft mellan användningens text och egenskapens text under den (mm på papper)

    @staticmethod
    def _text_point(feature, part: QgsGeometry) -> QgsPointXY:
        """Var ytans text står på delen ``part``: samma regel som etiketten (``symbology._TEXT_POINT``)."""
        x, y = _clean(feature["label_x"]), _clean(feature["label_y"])
        if x is not None and y is not None:
            own = QgsGeometry.fromPointXY(QgsPointXY(float(x), float(y)))
            if part.distance(own) <= feature.geometry().distance(own) + 0.001:
                return own.asPoint()
        centroid = part.centroid()
        return (centroid if part.intersects(centroid) else part.pointOnSurface()).asPoint()

    def _place_property_text(self, fid: int) -> None:
        """En ny egenskapsytas text får inte hamna ovanpå användningens text. Det gör den annars när egenskapsytan har
        (nästan) samma form som användningsytan, t.ex. när den fylls ut med ett klick eller läggs på hela
        användningsområdet: båda texterna står då mitt i ytan. Egenskapens text flyttas i stället söder om
        användningens (under den, och under andra egenskaper som redan står där), om den platsen ligger i egenskapsytan.
        Läget sparas som ett flyttat textläge (``label_x``/``label_y``) och kan flyttas eller återställas som vanligt."""
        layer, use_layer = self.layer("egenskap_yta"), self.layer(cat.USE_LAYER)
        feature = layer.getFeature(fid) if layer is not None else None
        if use_layer is None or feature is None or not feature.isValid() or feature.geometry().isEmpty():
            return
        if _clean(feature["label_x"]) is not None and _clean(feature["label_y"]) is not None:
            return  # texten har redan ett eget läge
        renderer = use_layer.renderer()
        per_mm = ((renderer.referenceScale() if renderer is not None else 0) or settings.reference_scale()) / 1000.0
        use_h, prop_h = symbology.USE_TEXT_MM * per_mm, symbology.PROPERTY_TEXT_MM * per_mm
        gap = self.PROPERTY_TEXT_GAP_MM * per_mm
        reach = 2.5 * use_h  # så långt åt sidan som texterna kan krocka (användningens beteckning är en–tre bokstäver)
        others = [self._text_point(f, part) for f in layer.getFeatures() if f.id() != fid
                  for part in f.geometry().asGeometryCollection()]
        for part in feature.geometry().asGeometryCollection():
            own = self._text_point(feature, part)
            probe = QgsGeometry.fromPointXY(own)
            for use in use_layer.getFeatures(probe.buffer(0.01, 2).boundingBox()):
                use_part = next((p for p in use.geometry().asGeometryCollection() if p.intersects(probe)), None)
                if use_part is None:
                    continue
                at = self._text_point(use, use_part)
                if abs(own.x() - at.x()) > reach or abs(own.y() - at.y()) >= (use_h + prop_h) / 2 + gap:
                    break  # egenskapens text står redan fri från användningens
                target = QgsPointXY(at.x(), at.y() - (use_h + prop_h) / 2 - gap)
                for _ in range(10):  # under de egenskaper som redan står söder om användningen
                    if not any(abs(o.x() - target.x()) < reach and abs(o.y() - target.y()) < prop_h + gap / 2
                               for o in others):
                        break
                    target = QgsPointXY(target.x(), target.y() - prop_h - gap)
                if part.contains(QgsGeometry.fromPointXY(target)):
                    self._modify(lambda: apply_attributes(layer, [fid], {"label_x": target.x(), "label_y": target.y()}))
                return  # ytan har bara ett sparat textläge

    # -- nya objekt -------------------------------------------------------------------
    def _on_added(self, layer: QgsVectorLayer, fid: int):
        if self._busy or fid >= 0:  # sparade objekt (QGIS anropar även efter sparande) är inte nya
            return
        if table_of(layer) in AREA_TABLES:
            source = self._split_source(layer, fid)
            if source is not None:
                self._split_parts[(layer.id(), fid)] = source
        # Objektet ligger i redigeringsbufferten först när ritverktyget är klart: ändra i nästa varv.
        QTimer.singleShot(0, lambda: self._process(layer, fid))

    def _on_deleted(self, table: Optional[str] = None):
        if not self._busy:
            QTimer.singleShot(0, lambda: self._cleanup(table))
        self._changed()

    def _cleanup(self, table: Optional[str] = None):
        """När en yta raderats ska allt som hör till den försvinna: tas ett planområde bort försvinner alla användningar,
        egenskaper och bestämmelser; tas en användning bort försvinner (eller beskärs) egenskaperna på den, och deras
        bestämmelser följer med. Bestämmelserna för borttagna ytor tas alltid bort."""
        if self._detached:  # en väntande städning från en styrenhet som inte längre används får inte röra projektet
            return
        try:
            removed = self._modify(lambda: self._cascade(table))
            rows = self._modify(lambda: assignments.remove_orphans(self.project))
        except (RuntimeError, KeyError):
            return
        if removed["uses"] or removed["properties"]:
            parts = []
            if removed["uses"]:
                parts.append(f"{removed['uses']} användningsyta" if removed["uses"] == 1 else f"{removed['uses']} användningsytor")
            if removed["properties"]:
                parts.append(f"{removed['properties']} egenskap" if removed["properties"] == 1 else f"{removed['properties']} egenskaper")
            if rows:
                parts.append(f"{rows} bestämmelse" if rows == 1 else f"{rows} bestämmelser")
            self._warn("Tog bort även " + ", ".join(parts[:-1]) + (" och " if len(parts) > 1 else "") + parts[-1]
                       + " som hörde till det du tog bort.")
        self._changed()

    def _cascade(self, table: Optional[str]) -> dict:
        """Tar bort det som ligger under en borttagen yta i hierarkin planområde → användning → egenskap.
        Returnerar hur många användningsytor och egenskaper som togs bort."""
        removed = {"uses": 0, "properties": 0}
        if table not in (PLAN_LAYER, cat.USE_LAYER):
            return removed
        plan_layer, use_layer = self.layer(PLAN_LAYER), self.layer(cat.USE_LAYER)
        if table == PLAN_LAYER and plan_layer is not None and use_layer is not None and use_layer.isEditable():
            if plan_layer.featureCount() == 0:
                ids = [f.id() for f in use_layer.getFeatures()]
                if ids and use_layer.deleteFeatures(ids):  # inget planområde kvar: användningarna hör inte till något
                    removed["uses"] = len(ids)
            else:  # ett av flera planområden togs bort: användningen som låg på det försvinner eller beskärs
                plan = rules.plan_geometry(plan_layer)
                for feature in list(use_layer.getFeatures()):
                    result = rules.constrain_use(feature.geometry(), plan, None)
                    if result.problems:
                        if use_layer.deleteFeature(feature.id()):
                            removed["uses"] += 1
                    elif result.changed:
                        use_layer.changeGeometry(feature.id(), result.geometry)
        uses = rules.use_geometry(use_layer) if use_layer is not None else None
        for prop_table in cat.PROPERTY_LAYERS:
            layer = self.layer(prop_table)
            if layer is None or not layer.isEditable():
                continue
            for feature in list(layer.getFeatures()):
                result = rules.constrain_property(feature.geometry(), uses)
                if result.problems:  # ligger inte längre på någon användning: försvinner
                    if layer.deleteFeature(feature.id()):
                        removed["properties"] += 1
                elif result.changed:  # ligger delvis kvar på andra användningar: det som låg på den borttagna försvinner
                    layer.changeGeometry(feature.id(), result.geometry)
        return removed

    def _process(self, layer: QgsVectorLayer, fid: int):
        if self._detached:
            return
        try:
            if not layer.isValid():
                return
            feature = layer.getFeature(fid)
            if not feature.isValid():
                return
            table = table_of(layer)
            source = self._split_parts.pop((layer.id(), fid), None)
            split = source is not None
            if table == PLAN_LAYER:
                self._modify(lambda: assignments.ensure_identity(layer, fid))
                if split:  # en delad del av planområdet är ett eget planområde med egen identitet
                    self._modify(lambda: apply_attributes(layer, [fid], {"objektidentitet": str(uuid.uuid4())}))
            else:  # nya ytor (även kopierade) börjar utan bestämmelser; en delad yta får ytans bestämmelser
                self._modify(lambda: assignments.reset_new_area(self.project, table, fid))
                if split:
                    self._modify(lambda: self._copy_rows_from(layer, table, source, fid))
            if table == PLAN_LAYER:
                self._handle_plan(layer, feature)
            elif table == cat.USE_LAYER:
                self._handle_use(layer, feature)
            elif table in cat.PROPERTY_LAYERS:
                self._handle_property(layer, feature)
                if table == "egenskap_yta" and self.secondary_mode and layer.getFeature(fid).isValid():
                    self._modify(lambda: apply_attributes(layer, [fid], {"sekundar": 1}))
                if table == "egenskap_yta" and layer.getFeature(fid).isValid():
                    self._divide_at_uses(fid, select=True)
                if table == "egenskap_yta" and not split:  # en delad yta behåller sin texts läge
                    self._place_property_text(fid)
            if split and table in SPLIT_BELOW and layer.getFeature(fid).isValid():
                counts = self._modify(lambda: self._split_below(table, layer.getFeature(fid).geometry()))
                if counts:
                    self._warn("Delade även " + _describe_counts(counts) + " som låg på båda sidor om delningen.")
        except (RuntimeError, KeyError) as exc:  # t.ex. lagret togs bort under tiden
            self._warn(f"Kunde inte hantera det nya objektet: {exc}")
        finally:
            self._changed()

    def _note_change(self, layer: QgsVectorLayer, fid: int) -> None:
        """Minns att en yta ändrats i det här varvet av händelseslingan: delar QGIS en yta ändras den ursprungliga
        och en ny yta läggs till, båda i samma anrop."""
        if not self._changed_now:
            QTimer.singleShot(0, self._changed_now.clear)
        self._changed_now.setdefault(layer.id(), set()).add(fid)

    def _split_source(self, layer: QgsVectorLayer, fid: int) -> Optional[int]:
        """Id för ytan som delats om den nya ytan uppstått när en yta delats (delaverktyget): en yta i samma lager
        ändrades i samma varv och den nya ytan delar en kant med den (eller med en annan ny del, vid flera
        delningslinjer). Annars None."""
        changed = [(other, other) for other in self._changed_now.get(layer.id(), set())]
        parts = [(part, source) for (lid, part), source in self._split_parts.items() if lid == layer.id()]
        feature = layer.getFeature(fid)
        if not (changed or parts) or not feature.isValid() or feature.geometry().isEmpty():
            return None
        for other_id, source in changed + parts:
            other = layer.getFeature(other_id)
            if other_id == fid or not other.isValid() or other.geometry().isEmpty():
                continue
            shared = feature.geometry().intersection(other.geometry())
            if (shared is not None and not shared.isEmpty() and shared.type() == Qgis.GeometryType.Line
                    and shared.length() > rules.TOLERANCE):
                return source
        return None

    def _copy_rows_from(self, layer: QgsVectorLayer, table: str, source_fid: int, fid: int) -> None:
        """Ytan som delats behåller sina bestämmelser på båda delarna: den nya delen får kopior av dem."""
        source, new = layer.getFeature(source_fid), layer.getFeature(fid)
        if not source.isValid() or not new.isValid() or table == PLAN_LAYER:
            return
        identity, new_identity = _clean(source["objektidentitet"]), _clean(new["objektidentitet"])
        if identity and new_identity and assignments.copy_rows(self.project, table, identity, new_identity):
            assignments.refresh_area(self.project, table, fid)

    def _split_below(self, table: str, part: QgsGeometry) -> dict:
        """När en yta delats delas allt med lägre hierarki som ligger på båda sidor av delningen på samma ställe: en
        egenskapsyta som ligger över två användningar blir två egenskapsytor, en på var användning. ``part`` är den
        nya delen; resten av ytan ligger kvar. Delarna behåller bestämmelserna. Returnerar antal delade per lager."""
        counts: dict[str, int] = {}
        for lower in SPLIT_BELOW[table]:
            layer = self.layer(lower)
            if layer is None or not layer.isEditable():
                continue
            kind = Qgis.GeometryType.Line if lower == "egenskap_linje" else Qgis.GeometryType.Polygon
            for feature in list(layer.getFeatures(part.boundingBox())):
                inside = rules.only_kind(feature.geometry().intersection(part), kind)
                outside = rules.only_kind(feature.geometry().difference(part), kind)
                if inside.isEmpty() or outside.isEmpty():
                    continue
                if kind == Qgis.GeometryType.Line and min(inside.length(), outside.length()) <= rules.TOLERANCE:
                    continue
                identity = _clean(feature["objektidentitet"])
                names = [field.name() for field in layer.fields()]
                skip = {"fid", "objektidentitet", "label_x", "label_y", "label_w", "label_rot"}
                attributes = {i: feature.attributes()[i] for i, name in enumerate(names) if name not in skip}
                context = QgsExpressionContext()
                context.appendScopes(QgsExpressionContextUtils.globalProjectLayerScopes(layer))
                new = QgsVectorLayerUtils.createFeature(layer, inside, attributes, context)
                layer.changeGeometry(feature.id(), outside)
                if not layer.addFeature(new):
                    layer.changeGeometry(feature.id(), feature.geometry())
                    continue
                if identity:
                    assignments.copy_rows(self.project, lower, identity, _clean(new["objektidentitet"]))
                    assignments.refresh_area(self.project, lower, new.id())
                counts[lower] = counts.get(lower, 0) + 1
        return counts

    def _modify(self, action: Callable[[], object]):
        """Kör en ändring av våra egna objekt utan att reagera på signalerna den ger upphov till."""
        self._busy = True
        try:
            return action()
        finally:
            self._busy = False

    def unruled(self, action: Callable[[], object]):
        """Kör en ändring utan att reglerna reagerar på den: när något ångras ska planen bli precis som den var. Lägena
        som väntar på kontroll glöms, eftersom ytorna de gäller kan vara borta."""
        self._pending_rechecks.clear()
        self._split_parts.clear()
        result = self._modify(action)
        self._changed()
        return result

    def _reject(self, layer: QgsVectorLayer, fid: int, message: str):
        self._modify(lambda: layer.deleteFeature(fid))
        self._error(message)

    EMPTY_MESSAGE = ("Ytan togs bort: den har ingen utbredning (alla brytpunkter ligger på en rät linje eller på samma "
                     "ställe). Klicka ut minst tre brytpunkter som spänner upp en yta.")

    def _handle_plan(self, layer: QgsVectorLayer, feature):
        if topology.is_degenerate(feature.geometry()):
            self._reject(layer, feature.id(), self.EMPTY_MESSAGE)
            return
        others = [f for f in layer.getFeatures() if f.id() != feature.id()]
        if not others:  # första planområdet: fråga efter planens uppgifter (namn, syfte, status …)
            if self._open_form is not None:
                self._open_form(layer, feature)
            return
        # ett till planområde: en egen yta som kan markeras och tas bort för sig, men bara ett planområde per plats
        existing = rules.plan_geometry(layer, exclude_fid=feature.id())
        rest = rules.remainder(feature.geometry(), existing)
        if rest.isEmpty():
            self._reject(layer, feature.id(), "Planområdet togs bort: ytan ligger helt inom ett planområde som redan finns.")
            return
        primary = min(others, key=lambda f: _creation_order(f.id()))
        shared = {name: _clean(primary[name]) for name in self.PLAN_FIELDS}

        def adopt():
            if rest.area() < feature.geometry().area() - rules.MIN_OVERLAP:
                layer.changeGeometry(feature.id(), rest)
            apply_attributes(layer, [feature.id()], shared)

        self._modify(adopt)
        self._warn("Planen har nu fler än ett planområde. De hör till samma plan och kan markeras och tas bort var för sig.")

    def _conflicting_uses(self, layer: QgsVectorLayer, fid: Optional[int] = None) -> Optional[QgsGeometry]:
        """De användningsytor som ytan ``fid`` (eller en ny yta, utan ``fid``) inte får överlappa: bara de som gäller på
        samma höjd (se ``rules.use_geometry_in_conflict``). En yta utan bestämmelse har ännu ingen känd höjd."""
        rows_ = assignments.read_rows(self.project, cat.USE_LAYER)
        extents = None
        feature = layer.getFeature(fid) if fid is not None else None
        if feature is not None and feature.isValid():
            mine = [r for r in rows_ if r.get("yta") == _clean(feature["objektidentitet"])]
            extents = [vertical.valid_extent_of(r) for r in mine] or None
        return rules.use_geometry_in_conflict(layer, rows_, extents, exclude_fid=fid)

    def _use_rows(self) -> list[dict]:
        """Användningarnas bestämmelser: en användningsyta kan ha flera användningsformer, på olika höjd."""
        return assignments.read_rows(self.project, cat.USE_LAYER)

    def _forms_of(self, table: str, feature) -> set[str]:
        """Användningsformerna hos en egenskaps bestämmelser (flera när den ligger på användningar ovanpå varandra)."""
        found = {r["anvandningsform"] for r in assignments.read_rows(self.project, table, _clean(feature["objektidentitet"]))
                 if r["anvandningsform"]}
        form = _clean(feature["anvandningsform"])
        return found or ({form} if form else set())

    def _handle_use(self, layer: QgsVectorLayer, feature):
        if topology.is_degenerate(feature.geometry()):
            self._reject(layer, feature.id(), self.EMPTY_MESSAGE)
            return
        plan = rules.plan_geometry(self.layer(PLAN_LAYER))
        result = rules.constrain_use(feature.geometry(), plan, self._conflicting_uses(layer, feature.id()))
        if result.problems:
            self._reject(layer, feature.id(), f"Användningsytan togs bort: {result.problems[0]}")
            return
        if result.changed:
            self._modify(lambda: layer.changeGeometry(feature.id(), result.geometry))
        for note in result.notes:
            self._warn(note)
        self._tidy(layer, feature.id())

    def _tidy(self, layer: QgsVectorLayer, fid: int) -> None:
        """Rättar brus upp till en centimeter i en nyritad eller ändrad yta (se ``topology.tidy``): brytpunkter som ligger
        så nära en annan brytpunkt eller gräns att ingen ser skillnaden flyttas dit, så att gränserna sammanfaller exakt.
        Bara den här ytan ändras, och tyst: det är samma ändringar som topologikontrollen gör under "Rättas automatiskt"."""
        table = table_of(layer)
        feature = layer.getFeature(fid)
        if table not in (cat.USE_LAYER, "egenskap_yta") or not feature.isValid():
            return
        others = [rules.plan_geometry(self.layer(PLAN_LAYER))] if self.layer(PLAN_LAYER) is not None else []
        for name in (cat.USE_LAYER, "egenskap_yta"):
            other_layer = self.layer(name)
            if other_layer is None or (name == "egenskap_yta" and table == cat.USE_LAYER):
                continue  # en användning anpassas till planområdet och andra användningar, inte till egenskaper
            others += [f.geometry() for f in other_layer.getFeatures() if not (name == table and f.id() == fid)]
        fixed, changes = topology.tidy(feature.geometry(), others)
        if changes:
            self._modify(lambda: layer.changeGeometry(fid, fixed))

    def _constrain_property(self, layer: QgsVectorLayer, fid: int, geometry: QgsGeometry) -> rules.Constrained:
        """Beskär en egenskap mot användningarna. Har den redan en användningsform (en bestämmelse) räknas bara
        användningar med den formen, annars alla."""
        use_layer = self.layer(cat.USE_LAYER)
        feature = layer.getFeature(fid)
        form = _clean(feature["anvandningsform"]) if feature.isValid() else None
        if form in rules.KNOWN_FORMS and use_layer is not None:
            return rules.constrain_property_to_form(geometry, use_layer, self._forms_of(table_of(layer), feature),
                                                    self._use_rows())
        result = rules.constrain_property(geometry, rules.use_geometry(use_layer))
        if result.problems or use_layer is None:
            return result
        # utan bestämmelse vet man inte vilken form som avses: ligger ytan över användningar med olika former klipps
        # den till den form där största delen ligger
        current = result.geometry if result.changed else geometry
        use_rows = self._use_rows()
        dominant = rules.dominant_form(current, use_layer, use_rows)
        if dominant is not None:
            clipped = rules.constrain_property_to_form(current, use_layer, dominant, use_rows)
            if clipped.changed and not clipped.problems:
                result.geometry, result.changed = clipped.geometry, True
                if clipped.notes:
                    result.notes.append(f"Egenskapen beskars mot användningsgränsen: största delen ligger på "
                                        f"{dominant.lower()}.")
        return result

    def _handle_property(self, layer: QgsVectorLayer, feature):
        if topology.is_degenerate(feature.geometry()):  # en yta som klickats ut med två punkter (den sista två gånger)
            self._reject(layer, feature.id(), self.EMPTY_MESSAGE)
            return
        result = self._constrain_property(layer, feature.id(), feature.geometry())
        if result.problems:
            self._reject(layer, feature.id(), f"Egenskapen togs bort: {result.problems[0]}")
            return
        if result.changed:
            self._modify(lambda: layer.changeGeometry(feature.id(), result.geometry))
        for note in result.notes:
            self._warn(note)
        self._tidy(layer, feature.id())

    # -- ändrad geometri --------------------------------------------------------------
    def _on_geometry_changed(self, layer: QgsVectorLayer, fid: int, geometry: QgsGeometry):
        if self._busy:
            return
        self._note_change(layer, fid)
        table = table_of(layer)
        try:
            self._warn_if_split_into_parts(table, geometry)
            if table == PLAN_LAYER:
                self._check_plan_change(layer)
            elif table == cat.USE_LAYER or table in cat.PROPERTY_LAYERS:
                self._schedule_recheck(layer, fid)
        except (RuntimeError, KeyError):
            return
        self._changed()

    def _schedule_recheck(self, layer: QgsVectorLayer, fid: int) -> None:
        """Kontrollerar en ändrad yta först när alla ändringar i det här varvet är gjorda. Flyttar man en gränspunkt som
        delas av flera ytor ändrar QGIS ytorna en i taget (topologisk redigering). Kontrollerades den första direkt
        skulle den klippas mot de andras gamla form och bli fel, och resultatet berodde på vilken yta som kom först."""
        first = not self._pending_rechecks
        self._pending_rechecks.setdefault(layer.id(), set()).add(fid)
        if first:
            QTimer.singleShot(0, self._run_rechecks)

    def _run_rechecks(self) -> None:
        pending, self._pending_rechecks = self._pending_rechecks, {}
        if self._detached:
            return
        layers = [(self._layers.get(layer_id), sorted(fids)) for layer_id, fids in pending.items()]
        # användningarna först (egenskaperna beskärs mot dem), sedan egenskaperna
        layers.sort(key=lambda item: 0 if item[0] is not None and table_of(item[0]) == cat.USE_LAYER else 1)
        for layer, fids in layers:
            for fid in fids:
                try:
                    if layer is None or not layer.isValid():
                        continue
                    feature = layer.getFeature(fid)
                    if not feature.isValid() or feature.geometry().isEmpty():
                        continue
                    if table_of(layer) == cat.USE_LAYER:
                        self._recheck_use(layer, fid, feature.geometry())
                    else:
                        self._recheck_property(layer, fid, feature.geometry())
                except (RuntimeError, KeyError):
                    continue
        if self._split_parts:  # en yta har just delats: ``_split_below`` delar det som ligger på den, och säger till
            layers = []
        for layer, fids in layers:  # det användaren själv format om hör till ändringen som pågår (inte det som klipps efteråt)
            for fid in fids:
                try:
                    if layer is not None and layer.isValid() and layer.getFeature(fid).isValid():
                        self._modify(lambda layer=layer, fid=fid: assignments.area_reshaped(self.project, table_of(layer), fid))
                except (RuntimeError, KeyError):
                    continue
        for layer, fids in layers:  # när alla ytor har sin nya form: egenskaperna delas där användningsgränserna nu går
            try:
                if layer is not None and layer.isValid():
                    self._divide_after_change(table_of(layer), fids)
            except (RuntimeError, KeyError):
                continue
        self._changed()

    def _divide_after_change(self, table: str, fids: list[int]) -> None:
        if table == "egenskap_yta":
            for fid in fids:
                self._divide_at_uses(fid, absorb=True)
        elif table == cat.USE_LAYER:
            for fid in fids:
                self._divide_on_use(fid, absorb=True)

    def _divide_on_use(self, use_fid: int, absorb: bool = False) -> None:
        """Delar egenskapsytorna som ligger på användningsytan och fortsätter över dess gräns."""
        layer = self.layer("egenskap_yta")
        use = self.layer(cat.USE_LAYER).getFeature(use_fid)
        if layer is None or not layer.isEditable() or not use.isValid() or use.geometry().isEmpty():
            return
        for fid in [f.id() for f in layer.getFeatures(use.geometry().boundingBox())]:
            feature = layer.getFeature(fid)
            if (feature.isValid() and whole_use.overlaps(feature.geometry(), use.geometry())
                    and not rules.uncovered(feature.geometry(), use.geometry()).isEmpty()):
                self._divide_at_uses(fid, absorb=absorb)

    def _divide_at_uses(self, fid: int, select: bool = False, absorb: bool = False) -> list[int]:
        """Delar en egenskapsyta som ligger på flera användningsområden vid användningsgränsen (se ``rules.parts_by_use``).
        Delarna får samma bestämmelser. ``select``: markera delarna, så att nästa bestämmelse kan läggas på alla på en gång.
        ``absorb``: en användningsgräns har flyttats, och det som hamnat på grannen går upp i egenskapsytan som redan finns
        där om den har samma bestämmelser, så att det inte blir en smal yta intill den. Returnerar de nya ytornas id."""
        layer, use_layer = self.layer("egenskap_yta"), self.layer(cat.USE_LAYER)
        feature = layer.getFeature(fid) if layer is not None and use_layer is not None else None
        if feature is None or not feature.isValid():
            return []
        own = self.rows_of("egenskap_yta", fid)
        forms = {row["anvandningsform"] for row in own if row.get("anvandningsform")}
        parts = rules.parts_by_use(feature.geometry(), use_layer, forms, self._use_rows())
        if not parts:
            return []
        if absorb:
            left = [(use_fid, part) for use_fid, part in parts
                    if not self._absorbed(fid, use_layer.getFeature(use_fid).geometry(), part)]
            if not left:  # allt ligger nu i ytorna intill
                self._modify(lambda: layer.deleteFeature(fid))
                self._modify(lambda: assignments.remove_orphans(self.project))
                return []
            parts = left
        kept = QgsGeometry(parts[0][1])
        kept.convertToMultiType()
        text = QgsGeometry.fromPointXY(self._text_point(feature, feature.geometry()))
        self._modify(lambda: layer.changeGeometry(fid, kept))
        if _clean(feature["label_x"]) is not None and feature.geometry().contains(text) and not kept.contains(text):
            self._modify(lambda: apply_attributes(layer, [fid], {"label_x": None, "label_y": None}))
            self._place_property_text(fid)  # texten stod på en del som nu hör till en annan yta
        new = [self._new_part(fid, part) for _, part in parts[1:]]
        if not new:
            return []
        if select:
            if fid not in layer.selectedFeatureIds():
                self.clear_selection()
            layer.selectByIds([fid, *new], Qgis.SelectBehavior.AddToSelection)
        self._warn("Egenskapsområdet delades vid användningsgränsen, så att varje användningsområde har sitt eget. "
                   + ("Delarna har samma bestämmelser." if own else
                      "Delarna är markerade, så att de kan få samma bestämmelse på en gång." if select else ""))
        return new

    def _absorbed(self, fid: int, use: QgsGeometry, part: QgsGeometry) -> bool:
        """Lägger ``part`` (av egenskapsytan ``fid``) till en egenskapsyta på användningen ``use`` som den gränsar till och som
        har samma bestämmelser. Returnerar om det gick."""
        layer = self.layer("egenskap_yta")

        def signature(area) -> tuple:
            found = self.rows_of("egenskap_yta", area.id())
            return bool(_clean(area["sekundar"])), {(rows.identity(r), vertical.valid_extent_of(r)) for r in found}

        wanted, grid = signature(layer.getFeature(fid)), QgsGeometryParameters()
        grid.setGridSize(0.0001)
        box = part.boundingBox()
        box.grow(rules.TOLERANCE)
        for other in list(layer.getFeatures(box)):
            geometry = other.geometry()
            if other.id() == fid or geometry.intersection(use).area() < 0.5 * geometry.area():
                continue
            if signature(other) != wanted:
                continue
            # kanterna mot varandra skiljer sig på sista decimalen i en sned plan: rutnätet får dem att sammanfalla
            whole = rules.only_kind(geometry.combine(part, grid), Qgis.GeometryType.Polygon)
            if whole.isEmpty() or len(whole.asGeometryCollection()) > len(geometry.asGeometryCollection()):
                continue  # de möts bara i en punkt, eller inte alls
            self._modify(lambda: layer.changeGeometry(other.id(), whole))
            self._tidy(layer, other.id())
            return True
        return False

    def _warn_if_split_into_parts(self, table: str, geometry: QgsGeometry) -> None:
        """QGIS "Dela geometridelar" delar en ytas geometri i flera delar utan att skapa en ny yta: samma identitet,
        samma bestämmelse, en enda rad. Det ser ut som en delning men är det inte (jämför "Dela upp objekt", som
        ``_split_below`` bygger vidare på). En varning så att man märker det direkt."""
        if table == "egenskap_punkt":
            return  # en punkt med flera delar är ingen delad yta; punkterna kontrolleras var för sig
        kind = Qgis.GeometryType.Line if table == "egenskap_linje" else Qgis.GeometryType.Polygon
        parts = list(rules.only_kind(geometry, kind).asGeometryCollection())
        if len(parts) > 1:
            self._warn(f"{TITLES[table]} har nu flera geometridelar men är fortfarande en enda yta med samma "
                       "bestämmelse (ett objekt, inte flera). Om du menade att dela den i skilda ytor: ångra och "
                       "använd i stället QGIS verktyg \"Dela upp objekt\" (inte \"Dela geometridelar\").")

    def _check_plan_change(self, plan_layer: QgsVectorLayer):
        use_layer = self.layer(cat.USE_LAYER)
        outside = rules.outside_plan(rules.use_geometry(use_layer), rules.plan_geometry(plan_layer)) \
            if use_layer is not None else 0.0
        if outside > rules.MIN_OVERLAP:
            self._warn(f"{outside:.0f} m² användning ligger nu utanför planområdet. "
                       "Flytta tillbaka planområdet eller beskär användningen.")

    def _recheck_use(self, layer: QgsVectorLayer, fid: int, geometry: QgsGeometry):
        plan = rules.plan_geometry(self.layer(PLAN_LAYER))
        result = rules.constrain_use(geometry, plan, self._conflicting_uses(layer, fid))
        if result.problems:
            self._warn(f"{result.problems[0]} Flytta tillbaka den eller ta bort den, annars stoppas leveransen.")
            return
        if result.changed:
            self._modify(lambda: layer.changeGeometry(fid, result.geometry))
            for note in result.notes:
                self._warn(note)
        self._tidy(layer, fid)
        if self.whole_use_mismatches(fid):
            self._warn("Användningsområdet har en egenskap som gäller hela området, men en del där det går att bygga saknar "
                       "den nu. Lägg bestämmelsen på användningsområdet igen, så får den delen den också.")

    def _recheck_property(self, layer: QgsVectorLayer, fid: int, geometry: QgsGeometry):
        result = self._constrain_property(layer, fid, geometry)
        if result.problems:
            self._warn(f"Objektet hör inte längre till en användning: {result.problems[0]} "
                       "Flytta tillbaka det eller ta bort det, annars stoppas leveransen.")
            return
        if result.changed:
            self._modify(lambda: layer.changeGeometry(fid, result.geometry))
            for note in result.notes:
                self._warn(note)
        self._tidy(layer, fid)
        if table_of(layer) == "egenskap_yta":
            self._divide_under(fid)

    # -- tilldela bestämmelser --------------------------------------------------------
    SELECTABLE = SELECTABLE

    def candidates_at(self, point: QgsPointXY, tolerance: float, tables: tuple = ASSIGN_TARGETS) -> list[Candidate]:
        """Ytor och linjer under en punkt: linjer först, sedan egenskapsytor (minsta först), sist användningen.
        ``tables`` = lagren att leta i, i ordning (det första vinner)."""
        target = QgsGeometry.fromPointXY(point)
        box = QgsRectangle(point.x() - tolerance, point.y() - tolerance, point.x() + tolerance, point.y() + tolerance)
        found: list[tuple[int, float, Candidate]] = []
        for rank, table in enumerate(tables):
            layer = self.layer(table)
            if layer is None:
                continue
            for feature in layer.getFeatures(box):
                geometry = feature.geometry()
                is_area = rules.geometry_kind(geometry) == "yta"
                if not (geometry.contains(target) if is_area else geometry.distance(target) <= tolerance):
                    continue
                size = geometry.area() if is_area else geometry.length()
                found.append((rank, size, Candidate(table, feature.id(), self.describe_area(table, feature.id()))))
        return [candidate for _, _, candidate in sorted(found, key=lambda item: (item[0], item[1]))]

    def describe_area(self, table: str, fid: int) -> str:
        layer = self.layer(table)
        feature = layer.getFeature(fid)
        geometry = feature.geometry()
        kind = rules.geometry_kind(geometry)
        if kind == "punkt":
            return TITLES[table]
        size = f"{geometry.length():,.0f} m" if kind == "linje" else f"{geometry.area():,.0f} m²"
        if table == PLAN_LAYER or table in HELPER_TABLES:
            return f"{TITLES[table]} · {size}".replace(",", " ")
        label = _clean(feature["beteckning"])
        count = _clean(feature["bestammelser"]) or 0
        state = "saknar bestämmelse" if not count else (label or f"{count} bestämmelse" + ("r" if count > 1 else ""))
        return f"{TITLES[table]} · {state} · {size}".replace(",", " ")

    def select(self, candidate: Candidate, add: bool = False) -> None:
        """Markerar ytan (och avmarkerar allt annat om ``add`` inte är sant)."""
        if not add:
            self.clear_selection()
        layer = self.layer(candidate.table)
        if layer is not None:
            layer.selectByIds([candidate.fid], Qgis.SelectBehavior.AddToSelection if add else Qgis.SelectBehavior.SetSelection)

    def move_label(self, table: str, fid: int, point: QgsPointXY) -> Optional[QgsPointXY]:
        """Flyttar ytans text till ``point``. Texten får gärna hamna utanför ytan: symbologin ritar då automatiskt en
        tunn ledlinje till ytan (se ``core.symbology``). Returnerar läget som sattes, eller None om ytan saknas."""
        layer = self.layer(table)
        feature = layer.getFeature(fid) if layer is not None and table in LABEL_TABLES else None
        if feature is None or not feature.isValid():
            return None
        self._modify(lambda: apply_attributes(layer, [fid], {"label_x": point.x(), "label_y": point.y()}))
        self._changed()
        return QgsPointXY(point)

    RESIZABLE_LABELS = (cat.USE_LAYER, "egenskap_yta")  # textrutor som kan omformas (bara bredden styr, aldrig bokstävernas storlek)
    MIN_LABEL_WIDTH = 1.0  # m

    def resize_label(self, table: str, fid: int, rect: QgsRectangle) -> Optional[QgsPointXY]:
        """Omformar ytans textruta till ``rect``: texten radbryts till rektangelns bredd och placeras i dess mitt.
        Textstorleken ändras aldrig (den ställs in i skalningsinställningarna). Returnerar textens nya läge, eller
        None om ytan saknas eller inte har en omformbar textruta."""
        layer = self.layer(table)
        feature = layer.getFeature(fid) if layer is not None and table in self.RESIZABLE_LABELS else None
        if feature is None or not feature.isValid():
            return None
        center = rect.center()
        width = max(rect.width(), self.MIN_LABEL_WIDTH)
        self._modify(lambda: apply_attributes(layer, [fid], {"label_x": center.x(), "label_y": center.y(),
                                                             "label_w": width}))
        self._changed()
        return QgsPointXY(center)

    ROTATABLE_LABELS = (cat.USE_LAYER, "egenskap_yta")  # en linjes text följer linjen och en punkts står intill punkten

    def rotate_label(self, table: str, fid: int, degrees: float, center: Optional[QgsPointXY] = None) -> Optional[float]:
        """Roterar ytans text till ``degrees`` (grader medurs, runt textens mitt; 0 = vågrät). Texten fästs vid ``center``
        (textens mitt just nu) om den inte redan har ett eget läge, så att den roterar runt sin plats och inte hoppar
        när den inte längre placeras automatiskt. Vinkeln lagras mellan 0 och 360; en vågrät text lagras som tom.
        Returnerar den lagrade vinkeln (0 för vågrät), eller None om ytan saknas eller inte har en text som kan roteras."""
        layer = self.layer(table)
        feature = layer.getFeature(fid) if layer is not None and table in self.ROTATABLE_LABELS else None
        if feature is None or not feature.isValid():
            return None
        angle = degrees % 360.0
        if angle < 1e-6 or angle > 360.0 - 1e-6:
            angle = 0.0
        values: dict = {"label_rot": angle or None}
        if center is not None and (_clean(feature["label_x"]) is None or _clean(feature["label_y"]) is None):
            values.update({"label_x": center.x(), "label_y": center.y()})
        self._modify(lambda: apply_attributes(layer, [fid], values))
        self._changed()
        return angle

    def reset_label(self, table: str, fid: int) -> None:
        """Låter ytans text placeras automatiskt igen (och textrutan får sin ursprungliga form och sin vågräta vinkel)."""
        layer = self.layer(table)
        if layer is not None:
            self._modify(lambda: apply_attributes(layer, [fid], {"label_x": None, "label_y": None,
                                                                 "label_w": None, "label_rot": None}))
            self._changed()

    def select_in_rect(self, rect: QgsRectangle, add: bool = False) -> list[Candidate]:
        """Markerar alla ytor och linjer (i alla markerbara lager) som rektangeln rör vid. Ersätter markeringen om
        ``add`` inte är sant. Returnerar det som markerades."""
        if not add:
            self.clear_selection()
        target = QgsGeometry.fromRect(rect)
        found: list[Candidate] = []
        for table in self.SELECTABLE:
            layer = self.layer(table)
            if layer is None:
                continue
            ids = [f.id() for f in layer.getFeatures(rect) if f.geometry().intersects(target)]
            if not ids:
                continue
            layer.selectByIds(ids, Qgis.SelectBehavior.AddToSelection)
            found += [Candidate(table, fid, self.describe_area(table, fid)) for fid in ids]
        return found

    def selected_candidates(self, table: str) -> list[Candidate]:
        """De markerade ytorna (eller linjerna) i ett lager, t.ex. för att ge dem samma bestämmelser på en gång."""
        layer = self.layer(table)
        if layer is None or table not in ASSIGN_TARGETS:
            return []
        return [Candidate(table, fid, self.describe_area(table, fid)) for fid in sorted(layer.selectedFeatureIds())]

    def clear_selection(self) -> None:
        for table in SELECTABLE:
            layer = self.layer(table)
            if layer is not None:
                layer.removeSelection()

    def all_rows(self) -> list[dict]:
        """Alla bestämmelser på planens ytor, en rad per yta och bestämmelse."""
        return assignments.read_rows(self.project)

    def unused_pdf_rows(self) -> list[dict]:
        """Bestämmelserna som är importerade från en pdf men inte ligger på någon yta än."""
        used = {rows.identity(r) for r in self.all_rows()}
        return [r for r in saved_rows(self.project) if rows.identity(r) not in used]

    def rows_of(self, table: str, fid: int) -> list[dict]:
        return assignments.rows_of_area(self.project, table, fid)

    def entries_for(self, catalog: cat.Catalog, table: str, fid: int,
                    include_interpretation: bool = False) -> list[cat.CatalogEntry]:
        catalog = self.versioned(catalog)
        if table in HELPER_TABLES:
            return assignments.helper_entries(self.project, catalog, table, fid, include_interpretation)
        return assignments.entries_for(self.project, catalog, table, fid, include_interpretation)

    def has_assignable_helpers(self) -> bool:
        """Om det finns hjälpobjekt (ytor, linjer eller punkter) som kan få en bestämmelse (och då bli planobjekt)."""
        return any(self.layer(table) is not None and self.layer(table).featureCount() > 0
                   for table in HELPER_ASSIGNABLE)

    def _constrained_for(self, table: str, geometry: QgsGeometry, entry: cat.CatalogEntry) -> rules.Constrained:
        """Samma regler som när man ritar ett objekt i ``table`` (se ``_handle_use`` och ``_handle_property``), men direkt,
        innan objektet skapas: en användning klipps mot planområdet och andra användningar, en egenskap mot användningarna
        (med bestämmelsens användningsform när den är känd)."""
        if table == cat.USE_LAYER:
            return rules.constrain_use(geometry, rules.plan_geometry(self.layer(PLAN_LAYER)),
                                       self._conflicting_uses(self.layer(cat.USE_LAYER)))
        use_layer = self.layer(cat.USE_LAYER)
        if use_layer is not None and entry.anvandningsform in rules.KNOWN_FORMS:
            return rules.constrain_property_to_form(geometry, use_layer, entry.anvandningsform, self._use_rows())
        return rules.constrain_property(geometry, rules.use_geometry(use_layer))

    def assign_helper(self, table: str, fid: int, entry: cat.CatalogEntry, values: list[bm.VariableValue],
                      motiv: Optional[str] = None, formulation: Optional[str] = None,
                      label: Optional[str] = None) -> Candidate:
        """Ger ett hjälpobjekt (hjälpyta, hjälplinje eller hjälppunkt) en bestämmelse: objektet *flyttas* till det
        planlager bestämmelsen hör till (användningsyta, egenskapsyta, egenskapslinje eller egenskapspunkt) och
        försvinner ur hjälplagret.
        Samma regler gäller som när man ritar objektet där: en användning klipps mot planområdet, en egenskap mot
        användningarna. Går det inte (eller passar inte bestämmelsen) kastas ``AssignmentError`` och hjälpobjektet
        ligger kvar orört. Returnerar det nya planobjektet."""
        targets = assignments.HELPER_TARGETS.get(table, ())
        if not targets:
            raise assignments.AssignmentError(f"{TITLES.get(table, 'Objektet')} kan inte få bestämmelser.")
        layer = self.layer(table)
        feature = layer.getFeature(fid) if layer is not None else None
        if feature is None or not feature.isValid():
            raise assignments.AssignmentError("Hjälpobjektet finns inte längre.")
        target = entry.layer_name
        if target not in targets:
            kinds = " eller ".join(TITLES[t].lower() for t in targets)
            raise assignments.AssignmentError(f"Bestämmelsen hör till en annan sorts objekt än {TITLES[table].lower()}"
                                              f"n, som kan bli {kinds}.")
        result = self._constrained_for(target, QgsGeometry(feature.geometry()), entry)
        if result.problems:
            raise assignments.AssignmentError(result.problems[0])
        geometry = result.geometry if result.changed and result.geometry is not None else feature.geometry()
        new_fid = self._modify(lambda: self._add_area(target, geometry))
        if target == "egenskap_yta":
            self._place_property_text(new_fid)
        try:
            self.add_bestammelse(target, new_fid, entry, values, motiv, formulation, label)
        except assignments.AssignmentError:
            self._modify(lambda: self.layer(target).deleteFeature(new_fid))
            raise
        self._modify(lambda: layer.deleteFeature(fid))
        for note in result.notes:
            self._warn(note)
        self._changed()
        return Candidate(target, new_fid, self.describe_area(target, new_fid))

    def whole_use_entries(self, catalog: cat.Catalog, use_fid: int) -> list[cat.CatalogEntry]:
        """Egenskapsbestämmelser som gäller hela användningsområdet (och passar det) – kan väljas på en användningsyta."""
        return assignments.whole_use_entries(self.project, self.versioned(catalog), use_fid)

    # -- bestämmelser som gäller hela användningsområdet (se core.whole_use) ----------------
    def _property_items(self) -> list[whole_use.Item]:
        layer = self.layer("egenskap_yta")
        if layer is None:
            return []
        by_area: dict = {}
        for row in assignments.read_rows(self.project, "egenskap_yta"):
            by_area.setdefault(row["yta"], []).append(row)
        return [whole_use.Item(f.id(), QgsGeometry(f.geometry()), by_area.get(_clean(f["objektidentitet"]), []),
                               bool(_clean(f["sekundar"])))
                for f in layer.getFeatures() if not f.geometry().isEmpty()]

    def _whole_rows_first(self, fid: int) -> None:
        """Ytans bestämmelser som gäller hela användningsområdet står före delens egna i beteckningen (e1 h1)."""
        own = self.rows_of("egenskap_yta", fid)
        for position, row in enumerate(r for r in own if whole_use.is_whole(r)):
            steps = position - next(i for i, r in enumerate(self.rows_of("egenskap_yta", fid)) if r["_fid"] == row["_fid"])
            if steps:
                self._modify(lambda row=row, steps=steps: assignments.move(self.project, row["_fid"], steps))

    def _keep_inside_use(self, item: whole_use.Item, use: QgsGeometry) -> int:
        """Ytan som ska få en bestämmelse för användningsområdet ``use``. Ligger den på flera användningsområden delas den
        vid användningsgränsen, annars skulle bestämmelsen gälla även i de andra. Delarna behåller sina bestämmelser."""
        layer = self.layer("egenskap_yta")
        kind = Qgis.GeometryType.Polygon
        outside = rules.uncovered(item.geometry, use)
        if not whole_use.buildable_parts(outside):
            return item.fid
        inside = rules.only_kind(item.geometry.intersection(use), kind)
        self._modify(lambda: layer.changeGeometry(item.fid, inside))
        self._new_part(item.fid, outside)
        return item.fid

    def _new_part(self, source_fid: int, geometry: QgsGeometry) -> int:
        """En ny egenskapsyta med samma bestämmelser som ``source_fid``."""
        layer = self.layer("egenskap_yta")
        fid = self._modify(lambda: self._add_area("egenskap_yta", geometry))
        source, new = layer.getFeature(source_fid), layer.getFeature(fid)
        self._modify(lambda: assignments.copy_rows(self.project, "egenskap_yta", source["objektidentitet"],
                                                   new["objektidentitet"]))
        self._modify(lambda: assignments.refresh_area(self.project, "egenskap_yta", fid))
        if _clean(source["sekundar"]):
            self._modify(lambda: apply_attributes(layer, [fid], {"sekundar": 1}))
        self._place_property_text(fid)
        return fid

    def add_to_whole_use(self, use_fid: int, entry: cat.CatalogEntry, values: list[bm.VariableValue],
                         motiv: Optional[str] = None, formulation: Optional[str] = None,
                         label: Optional[str] = None) -> dict:
        """Lägger en egenskapsbestämmelse som gäller hela användningsområdet på varje del av användningsytan där det går att
        bygga: på egenskapsytorna som redan finns där, och på en ny yta för varje del som saknar en. Är användningsytan
        inte uppdelad blir det en enda yta med dess form. Delar som redan har bestämmelsen hoppas över. Returnerar en av
        raderna. Kastar ``AssignmentError`` om bestämmelsen inte passar; då ändras ingenting."""
        use_layer, layer = self.layer(cat.USE_LAYER), self.layer("egenskap_yta")
        use = use_layer.getFeature(use_fid) if use_layer is not None else None
        if use is None or not use.isValid() or layer is None:
            raise assignments.AssignmentError("Användningsområdet finns inte längre.")
        if not entry.whole_use:
            raise assignments.AssignmentError("Bestämmelsen gäller inte hela användningsområdet.")
        geometry = QgsGeometry(use.geometry())
        for item, _ in whole_use.undivided(self._property_items()):  # en plan från en äldre version
            if whole_use.overlaps(item.geometry, geometry):
                self.divide_whole_use(item.fid)
        dividing = [i for i in self._property_items() if i.divides and whole_use.overlaps(i.geometry, geometry)]
        found = whole_use.hosts(geometry, dividing)
        free = whole_use.free_parts(geometry, dividing) if dividing else [geometry]
        if not found and not free:
            raise assignments.AssignmentError("Det går inte att bygga någonstans i användningsområdet (prickmark), så "
                                              "bestämmelsen har ingen yta att gälla på.")
        first, already = None, None
        for part in free:
            fid = self._modify(lambda part=part: self._add_area("egenskap_yta", part))
            self._place_property_text(fid)
            try:
                row = self._add_row("egenskap_yta", fid, entry, values, motiv, formulation, label)
            except assignments.AssignmentError:
                self._modify(lambda fid=fid: layer.deleteFeature(fid))
                raise
            first = first or row
        for item in found:
            if not item.carries:
                self._keep_inside_use(item, geometry)
            try:
                row = self._add_row("egenskap_yta", item.fid, entry, values, motiv, formulation, label)
            except assignments.AssignmentError as exc:
                if str(exc) != assignments.ALREADY_THERE:
                    raise
                already = exc
                continue
            self._whole_rows_first(item.fid)
            first = first or row
        if first is None:
            raise already
        self._after_assignment("egenskap_yta")
        return first

    def divide_whole_use(self, fid: int) -> bool:
        """Delar upp en egenskapsyta som bara har bestämmelser för hela användningsområdet, där prickmark eller andra
        egenskapsytor delar den: egenskapsytorna där det går att bygga får bestämmelserna, och resten blir en yta per del.
        Returnerar om något ändrades."""
        items = self._property_items()
        item, over = next(((i, o) for i, o in whole_use.undivided(items) if i.fid == fid), (None, []))
        if item is None:
            return False
        layer, use_layer = self.layer("egenskap_yta"), self.layer(cat.USE_LAYER)
        found = whole_use.hosts(item.geometry, over)
        parts = whole_use.free_parts(item.geometry, over)
        if not found and not parts:
            return False  # hela ytan är prickmark: bestämmelsen har ingen annan plats och får ligga kvar
        use = max((f.geometry() for f in use_layer.getFeatures(item.geometry.boundingBox())),
                  key=lambda g: g.intersection(item.geometry).area(), default=None)
        for host in found:
            if use is not None:
                self._keep_inside_use(host, use)
            self._modify(lambda host=host: assignments.copy_provisions(self.project, "egenskap_yta", fid, host.fid))
            self._whole_rows_first(host.fid)
        if not parts:
            self._modify(lambda: layer.deleteFeature(fid))
            self._modify(lambda: assignments.remove_orphans(self.project))
        else:
            feature = layer.getFeature(fid)
            at = self._text_point(feature, item.geometry)
            keep = next((p for p in parts if p.contains(QgsGeometry.fromPointXY(at))), None)  # delen där texten står
            if keep is None:
                keep = parts[0]
                self._modify(lambda: apply_attributes(layer, [fid], {"label_x": None, "label_y": None}))
            kept = QgsGeometry(keep)
            kept.convertToMultiType()
            self._modify(lambda: layer.changeGeometry(fid, kept))
            self._place_property_text(fid)
            for part in parts:
                if part is not keep:
                    self._new_part(fid, part)
        self._changed()
        return True

    def divide_whole_uses(self, fids: Optional[list[int]] = None) -> int:
        """Delar upp alla sådana ytor i planen, eller bara ``fids`` (knappen i Kontrollera planen). Returnerar antalet."""
        if not self.editing and not self.start_editing():
            raise assignments.AssignmentError("Planen går inte att redigera just nu.")
        found = [i.fid for i, _ in whole_use.undivided(self._property_items())]
        return sum(self.divide_whole_use(fid) for fid in found if fids is None or fid in fids)

    def _divide_under(self, fid: int) -> None:
        """När en egenskapsyta fått en bestämmelse eller ändrat form: delar upp ytorna för hela användningsområdet som den
        ligger på, så att till exempel ny prickmark delar kvarteret."""
        items = self._property_items()
        if not any(i.carries for i in items):
            return
        under = [i.fid for i, over in whole_use.undivided(items) if any(o.fid == fid for o in over)]
        if sum(self.divide_whole_use(other) for other in under):
            self._warn("Kvarteret har en bestämmelse som gäller hela användningsområdet. Den ligger nu på varje del där det "
                       "går att bygga.")

    def whole_use_mismatches(self, use_fid: int) -> int:
        """Antal byggbara delar av användningsytan som saknar en bestämmelse som gäller hela området."""
        use_layer = self.layer(cat.USE_LAYER)
        use = use_layer.getFeature(use_fid) if use_layer is not None else None
        if use is None or not use.isValid():
            return 0
        return len(whole_use.missing_parts(use.geometry(), self._property_items()))

    def allowed_forms(self, table: str, fid: int):
        """Användningsformer som ytan får bestämmelser för (kvartersmark, allmän plats …), eller None om det inte är känt."""
        return assignments.allowed_forms(self.project, table, fid)

    def provisions(self) -> list[dict]:
        """Planens använda planbestämmelser, en per bestämmelse (samma bestämmelse på flera ytor räknas en gång), med
        nyckeln ``key`` (``rows.identity``), ``text``, ``label`` (beteckning), ``kind`` (ytlager), ``areas`` (antal
        ytor), ``motiv`` och ``technical`` (motivet är fast). Användningar först, sedan egenskaper."""
        order = {cat.USE_LAYER: 0, "egenskap_yta": 1, "egenskap_linje": 2, "egenskap_punkt": 3}
        found: dict[tuple, dict] = {}
        for row in assignments.read_rows(self.project):
            key = rows.identity(row)
            item = found.setdefault(key, {
                "key": key, "text": rows.display_text_with_units(row), "label": row.get("beteckning") or "",
                "kind": row.get("tabell"), "areas": 0, "motiv": "",
                "technical": row.get("bestammelseformulering") == cat.TECHNICAL_FORMULATION})
            item["areas"] += 1
            if not item["motiv"] and row.get("motiv"):
                item["motiv"] = row["motiv"]
        return sorted(found.values(), key=lambda p: (order.get(p["kind"], 9), p["label"].lower(), p["text"].lower()))

    def set_motives(self, motives: dict) -> int:
        """Sparar motiven ({``key``: text}) för planbestämmelserna i redigeringsbufferten. Returnerar antal ändrade rader."""
        changed = self._modify(lambda: assignments.set_motives(self.project, motives))
        if changed:
            self._changed()
        return changed

    def plan_provisions(self, table: str, fid: int) -> list[dict]:
        """Bestämmelser som redan används i planen på samma typ av yta och som ytan inte redan har: en rad per
        bestämmelse och beteckning (samma bestämmelse på flera ytor räknas en gång). Används för att lägga till en
        redan använd bestämmelse utan att skriva den igen."""
        layer = self.layer(table)
        feature = layer.getFeature(fid) if layer is not None else None
        if feature is None or not feature.isValid():
            return []
        own = {rows.identity(r) for r in assignments.read_rows(self.project, table, feature["objektidentitet"])}
        found: dict[tuple, dict] = {}
        for row in assignments.read_rows(self.project, table):
            key = (rows.identity(row), rows.base(row.get("beteckning"), row.get("beteckningsindex")))
            if rows.identity(row) not in own and row.get("planbestammelsekatalogreferens"):
                found.setdefault(key, row)
        return sorted(found.values(), key=lambda r: ((r.get("beteckning") or "").lower(), rows.display_text(r).lower()))

    def add_bestammelse(self, table: str, fid: int, entry: cat.CatalogEntry, values: list[bm.VariableValue],
                        motiv: Optional[str] = None, formulation: Optional[str] = None,
                        label: Optional[str] = None) -> dict:
        """Sätter en bestämmelse på en yta. Kastar ``AssignmentError`` (med förklaring) om den inte passar. ``label``:
        beteckningen på plankartan när katalogens beteckning har en variabel ("[beteckning:text]#")."""
        row = self._add_row(table, fid, entry, values, motiv, formulation, label)
        if table == "egenskap_yta":
            for part in (fid, *self._divide_at_uses(fid, select=True)):
                self._divide_under(part)
        self._after_assignment(table, fid)
        self._warn_same_height(table, row)
        return row

    def _add_row(self, table: str, fid: int, entry: cat.CatalogEntry, values: list[bm.VariableValue],
                 motiv: Optional[str], formulation: Optional[str], label: Optional[str]) -> dict:
        self._fit_to_form(table, fid, entry)
        return self._modify(lambda: assignments.add(self.project, table, fid, entry, values, motiv, formulation, label))

    def copy_bestammelser(self, table: str, source_fid: int, target_fid: int) -> assignments.CopyReport:
        """Kopierar alla bestämmelser från en egenskapsyta (eller -linje) till en annan av samma sort, se
        ``assignments.copy_provisions``. Kastar ``AssignmentError`` (med förklaring) om det inte går."""
        report = self._modify(lambda: assignments.copy_provisions(self.project, table, source_fid, target_fid))
        if report.copied:
            if table == "egenskap_yta":
                for part in (target_fid, *self._divide_at_uses(target_fid)):
                    self._divide_under(part)
            self._after_assignment(table)
        return report

    def update_bestammelse(self, row_fid: int, entry: cat.CatalogEntry, values: list[bm.VariableValue],
                           motiv: Optional[str] = None, formulation: Optional[str] = None,
                           label: Optional[str] = None) -> dict:
        current = next((r for r in assignments.read_rows(self.project) if r["_fid"] == row_fid), None)
        feature = None
        if current is not None:
            layer = self.layer(current["tabell"])
            feature = next((f for f in layer.getFeatures() if f["objektidentitet"] == current["yta"]), None) \
                if layer is not None else None
            if feature is not None:
                self._fit_to_form(current["tabell"], feature.id(), entry)
        row = self._modify(lambda: assignments.update(self.project, row_fid, entry, values, motiv, formulation, label))
        self._after_assignment(row["tabell"], feature.id() if feature is not None else None)
        self._warn_same_height(row["tabell"], row)
        return row

    def move_bestammelse(self, row_fid: int, steps: int) -> bool:
        """Flyttar en bestämmelse upp (negativt ``steps``) eller ned bland ytans bestämmelser."""
        moved = self._modify(lambda: assignments.move(self.project, row_fid, steps))
        self._changed()
        return moved

    def remove_bestammelse(self, row_fid: int) -> None:
        self._modify(lambda: assignments.remove(self.project, row_fid))
        self._changed()

    def reindex_bestammelser(self, table: str, fid: int) -> int:
        """Numrerar om index (t.ex. F1/F2) bland ytans bestämmelser efter deras ordning i listan. Returnerar
        antal ändrade rader."""
        changed = self._modify(lambda: assignments.reindex(self.project, table, fid))
        self._changed()
        return changed

    def bestammelse_quality(self, row_fid: int) -> dict:
        """Bestämmelsens kvalitetsbeskrivning och användbarhet (se ``assignments.quality_values``)."""
        return assignments.quality_values(self.project, row_fid)

    def set_bestammelse_quality(self, row_fid: int, values: dict) -> None:
        self._modify(lambda: assignments.set_quality(self.project, row_fid, values))
        self._changed()

    def bestammelse_height(self, row_fid: int) -> dict:
        """Bestämmelsens höjd i meter (RH2000), se ``assignments.height_values``."""
        return assignments.height_values(self.project, row_fid)

    def set_bestammelse_height(self, row_fid: int, lower: Optional[float], upper: Optional[float]) -> None:
        """Sparar bestämmelsens underkant och överkant. Kastar ``AssignmentError`` (med förklaring) om de inte går ihop."""
        self._modify(lambda: assignments.set_height(self.project, row_fid, lower, upper))
        self._changed()

    def set_secondary(self, fid: int, on: bool) -> None:
        """Ger en egenskapsyta sekundär egenskapsgräns, eller vanlig."""
        layer = self.layer("egenskap_yta")
        self._modify(lambda: apply_attributes(layer, [fid], {"sekundar": 1 if on else None}))
        self._changed()

    def plan_identity(self) -> Optional[str]:
        """Den aktiva planens egen identitet (UUID), eller None om planområdet inte är ritat."""
        feature = self.plan_feature()
        return _clean(feature["objektidentitet"]) if feature is not None else None

    def provision_targets(self) -> list[dict]:
        """Planens bestämmelser, en per bestämmelse, som ``{"key", "label", "text", "refs", "technical"}``. ``refs`` är identiteterna
        på bestämmelsens alla förekomster (varje yta har ett eget objekt i leveransen). Används för att koppla motiv i en
        planbeskrivning till rätt bestämmelse."""
        found: dict = {}
        for row in assignments.read_rows(self.project):
            if not row.get("objektidentitet"):
                continue
            key = rows.identity(row)
            item = found.setdefault(key, {"key": key, "label": row.get("beteckning") or "",
                                          "text": rows.display_text(row), "refs": [],
                                          "technical": row.get("bestammelseformulering") == cat.TECHNICAL_FORMULATION})
            item["refs"].append(row["objektidentitet"])
        return list(found.values())

    def bestammelse_regulates_plan(self, row_fid: int) -> Optional[str]:
        """Identiteten (UUID) på den andra detaljplan bestämmelsen reglerar (se ``assignments.regulates_plan``)."""
        return assignments.regulates_plan(self.project, row_fid)

    def set_bestammelse_regulates_plan(self, row_fid: int, identity: Optional[str]) -> None:
        self._modify(lambda: assignments.set_regulates_plan(self.project, row_fid, identity))
        self._changed()

    def _fit_to_form(self, table: str, fid: int, entry: cat.CatalogEntry) -> None:
        """En egenskap som får en bestämmelse klipps mot användningsgränsen: den del som ligger på en användning med
        annan användningsform än bestämmelsens tas bort (som när en egenskap ritats utanför all användning), i stället
        för att bestämmelsen vägras. Ligger inget kvar på rätt form lämnas ytan orörd och tilldelningen vägras."""
        layer, use_layer = self.layer(table), self.layer(cat.USE_LAYER)
        if table not in cat.PROPERTY_LAYERS or layer is None or use_layer is None or entry.anvandningsform not in rules.KNOWN_FORMS:
            return
        feature = layer.getFeature(fid)
        if not feature.isValid() or feature.geometry().isEmpty() or rules.geometry_kind(feature.geometry()) == "punkt":
            return
        result = rules.constrain_property_to_form(feature.geometry(), use_layer, entry.anvandningsform, self._use_rows())
        if result.changed and not result.problems:
            self._modify(lambda: layer.changeGeometry(fid, result.geometry))
            if result.notes:
                self._warn(f"{TITLES[table]} beskars mot användningsgränsen: en del låg på en användning med annan "
                           "användningsform än bestämmelsens.")

    def _after_assignment(self, table: str, fid: Optional[int] = None):
        if table == cat.USE_LAYER:
            conflicts = self.form_conflicts()
            if fid is not None:
                self._divide_on_use(fid)
            if conflicts:
                self._warn(f"{conflicts} egenskaper ligger nu på en användning med annan användningsform.")
        self._changed()

    def _warn_same_height(self, table: str, row: dict) -> None:
        """Säger till när en användningsyta fått en andra användningsform men höjden som skiljer dem åt saknas än."""
        if table != cat.USE_LAYER:
            return
        forms = vertical.forms_on_same_height(assignments.read_rows(self.project, table, row["yta"]))
        if row.get("anvandningsform") in forms:
            self._warn("Ytan är nu både " + " och ".join(sorted(f.lower() for f in forms)) + " på samma höjd. Ange "
                       "bestämmelsens höjd med Höjd…, så att de inte överlappar.")

    def form_conflicts(self) -> int:
        """Åtgärdar egenskaper vars användningsform inte längre stämmer med användningen de ligger på (t.ex. sedan en
        tidigare obestämd användning fått sin form): den del som nu ligger på fel form klipps bort automatiskt, som
        när en egenskap hamnar delvis utanför all användning. Returnerar antal kvarvarande konflikter – egenskaper
        som ligger helt på fel form och därför inte går att klippa till något giltigt; de lämnas orörda."""
        use_layer = self.layer(cat.USE_LAYER)
        if use_layer is None:
            return 0
        remaining = 0
        use_rows = self._use_rows()
        for table in cat.PROPERTY_LAYERS:
            layer = self.layer(table)
            if layer is None:
                continue
            forms_of: dict = {}
            for row in assignments.read_rows(self.project, table):
                if row["anvandningsform"]:
                    forms_of.setdefault(row["yta"], set()).add(row["anvandningsform"])
            for feature in list(layer.getFeatures()):
                form = _clean(feature["anvandningsform"])
                if not form:
                    continue
                forms = forms_of.get(_clean(feature["objektidentitet"])) or {form}
                result = rules.constrain_property_to_form(feature.geometry(), use_layer, forms, use_rows)
                if result.changed:
                    fid, geometry = feature.id(), result.geometry
                    self._modify(lambda layer=layer, fid=fid, geometry=geometry: layer.changeGeometry(fid, geometry))
                    if result.notes:
                        self._warn(f"{TITLES[table]} beskars: en del låg på en användning med annan användningsform.")
                if result.problems:
                    remaining += 1
        return remaining
