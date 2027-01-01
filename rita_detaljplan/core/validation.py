"""Validering av en detaljplan mot Lantmäteriets regler (se docs/ngp-regler.md) inför leverans till NGP.

Valideringen läser planen (``collect``) och kontrollerar den (``validate``); den ändrar ingenting. Varje avvikelse är
ett ``Issue`` med allvarlighet:

  * ``fel``      – leveransen stoppas av NGP (eller pluginets egen regel bryts),
  * ``varning``  – NGP varnar, eller något bör ses över,
  * ``info``     – något som återstår att fylla i men som inte går att göra i pluginet än.

Geometrireglerna räknar med 10 cm tolerans åt båda håll, som NGP.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date
from typing import Iterable, Optional

from qgis.core import NULL, QgsGeometry, QgsProject

from . import decisions, bestammelse as bm
from . import catalog as cat
from . import codelists as cl
from . import documents as documents_module
from . import kommuner, rules, schemakontroll, topology, vertical, whole_use
from .assignments import read_rows
from .project import find_layer, is_digitising
from .requirements import REQUIRED_PLAN_FIELDS

ERROR, WARNING, INFO = "fel", "varning", "info"
SEVERITIES = (ERROR, WARNING, INFO)
TOLERANCE = rules.TOLERANCE  # 0,10 m
MIN_AREA = rules.MIN_OVERLAP  # m²: mindre än så är avrundningsfel
SMALL_OVERLAP = 5.0  # m²: mindre överlapp varnar (DP-Krav-0013)
NARROW_HALF_WIDTH = 0.25  # m: ytor som försvinner när de krymps så mycket är smalare än 0,5 m (DP-Krav-0014)
NEAR_NEW = 0.5  # m (DP-Krav-0011): planer påbörjade efter 2021
NEAR_OLD = 2.0  # m (DP-Krav-0012): planer påbörjade före 2022
LAGA_KRAFT = "laga kraft"
REPEAL = "antagande om upphävande"
NEW_PLAN_FROM = date(2022, 1, 1)
# uppgifter i beslutsinformationen som en äldre plan ofta saknar (före PBL 1987 fanns ingen genomförandetid): en varning
OLD_PLAN_MAY_LACK = ("diarienummerKommun", "genomforandetidStartar")

SCHEMA_FILE = "detaljplan-4.1.json"  # Lantmäteriets schema för leveransen, i data/schemas
SCHEMA_CODE = "JSON-schema"
EMPTY_AREA_KIND = "tom"  # ``Issue.kind``: ytan har ingen utbredning (area 0) och kan tas bort
WHOLE_USE_KIND = "hela"  # ``Issue.kind``: en egenskap för hela användningsområdet som ska delas upp (se ``core.whole_use``)
WRONG_FORM_KIND = "form"  # ``Issue.kind``: en egenskapsbestämmelse för fel användningsform (se ``core.variants``)
TABLE_TITLES = {"detaljplan": "Planområde", "anvandning_yta": "Användningsområde", "egenskap_yta": "Egenskapsområde",
                "egenskap_linje": "Egenskapslinje", "egenskap_punkt": "Egenskapspunkt", "bestammelse": "Bestämmelse",
                "beslutsinformation": "Beslut",
                "dokument": "Dokument"}
_TABLE_ORDER = {name: i for i, name in enumerate(TABLE_TITLES)}
_AREA_TABLES = ("anvandning_yta", "egenskap_yta", "egenskap_linje", "egenskap_punkt")


@dataclass(frozen=True)
class Issue:
    severity: str
    code: str  # regelns kod hos Lantmäteriet (DP-0002 …), eller tom
    text: str
    table: Optional[str] = None  # var felet finns: ytlager (för att kunna visa det i kartan) eller tabell
    fid: Optional[int] = None  # den yta felet hör till (för fel som gäller en hel yta)
    # Den exakta delen felet gäller, om det bara är en del av ytan (t.ex. ett område av planområdet som saknar
    # användning): visas då i stället för att markera hela ``fid``. Räknas inte med i jämförelse/hash (två annars
    # likadana fel med skilda geometriobjekt, t.ex. från två separata anrop, ska ändå räknas som samma fel).
    geometry: Optional[QgsGeometry] = field(default=None, compare=False)
    kind: str = ""  # sorten, när felet går att åtgärda med en knapp: EMPTY_AREA_KIND, WHOLE_USE_KIND eller WRONG_FORM_KIND, annars tom

    @property
    def where(self) -> str:
        return TABLE_TITLES.get(self.table or "", "Planen")

    @property
    def locatable(self) -> bool:
        """Kan visas i kartan (hör till en yta)."""
        return self.table in ("detaljplan", *_AREA_TABLES) and self.fid is not None


@dataclass
class Area:
    """En yta, linje eller punkt ur ett planlager."""
    table: str
    fid: int
    identity: Optional[str]
    geometry: QgsGeometry
    attrs: dict = field(default_factory=dict)

    @property
    def is_area(self) -> bool:
        return self.table not in ("egenskap_linje", "egenskap_punkt")


@dataclass
class PlanData:
    """Allt valideringen behöver, som vanliga värden (går att bygga i tester utan lager)."""
    plan: Optional[Area] = None  # planområdet (delytorna hopslagna)
    plan_areas: list[Area] = field(default_factory=list)  # planområdets delytor var för sig (flera vid flera planområden)
    areas: list[Area] = field(default_factory=list)
    rows: list[dict] = field(default_factory=list)  # tilldelade bestämmelser (tabellen bestammelse)
    beslut: list[dict] = field(default_factory=list)
    dokument: list[dict] = field(default_factory=list)
    meta_kommun: str = ""  # kommunen planen skapades för
    digitising: bool = False  # digitaliseringsläge: en äldre plan som digitaliseras, motiv krävs inte
    epsg: int = 3006  # planens koordinatsystem (SWEREF 99-projektion)

    def of(self, table: str) -> list[Area]:
        return [a for a in self.areas if a.table == table]


# -- läsa planen ----------------------------------------------------------------------------
def _clean(value):
    if value == NULL or value is None:
        return None
    if hasattr(value, "toUTC") and hasattr(value, "isValid"):  # QDateTime: exakt tidpunkt, i UTC
        return value.toUTC().toString("yyyy-MM-ddTHH:mm:ss'Z'") if value.isValid() else None
    if hasattr(value, "toString") and hasattr(value, "isValid"):  # QDate
        return value.toString("yyyy-MM-dd") if value.isValid() else None
    return value


def _attrs(feature) -> dict:
    return {name: _clean(value) for name, value in zip([f.name() for f in feature.fields()], feature.attributes())}


def _table_rows(project: QgsProject, table: str) -> list[dict]:
    layer = find_layer(project, table)
    return [_attrs(f) for f in layer.getFeatures()] if layer is not None else []


def collect(project: QgsProject) -> PlanData:
    """Läser planen ur projektets lager (inklusive osparade ändringar)."""
    data = PlanData()
    plan_layer = find_layer(project, "detaljplan")
    if plan_layer is not None:
        features = list(plan_layer.getFeatures())
        if features:
            merged = rules.plan_geometry(plan_layer)
            first = min(features, key=lambda f: (f.id() < 0, abs(f.id())))  # det först ritade planområdet bär planens id
            data.plan = Area("detaljplan", first.id(), _clean(first["objektidentitet"]),
                             merged if merged is not None else first.geometry(), _attrs(first))
            data.plan_areas = [Area("detaljplan", f.id(), _clean(f["objektidentitet"]), f.geometry(), _attrs(f))
                              for f in features]
    for table in _AREA_TABLES:
        layer = find_layer(project, table)
        if layer is None:
            continue
        for feature in layer.getFeatures():
            data.areas.append(Area(table, feature.id(), _clean(feature["objektidentitet"]), feature.geometry(),
                                   _attrs(feature)))
    data.rows = read_rows(project)
    secondary = {a.identity for a in data.areas if a.table == "egenskap_yta" and a.attrs.get("sekundar")}
    for row in data.rows:  # bestämmelser på sekundära egenskapsytor levereras med sekundarEgenskapsgrans
        if row.get("tabell") == "egenskap_yta" and row.get("yta") in secondary:
            row["sekundarEgenskapsgrans"] = True
    data.beslut = _table_rows(project, "beslutsinformation")
    data.dokument = _table_rows(project, "dokument")
    data.meta_kommun = _created_for(plan_layer)
    data.digitising = is_digitising(project)
    if plan_layer is not None and plan_layer.crs().isValid():
        data.epsg = int(plan_layer.crs().postgisSrid()) or 3006
    return data


def _created_for(plan_layer) -> str:
    """Kommunen planen skapades för: standardvärdet på kommunfältet (satt vid skapandet ur planens metadata)."""
    if plan_layer is None:
        return ""
    index = plan_layer.fields().indexOf("kommun")
    expression = plan_layer.defaultValueDefinition(index).expression() if index >= 0 else ""
    return expression[1:-1].replace("''", "'") if len(expression) >= 2 and expression[0] == expression[-1] == "'" else ""


# -- små hjälpmedel -------------------------------------------------------------------------
def _blank(value) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _to_date(value) -> Optional[date]:
    text = str(value or "")[:10]
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _union(geometries: Iterable[QgsGeometry]) -> Optional[QgsGeometry]:
    geometries = [g for g in geometries if g is not None and not g.isNull() and not g.isEmpty()]
    return QgsGeometry.unaryUnion(geometries) if geometries else None


def _owner(part: QgsGeometry, areas: list[Area]) -> Optional[int]:
    """Vilken av planområdets delytor (``plan_areas``) ``part`` (t.ex. ett område utan användning) ligger på: den med
    störst överlapp. None om ingen alls överlappar (bör inte hända: ``part`` kommer ur planytan)."""
    best_fid, best_overlap = None, 0.0
    for area in areas:
        if area.geometry is None or area.geometry.isEmpty():
            continue
        overlap = part.intersection(area.geometry.buffer(TOLERANCE, 4)).area()
        if overlap > best_overlap:
            best_fid, best_overlap = area.fid, overlap
    return best_fid


def _parts(geometry: Optional[QgsGeometry]) -> list[QgsGeometry]:
    """De skilda delarna av en (multi-)yta, större än avrundningsfel."""
    if geometry is None or geometry.isNull() or geometry.isEmpty():
        return []
    return [part for part in geometry.asGeometryCollection() if not part.isEmpty() and part.area() > MIN_AREA]


def _m2(value: float) -> str:
    return f"{value:,.1f} m²".replace(",", " ")


def plan_started(data: PlanData) -> Optional[date]:
    """Datum då planen påbörjades (tidigaste datumPaborjat i beslutsinformationen), om det är angivet."""
    dates = [d for d in (_to_date(b.get("datumPaborjat")) for b in data.beslut) if d]
    return min(dates) if dates else None


def _dates(value) -> list[date]:
    """Datumen i ett fält som kan vara ett datum eller en lista med datum (datumLagakraft i NGP:s format)."""
    values = value if isinstance(value, (list, tuple)) else [value]
    return [d for d in (_to_date(v) for v in values) if d]


def plan_decided(data: PlanData) -> Optional[date]:
    """Tidigaste datum för antagande eller laga kraft i beslutsinformationen, om något är angivet."""
    dates = [d for b in data.beslut for name in ("datumAntagande", "datumLagakraft") for d in _dates(b.get(name))]
    return min(dates) if dates else None


def is_new_plan(data: PlanData) -> bool:
    """Planer påbörjade efter 2021-12-31 följer de skarpare reglerna. Saknas datum påbörjat räknas planen som ny, utom
    när den antogs eller vann laga kraft före 2022: då påbörjades den uppenbarligen före (en äldre plan som digitaliserats
    i efterhand, där datum påbörjat sällan finns)."""
    started = plan_started(data)
    if started is not None:
        return started >= NEW_PLAN_FROM
    decided = plan_decided(data)
    return decided is None or decided >= NEW_PLAN_FROM


# -- kontroller -----------------------------------------------------------------------------
def check_plan(data: PlanData) -> list[Issue]:
    issues: list[Issue] = []
    if data.plan is None:
        return [Issue(ERROR, "DP-0002", "Planområdet är inte ritat.", "detaljplan")]
    attrs, table, fid = data.plan.attrs, "detaljplan", data.plan.fid
    for name, label in REQUIRED_PLAN_FIELDS:
        if _blank(attrs.get(name)):
            issues.append(Issue(ERROR, "", f"{label} saknas i planens uppgifter.", table, fid))
    kommun = attrs.get("kommun")
    if not _blank(kommun):
        if kommuner.by_name(kommun) is None:
            issues.append(Issue(ERROR, "", f"Kommunen {kommun!r} finns inte i Sveriges kommuner.", table, fid))
        elif data.meta_kommun and kommuner.by_name(data.meta_kommun) and \
                kommuner.by_name(data.meta_kommun) != kommuner.by_name(kommun):
            issues.append(Issue(ERROR, "", f"Kommunen i planens uppgifter ({kommun}) stämmer inte med kommunen planen "
                                f"skapades för ({data.meta_kommun}).", table, fid))
    if is_new_plan(data):
        if plan_started(data) is None:
            issues.append(Issue(WARNING, "", "Datum påbörjat saknas. Det krävs för planer påbörjade efter 2021 och "
                                "anges i beslutsinformationen inför leverans.", "beslutsinformation"))
        for name, label in (("lagesmetodTyp", "Lägesbestämningsmetod i plan"),
                            ("tidpunktForLagesbestamning", "Tidpunkt för lägesbestämning i plan")):
            if _blank(attrs.get(name)):
                issues.append(Issue(ERROR, "", f"{label} saknas (obligatoriskt för planer påbörjade efter 2021).",
                                    table, fid))
    return issues


def check_implementation(data: PlanData) -> list[Issue]:
    """Varje detaljplan ska ha en genomförandetid, och den ska vara mellan fem och femton år (PBL 4 kap. 21 §)."""
    if data.plan is None:
        return []
    months = []
    for beslut in data.beslut:
        try:
            months.append(int(beslut.get("genomforandetid")))
        except (TypeError, ValueError):
            pass
    months = [m for m in months if m > 0]
    table = "detaljplan"
    if not months:
        if not is_new_plan(data):  # före PBL 1987 fanns ingen genomförandetid, och äldre planer saknar den ofta i datan
            return [Issue(WARNING, "", "Genomförandetid saknas. Planen är äldre (påbörjad före 2022), och planer från "
                          "före 1987 har ingen genomförandetid alls.", table, data.plan.fid)]
        return [Issue(ERROR, "", "Genomförandetid saknas: varje detaljplan ska ha en genomförandetid (anges i planens "
                      "uppgifter).", table, data.plan.fid)]
    if any(not 60 <= m <= 180 for m in months):
        return [Issue(WARNING, "", "Genomförandetiden ska vara lägst fem och högst femton år (PBL 4 kap. 21 §).",
                      table, data.plan.fid)]
    return []


def check_position_data(data: PlanData) -> list[Issue]:
    """Osäkert läge får inte anges (DP-0010), och höjderna ska gå ihop med den vertikala avgränsningen (``_check_height``).
    Avgränsningen får finnas på punkt, linje och yta (DP-0015)."""
    issues = []
    for area in ([data.plan] if data.plan else []) + data.areas:
        if not _blank(area.attrs.get("absolutLagesosakerhetPlan")):
            issues.append(Issue(ERROR, "DP-0010", "Absolut lägesosäkerhet får inte anges.", area.table, area.fid))
    by_identity = {(a.table, a.identity): a for a in data.areas}
    for row in data.rows:
        table = row.get("tabell")
        issues += _check_height(row, by_identity.get((table, row.get("yta"))))
    return issues


def _check_height(row: dict, found: Optional[Area]) -> list[Issue]:
    """Bestämmelsens höjd (``core.vertical``): underkanten under överkanten, bara ytor, och ingen vertikal avgränsning
    som säger emot höjderna (en kropp får ingen: DP-0015, DP-0016)."""
    extent = vertical.extent_of(row)
    if not extent.limited:
        return []
    table, fid = row.get("tabell"), found.fid if found else None
    if table in ("egenskap_linje", "egenskap_punkt"):
        kind = "linjer" if table == "egenskap_linje" else "punkter"
        return [Issue(WARNING, "", f"Höjd kan bara anges för ytor, inte {kind}: höjderna följer inte med i leveransen.",
                      table, fid)]
    if not extent.consistent:
        return [Issue(ERROR, "", f"Underkanten ({extent.lower:g} m) ligger inte under överkanten ({extent.upper:g} m).",
                      table, fid)]
    stored = row.get("vertikalAvgransning")
    if _blank(stored) or stored == extent.limit:
        return []
    if extent.kind == vertical.SOLID:
        return [Issue(WARNING, "DP-0015", "Vertikal avgränsning får inte anges när både underkant och överkant finns "
                      "(bestämmelsen levereras som kropp): den följer inte med i leveransen.", table, fid)]
    return [Issue(WARNING, "", f"Vertikal avgränsning {stored} stämmer inte med höjden: leveransen använder "
                  f"{extent.limit}, som följer av om bestämmelsen har underkant eller överkant.", table, fid)]


def check_geometry(data: PlanData) -> list[Issue]:
    issues: list[Issue] = []
    everything = ([data.plan] if data.plan else []) + data.areas
    for area in everything:
        geometry = area.geometry
        if geometry is None or geometry.isNull() or geometry.isEmpty():
            issues.append(Issue(ERROR, "", "Ytan saknar geometri.", area.table, area.fid))
            continue
        if area.is_area and area.table != "detaljplan" and topology.is_degenerate(geometry):
            issues.append(Issue(ERROR, "", "Ytan har ingen utbredning (area 0), till exempel en spets längs en gräns. "
                                "Ta bort den.", area.table, area.fid, kind=EMPTY_AREA_KIND))
        elif area.is_area and not geometry.isGeosValid():
            issues.append(Issue(ERROR, "DP-Krav-0018", f"Gränsen korsar sig själv eller är ogiltig "
                                f"({geometry.lastError() or 'ogiltig geometri'}).", area.table, area.fid))
        elif area.table == "egenskap_linje" and not geometry.isSimple():
            issues.append(Issue(ERROR, "DP-Krav-0018", "Linjen korsar sig själv.", area.table, area.fid))
    if data.plan is None or data.plan.geometry is None:
        return issues

    plan = data.plan.geometry
    uses = data.of("anvandning_yta")
    use_union = _union(a.geometry for a in uses)
    if use_union is None:
        for part in _parts(plan) or [plan]:
            issues.append(Issue(ERROR, "DP-0002",
                                "Planområdet saknar användning: hela ytan ska ha en användningsbestämmelse.",
                                "detaljplan", _owner(part, data.plan_areas) or data.plan.fid, part))
    else:
        padded = use_union.buffer(TOLERANCE, 4)
        if plan.difference(padded).area() > MIN_AREA:  # 10 cm tolerans avgör
            for part in _parts(plan.difference(use_union)):  # den rapporterade ytan är den verkliga, obuffrad
                if part.difference(padded).area() <= MIN_AREA:
                    continue  # en del som helt ryms inom toleransen (en remsa under 10 cm) saknar inte användning
                issues.append(Issue(ERROR, "DP-0002", f"{_m2(part.area())} av planområdet saknar användning.",
                                    "detaljplan", _owner(part, data.plan_areas) or data.plan.fid, part))
        for use in uses:
            outside = use.geometry.difference(plan.buffer(TOLERANCE, 4)).area()
            if outside > MIN_AREA:
                issues.append(Issue(ERROR, "DP-0003", f"{_m2(outside)} av användningen ligger utanför planområdet.",
                                    use.table, use.fid))
    issues += _pairwise(uses, is_use=True, near=NEAR_NEW if is_new_plan(data) else NEAR_OLD,
                        near_code="DP-Krav-0011" if is_new_plan(data) else "DP-Krav-0012", rows=data.rows)
    issues += _pairwise(data.of("egenskap_yta"), is_use=False, near=None, near_code="", rows=data.rows)

    for prop in data.of("egenskap_yta"):
        if use_union is None:
            continue
        outside = prop.geometry.difference(use_union.buffer(TOLERANCE, 4)).area()
        if outside > MIN_AREA:
            issues.append(Issue(ERROR, "", f"{_m2(outside)} av egenskapsområdet ligger utanför användningsområdena.",
                                prop.table, prop.fid))
    for line in data.of("egenskap_linje"):
        if use_union is None:
            continue
        padded = use_union.buffer(TOLERANCE, 4)
        outside = line.geometry.difference(padded).length()
        if outside > TOLERANCE:
            issues.append(Issue(ERROR, "", f"{outside:.1f} m av linjen ligger utanför användningsområdena.",
                                line.table, line.fid))
    for point in data.of("egenskap_punkt"):
        if use_union is not None and not use_union.buffer(TOLERANCE, 4).intersects(point.geometry):
            issues.append(Issue(ERROR, "", "Punkten ligger utanför användningsområdena.", point.table, point.fid))
    for area in uses + data.of("egenskap_yta"):
        if not area.geometry.isEmpty() and area.geometry.area() > MIN_AREA \
                and area.geometry.buffer(-NARROW_HALF_WIDTH, 2).isEmpty():
            issues.append(Issue(WARNING, "DP-Krav-0014", "Ytan är onormalt smal (smalare än 0,5 m).", area.table,
                                area.fid))
    return issues


def _pairwise(areas: list[Area], is_use: bool, near: Optional[float], near_code: str,
              rows: Optional[list[dict]] = None) -> list[Issue]:
    """Överlapp mellan ytor i samma lager, och (för användning) glapp som är smalare än ``near`` meter. Ytor som gäller
    på olika höjd (garaget under gården, se ``core.vertical``) delar inte plats: de får ligga över varandra i planet."""
    by_area: dict = {}
    for row in rows or []:
        by_area.setdefault((row.get("tabell"), row.get("yta")), []).append(row)
    extents = {id(a): [vertical.valid_extent_of(r) for r in by_area.get((a.table, a.identity), [])] for a in areas}
    issues = []
    for i, a in enumerate(areas):
        for b in areas[i + 1:]:
            ga, gb = a.geometry, b.geometry
            if ga.isEmpty() or gb.isEmpty():
                continue
            if not vertical.any_overlap(extents[id(a)], extents[id(b)]):
                continue
            overlap = ga.intersection(gb).area() if ga.boundingBoxIntersects(gb) else 0.0
            if overlap > MIN_AREA:
                if is_use and overlap >= SMALL_OVERLAP:
                    issues.append(Issue(ERROR, "DP-Krav-0013", f"Användningsområden överlappar varandra "
                                        f"({_m2(overlap)}).", a.table, a.fid))
                elif overlap < SMALL_OVERLAP:
                    issues.append(Issue(WARNING, "DP-Krav-0013", f"{_m2(overlap)} överlapp med ett annat "
                                        f"{'användningsområde' if is_use else 'egenskapsområde'} (mindre än "
                                        f"{SMALL_OVERLAP:.0f} m²).", a.table, a.fid))
            elif near and 0 < ga.distance(gb) < near:
                issues.append(Issue(WARNING, near_code, f"Glapp på {ga.distance(gb) * 100:.0f} cm mot ett annat "
                                    f"användningsområde (bör vara minst {near:g} m eller inget alls).", a.table, a.fid))
    return issues


def _rows_by_area(data: PlanData) -> dict[tuple, list[dict]]:
    """Bestämmelserna per yta: {(tabell, ytans identitet): rader}."""
    found: dict[tuple, list[dict]] = {}
    for row in data.rows:
        found.setdefault((row.get("tabell"), row.get("yta")), []).append(row)
    return found


def unassigned_areas(data: PlanData) -> list[Issue]:
    """Ytor som ritats men inte fått någon bestämmelse (rött snedstreck i kartan). Egen funktion (inte bara en del
    av ``check_hierarchy``) så att t.ex. topologikontrollen (``PlanController.topology_findings``) kan visa samma
    fel utan att köra hela valideringen."""
    rows_by_area = _rows_by_area(data)
    return [Issue(ERROR, "", "Saknar bestämmelse.", area.table, area.fid)
            for area in data.areas if not rows_by_area.get((area.table, area.identity))
            and not (area.is_area and topology.is_degenerate(area.geometry))]  # en yta utan utbredning har ett eget fel


def _property_forms(data: PlanData):
    """För varje egenskap som ligger på en användning med känd form: (egenskapen, dess bestämmelser, [(form, höjd)] för
    varje användningsbestämmelse under den)."""
    by_area = _rows_by_area(data)
    for prop in data.of("egenskap_yta") + data.of("egenskap_linje") + data.of("egenskap_punkt"):
        own = [r for r in by_area.get((prop.table, prop.identity), [])
               if r.get("anvandningsform") and r.get("anvandningsform") != "Planområdet"]
        if not own or prop.geometry.isEmpty():
            continue
        below = []
        for use in data.of("anvandning_yta"):
            hit = use.geometry.intersection(prop.geometry)
            touching = hit.area() > MIN_AREA if prop.is_area else use.geometry.distance(prop.geometry) <= TOLERANCE
            if touching:
                below += [(r["anvandningsform"], vertical.valid_extent_of(r))
                          for r in by_area.get((use.table, use.identity), []) if r.get("anvandningsform")]
        if below:
            yield prop, own, below


def _match_forms(own: list[dict], below: list[tuple]):
    """(bestämmelsen, dess höjd, användningsformerna under den på den höjden) för en egenskaps bestämmelser."""
    for row in own:
        extent = vertical.valid_extent_of(row) if row.get("tabell") == "egenskap_yta" else vertical.Extent()
        yield row, extent, {form for form, height in below if height.overlaps(extent)}


def wrong_forms(data: PlanData) -> list[tuple[Area, dict, set[str]]]:
    """Egenskapsbestämmelser vars användningsform inte stämmer: (egenskapen, bestämmelsen, formerna under den)."""
    return [(prop, row, forms) for prop, own, below in _property_forms(data)
            for row, _, forms in _match_forms(own, below) if forms and row["anvandningsform"] not in forms]


def check_hierarchy(data: PlanData) -> list[Issue]:
    issues: list[Issue] = list(unassigned_areas(data))
    rows_by_area = _rows_by_area(data)
    uses = data.of("anvandning_yta")
    for use in uses:
        forms = vertical.forms_on_same_height(rows_by_area.get((use.table, use.identity), []))
        if forms:
            issues.append(Issue(ERROR, "", "Användningen är både " + " och ".join(sorted(f.lower() for f in forms)) +
                                " på samma höjd. Ligger de ovanpå varandra: ange bestämmelsernas höjd (Höjd…). Annars "
                                "har en yta en användningsform.", use.table, use.fid))
    for prop, own, below in _property_forms(data):
        missed, wrong, under = [], set(), set()
        for row, extent, forms in _match_forms(own, below):
            if not forms:
                missed.append(extent.text())
            elif row["anvandningsform"] not in forms:
                wrong.add(row["anvandningsform"])
                under |= forms
        for text in dict.fromkeys(missed):
            issues.append(Issue(ERROR, "", f"Ingen användning under egenskapen gäller på bestämmelsens höjd ({text}).",
                                prop.table, prop.fid))
        if wrong:
            issues.append(Issue(ERROR, "", f"Bestämmelsen gäller {', '.join(sorted(f.lower() for f in wrong))} men "
                                f"användningen under är {', '.join(sorted(f.lower() for f in under))}.",
                                prop.table, prop.fid, kind=WRONG_FORM_KIND))
    items = {a.fid: whole_use.Item(a.fid, a.geometry, rows_by_area.get((a.table, a.identity), []),
                                   bool(a.attrs.get("sekundar"))) for a in data.of("egenskap_yta") if not a.geometry.isEmpty()}
    if any(item.carries for item in items.values()):  # egenskaper som gäller hela användningsområdet
        for item, _ in whole_use.undivided(items.values()):
            issues.append(Issue(WARNING, "", "Bestämmelsen gäller hela användningsområdet men ytan ligger under prickmark eller "
                                "andra egenskapsytor. Beteckningen syns då bara i en del av kvarteret. Dela upp ytan, så får "
                                "varje del där det går att bygga bestämmelsen.", "egenskap_yta", item.fid, kind=WHOLE_USE_KIND))
        for use in uses:
            missing = whole_use.missing_parts(use.geometry, items.values())
            if missing:
                size = f"{sum(part.area() for part in missing):,.0f}".replace(",", " ")
                issues.append(Issue(WARNING, "", "En bestämmelse gäller hela användningsområdet men saknas i "
                                    f"{'en del' if len(missing) == 1 else f'{len(missing)} delar'} där det går att bygga "
                                    f"({size} m²). Lägg bestämmelsen på användningsområdet igen, så får "
                                    f"{'den delen' if len(missing) == 1 else 'delarna'} den också.", use.table, use.fid))
    return issues


def check_labels(data: PlanData) -> list[Issue]:
    """En beteckning (t.ex. f1) ska höra till exakt en bestämmelse i hela planen: annars går plankartan inte att tolka."""
    from . import assignments  # här för att undvika cirkulär import (assignments läser in projektet)
    areas = {(a.table, a.identity): a for a in data.areas}
    issues: list[Issue] = []
    for (_, key, index), identities in sorted(assignments.duplicate_labels(data.rows).items(),
                                              key=lambda kv: (kv[0][1], kv[0][2])):
        for rows_ in list(identities.values())[1:]:
            area = areas.get((rows_[0].get("tabell"), rows_[0].get("yta")))
            issues.append(Issue(ERROR, "", f"Beteckningen {key}{index} används för olika bestämmelser i planen. "
                                "Välj Indexera om under Tilldela bestämmelser så numreras de om.",
                                area.table if area else rows_[0].get("tabell"), area.fid if area else None))
    return issues


def check_rows(data: PlanData, catalog: Optional[cat.Catalog]) -> list[Issue]:
    issues: list[Issue] = list(check_labels(data))
    areas = {(a.table, a.identity): a for a in data.areas}
    carried: dict[tuple, list] = {}  # (sort, text) -> [antal, tabell, yta]: äldre och administrativa bestämmelser
    for row in data.rows:
        area = areas.get((row.get("tabell"), row.get("yta")))
        table, fid = (area.table, area.fid) if area else (row.get("tabell"), None)
        name = row.get("bestammelsekod") or row.get("beteckning") or "bestämmelse"
        if area is None:
            issues.append(Issue(WARNING, "", f"Bestämmelsen {name} hör till en yta som inte finns längre (tas bort "
                                "vid sparande).", "bestammelse"))
            continue
        reference = row.get("planbestammelsekatalogreferens")
        if _blank(reference):
            issues.append(Issue(ERROR, "", f"Bestämmelsen {name} saknar koppling till planbestämmelsekatalogen.",
                                table, fid))
            continue
        if _blank(row.get("bestammelseformulering")):
            issues.append(Issue(ERROR, "", f"Bestämmelsen {name} saknar formulering.", table, fid))
        if row.get("avviker"):
            issues.append(Issue(WARNING, "DP-Krav-0017", f"Formuleringen för {name} avviker från katalogens.", table,
                                fid))
        entry = catalog.get(reference) if catalog is not None else None
        if entry is None:
            if catalog is not None:
                issues.append(Issue(WARNING, "", f"Bestämmelsen {name} finns inte i den laddade katalogen "
                                    "(uppdatera katalogen).", table, fid))
            continue
        if not entry.fits_layer(row.get("tabell")):
            issues.append(Issue(ERROR, "", f"Bestämmelsen {name} hör till en annan typ av yta.", table, fid))
        if entry.carried:
            # en äldre eller administrativ bestämmelse behålls som den är: texten och värdena är filens egna och kan inte
            # kontrolleras mot dagens katalog. En varning per text (med antal), inte per rad.
            what = "administrativ bestämmelse" if entry.is_administrative else "bestämmelse från en äldre katalog"
            key = (what, (row.get("bestammelseformulering") or name).strip())
            carried.setdefault(key, [0, table, fid])[0] += 1
            continue
        values = bm.values_from_attributes(entry, row.get("bestammelsevarde"))
        formulation = row.get("bestammelseformulering") if row.get("avviker") else None
        problems = bm.check(entry, values, formulation)
        problems += [p for p in _stored_unit_problems(entry, row.get("bestammelsevarde")) if p not in problems]
        for problem in problems:
            code = "DP-0009" if ("Värdetyp" in problem or "Enhet" in problem) else "DP-0022"
            issues.append(Issue(ERROR, code, f"{name}: {problem}", table, fid))
        decimals = [v for v in entry.variables if v.datatype == "decimaltal"]
        if len(decimals) > 1 and "lutning" not in entry.formulering.lower():
            issues.append(Issue(WARNING, "", f"{name} har fler än ett decimaltal.", table, fid))
        if entry.is_technical:
            for label, value, code in (("formuleringen", row.get("bestammelseformulering"), "DP-0019"),
                                       ("motivet", row.get("motiv"), "DP-0020")):
                if (value or "").strip() != cat.TECHNICAL_FORMULATION:
                    issues.append(Issue(ERROR, code, f"För tekniska anläggningar ska {label} vara exakt "
                                        f"\"{cat.TECHNICAL_FORMULATION}\".", table, fid))
    for (what, text), (count, table, fid) in carried.items():
        issues.append(Issue(WARNING, "", f"En {what} behölls som den är, utan översättning till dagens katalog"
                            + (f" ({count} st)" if count > 1 else "") + f": {text[:70]}", table, fid))
    return issues


def _stored_unit_problems(entry: cat.CatalogEntry, stored_json) -> list[str]:
    """Decimaltal ska vara lagrade med värdetyp och enhet (DP-0009); läser det som faktiskt är sparat, inte
    standardvärdena som fylls i när en bestämmelse öppnas för ändring."""
    try:
        stored = json.loads(stored_json) if stored_json else []
    except (TypeError, json.JSONDecodeError):
        return []
    decimals = {var.name for var in entry.variables if var.datatype == "decimaltal"}
    problems = []
    for item in stored if isinstance(stored, list) else []:
        if not isinstance(item, dict) or item.get("beskrivning") not in decimals or _blank(item.get("variabelvarde")):
            continue
        if item.get("vardetyp") not in cl.VARDETYP:
            problems.append(f"Värdetyp (min/max/exakt) saknas för [{item.get('beskrivning')}].")
        if item.get("enhet") not in cl.ENHET:
            problems.append(f"Enhet saknas för [{item.get('beskrivning')}].")
    return problems


def check_documents(data: PlanData) -> list[Issue]:
    """Handlingarna som ska följa med planen till NGP. Vid laga kraft krävs planbeskrivning (DP-0005) och minst en
    beslutshandling som innehåller plankartan (DP-0014, DP-0017): då är det fel. Före laga kraft är de valfria enligt
    specifikationen, men saknas de visas en varning så att de inte glöms."""
    if data.plan is None:
        return []
    laga_kraft = data.plan.attrs.get("status") == LAGA_KRAFT
    severity = ERROR if laga_kraft else WARNING
    ending = "krävs vid laga kraft" if laga_kraft else "krävs vid laga kraft, men lägg gärna till den redan nu"
    where = "Lägg till den under Planens uppgifter → Handlingar."
    issues = []
    if not documents_module.has_description(data.dokument):
        issues.append(Issue(severity, "DP-0005" if laga_kraft else "", f"Planbeskrivning saknas bland handlingarna "
                            f"({ending}). {where}", "dokument"))
    if laga_kraft:
        if not documents_module.has_plan_map(data.dokument):
            issues.append(Issue(ERROR, "DP-0014", "Ingen beslutshandling innehåller plankartan (krävs vid laga kraft). "
                                "Lägg till plankartan, eller ett protokoll som innehåller den, som beslutshandling under "
                                "Planens uppgifter → Handlingar.", "dokument"))
    elif not documents_module.has_decision_document(data.dokument):
        issues.append(Issue(WARNING, "", "Beslutshandling saknas (krävs vid laga kraft, t.ex. plankartan eller ett "
                            "protokoll): lägg gärna till den redan nu under Planens uppgifter → Handlingar.", "dokument"))
    return issues


def check_decision_links(data: PlanData) -> list[Issue]:
    """Har planen ändrats ska varje bestämmelse höra till ett av besluten (annars saknas den i leveransens beslut)."""
    if len(data.beslut) < 2:
        return []
    numbers = {str(beslut.get("nummer")) for beslut in data.beslut}
    loose = [row for row in data.rows if not numbers & set(decisions.split(row.get("beslut")))]
    if not loose:
        return []
    first = next((a for a in data.areas if (a.table, a.identity) == (loose[0].get("tabell"), loose[0].get("yta"))), None)
    what = "En bestämmelse hör" if len(loose) == 1 else f"{len(loose)} bestämmelser hör"
    return [Issue(WARNING, "", f"{what} inte till något av planens beslut. Koppla under Planens uppgifter → Beslut → "
                  "Bestämmelser….", first.table if first else "bestammelse", first.fid if first else None)]


def check_laga_kraft(data: PlanData) -> list[Issue]:
    """Kraven som gäller när planen har status laga kraft (DP-0005, DP-0014, DP-0017)."""
    if data.plan is None or data.plan.attrs.get("status") != LAGA_KRAFT:
        return []
    issues = []
    table, fid = "detaljplan", data.plan.fid
    code = "DP-0005"
    if _blank(data.plan.attrs.get("beteckning")):
        issues.append(Issue(ERROR, code, "Planen saknar beteckning (krävs vid laga kraft).", table, fid))
    if not data.rows:
        issues.append(Issue(ERROR, code, "Planen har inga bestämmelser (krävs vid laga kraft).", table, fid))
    if not data.beslut:
        issues.append(Issue(ERROR, "DP-0014", "Beslutsinformation saknas (krävs vid laga kraft).", "beslutsinformation"))
    if _blank(data.plan.attrs.get("digitaliseringsniva")) or _blank(data.plan.attrs.get("anvandbarhet")):
        issues.append(Issue(ERROR, code, "Planen saknar kvalitetsbeskrivning (digitaliseringsnivå och "
                            "användbarhet, krävs vid laga kraft).", table, fid))
    for row in data.rows:
        if _blank(row.get("digitaliseringsniva")) or _blank(row.get("anvandbarhet")):
            area = next((a for a in data.areas if (a.table, a.identity) == (row.get("tabell"), row.get("yta"))), None)
            issues.append(Issue(ERROR, code, f"{row.get('bestammelsekod') or 'Bestämmelsen'} saknar "
                                "kvalitetsbeskrivning (krävs vid laga kraft).",
                                area.table if area else "bestammelse", area.fid if area else None))
    new = is_new_plan(data)
    for position, beslut in enumerate(sorted(data.beslut, key=lambda b: b.get("nummer") or 0), 1):
        what = f"Beslut {position} ({beslut.get('beslutstyp') or 'utan beslutstyp'})" if len(data.beslut) > 1 \
            else "Beslutsinformationen"
        for name, label in (("diarienummerKommun", "diarienummer"), ("beslutstyp", "beslutstyp"),
                            ("datumAntagande", "datum för antagande"), ("datumLagakraft", "datum för laga kraft"),
                            ("genomforandetidStartar", "när genomförandetiden startar")):
            if _blank(beslut.get(name)):
                if name == "genomforandetidStartar" and beslut.get("beslutstyp") == REPEAL:
                    continue  # det som upphävs får ingen genomförandetid (PBL 4 kap. 22 §)
                if not new and name in OLD_PLAN_MAY_LACK:
                    issues.append(Issue(WARNING, "DP-0017", f"{what} saknar {label}. Planen är äldre "
                                        "(påbörjad före 2022), och uppgiften finns ofta inte för en plan som "
                                        "digitaliserats i efterhand.", "beslutsinformation"))
                else:
                    issues.append(Issue(ERROR, "DP-0017", f"{what} saknar {label} (krävs vid laga "
                                        "kraft).", "beslutsinformation"))
    if data.digitising:
        issues.append(Issue(INFO, "", "Digitaliseringsläget är på: motiv till planbestämmelserna krävs inte här. NGP kräver "
                            "ändå motiv för planer påbörjade efter 2021, så stäng av läget under Planens uppgifter "
                            "innan en ny plan levereras.", "detaljplan"))
    elif is_new_plan(data):
        for row in data.rows:
            if _blank(row.get("motiv")):
                area = next((a for a in data.areas if (a.table, a.identity) == (row.get("tabell"), row.get("yta"))), None)
                issues.append(Issue(ERROR, "DP-0011", f"{row.get('bestammelsekod') or 'Bestämmelsen'} saknar motiv "
                                    "(planbestämmelsebeskrivning krävs vid laga kraft).",
                                    area.table if area else "bestammelse", area.fid if area else None))
    return issues


def validate(data: PlanData, catalog: Optional[cat.Catalog] = None) -> list[Issue]:
    """Alla avvikelser, allvarligaste först."""
    issues = (check_plan(data) + check_implementation(data) + check_geometry(data) + check_position_data(data) + check_hierarchy(data)
              + check_rows(data, catalog) + check_documents(data) + check_laga_kraft(data)
              + check_decision_links(data))
    unique = list(dict.fromkeys(issues))  # samma sak hittad två gånger visas en gång
    return sorted(unique, key=lambda i: (SEVERITIES.index(i.severity), _TABLE_ORDER.get(i.table or "", -1),
                                         i.fid if i.fid is not None else 0, i.code, i.text))


def check_schema(collection: dict) -> list[Issue]:
    """Leveransfilen (``export_ngp.export_plan``) mot Lantmäteriets JSON-schema. Ett fel här betyder att exporten skrev
    något som schemat inte godtar; felet visar var i filen det sitter."""
    issues = []
    features = collection.get("features") or []
    for error in schemakontroll.validate(collection, SCHEMA_FILE):
        props = {}
        if error.feature is not None and error.feature < len(features):
            props = features[error.feature].get("properties") or {}
        is_plan = props.get("feature:typ") == "detaljplan" if isinstance(props, dict) else False
        table = "detaljplan" if is_plan else ("bestammelse" if props else None)
        label = ""
        if props and not is_plan and isinstance(props, dict):
            label = f"{props.get('bestammelseformulering') or props.get('planbestammelsekatalogreferens') or ''}: "
        issues.append(Issue(ERROR, SCHEMA_CODE, f"{label}Leveransfilen följer inte Lantmäteriets JSON-schema: "
                                                f"{error.where}: {error.text}", table))
    return issues


def summary(issues: list[Issue]) -> str:
    errors = sum(i.severity == ERROR for i in issues)
    warnings = sum(i.severity == WARNING for i in issues)
    infos = sum(i.severity == INFO for i in issues)
    if not issues:
        return "Inga avvikelser: planen klarar kontrollen."
    parts = [f"{errors} fel", f"{warnings} varning" + ("ar" if warnings != 1 else "")]
    if infos:
        parts.append(f"{infos} att fylla i")
    return ", ".join(parts)
