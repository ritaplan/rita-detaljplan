"""Regler som binder egenskaper till användning.

En egenskapsbestämmelse hör alltid till en användning:
  * en egenskapsyta ska ligga helt inom användningsyta/-ytor,
  * en egenskapslinje eller -punkt ska ligga på eller inom en användningsyta,
  * användningsformen (allmän plats, kvartersmark, vattenområde) ska stämma med ytans. Ligger användningar med olika form
    ovanpå varandra (gata över garage, skilda i höjdled) räcker det att den stämmer med en av dem.
Kopplingen sparas i ``reglerarAnvandningsbestammelse`` (som schemat kräver) och fylls i automatiskt.

Toleransen är 10 cm, samma som NGP tillåter för bestämmelsegeometrier i förhållande till planen.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Iterable

from qgis.core import NULL, Qgis, QgsFeatureRequest, QgsGeometry, QgsPointXY, QgsVectorLayer

from . import vertical

TOLERANCE = 0.10  # meter
MIN_OVERLAP = 0.01  # m²: mindre överlapp räknas inte som koppling (avrundningsfel i gränser)
KNOWN_FORMS = ("Kvartersmark", "Allmän plats", "Vattenområde")


@dataclass
class LinkResult:
    use_ids: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.problems


def geometry_kind(geometry: QgsGeometry) -> str:
    """"yta", "linje" eller "punkt"."""
    kind = geometry.type()
    if kind == Qgis.GeometryType.Polygon:
        return "yta"
    return "linje" if kind == Qgis.GeometryType.Line else "punkt"


def use_count(use_layer: QgsVectorLayer) -> int:
    return use_layer.featureCount()


def _nearby_uses(use_layer: QgsVectorLayer, geometry: QgsGeometry):
    box = geometry.boundingBox()
    box.grow(TOLERANCE * 2)
    return list(use_layer.getFeatures(QgsFeatureRequest().setFilterRect(box)))


def rows_by_area(rows: Iterable[dict]) -> dict:
    """Bestämmelserna för ett lager per yta (``objektidentitet``)."""
    found: dict = {}
    for row in rows or ():
        found.setdefault(row.get("yta"), []).append(row)
    return found


def use_forms(use, by_area: dict, extent: vertical.Extent | None = None) -> set[str]:
    """Användningsformerna på en användningsyta (de kan vara flera, på olika höjd), eller bara de som gäller någonstans
    inom ``extent``. Utan bestämmelserader gäller ytans egen användningsform, på alla höjder."""
    rows = by_area.get(use["objektidentitet"])
    if not rows:
        return {use["anvandningsform"]} if use["anvandningsform"] else set()
    return {row["anvandningsform"] for row in rows if row.get("anvandningsform")
            and (extent is None or vertical.valid_extent_of(row).overlaps(extent))}


def link_property(geometry: QgsGeometry, use_layer: QgsVectorLayer, anvandningsform: str | None = None,
                  mixed: bool = False, extent: vertical.Extent | None = None,
                  use_rows: Callable[[], list[dict]] | None = None) -> LinkResult:
    """Hittar användningsytorna som en egenskapsgeometri hör till, och kontrollerar reglerna ovan. ``mixed``: en
    egenskapsyta får också ligga över användning av en annan form, bara någon av användningarna under har
    bestämmelsens form (som valideringen kräver). Gäller planer som läses in från en fil: en antagen plan kan ha en
    egenskapsyta som går över gränsen mellan kvartersmark och gata, och den ska inte tappas.

    ``extent`` är egenskapens höjd (None: alla höjder) och ``use_rows`` hämtar användningslagrets bestämmelser, som har
    användningarnas höjd. Bara användningar som gäller på egenskapens höjd räknas, och en användning av fel form gör inget
    där en av rätt form ligger ovanpå eller under den. ``use_rows`` anropas bara när svaret beror på höjden."""
    result = LinkResult()
    if geometry is None or geometry.isNull() or geometry.isEmpty():
        result.problems.append("Objektet saknar geometri.")
        return result
    if use_count(use_layer) == 0:
        result.problems.append("Det finns ingen användningsyta än. Rita användningen först.")
        return result

    kind = geometry_kind(geometry)
    linked = []
    for use in _nearby_uses(use_layer, geometry):
        use_geometry = use.geometry()
        if kind == "yta":
            overlap = geometry.intersection(use_geometry)
            if not overlap.isNull() and overlap.area() > MIN_OVERLAP:
                linked.append(use)
        elif use_geometry.distance(geometry) <= TOLERANCE:
            linked.append(use)

    if not linked:
        result.problems.append({
            "yta": "Egenskapsytan ligger inte inom någon användningsyta.",
            "linje": "Egenskapslinjen ligger inte på eller inom någon användningsyta.",
            "punkt": "Egenskapspunkten ligger inte på eller inom någon användningsyta.",
        }[kind])
        return result

    if kind == "yta":
        covered = QgsGeometry.unaryUnion([use.geometry() for use in linked]).buffer(TOLERANCE, 4)
        if not covered.contains(geometry):
            result.problems.append("Egenskapsytan ligger inte helt inom användningsytor. "
                                   "Rita om den så att den ryms inom användningen.")
            return result

    if anvandningsform in KNOWN_FORMS:
        problem = _form_problem(geometry, kind, linked, anvandningsform, mixed, extent, use_rows)
        if problem:
            result.problems.append(problem)
            return result

    result.use_ids = [use["objektidentitet"] for use in linked if use["objektidentitet"]]
    return result


def _form_problem(geometry: QgsGeometry, kind: str, linked: list, form: str, mixed: bool,
                  extent: vertical.Extent | None, use_rows: Callable[[], list[dict]] | None) -> str | None:
    """Varför en egenskap med användningsformen ``form`` inte får ligga på användningarna ``linked``, eller None."""
    limited = extent is not None and extent.limited
    if not limited and all(use["anvandningsform"] in (None, NULL, "", form) for use in linked):
        return None  # samma form överallt: höjden spelar ingen roll
    by_area = rows_by_area(use_rows() if use_rows is not None else ())
    found = [(use, use_forms(use, by_area, extent if limited else None)) for use in linked]
    if limited and not any(forms for _, forms in found) and any(use_forms(use, by_area) for use in linked):
        return f"Ingen användning under egenskapen gäller på bestämmelsens höjd ({extent.text()})."
    matching = [use for use, forms in found if form in forms]
    others = [(use, forms) for use, forms in found if forms and form not in forms]
    if not others or (matching and (mixed or kind != "yta")):
        return None
    if matching:  # fel form gör inget där en användning av rätt form ligger ovanpå eller under
        right = QgsGeometry.unaryUnion([use.geometry() for use in matching])
        others = [(use, forms) for use, forms in others
                  if geometry.intersection(use.geometry()).difference(right).area() > MIN_OVERLAP]
        if not others:
            return None
    wrong = sorted(set().union(*(forms for _, forms in others)))
    return f"Bestämmelsen gäller {form.lower()} men användningsytan är {', '.join(wrong).lower()}."


# -- hierarki: planområde -> användning -> egenskap ---------------------------------------
@dataclass
class Constrained:
    """Resultat av att tvinga en geometri in i sin förälder (beskärning) och undan syskon (överlapp)."""
    geometry: QgsGeometry | None = None
    notes: list[str] = field(default_factory=list)  # t.ex. "Beskuren mot planområdet."
    problems: list[str] = field(default_factory=list)  # gör att objektet inte kan behållas
    changed: bool = False

    @property
    def ok(self) -> bool:
        return not self.problems


def _only(geometry: QgsGeometry, kind: Qgis.GeometryType) -> QgsGeometry:
    """Behåller bara delar av en viss geometrityp (en beskärning kan ge blandade delar) som multigeometri."""
    if geometry is None or geometry.isNull():
        return QgsGeometry()
    parts = [part for part in geometry.asGeometryCollection() if part.type() == kind and not part.isEmpty()]
    if kind == Qgis.GeometryType.Polygon:
        parts = [part for part in parts if part.area() > MIN_OVERLAP]
    if not parts:
        return QgsGeometry()
    collected = QgsGeometry.collectGeometry(parts)
    collected.convertToMultiType()
    return collected


def only_kind(geometry: QgsGeometry, kind: Qgis.GeometryType) -> QgsGeometry:
    """Bara delarna av en viss geometrityp (ytor större än ``MIN_OVERLAP``), som multigeometri; tom om ingen finns."""
    return _only(geometry, kind)


def _merged(geometries) -> QgsGeometry | None:
    geometries = [g for g in geometries if g is not None and not g.isNull() and not g.isEmpty()]
    return QgsGeometry.unaryUnion(geometries) if geometries else None


def plan_geometry(plan_layer: QgsVectorLayer, exclude_fid: int | None = None) -> QgsGeometry | None:
    """Planområdet: alla delytor i planlagret som en geometri (None om planområdet inte är ritat)."""
    return _merged(f.geometry() for f in plan_layer.getFeatures() if f.id() != exclude_fid)


def use_geometry(use_layer: QgsVectorLayer, exclude_fid: int | None = None) -> QgsGeometry | None:
    return _merged(f.geometry() for f in use_layer.getFeatures() if f.id() != exclude_fid)


def use_geometry_in_conflict(use_layer: QgsVectorLayer, rows: list[dict], extents: list[vertical.Extent] | None,
                             exclude_fid: int | None = None) -> QgsGeometry | None:
    """Unionen av de användningsytor som ``extents`` (höjderna ytans bestämmelser gäller på) inte får överlappa. Användningar på
    olika höjd (garaget under gården) får ligga över varandra i planet, så bara de som delar höjdled räknas.

    ``extents`` None betyder att ytan ännu inte har någon bestämmelse, så höjden är okänd (en nyritad yta): då räknas bara
    de användningar som gäller på alla höjder, så att man kan rita en yta under eller över en användning som begränsats
    i höjdled och sedan ge den sin höjd. Överlappar de ändå, när höjden är satt, anmäler valideringen det.
    ``rows`` är bestämmelserna för användningslagret (``assignments.read_rows``)."""
    by_area = rows_by_area(rows)
    found = []
    for feature in use_layer.getFeatures():
        if feature.id() == exclude_fid:
            continue
        others = [vertical.valid_extent_of(row) for row in by_area.get(feature["objektidentitet"], [])]
        if (not vertical.hull(others).limited) if extents is None else vertical.any_overlap(others, extents):
            found.append(feature.geometry())
    return _merged(found)


def use_geometry_for_form(use_layer: QgsVectorLayer, forms: str | Iterable[str], rows: list[dict] = ()) -> QgsGeometry | None:
    """Unionen av användningsytor som har (eller ännu inte fått) någon av användningsformerna ``forms``: de andra formerna
    räknas inte med. Används för att klippa en egenskap som blivit fel efter att en användning fått sin form. ``rows`` är
    användningslagrets bestämmelser: en yta kan ha flera former, på olika höjd, men dess eget fält visar bara en."""
    wanted = {forms} if isinstance(forms, str) else set(forms)
    by_area = rows_by_area(rows)
    return _merged(f.geometry() for f in use_layer.getFeatures()
                   if f["anvandningsform"] in (None, NULL) or use_forms(f, by_area) & wanted)


def constrain_use(geometry: QgsGeometry, plan: QgsGeometry | None, other_uses: QgsGeometry | None) -> Constrained:
    """En användningsyta ska ligga inom planområdet och får inte överlappa andra användningsytor på samma höjd.

    Det som ligger utanför planområdet eller över en annan användning klipps bort. Ligger hela ytan utanför
    (eller helt inom en annan användning) kan den inte behållas. ``other_uses`` är de användningar som ytan inte får
    överlappa: de på en annan höjd ingår inte (se ``use_geometry_in_conflict``).
    """
    result = Constrained(geometry=geometry)
    if plan is None or plan.isEmpty():
        result.problems.append("Rita planområdet först: användningsytor får bara ligga inom planområdet.")
        return result
    current = geometry
    if not plan.buffer(TOLERANCE, 4).contains(current):
        inside = _only(current.intersection(plan), Qgis.GeometryType.Polygon)
        if inside.isEmpty():
            result.problems.append("Användningsytan ligger utanför planområdet.")
            return result
        result.notes.append("Användningsytan beskars mot planområdet.")
        current = inside
    if other_uses is not None and not other_uses.isEmpty():
        rest = _only(current.difference(other_uses), Qgis.GeometryType.Polygon)
        if rest.isEmpty():
            result.problems.append("Ytan ligger helt inom en annan användningsyta. Användningsytor får inte överlappa.")
            return result
        if current.area() - rest.area() > MIN_OVERLAP:
            result.notes.append("Överlapp med en annan användningsyta klipptes bort.")
            current = rest
    result.changed = current is not geometry
    result.geometry = current
    return result


def constrain_property(geometry: QgsGeometry, uses: QgsGeometry | None) -> Constrained:
    """En egenskap ska ligga inom användningsytorna: ytor och linjer beskärs, punkter kontrolleras."""
    result = Constrained(geometry=geometry)
    if uses is None or uses.isEmpty():
        result.problems.append("Det finns ingen användningsyta än. Rita användningen först.")
        return result
    kind = geometry_kind(geometry)
    padded = uses.buffer(TOLERANCE, 4)
    if kind == "punkt":
        if not padded.intersects(geometry):
            result.problems.append("Egenskapspunkten ligger inte på eller inom någon användningsyta.")
        return result
    if padded.contains(geometry):
        return result
    if kind == "yta":
        clipped = _only(geometry.intersection(uses), Qgis.GeometryType.Polygon)
        message = "Egenskapsytan ligger inte inom någon användningsyta."
    else:
        clipped = _only(geometry.intersection(padded), Qgis.GeometryType.Line)
        message = "Egenskapslinjen ligger inte på eller inom någon användningsyta."
    if clipped.isEmpty():
        result.problems.append(message)
        return result
    result.notes.append("Egenskapen beskars mot användningen.")
    result.geometry = clipped
    result.changed = True
    return result


def dominant_form(geometry: QgsGeometry, use_layer: QgsVectorLayer, rows: list[dict] = ()) -> str | None:
    """Användningsformen där största delen av en egenskapsyta ligger, men bara om ytan ligger över användningar med
    flera olika (kända) användningsformer; annars None. En egenskap får bara höra till en form, så den del som ligger på
    en annan form ska klippas bort. Ligger formerna ovanpå varandra räknas ytan i planet, en gång per form."""
    if geometry is None or geometry.isEmpty() or geometry_kind(geometry) != "yta":
        return None
    by_area = rows_by_area(rows)
    overlaps: dict[str, list[QgsGeometry]] = {}
    for use in _nearby_uses(use_layer, geometry):
        overlap = geometry.intersection(use.geometry())
        if not overlap.isNull():
            for form in use_forms(use, by_area) & set(KNOWN_FORMS):
                overlaps.setdefault(form, []).append(overlap)
    area = {form: QgsGeometry.unaryUnion(parts).area() for form, parts in overlaps.items()}
    present = {form: size for form, size in area.items() if size > MIN_OVERLAP}
    return max(present, key=present.get) if len(present) > 1 else None


def constrain_property_to_form(geometry: QgsGeometry, use_layer: QgsVectorLayer, forms: str | Iterable[str],
                               rows: list[dict] = ()) -> Constrained:
    """Som ``constrain_property``, men bara mot användningsytor som har (eller ännu inte fått) någon av ``forms``: en
    egenskap som delvis hamnat på en användning med en annan form klipps automatiskt till den del som fortfarande
    stämmer, precis som när den hamnar delvis utanför all användning. Ligger den helt på fel form återstår inget att
    klippa till, och den lämnas orörd (``problems`` sätts, men geometrin ändras inte här). ``rows``: se
    ``use_geometry_for_form``."""
    wanted = {forms} if isinstance(forms, str) else set(forms)
    result = constrain_property(geometry, use_geometry_for_form(use_layer, wanted, rows))
    if result.problems and use_count(use_layer) > 0:
        result.problems = [f"Ingen användningsyta med användningsformen {' eller '.join(sorted(wanted)).lower()} "
                           "täcker längre ytan."]
    elif not result.changed and geometry_kind(geometry) == "yta":
        # En strimla smalare än toleransen på fel form syns inte, men hindrar ytan från att delas och få sin bestämmelse.
        # Den klipps tyst (``notes`` är tom).
        right = use_geometry_for_form(use_layer, wanted, rows)
        strip = _only(geometry.difference(right), Qgis.GeometryType.Polygon)
        if not strip.isEmpty() and strip.intersection(use_geometry(use_layer)).area() > MIN_OVERLAP:
            result.geometry, result.changed = _only(geometry.intersection(right), Qgis.GeometryType.Polygon), True
    return result


def parts_by_use(geometry: QgsGeometry, use_layer: QgsVectorLayer, forms: Iterable[str] = (),
                 rows: list[dict] = ()) -> list[tuple[int, QgsGeometry]]:
    """Delarna av en egenskapsyta, en per användningsyta den ligger på (användningens id och delen, störst först), eller en
    tom lista när den inte ska delas. En egenskapsgräns gäller fram till användningsgränsen (Boverkets allmänna råd
    BFS 2020:6, 3.4), så en egenskapsyta ska inte fortsätta över den.

    ``forms`` är egenskapens användningsformer, om den har någon bestämmelse: användningar med andra former räknas inte.
    Saknar någon av användningarna form ännu delas ytan inte, eftersom den delen kan komma att klippas bort när användningen
    får sin bestämmelse. Samma sak gäller en egenskap utan bestämmelse på användningar med olika former. Ligger hela ytan på en användning delas den inte, även om en annan användning finns ovanpå (på en
    annan höjd). Det som bara når in under ``TOLERANCE`` på en granne räknas inte som en del."""
    if geometry is None or geometry.isEmpty() or geometry_kind(geometry) != "yta":
        return []
    wanted, by_area = set(forms) & set(KNOWN_FORMS), rows_by_area(rows)
    uses, shared = [], None
    for use in _nearby_uses(use_layer, geometry):
        overlap = _only(geometry.intersection(use.geometry()), Qgis.GeometryType.Polygon)
        if overlap.isEmpty() or overlap.area() <= MIN_OVERLAP:
            continue
        own = use_forms(use, by_area)
        if not own:
            return []
        if not wanted or own & wanted:
            uses.append((-overlap.area(), use.id(), use.geometry()))
            shared = own if shared is None else shared & own
    if len(uses) < 2 or not (wanted or shared):
        return []
    uses.sort(key=lambda use: use[:2])
    if uncovered(geometry, uses[0][2]).isEmpty():
        return []
    rest, parts = geometry, []
    for _, fid, area in uses:
        inside = _only(rest.intersection(area), Qgis.GeometryType.Polygon)
        rest = _only(rest.difference(area), Qgis.GeometryType.Polygon)
        if not inside.isEmpty() and inside.area() > MIN_OVERLAP and not inside.buffer(-TOLERANCE / 2, 2).isEmpty():
            inside.removeDuplicateNodes(0.001)  # avrundningen i en sned plan kan ge två hörn på samma ställe
            parts.append((fid, inside))
        if rest.isEmpty():
            break
    return parts if len(parts) > 1 else []


def remainder(area: QgsGeometry | None, covered: QgsGeometry | None) -> QgsGeometry:
    """Den del av ``area`` som ännu inte täcks av ``covered`` (som yta; tom om inget återstår att fylla)."""
    if area is None or area.isEmpty():
        return QgsGeometry()
    rest = area if covered is None or covered.isEmpty() else area.difference(covered)
    return _only(rest, Qgis.GeometryType.Polygon)


def uncovered(area: QgsGeometry | None, covered: QgsGeometry | None, tolerance: float = TOLERANCE) -> QgsGeometry:
    """Som ``remainder``, men bara det som verkligen saknar täckning enligt reglerna (som valideringen av DP-0002):
    delar som ryms inom ``tolerance`` från det täckta (en remsa under 10 cm) räknas som täckta, och smala gångar som
    hänger ihop med en större del tas bort. Det som är kvar behåller sina riktiga gränser och hörn. Används när något ska
    fyllas: en fyllning ska inte få en 3 cm bred gång längs ett glapp eller en sliver som ändå räknas som täckt."""
    rest = remainder(area, covered)
    if rest.isEmpty():
        return rest
    padded = covered.buffer(tolerance, 4) if covered is not None and not covered.isEmpty() else None
    sharp = dict(segments=4, endCapStyle=Qgis.EndCapStyle.Flat, joinStyle=Qgis.JoinStyle.Miter, miterLimit=5.0)
    kept = []
    for part in rest.asGeometryCollection():
        if padded is not None and part.difference(padded).area() <= MIN_OVERLAP:
            continue  # ryms helt inom toleransen: täckt
        opened = part.buffer(-tolerance / 2, **sharp).buffer(tolerance / 2, **sharp)  # tar bort gångar smalare än toleransen
        if opened.isNull() or opened.isEmpty():
            continue
        kept.append(part.intersection(opened))
    return _only(QgsGeometry.collectGeometry(kept), Qgis.GeometryType.Polygon) if kept else QgsGeometry()


def part_at(geometry: QgsGeometry | None, point: QgsPointXY) -> QgsGeometry:
    """Den sammanhängande delen av en (eventuellt multi-) yta som innehåller punkten. Tom geometri om ingen del gör
    det. Används av "fyll resten"-verktygen så att bara den yta man klickar i fylls, inte hela resten på en gång."""
    if geometry is None or geometry.isNull() or geometry.isEmpty():
        return QgsGeometry()
    target = QgsGeometry.fromPointXY(point)
    for part in geometry.asGeometryCollection():
        if part.type() == Qgis.GeometryType.Polygon and not part.isEmpty() and part.contains(target):
            return part
    return QgsGeometry()


def outside_plan(uses: QgsGeometry | None, plan: QgsGeometry | None) -> float:
    """Yta (m²) av användningen som ligger utanför planområdet; används när planområdet ändras."""
    if uses is None or plan is None:
        return 0.0
    return uses.difference(plan.buffer(TOLERANCE, 4)).area()


def coverage(uses: QgsGeometry | None, plan: QgsGeometry | None) -> float:
    """Andel (0–1) av planområdet som har en användningsyta."""
    if plan is None or plan.isEmpty() or plan.area() <= 0:
        return 0.0
    if uses is None:
        return 0.0
    return min(1.0, uses.intersection(plan).area() / plan.area())


def format_links(use_ids: list[str]) -> str:
    """Lagringsformat för ``reglerarAnvandningsbestammelse`` (semikolonseparerade UUID)."""
    return ";".join(use_ids)


def parse_links(text: str | None) -> list[str]:
    return [part for part in (text or "").split(";") if part]
