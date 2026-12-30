"""Beteckningen för en bestämmelse "inom användningsområdet" (t.ex. e1, största byggnadsarea) i ett delat kvarter.

Bestämmelsen är en enda egenskapsyta med användningsytans form, och beteckningen skrevs därför ut en gång. Delar andra
egenskapsgränser kvarteret ser det då ut som att bestämmelsen bara gäller den del där texten råkar stå. Här räknas det ut
var beteckningen ska stå i stället: en gång i varje del där det går att bygga, tillsammans med delens egen beteckning
("e1 h1") om den har en.

Bara visningen ändras. Resultatet är ett tillägg per yta (``VARIABLE``, JSON i en lagervariabel på egenskapsytornas lager)
som etikettens och ledlinjens uttryck läser (``symbology``); varken ytorna, bestämmelserna eller leveransen rörs. Variabeln
sparas i projektet, så kartan och den exporterade plankartan ser likadana ut också utan pluginet. Den räknas om varje gång
planen ändras (``PlanController``) och ligger därför utanför QGIS ångra-lista.

Vad som räknas som en del:

  * Prickmark (ingen byggnad) och ringmark (bara under mark) är inte delar och får aldrig någon upprepad text.
  * Korsmark är en egen del: komplementbyggnader får byggas där, och de räknas in i byggnadsarean.
  * En vanlig egenskapsgräns skiljer två delar åt. En sekundär gör det inte: det som avgränsas med en vanlig egenskapsgräns
    gäller även över den.
  * Remsor smalare än ``MIN_WIDTH`` räknas inte.

Ett kvarter med högst en sådan del är inte uppdelat och ritas precis som förut."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Optional

from qgis.core import (NULL, Qgis, QgsExpression, QgsExpressionContext, QgsExpressionContextUtils, QgsFeature, QgsGeometry,
                       QgsPointXY, QgsProject, QgsRectangle, QgsVectorLayer)

from . import assignments, rules, settings, symbology
from . import catalog as cat
from .project import find_layer

VARIABLE = symbology.REPEATED_VARIABLE
AREA_TABLE = "egenskap_yta"
MIN_WIDTH = 1.0  # meter: en smalare remsa (eller glugg mellan två prickmarker) är ingen del där det går att bygga
NOT_BUILDABLE = ("Marken får inte förses med byggnad/byggnadsverk",  # prickmark
                 "Marken får endast förses med byggnadsverk under mark")  # ringmark
LINE_HEIGHT = 1.4  # radavstånd, i delar av textstorleken
_SHARP = {"segments": 2, "endCapStyle": Qgis.EndCapStyle.Flat, "joinStyle": Qgis.JoinStyle.Miter, "miterLimit": 5.0}
_EMPTY_WKT = "GEOMETRYCOLLECTION EMPTY"


@dataclass
class _Area:
    """En egenskapsyta, så som uträkningen behöver den."""
    feature: QgsFeature
    identity: str
    geometry: QgsGeometry
    text: str
    blocked: bool  # prickmark eller ringmark
    secondary: bool
    whole_use: bool

    @property
    def parts(self) -> list[QgsGeometry]:
        return self.geometry.asGeometryCollection()


@dataclass
class _Group:
    """Egenskapsytorna som gäller samma hela användningsområde (oftast en) och de delar beteckningen ska stå i."""
    leader: _Area
    others: list[_Area]
    text: str
    cells: list[QgsGeometry] = field(default_factory=list)  # delarna, i de kvarter som är uppdelade
    single: list[QgsGeometry] = field(default_factory=list)  # kvarter (delar av ytan) som inte är uppdelade
    hosted: set[int] = field(default_factory=set)  # delar där beteckningen skrivs ihop med delens egen

    @property
    def own_cells(self) -> list[QgsGeometry]:
        return [cell for index, cell in enumerate(self.cells) if index not in self.hosted]


def _clean(value):
    return None if value is None or value == NULL else value


def _own_point(feature: QgsFeature) -> Optional[QgsPointXY]:
    x, y = _clean(feature["label_x"]), _clean(feature["label_y"])
    return None if x is None or y is None else QgsPointXY(float(x), float(y))


def text_point(feature: QgsFeature, part: QgsGeometry) -> QgsPointXY:
    """Var ytans text står på delen ``part``: samma regel som etiketten (``symbology._TEXT_POINT``)."""
    own = _own_point(feature)
    if own is not None:
        at = QgsGeometry.fromPointXY(own)
        if part.distance(at) <= feature.geometry().distance(at) + 0.001:
            return own
    centroid = part.centroid()
    return (centroid if part.intersects(centroid) else part.pointOnSurface()).asPoint()


# -- vad som delar kvarteret --------------------------------------------------------------------------
def _areas(project: QgsProject, layer: QgsVectorLayer) -> list[_Area]:
    whole = {row.get("yta") for row in assignments.read_rows(project, AREA_TABLE)
             if cat.is_whole_use_text(row.get("bestammelseformulering"))}
    if not whole:
        return []  # det vanliga: ingen sådan bestämmelse i planen, och då läses inga ytor
    found = []
    for feature in layer.getFeatures():
        if feature.geometry().isNull() or feature.geometry().isEmpty():
            continue
        identity = _clean(feature["objektidentitet"]) or ""
        symbols = (_clean(feature["symbol"]) or "").split("|")
        found.append(_Area(feature, identity, feature.geometry(), (_clean(feature["beteckning"]) or "").strip(),
                           any(name in symbols for name in NOT_BUILDABLE), bool(_clean(feature["sekundar"])),
                           identity in whole))
    return found


def _same_form(one: QgsGeometry, other: QgsGeometry) -> bool:
    return (one.boundingBox().intersects(other.boundingBox())
            and one.symDifference(other).area() <= rules.MIN_OVERLAP)


def _buildable(geometry: QgsGeometry) -> list[QgsGeometry]:
    """Ytans sammanhängande delar, utan remsor och gångar smalare än ``MIN_WIDTH``."""
    if geometry.isNull() or geometry.isEmpty():
        return []
    opened = geometry.buffer(-MIN_WIDTH / 2, **_SHARP)
    if opened.isNull() or opened.isEmpty():
        return []
    opened = opened.buffer(MIN_WIDTH / 2, **_SHARP).intersection(geometry)
    # två delar som bara möts i ett hörn är två delar: asGeometryCollection skiljer dem åt
    return [part for part in rules.only_kind(opened, Qgis.GeometryType.Polygon).asGeometryCollection()
            if part.area() >= MIN_WIDTH * MIN_WIDTH]


def _cells(quarter: QgsGeometry, others: list[_Area]) -> list[QgsGeometry]:
    """Delarna av ``quarter`` där det går att bygga, åtskilda av prickmark, ringmark och egenskapsgränser."""
    near = [area for area in others if area.geometry.boundingBox().intersects(quarter.boundingBox())]
    rest = quarter
    blocked = [area.geometry for area in near if area.blocked]
    if blocked:
        rest = rest.difference(QgsGeometry.unaryUnion(blocked))
    regions = _buildable(rest)
    for area in near:
        if area.blocked or area.secondary:
            continue
        split = []
        for region in regions:
            inside = region.intersection(area.geometry)
            if inside.area() <= rules.MIN_OVERLAP:
                split.append(region)
                continue
            split += _buildable(inside) + _buildable(region.difference(area.geometry))
        regions = split
    return regions


def _groups(areas: list[_Area]) -> list[_Group]:
    """Beteckningarna som ska upprepas, med delarna de ska stå i. Kvarter som inte är uppdelade ger ingen grupp."""
    groups: list[_Group] = []
    for area in sorted((a for a in areas if a.whole_use and a.text and not a.blocked), key=lambda a: (a.text, a.identity)):
        group = next((g for g in groups if _same_form(g.leader.geometry, area.geometry)), None)
        if group is None:
            groups.append(_Group(area, [], area.text))
        else:  # två bestämmelser på var sin yta med samma form (t.ex. en importerad plan): en gemensam text
            group.others.append(area)
            group.text = _joined(group.text, area.text)
    divided = []
    for group in groups:
        own = {group.leader.identity, *(a.identity for a in group.others)}
        others = [a for a in areas if a.identity not in own]
        for quarter in group.leader.parts:
            cells = _cells(quarter, others)
            if len(cells) > 1:
                group.cells += cells
            else:
                group.single.append(quarter)
        if group.cells:
            divided.append(group)
    return divided


def _joined(first: str, second: str) -> str:
    """Beteckningarna efter varandra, var och en en gång."""
    return " ".join(dict.fromkeys(first.split() + second.split()))


# -- texterna på delarna --------------------------------------------------------------------------------
def _cell_of_text(host: _Area, part: QgsGeometry, cells: list[QgsGeometry]) -> Optional[int]:
    """Vilken del av kvarteret som ytans text på ``part`` hör till, eller None (den står t.ex. i prickmark)."""
    at = QgsGeometry.fromPointXY(text_point(host.feature, part))
    shared = {i: cell.intersection(part).area() for i, cell in enumerate(cells)
              if cell.boundingBox().intersects(part.boundingBox())}
    shared = {i: size for i, size in shared.items() if size >= 0.5 * cells[i].area()}
    if not shared:
        return None
    if part.intersects(at):
        return next((i for i in shared if cells[i].distance(at) <= rules.TOLERANCE), None)
    return max(shared, key=shared.get)  # flyttad ut ur ytan, med ledlinje in i den


def _share_labels(group: _Group, areas: list[_Area]) -> dict[str, str]:
    """Delar som har en egen beteckning får den gemensamma i samma text. Returnerar texterna, per ytas identitet."""
    texts: dict[str, str] = {}
    own = {group.leader.identity, *(a.identity for a in group.others)}
    # en del som redan har beteckningen (användaren har lagt bestämmelsen även där) får den inte en gång till
    has_it = {a.identity for a in areas if set(group.text.split()) <= set(a.text.split())}
    hosts = [a for a in areas if a.text and not (a.identity in own or a.blocked or a.secondary)
             and (not a.whole_use or a.identity in has_it)
             and a.geometry.boundingBox().intersects(group.leader.geometry.boundingBox())]
    for host in sorted(hosts, key=lambda a: (a.geometry.area(), a.identity)):  # den som bäst motsvarar delen först
        found = [_cell_of_text(host, part, group.cells) for part in host.parts]
        # ytan har samma text på alla sina delar: står en av dem där bestämmelsen inte gäller får ingen den
        if None in found or any(index in group.hosted for index in found):
            continue
        if host.identity not in has_it:
            texts[host.identity] = _joined(group.text, host.text)
        group.hosted.update(found)
    return texts


def _text_box(text: str, at: QgsPointXY, size: float, width: Optional[float] = None) -> QgsRectangle:
    """Textrutan runt ``at``, uppskattad ur textens längd och (för egenskapsytor) radbruten efter ytans bredd."""
    per_char = size * symbology.CHAR_WIDTH
    longest, lines = len(text), 1
    if width is not None:
        limit = max(3, int(width * 0.9 / per_char))
        rows = [""]
        for word in text.split():
            if rows[-1] and len(rows[-1]) + 1 + len(word) > limit:
                rows.append(word)
            else:
                rows[-1] = f"{rows[-1]} {word}".strip()
        longest, lines = max(len(row) for row in rows), len(rows)
    half_w = longest * per_char / 2
    half_h = size * (1 + (lines - 1) * LINE_HEIGHT) / 2
    return QgsRectangle(at.x() - half_w, at.y() - half_h, at.x() + half_w, at.y() + half_h)


def _place(cell: QgsGeometry, text: str, size: float, gap: float, width: float,
           taken: list[QgsRectangle]) -> QgsPointXY:
    """En plats i delen där texten inte står på någon annan: helst mitt i, annars så nära mitten som det går."""
    centroid, pole = cell.centroid(), cell.poleOfInaccessibility(max(size / 4, 0.1))[0]
    middle = (centroid if cell.intersects(centroid) else pole).asPoint()
    candidates = [middle, pole.asPoint()]
    for box in taken:  # intill en annan text i delen, så att de läses ihop
        center = box.center()
        if cell.intersects(QgsGeometry.fromPointXY(center)):
            offset = box.height() / 2 + gap + _text_box(text, center, size, width).height() / 2
            candidates += [QgsPointXY(center.x(), center.y() - offset), QgsPointXY(center.x(), center.y() + offset)]
    bounds = cell.boundingBox()
    steps = 12
    grid = [QgsPointXY(bounds.xMinimum() + bounds.width() * (i + 0.5) / steps,
                       bounds.yMinimum() + bounds.height() * (j + 0.5) / steps)
            for i in range(steps) for j in range(steps)]
    candidates += sorted(grid, key=lambda p: p.sqrDist(middle))
    fallback = None
    for point in candidates:
        if not cell.intersects(QgsGeometry.fromPointXY(point)):
            continue
        box = _text_box(text, point, size, width)
        if any(box.buffered(gap / 2).intersects(other) for other in taken):
            continue
        if cell.contains(QgsGeometry.fromRect(box)):
            return point
        fallback = fallback or point  # texten sticker ut, men står inte på någon annan
    return fallback or pole.asPoint()


def _moved_to(group: _Group, point: QgsPointXY) -> Optional[int]:
    """Vilken av delarna (``own_cells``) ett flyttat textläge gäller: delen det ligger i, eller den närmaste om texten
    ställts utanför kvarteret. None om läget ligger där bestämmelsens text inte ska stå (prickmark, eller en del där
    den står ihop med delens egen)."""
    at, cells = QgsGeometry.fromPointXY(point), group.own_cells
    if not cells:
        return None
    index = min(range(len(cells)), key=lambda i: cells[i].distance(at))
    inside = group.leader.geometry.intersects(at)
    return None if inside and cells[index].distance(at) > rules.TOLERANCE else index


def _leader(layer: QgsVectorLayer, area: _Area, geometry: QgsGeometry, text: str, per_mm: float) -> str:
    """Ledlinjen till en text utanför sin yta, med samma uttryck som annars men mot ``geometry`` och med hela texten."""
    feature = QgsFeature(area.feature)
    feature.setGeometry(geometry)
    feature.setAttribute("beteckning", text)
    context = QgsExpressionContext(QgsExpressionContextUtils.globalProjectLayerScopes(layer))
    context.setFeature(feature)
    line = QgsExpression(symbology.leader_expression(per_mm, symbology.PROPERTY_TEXT_MM)).evaluate(context)
    return line.asWkt(3) if isinstance(line, QgsGeometry) and not line.isNull() else _EMPTY_WKT


def _width(area: _Area) -> float:
    """Bredden som ytans text radbryts efter: textrutans, om användaren omformat den, annars den smalaste delens."""
    own = _clean(area.feature["label_w"])
    return float(own) / 0.9 if own is not None else min(part.boundingBox().width() for part in area.parts)


def _shown(area: _Area, text: str, size: float) -> list[QgsRectangle]:
    """Textrutorna som ``text`` tar på ytans vanliga platser, en per del."""
    return [_text_box(text, text_point(area.feature, part), size, _width(area)) for part in area.parts]


def compute(project: QgsProject) -> dict[str, dict]:
    """Det som ska visas i stället för ytans vanliga text, per ytas identitet (bara för ytor som berörs):

    ``t`` texten, ``p`` var den ska stå (WKT, en punkt per del), ``w`` bredden att radbryta efter och ``l`` ledlinjen (WKT).
    Det som saknas ritas som vanligt."""
    layer, use_layer = find_layer(project, AREA_TABLE), find_layer(project, cat.USE_LAYER)
    if layer is None or use_layer is None:
        return {}
    areas = _areas(project, layer)
    groups = _groups(areas)
    if not groups:
        return {}
    renderer = layer.renderer()
    per_mm = ((renderer.referenceScale() if renderer is not None else 0) or settings.reference_scale()) / 1000.0
    size, gap = symbology.PROPERTY_TEXT_MM * per_mm, 0.8 * per_mm
    result: dict[str, dict] = {}
    for group in groups:
        for identity, text in _share_labels(group, areas).items():
            result[identity] = {"t": text}
    repeated = {a.identity for g in groups for a in (g.leader, *g.others)}
    taken = [_text_box(_clean(use["beteckning"]) or "", text_point(use, part), symbology.USE_TEXT_MM * per_mm)
             for use in use_layer.getFeatures() if _clean(use["beteckning"])
             for part in use.geometry().asGeometryCollection()]
    uses = list(taken)
    for area in areas:
        if area.identity in repeated or not area.text:
            continue
        text = result.get(area.identity, {}).get("t", area.text)
        boxes = _shown(area, text, size)
        if area.identity in result and any(new.intersects(use) and not old.intersects(use) for use in uses
                                           for old, new in zip(_shown(area, area.text, size), boxes)):
            # texten blev längre och når nu användningens beteckning: den får en ledig plats i stället
            width, places = _width(area), []
            for part in area.parts:
                places.append(_place(part, text, size, gap, width, taken))
            result[area.identity]["p"] = QgsGeometry.fromMultiPointXY(places).asWkt(3)
            boxes = [_text_box(text, point, size, width) for point in places]
        taken += boxes
        own = _own_point(area.feature)
        if area.identity in result and "p" not in result[area.identity] and own is not None and not area.geometry.intersects(QgsGeometry.fromPointXY(own)):
            result[area.identity]["l"] = _leader(layer, area, area.geometry, text, per_mm)
    for group in groups:
        for other in group.others:
            result[other.identity] = {"t": "", "l": _EMPTY_WKT}
        leader, cells = group.leader, group.own_cells
        places = [text_point(leader.feature, quarter) for quarter in group.single]
        if not cells and not places:  # alla delar har en egen beteckning som den står ihop med
            result[leader.identity] = {"t": "", "l": _EMPTY_WKT}
            continue
        width = min(part.boundingBox().width() for part in (*cells, *group.single))
        entry: dict = {"t": group.text, "w": round(width, 2)}
        if _clean(leader.feature["label_w"]) is not None:
            width = _width(leader)
        near = [box for box in taken if box.intersects(leader.geometry.boundingBox())]
        own = _own_point(leader.feature)
        in_single = own is not None and own in places  # gäller ett kvarter som inte är uppdelat: ritas som vanligt
        moved = _moved_to(group, own) if own is not None and not in_single else None
        if own is not None and not in_single and not leader.geometry.intersects(QgsGeometry.fromPointXY(own)):
            entry["l"] = _EMPTY_WKT if moved is None else _leader(layer, leader, cells[moved], group.text, per_mm)
        if moved is not None:
            places.append(own)
            near.append(_text_box(group.text, own, size, width))
        for index, cell in enumerate(cells):
            if index != moved:
                point = _place(cell, group.text, size, gap, width, near)
                places.append(point)
                near.append(_text_box(group.text, point, size, width))
        entry["p"] = QgsGeometry.fromMultiPointXY(places).asWkt(3)
        result[leader.identity] = entry
    return result


def accepts(project: QgsProject, identity: Optional[str], point: QgsPointXY) -> bool:
    """Om ytans text kan flyttas till ``point``. En upprepad text kan inte ställas i prickmark eller i en del som redan
    visar beteckningen; alla andra texter går att ställa var som helst."""
    layer = find_layer(project, AREA_TABLE)
    areas = _areas(project, layer) if layer is not None else []
    for group in _groups(areas):
        if group.leader.identity == identity:
            _share_labels(group, areas)
            at = QgsGeometry.fromPointXY(point)
            return any(quarter.intersects(at) for quarter in group.single) or _moved_to(group, point) is not None
    return True


# -- lagervariabeln --------------------------------------------------------------------------------------
def _stored(layer: QgsVectorLayer) -> str:
    return str(_clean(QgsExpressionContextUtils.layerScope(layer).variable(VARIABLE)) or "")


def shown(layer: QgsVectorLayer, identity: Optional[str]) -> Optional[dict]:
    """Det som visas för ytan i stället för dess vanliga text (se ``compute``), eller None."""
    text = _stored(layer)
    return json.loads(text).get(identity) if text else None


def refresh(project: QgsProject) -> bool:
    """Räknar om texterna och ritar om lagret om något ändrats. Returnerar om det gjorde det."""
    layer = find_layer(project, AREA_TABLE)
    if layer is None:
        return False
    found = compute(project)
    text = json.dumps(found, ensure_ascii=False, sort_keys=True) if found else ""
    if text == _stored(layer):
        return False
    QgsExpressionContextUtils.setLayerVariable(layer, VARIABLE, text)
    layer.triggerRepaint()
    return True
