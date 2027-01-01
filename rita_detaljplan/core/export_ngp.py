"""Export av detaljplanen till Lantmäteriets JSON-format för NGP (Nationell informationsspecifikation Detaljplan 4.1).

Resultatet är en GeoJSON-liknande ``FeatureCollection`` (mediatyp ``application/vnd.lm.detaljplan.v4+json``) med

  * ett detaljplanobjekt (planens uppgifter, plangeometri, beslutsinformation, planbeskrivning och underlag), och
  * ett planbestämmelseobjekt per tilldelad bestämmelse (en rad i tabellen ``bestammelse``), med ytans, linjens eller
    punktens geometri.

Avvikelser från lagringen i pluginet, som exporten löser (se docs/ngp-regler.md):

  * **Inga multigeometrier**: ``plangeometri`` och ``bestammelsegeometri`` är listor, och varje del av en
    multigeometri blir en egen post (DP-0004, DP-0018).
  * ``reglerarAnvandningsbestammelse`` lagras inte utan härleds här ur geometrin.
  * Kolumner som bara pluginet använder (beteckning, färg, symbol …) följer inte med.
  * Hjälplinjer exporteras aldrig.

Koordinater skrivs som [x, y] = [öst, nord] (som i GeoJSON) med millimeters precision, med ytterringar moturs.
En bestämmelse med höjd (``hojdUnderkant``/``hojdOverkant``) får [x, y, z] med z i RH2000: en kropp av ytan när båda
höjderna finns, annars en yta med höjdvärde (se ``core.vertical``).
Exporten läser bara planen och ändrar ingenting.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

from qgis.core import Qgis, QgsGeometry

from . import catalog as cat
from . import documents as documents_module
from . import model, rules, vertical
from .validation import Area, PlanData, _blank, _clean, _to_date

MEDIATYP = model.MEDIATYP
DECIMALS = 3  # millimeter
USE_TYPE = "användningsbestämmelse"
PROPERTY_TYPE = "egenskapsbestämmelse"


# -- hjälpmedel -----------------------------------------------------------------------------
def _put(target: dict, key: str, value: Any) -> None:
    """Lägger till ``key`` om värdet är ifyllt (tomma värden utelämnas ur leveransen)."""
    if value is None or value == "" or value == [] or value == {}:
        return
    target[key] = value


def _split(text) -> list[str]:
    """"a; b" -> ["a", "b"] (flera värden lagras som semikolonseparerad text)."""
    return [part.strip() for part in str(text or "").split(";") if part.strip()]


def _as_int(value) -> Optional[int]:
    try:
        return None if _blank(value) else int(float(value))
    except (TypeError, ValueError):
        return None


def _as_bool(value) -> bool:
    return value in (True, 1, "1", "true", "True")


def _date(value) -> Optional[str]:
    parsed = _to_date(value)
    return parsed.isoformat() if parsed else None


def _round(value: float) -> float:
    rounded = round(float(value), DECIMALS)
    return 0.0 if rounded == 0 else rounded  # inget "-0.0"


def _signed_area(ring: list[tuple[float, float]]) -> float:
    return sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(ring, ring[1:] + ring[:1])) / 2.0


def _ring(points) -> list[list[float]]:
    return [[_round(p.x()), _round(p.y())] for p in points]


def _oriented(ring: list[list[float]], counter_clockwise: bool) -> list[list[float]]:
    """Ringen med önskat varv (den är sluten: första och sista punkten är lika, så omvänd ordning är också sluten)."""
    pairs = [(x, y) for x, y in ring[:-1]]
    return ring if (_signed_area(pairs) > 0) == counter_clockwise else ring[::-1]


def geometry_parts(geometry: Optional[QgsGeometry]) -> list[tuple[str, dict]]:
    """Delarna av en geometri som (typ, GeoJSON-position): "yta" (Polygon), "linje" (LineString) eller "punkt" (Point).

    Multigeometrier delas upp (NGP godtar inte multigeometrier); tomma delar hoppas över. Ytor får
    ytterringen moturs och hålen medurs. Dubbla punkter efter avrundning tas bort."""
    if geometry is None or geometry.isNull() or geometry.isEmpty():
        return []
    parts: list[tuple[str, dict]] = []
    for part in geometry.asGeometryCollection():
        kind = part.type()
        if kind == Qgis.GeometryType.Polygon:
            rings = part.asPolygon()
            if not rings:
                continue
            coordinates = []
            for index, points in enumerate(rings):
                ring = _dedupe(_ring(points))
                if len(ring) < 4:
                    if index == 0:
                        coordinates = []
                        break
                    continue
                coordinates.append(_oriented(ring, counter_clockwise=(index == 0)))
            if coordinates:
                parts.append(("yta", {"type": "Polygon", "coordinates": coordinates}))
        elif kind == Qgis.GeometryType.Line:
            line = _dedupe(_ring(part.asPolyline()))
            if len(line) >= 2:
                parts.append(("linje", {"type": "LineString", "coordinates": line}))
        elif kind == Qgis.GeometryType.Point:
            point = part.asPoint()
            parts.append(("punkt", {"type": "Point", "coordinates": [_round(point.x()), _round(point.y())]}))
    return parts


def _dedupe(points: list[list[float]]) -> list[list[float]]:
    result: list[list[float]] = []
    for point in points:
        if not result or point != result[-1]:
            result.append(point)
    return result


# -- geometribeskrivning --------------------------------------------------------------------
def geometry_metadata(attrs: dict) -> dict:
    """``geometrimetadata`` ur ytans kolumner (lägesbestämningsmetod, tidpunkter)."""
    meta: dict[str, Any] = {}
    _put(meta, "tidpunktForLagesbestamning", attrs.get("tidpunktForLagesbestamning"))
    _put(meta, "tidpunktForKontrollAvGeometri", attrs.get("tidpunktForKontrollAvGeometri"))
    method_type = attrs.get("lagesmetodTyp")
    if not _blank(method_type):
        method: dict[str, Any] = {"typ": method_type}
        _put(method, "variant", attrs.get("lagesmetodVariant"))
        scale = _as_int(attrs.get("presentationsskala"))
        if scale and method_type == "lägesplacering":
            method["presentationsskala"] = scale
        meta["lagesbestamningsmetodIPlan"] = method
    return meta


def _three_dimensional(kind: str, position: dict, extent: vertical.Extent) -> tuple[str, dict]:
    """En yta med höjd som yta med höjdvärde (en höjd) eller som kropp (två höjder), se ``core.vertical``."""
    rings = position["coordinates"]
    if extent.kind == vertical.SOLID:
        return "kropp", {"type": "MultiPolygon", "coordinates": vertical.solid_faces(rings, extent.lower, extent.upper)}
    height = _round(extent.height)
    return kind, {"type": "Polygon", "coordinates": [vertical.surface_ring(ring, height) for ring in rings]}


def geometry_descriptions(geometry: Optional[QgsGeometry], attrs: dict, epsg: int,
                          extent: Optional[vertical.Extent] = None) -> list[dict]:
    """``plangeometri``/``bestammelsegeometri``: en post per del av geometrin. Med ``extent`` (bara för ytor) får
    ytorna höjd: en yta med höjdvärde och dimension 3, eller en kropp med båda höjderna (varje del av en multiyta blir
    en egen kropp, eftersom multikroppar inte godtas)."""
    metadata = geometry_metadata(attrs)
    result = []
    for kind, position in geometry_parts(geometry):
        description = {"typ": kind, "position": position, "koordinatsystemPlan": f"EPSG:{epsg}", "dimension": 2}
        if kind == "yta" and extent is not None and extent.limited and extent.consistent:
            description["typ"], description["position"] = _three_dimensional(kind, position, extent)
            description["dimension"] = 3
            description["hojdsystem"] = vertical.HEIGHT_SYSTEM
        result.append({"geometri": description, "geometrimetadata": dict(metadata)})
    return result


# -- dokument och beslut --------------------------------------------------------------------
def document_reference(row: dict) -> dict:
    """``dokumentreferens`` ur en rad i tabellen ``dokument``."""
    reference: dict[str, Any] = {}
    _put(reference, "namn", row.get("namn"))
    _put(reference, "kortnamn", row.get("kortnamn"))
    date, event = _date(row.get("datum")), row.get("handelse")
    if date and event:
        reference["datum"] = {"datum": date, "handelse": event}
    link: dict[str, Any] = {}
    _put(link, "identitet", row.get("referensIdentitet"))
    _put(link, "lank", row.get("lank"))
    reference["referens"] = [link] if link else []
    _put(reference, "specifikReferens", _split(row.get("specifikReferens")))
    return reference


def belongs_to(row: dict, number: Optional[int]) -> bool:
    """Om en bestämmelse eller handling hör till beslutet med numret ``number``."""
    return number is not None and str(number) in _split(row.get("beslut"))


def decisions_info(data: PlanData) -> list[dict]:
    """Planens beslut. Har planen ett beslut hör alla bestämmelser och handlingar till det. Har den flera räknar varje
    beslut upp sina egna; en handling som inte är knuten till något beslut följer med alla."""
    rows = [row for row in data.rows if row.get("objektidentitet")]
    if len(data.beslut) < 2:
        # NGP kräver minst en beslutsinformation, också för en plan som inte har beslutats än (samråd, granskning):
        # då en utan beslut, med beslutshandlingarna och bestämmelserna
        beslut = data.beslut[0] if data.beslut else {}
        return [decision_info(beslut, data.dokument, [row["objektidentitet"] for row in rows])]
    result = []
    for beslut in sorted(data.beslut, key=lambda b: _as_int(b.get("nummer")) or 0):
        number = _as_int(beslut.get("nummer"))
        documents = [doc for doc in data.dokument if _blank(doc.get("beslut")) or belongs_to(doc, number)]
        result.append(decision_info(beslut, documents,
                                    [row["objektidentitet"] for row in rows if belongs_to(row, number)]))
    return result


def decision_info(beslut: dict, documents: list[dict], rule_ids: list[str]) -> dict:
    """``beslutsinformation`` ur en rad i tabellen ``beslutsinformation``."""
    info: dict[str, Any] = {}
    for key in ("instansInomKommunen", "diarienummerKommun", "diarienummerFullmaktige", "beslutstyp",
                "arkividentitetKommun"):
        _put(info, key, beslut.get(key))
    handlingar = [{"innehall": documents_module.contents(doc["innehall"]), "dokument": document_reference(doc)}
                  for doc in documents if doc.get("roll") == "beslutshandling"
                  and documents_module.contents(doc.get("innehall"))]
    _put(info, "beslutshandling", handlingar)
    for key in ("datumPaborjat", "datumAntagande", "genomforandetidStartar"):
        _put(info, key, _date(beslut.get(key)))
    _put(info, "datumLagakraft", [d for d in (_date(x) for x in _split(beslut.get("datumLagakraft"))) if d])
    _put(info, "genomforandetid", _as_int(beslut.get("genomforandetid")))
    _put(info, "foregaendePlansBeteckning", _split(beslut.get("foregaendePlansBeteckning")))
    _put(info, "berordDomsMalnummer", _split(beslut.get("berordDomsMalnummer")))
    _put(info, "planbestammelse", rule_ids)
    return info


# -- kvalitet -------------------------------------------------------------------------------
def quality(attrs: dict) -> dict:
    """``kvalitetsbeskrivning``; de två booleska fälten är obligatoriska så snart beskrivningen finns."""
    if all(_blank(attrs.get(k)) for k in ("digitaliseringsniva", "beskrivningNiva", "korrigeradeGranser",
                                          "kontrolleratPlaneringsunderlag")):
        return {}
    result: dict[str, Any] = {}
    _put(result, "digitaliseringsniva", attrs.get("digitaliseringsniva"))
    _put(result, "beskrivningNiva", attrs.get("beskrivningNiva"))
    result["korrigeradeGranser"] = _as_bool(attrs.get("korrigeradeGranser"))
    result["kontrolleratPlaneringsunderlag"] = _as_bool(attrs.get("kontrolleratPlaneringsunderlag"))
    return result


def _identity(properties: dict, attrs: dict) -> None:
    properties["objektidentitet"] = attrs.get("objektidentitet")
    properties["objektversion"] = _as_int(attrs.get("objektversion")) or 1
    properties["versionGiltigFran"] = attrs.get("versionGiltigFran")


# -- objekten -------------------------------------------------------------------------------
def _feature(properties: dict) -> dict:
    """Ett GeoJSON-objekt (Feature). ``id`` är objektets identitet: schemat kräver det inte, men verktyg som tolkar
    leveransen som vanlig GeoJSON (t.ex. Focus Detaljplan) förväntar sig det."""
    feature: dict[str, Any] = {"type": "Feature"}
    if properties.get("objektidentitet"):
        feature["id"] = properties["objektidentitet"]
    feature["geometry"] = None
    feature["properties"] = properties
    return feature


def plan_feature(data: PlanData) -> dict:
    plan = data.plan
    attrs = plan.attrs
    properties: dict[str, Any] = {"feature:typ": "detaljplan"}
    _identity(properties, attrs)
    for key in ("kommun", "beteckning", "namn", "syfte", "status", "typ"):
        _put(properties, key, attrs.get(key))
    _put(properties, "datumStatusforandring", _date(attrs.get("datumStatusforandring")))
    _put(properties, "kvalitetsbeskrivning", quality(attrs))
    _put(properties, "anvandbarhet", attrs.get("anvandbarhet"))
    _put(properties, "beskrivningAnvandbarhet", attrs.get("beskrivningAnvandbarhet"))
    properties["plangeometri"] = geometry_descriptions(plan.geometry, attrs, data.epsg)
    _put(properties, "vertikalAvgransning", attrs.get("vertikalAvgransning"))

    documents = data.dokument
    properties["beslutsinformation"] = decisions_info(data)
    description = next((d for d in documents if d.get("roll") == "planbeskrivning"), None)
    if description is not None:
        properties["planbeskrivning"] = {"planbeskrivning": document_reference(description)}
    background = []
    for doc in documents:
        if doc.get("roll") == "planeringsunderlag" and not _blank(doc.get("huvudomrade")):
            item: dict[str, Any] = {"huvudomrade": doc["huvudomrade"]}
            _put(item, "underlagstyp", doc.get("underlagstyp"))
            item["underlag"] = document_reference(doc)
            background.append(item)
    _put(properties, "planeringsunderlag", background)
    return _feature(properties)


def regulated_uses(area: Area, data: PlanData, extent: Optional[vertical.Extent] = None,
                   form: Optional[str] = None) -> list[str]:
    """``reglerarAnvandningsbestammelse``: användningsbestämmelserna på de användningsytor som egenskapen ligger på
    (och, när egenskapen har en höjd, bara de som gäller på den höjden). Ligger användningar med olika användningsform
    ovanpå varandra regleras bara de som har egenskapens form ``form``: en bestämmelse för kvartersmark hör till
    garaget och inte till gatan ovanpå."""
    if area.geometry is None or area.geometry.isEmpty():
        return []
    found: list[dict] = []
    for use in data.of("anvandning_yta"):
        if use.geometry.isEmpty():
            continue
        rows = [r for r in data.rows if r.get("tabell") == "anvandning_yta" and r.get("yta") == use.identity
                and r.get("objektidentitet") and (extent is None or vertical.valid_extent_of(r).overlaps(extent))]
        if not rows:
            continue
        if area.is_area:
            touching = use.geometry.intersection(area.geometry).area() > rules.MIN_OVERLAP
        else:
            touching = use.geometry.distance(area.geometry) <= rules.TOLERANCE
        if touching:
            found += rows
    if form in rules.KNOWN_FORMS and any(r.get("anvandningsform") == form for r in found):
        found = [r for r in found if r.get("anvandningsform") in (None, form) or not vertical.valid_extent_of(r).limited]
    return list(dict.fromkeys(r["objektidentitet"] for r in found))


@lru_cache(maxsize=1)
def _bundled_catalog() -> cat.Catalog:
    return cat.Catalog.load(Path(__file__).resolve().parent.parent / "data" / "planbestammelsekatalog.json")


def is_administrative(reference: Optional[str], catalog: Optional[cat.Catalog] = None) -> bool:
    """Om katalogposten en rad pekar på är en administrativ bestämmelse. Typen lagras inte på raden utan läses ur
    katalogen (``catalog``, annars den som följer med pluginet, som innehåller alla poster som funnits)."""
    for source in (catalog, _bundled_catalog()):
        entry = source.get(reference) if source is not None and reference else None
        if entry is not None:
            return entry.is_administrative
    return False


def provision_feature(row: dict, area: Area, data: PlanData, administrative: bool = False) -> dict:
    row = {key: _clean(value) for key, value in row.items()}  # tidpunkter som text, tomma värden som None
    is_use = row.get("tabell") == "anvandning_yta" and not administrative
    kind = cat.ADMINISTRATIVE_TYPE if administrative else USE_TYPE if is_use else PROPERTY_TYPE
    properties: dict[str, Any] = {"feature:typ": kind, "detaljplan": data.plan.attrs.get("objektidentitet")}
    _identity(properties, row)
    properties["planbestammelsekatalogreferens"] = row.get("planbestammelsekatalogreferens")
    properties["bestammelseformulering"] = row.get("bestammelseformulering")
    if row.get("avviker"):
        _put(properties, "ursprungligBestammelseformulering", row.get("ursprungligBestammelseformulering"))
    values = _stored_values(row.get("bestammelsevarde"))
    _put(properties, "bestammelsevarde", values)
    _put(properties, "kvalitetsbeskrivning", quality(row))
    _put(properties, "anvandbarhet", row.get("anvandbarhet"))
    _put(properties, "beskrivningAnvandbarhet", row.get("beskrivningAnvandbarhet"))
    extent = vertical.extent_of(row) if area.is_area else vertical.Extent()  # höjd gäller bara ytor
    if not extent.consistent:
        extent = vertical.Extent()  # underkanten över överkanten: valideringen stoppar leveransen, exporten skriver 2D
    properties["bestammelsegeometri"] = geometry_descriptions(area.geometry, area.attrs, data.epsg, extent)
    # med höjd härleds avgränsningen ur den (bara en höjd: uppåt eller nedåt; en kropp får ingen), annars gäller det
    # sparade, också på linjer och punkter (DP-0015: punkt, linje eller yta)
    _put(properties, "vertikalAvgransning",
         extent.limit if extent.limited else row.get("vertikalAvgransning"))
    if not _blank(row.get("motiv")):
        properties["planbestammelsebeskrivning"] = {"motiv": row["motiv"]}
    if is_use:
        _put(properties, "giltighetstid", _as_int(row.get("giltighetstid")))
        _put(properties, "borjarGallaEfter", _as_int(row.get("borjarGallaEfter")))
    else:
        if row.get("sekundarEgenskapsgrans") is not None and not administrative:  # finns inte på administrativa
            properties["sekundarEgenskapsgrans"] = _as_bool(row.get("sekundarEgenskapsgrans"))
        if not (administrative and row.get("reglerarDetaljplan")):  # en bestämmelse om planen själv gäller inte en användning
            _put(properties, "reglerarAnvandningsbestammelse",
                 regulated_uses(area, data, extent if extent.limited else None, row.get("anvandningsform")))
        _put(properties, "reglerarDetaljplan", row.get("reglerarDetaljplan"))
    return _feature(properties)


def _stored_values(stored) -> list[dict]:
    try:
        values = json.loads(stored) if stored else []
    except (TypeError, json.JSONDecodeError):
        return []
    return [v for v in values if isinstance(v, dict)]


def export_plan(data: PlanData, catalog: Optional[cat.Catalog] = None) -> dict:
    """Hela leveransen som en ``FeatureCollection``. Kastar ``ValueError`` om planområdet saknas. ``catalog``: avgör vilka
    bestämmelser som är administrativa (se ``is_administrative``)."""
    if data.plan is None:
        raise ValueError("Planområdet är inte ritat.")
    areas = {(a.table, a.identity): a for a in data.areas}
    features = [plan_feature(data)]
    for row in data.rows:
        area = areas.get((row.get("tabell"), row.get("yta")))
        if area is not None:  # bestämmelser vars yta raderats levereras inte
            features.append(provision_feature(
                row, area, data,
                administrative=area.table != "anvandning_yta"
                and is_administrative(row.get("planbestammelsekatalogreferens"), catalog)))
    return {"type": "FeatureCollection", "feature:mediatyp": MEDIATYP, "features": features}


def counts(collection: dict) -> tuple[int, int]:
    """(antal bestämmelseobjekt, antal geometrier) i en leverans, till meddelandet efter exporten."""
    provisions = collection["features"][1:]
    geometries = sum(len(f["properties"]["bestammelsegeometri"]) for f in provisions)
    return len(provisions), geometries


def dumps(collection: dict) -> str:
    return json.dumps(collection, ensure_ascii=False, indent=2)
