"""Exporterar plankartan till DXF, för CAD-program, med samma utseende som i QGIS.

QGIS egen DXF-export klarar inte planens symboler: gränsernas streck, prickmark och korsmark, utfartsförbud och de flesta
beteckningar försvinner. Här översätts symbolerna i stället till det som motsvarar dem i CAD (se ``core.dxf``):

  * varje slags gräns är polylinjer på ett eget lager, med rätt linjetyp och bredd. Gränser som sammanfaller ritas en gång,
    precis som i kartan;
  * användningens färg är en fylld yta, med ett lager för varje beteckning;
  * prickmark, korsmark och ringprickad mark är ett block för varje yta, med hela prickar och kors som i kartan;
  * beteckningarna är redigerbara texter, där de står i kartan.

Uttrycken, måtten och färgerna hämtas ur lagrens symbologi, så att kartan och DXF-filen inte kan glida isär. Måtten gäller i
planens referensskala. Hjälplagren och grundkartan följer inte med.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Iterator, Optional

from qgis.core import (
    Qgis,
    QgsExpression,
    QgsExpressionContext,
    QgsExpressionContextUtils,
    QgsFeature,
    QgsGeometry,
    QgsGeometryGeneratorSymbolLayer,
    QgsHashedLineSymbolLayer,
    QgsLinePatternFillSymbolLayer,
    QgsMarkerLineSymbolLayer,
    QgsPalLayerSettings,
    QgsPointPatternFillSymbolLayer,
    QgsSimpleFillSymbolLayer,
    QgsSimpleLineSymbolLayer,
    QgsSimpleMarkerSymbolLayer,
    QgsStringUtils,
    QgsTemplatedLineSymbolLayerBase,
    QgsVectorLayer,
)
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QColor

from . import symbology
from .dxf import CONTINUOUS, Drawing, Point, rows

TABLES = ("detaljplan", "anvandning_yta", "egenskap_yta", "egenskap_linje", "egenskap_punkt")  # lagren som följer med
PREFIX = "DP_"  # planens lager hålls ihop i CAD-programmets lagerlista
CAP_HEIGHT = 0.716  # versalhöjden i delar av textstorleken (Arial); CAD anger textens höjd som versalhöjd
FONTS = {False: ("Rita", "arial.ttf"), True: ("Rita fet", "arialbd.ttf")}
HAIRLINE_MM = 0.13  # en linje med bredden noll är en hårfin linje i QGIS
MISSING = "Saknar bestämmelse"
FILL_LAYERS = {
    "Marken får inte förses med byggnad/byggnadsverk": "Prickmark",
    "Marken får endast förses med viss typ av byggnadsverk": "Korsmark",
    "Marken får endast förses med byggnadsverk under mark": "Ringprickad mark",
    symbology.UNASSIGNED: MISSING,
}
# Linjetyperna har standardnamn som liknar dem mest. Program som inte läser måtten i filen (LibreCAD) ritar då sin egen
# motsvarighet i stället för en heldragen linje. Varianterna på 2 används sällan, så de krockar inte med mottagarens.
LINETYPES = {"Planområdesgräns": "BORDER2", "Användningsgräns": "DASHDOT2", "Egenskapsgräns": "DIVIDE2"}
LINE_LAYERS = {"Utfart får inte finnas": "Utfartsförbud", "Stängsel ska finnas": "Stängsel",
               symbology.UNASSIGNED: MISSING}
MM_PER_UNIT = {Qgis.RenderUnit.Millimeters: 1.0, Qgis.RenderUnit.Points: 25.4 / 72, Qgis.RenderUnit.Inches: 25.4}
Shape = Qgis.MarkerShape
Placement = QgsTemplatedLineSymbolLayerBase.Placement


class DxfError(Exception):
    """Planen går inte att exportera till DXF."""


@dataclass
class _Line:
    """En linje (en del av en geometri) med avståndet från början till varje brytpunkt."""
    points: list[Point]

    def __post_init__(self):
        self.distances = [0.0]
        for (x0, y0), (x1, y1) in zip(self.points, self.points[1:]):
            self.distances.append(self.distances[-1] + math.hypot(x1 - x0, y1 - y0))

    @property
    def length(self) -> float:
        return self.distances[-1]

    def at(self, distance: float) -> tuple[Point, float]:
        """Punkten på ett avstånd från början, och linjens riktning där (grader moturs från öster)."""
        for index in range(1, len(self.points)):
            if distance <= self.distances[index] or index == len(self.points) - 1:
                (x0, y0), (x1, y1) = self.points[index - 1], self.points[index]
                size = self.distances[index] - self.distances[index - 1]
                part = (distance - self.distances[index - 1]) / size if size else 0.0
                return (x0 + part * (x1 - x0), y0 + part * (y1 - y0)), math.degrees(math.atan2(y1 - y0, x1 - x0))
        return self.points[0], 0.0

    def between(self, start: float, end: float) -> list[Point]:
        inner = [p for p, d in zip(self.points, self.distances) if start + 1e-9 < d < end - 1e-9]
        return [self.at(start)[0], *inner, self.at(end)[0]]


def _without_repeats(points: Iterable) -> list[Point]:
    result: list[Point] = []
    for point in points:
        xy = (point.x(), point.y())
        if not result or math.hypot(xy[0] - result[-1][0], xy[1] - result[-1][1]) > 1e-6:
            result.append(xy)
    return result


def _straight(geometry: QgsGeometry) -> QgsGeometry:
    """Bågar som raka bitar, som i leveransen."""
    return QgsGeometry(geometry.constGet().segmentize()) if geometry.constGet() is not None else QgsGeometry()


def _lines(geometry: Optional[QgsGeometry]) -> Iterator[_Line]:
    if geometry is None or geometry.isEmpty():
        return
    for part in geometry.asGeometryCollection():
        if part.type() == Qgis.GeometryType.Line:
            points = _without_repeats(_straight(part).asPolyline())
            if len(points) > 1:
                yield _Line(points)


def rings_of(geometry: QgsGeometry) -> Iterator[list[list[Point]]]:
    """Ringarna i varje del av en yta, ytterringen först."""
    for part in geometry.asGeometryCollection():
        if part.type() == Qgis.GeometryType.Polygon:
            rings = [_without_repeats(ring) for ring in _straight(part).asPolygon()]
            rings = [ring for ring in rings if len(ring) > 3]
            if rings:
                yield rings


def _rgb(colour: QColor) -> tuple[int, int, int]:
    return colour.red(), colour.green(), colour.blue()


class _Exporter:
    def __init__(self, layers: dict[str, QgsVectorLayer], scale: float):
        self.layers = layers
        self.per_mm = scale / 1000.0  # meter i kartan per millimeter på papper
        self.style = symbology.load_style()
        self.drawing = Drawing()

    # -- mått och uttryck -------------------------------------------------------------
    def _mm(self, value: float, unit) -> float:
        return value * MM_PER_UNIT[unit] if unit in MM_PER_UNIT else value / self.per_mm  # annars kartenheter

    def _metres(self, value: float, unit) -> float:
        return self._mm(value, unit) * self.per_mm

    @staticmethod
    def _context(layer: QgsVectorLayer) -> QgsExpressionContext:
        context = QgsExpressionContext(QgsExpressionContextUtils.globalProjectLayerScopes(layer))
        context.setFields(layer.fields())
        return context

    @staticmethod
    def _evaluate(expression: QgsExpression, context: QgsExpressionContext, feature: QgsFeature):
        context.setFeature(feature)
        context.setGeometry(feature.geometry())
        value = expression.evaluate(context)
        if expression.hasEvalError():
            raise DxfError(f"Kunde inte räkna fram kartans symboler: {expression.evalErrorString()}")
        return value

    def _prepared(self, text: str, context: QgsExpressionContext) -> QgsExpression:
        expression = QgsExpression(text)
        if expression.hasParserError() or not expression.prepare(context):
            raise DxfError(f"Kunde inte läsa kartans symboler: {expression.parserErrorString() or expression.evalErrorString()}")
        return expression

    def _features(self, table: str) -> list[QgsFeature]:
        layer = self.layers.get(table)
        return [] if layer is None else [f for f in layer.getFeatures() if f.hasGeometry() and not f.geometry().isEmpty()]

    def _classes(self, table: str) -> list[tuple[QgsFeature, str, object]]:
        """Varje objekt med sin klass i kartan och klassens symbol."""
        features = self._features(table)
        if not features:
            return []
        layer = self.layers[table]
        renderer = layer.renderer()
        if not hasattr(renderer, "classAttribute"):  # användaren har valt en annan symbolsättning
            raise DxfError(f"Lagret {layer.name()} har fått en egen symbolsättning, som inte går att översätta till DXF.")
        context = self._context(layer)
        expression = self._prepared(renderer.classAttribute(), context)
        symbols = {category.value(): category.symbol().clone() for category in renderer.categories()}
        result = []
        for feature in features:
            value = self._evaluate(expression, context, feature)
            value = value if value in symbols else ""
            result.append((feature, value, symbols.get(value)))
        return result

    # -- linjer -----------------------------------------------------------------------
    def line_symbol(self, name: str, symbol, lines: Iterable[_Line]) -> None:
        """Linjerna med en linjesymbol, på lagret ``name``."""
        lines = list(lines)
        if not lines:
            return
        parts = list(symbol.symbolLayers())
        # Markörer med jämna mellanrum sitter i luckorna (eller på strecken) i en streckad linje. CAD-programmen passar själva
        # in en linjetyp efter linjens längd, så där måste strecken ritas vart och ett för att hamna rätt mot markörerna.
        fixed = any(isinstance(p, QgsTemplatedLineSymbolLayerBase) for p in parts)
        for part in parts:
            if isinstance(part, QgsSimpleLineSymbolLayer):
                self._simple_line(name, part, lines, fixed)
            elif isinstance(part, QgsTemplatedLineSymbolLayerBase):
                self._templated_line(name, part, lines)

    def _simple_line(self, name: str, part: QgsSimpleLineSymbolLayer, lines: list[_Line], fixed: bool) -> None:
        width = self._mm(part.width(), part.widthUnit())
        pattern = self._pattern(part, width)
        linetype = CONTINUOUS
        if pattern and not fixed:
            linetype = self.drawing.linetype(LINETYPES.get(name, "DASHED2"), pattern, name)
        layer = self.drawing.layer(PREFIX + name, _rgb(part.color()), linetype, width)
        offset = self._metres(part.dashPatternOffset(), part.dashPatternOffsetUnit()) if part.useCustomDashPattern() else 0.0
        for line in lines:
            if pattern and fixed:
                for points in _dashes(line, pattern, offset):
                    self.drawing.polyline(layer, points, width_mm=width)
            else:
                self._polyline(layer, line, width)

    def _polyline(self, layer: str, line: _Line, width: float) -> None:
        closed = len(line.points) > 3 and line.points[0] == line.points[-1]
        self.drawing.polyline(layer, line.points[:-1] if closed else line.points, closed, width_mm=width)

    def _pattern(self, part: QgsSimpleLineSymbolLayer, width: float) -> list[float]:
        if part.useCustomDashPattern():
            return [self._metres(v, part.customDashPatternUnit()) for v in part.customDashVector()]
        if part.penStyle() == Qt.PenStyle.DashLine:  # Qt:s streckade linje: fyra linjebredder streck, två lucka
            return [4 * width * self.per_mm, 2 * width * self.per_mm]
        return []

    def _templated_line(self, name: str, part, lines: list[_Line]) -> None:
        """Markörer eller tvärstreck längs linjen, som block."""
        if isinstance(part, QgsMarkerLineSymbolLayer):
            draw, colour = self._marker(part.subSymbol().symbolLayer(0))
        elif isinstance(part, QgsHashedLineSymbolLayer):
            draw, colour = self._hash(part)
        else:
            return
        layer = self.drawing.layer(PREFIX + name, colour)
        block = self.drawing.block(self._block_name(name, self._block_number(name, part)), draw)
        for line in lines:
            for distance in self._places(part, line):
                point, angle = line.at(distance)
                self.drawing.insert(layer, block, point, angle if part.rotateSymbols() else 0.0)

    def _block_name(self, name: str, which) -> str:
        """Skalan (eller ytans identitet) ingår: klistras två planer in i samma ritning får de inte ta varandras block."""
        return f"RITA_{name.upper().replace(' ', '_')}_{which}_{self.per_mm * 1000:.0f}"

    def _block_number(self, name: str, part) -> int:
        numbers = self.__dict__.setdefault("_numbers", {}).setdefault(name, [])
        key = repr(sorted((k, str(v)) for k, v in part.properties().items())) + part.subSymbol().dump()
        if key not in numbers:
            numbers.append(key)
        return numbers.index(key) + 1

    def _places(self, part, line: _Line) -> list[float]:
        placements = part.placements()
        places = []
        if placements & Placement.Interval:
            interval = self._metres(part.interval(), part.intervalUnit())
            distance = self._metres(part.offsetAlongLine(), part.offsetAlongLineUnit())
            while interval > 0 and distance <= line.length:
                places.append(distance)
                distance += interval
        if placements & Placement.FirstVertex:
            places.append(0.0)
        if placements & Placement.LastVertex:
            places.append(line.length)
        return places

    def _hash(self, part: QgsHashedLineSymbolLayer):
        half = self._metres(part.hashLength(), part.hashLengthUnit()) / 2
        stroke = part.subSymbol().symbolLayer(0)
        width = self._mm(stroke.width(), stroke.widthUnit())
        angle = math.radians(90 - part.hashAngle())
        end = (half * math.cos(angle), half * math.sin(angle))
        return (lambda d: d.polyline("0", [(-end[0], -end[1]), end], width_mm=width)), _rgb(stroke.color())

    def _marker(self, marker: QgsSimpleMarkerSymbolLayer):
        """En markör som en ritfunktion för ett block, och dess färg."""
        radius = self._metres(marker.size(), marker.sizeUnit()) / 2
        filled = marker.color().alpha() > 0
        stroked = marker.strokeStyle() != Qt.PenStyle.NoPen
        width = self._mm(marker.strokeWidth(), marker.strokeWidthUnit()) or HAIRLINE_MM
        turn = math.radians(-marker.angle())  # QGIS vrider medurs

        def place(points):
            return [(radius * (x * math.cos(turn) - y * math.sin(turn)), radius * (x * math.sin(turn) + y * math.cos(turn)))
                    for x, y in points]

        open_shapes = {Shape.Line: [[(0, -1), (0, 1)]], Shape.Cross: [[(-1, 0), (1, 0)], [(0, -1), (0, 1)]]}
        closed_shapes = {  # hörn, och bågar (1 = halvcirkel) från varje hörn till nästa
            Shape.Circle: ([(-1, 0), (1, 0)], [1, 1]),
            Shape.SemiCircle: ([(1, 0), (-1, 0)], [1, 0]),
            Shape.Square: ([(-1, -1), (1, -1), (1, 1), (-1, 1)], []),
            Shape.Triangle: ([(-1, -1), (1, -1), (0, 1)], []),
        }
        shape = marker.shape()
        if shape in open_shapes:
            strokes = [place(points) for points in open_shapes[shape]]
            return (lambda d: [d.polyline("0", points, width_mm=width) for points in strokes]), _rgb(marker.strokeColor())
        if shape not in closed_shapes:
            raise DxfError("En markör i kartan går inte att översätta till DXF.")
        corners, bulges = closed_shapes[shape]
        points = place(corners)

        def draw(d: Drawing) -> None:
            if filled:
                d.fill("0", [points], bulges=[bulges] if bulges else ())
            if stroked:
                d.polyline("0", points, True, bulges, width)

        return draw, _rgb(marker.strokeColor() if stroked else marker.color())

    def outlines(self, table: str, parts: dict[str, QgsGeometryGeneratorSymbolLayer]) -> None:
        """Ytornas linjer: varje linjeskikt räknar fram sin geometri, t.ex. gränsen utan det som ett högre lager ritar."""
        features = self._features(table)
        if not features:
            return
        for name, generator in parts.items():
            if generator is None:
                continue
            context = self._context(self.layers[table])
            expression = self._prepared(generator.geometryExpression(), context)
            lines = [line for feature in features for line in _lines(self._evaluate(expression, context, feature))]
            self.line_symbol(name, generator.subSymbol(), lines)

    # -- ytor -------------------------------------------------------------------------
    def fills(self, table: str, is_use: bool) -> None:
        for feature, value, symbol in self._classes(table):
            if symbol is None:
                continue
            for part in symbol.symbolLayers():
                for rings in rings_of(feature.geometry()):
                    if isinstance(part, QgsSimpleFillSymbolLayer) and part.color().alpha() > 0 \
                            and part.brushStyle() != Qt.BrushStyle.NoBrush:
                        self._solid(feature, value, part, rings, is_use)
                    elif isinstance(part, QgsPointPatternFillSymbolLayer):
                        self._points(feature, value, part, rings)
                    elif isinstance(part, QgsLinePatternFillSymbolLayer):
                        self._stripes(feature, value, part, rings)

    def _solid(self, feature: QgsFeature, value: str, part, rings, is_use: bool) -> None:
        missing = value == symbology.UNASSIGNED
        label = str(feature["beteckning"] or "").strip() if is_use and not missing else ""
        colour = _rgb(part.color())
        layer = self.drawing.layer(f"{PREFIX}{MISSING} (användning)" if missing else f"{PREFIX}Användning {label}", colour)
        self.drawing.fill(layer, rings, colour=colour)

    def _area_block(self, feature: QgsFeature, name: str, rings, draw) -> None:
        """Mönstret på en ytdel som ett block, så att det går att markera och flytta som ett objekt."""
        number = self.__dict__.setdefault("_areas", 0) + 1
        self._areas = number
        corner = min(x for x, _y in rings[0]), min(y for _x, y in rings[0])
        local = [[(x - corner[0], y - corner[1]) for x, y in ring] for ring in rings]  # små tal inne i blocket
        block = self.drawing.block(self._block_name(name, f"{feature['objektidentitet']}_{number}"), lambda d: draw(d, local))
        self.drawing.insert(PREFIX + name, block, corner)

    def _points(self, feature: QgsFeature, value: str, part: QgsPointPatternFillSymbolLayer, rings) -> None:
        name = FILL_LAYERS[value]
        draw, colour = self._pattern_marker(part.subSymbol().symbolLayer(0))
        self.drawing.layer(PREFIX + name, colour)
        marker = self.drawing.block(self._block_name(name, "markör"), draw)
        across = self._metres(part.distanceX(), part.distanceXUnit())
        up = self._metres(part.distanceY(), part.distanceYUnit())
        shift = self._metres(part.displacementX(), part.displacementXUnit())  # varannan rad

        def pattern(d: Drawing, local) -> None:
            for index, y, left, right in rows(local, up, up / 2):
                start = across / 2 + (shift if index % 2 else 0.0)
                first = math.ceil((left - start) / across)
                count = math.floor((right - start) / across) - first + 1
                if count > 0:
                    d.row("0", marker, (start + first * across, y), count, across)

        self._area_block(feature, name, rings, pattern)

    def _pattern_marker(self, marker: QgsSimpleMarkerSymbolLayer):
        if marker.shape() != Shape.Circle or marker.color().alpha() == 0:
            return self._marker(marker)
        # en fylld prick: en ring med halva måttet, så smal att linjens bredd fyller den (lättare att rita än tusentals ytor)
        quarter = self._metres(marker.size(), marker.sizeUnit()) / 4
        width = 2 * quarter / self.per_mm
        return (lambda d: d.polyline("0", [(-quarter, 0), (quarter, 0)], True, [1, 1], width)), _rgb(marker.color())

    def _stripes(self, feature: QgsFeature, value: str, part: QgsLinePatternFillSymbolLayer, rings) -> None:
        name = FILL_LAYERS[value]
        distance = self._metres(part.distance(), part.distanceUnit())
        angle = math.radians(part.lineAngle())
        width = self._mm(part.lineWidth(), part.lineWidthUnit())
        self.drawing.layer(PREFIX + name, _rgb(part.color()), width_mm=width)

        def turned(point: Point, by: float) -> Point:
            return (point[0] * math.cos(by) - point[1] * math.sin(by), point[0] * math.sin(by) + point[1] * math.cos(by))

        def pattern(d: Drawing, local) -> None:
            level = [[turned(point, -angle) for point in ring] for ring in local]
            for _index, y, left, right in rows(level, distance, 0.0):
                d.polyline("0", [turned((left, y), angle), turned((right, y), angle)], width_mm=width)

        self._area_block(feature, name, rings, pattern)

    # -- objekt på linjer och punkter -----------------------------------------------------
    def line_objects(self, table: str) -> None:
        for feature, value, symbol in self._classes(table):
            if symbol is not None:
                self.line_symbol(LINE_LAYERS.get(value, "Egenskapslinje"), symbol, _lines(feature.geometry()))

    def point_objects(self, table: str) -> None:
        """Bara punkter som saknar bestämmelse har en symbol (ett kryss); de andra är sin text."""
        for feature, value, symbol in self._classes(table):
            if value != symbology.UNASSIGNED or symbol is None:
                continue
            draw, colour = self._marker(symbol.symbolLayer(0))
            layer = self.drawing.layer(PREFIX + MISSING, colour)
            block = self.drawing.block(self._block_name(MISSING, "punkt"), draw)
            for vertex in feature.geometry().vertices():
                self.drawing.insert(layer, block, (vertex.x(), vertex.y()))

    # -- texter -----------------------------------------------------------------------
    def texts(self, table: str, name: str) -> None:
        features = self._features(table)
        layer = self.layers.get(table)
        labeling = layer.labeling() if layer is not None else None
        if not features or labeling is None:
            return
        settings = labeling.settings()
        context = self._context(layer)
        content = self._prepared(settings.fieldName, context)
        place = self._prepared(settings.geometryGenerator, context) if settings.geometryGeneratorEnabled else None
        properties = settings.dataDefinedProperties()

        def value(key, feature) -> float:
            context.setFeature(feature)
            context.setGeometry(feature.geometry())
            return properties.valueAsDouble(key, context, 0.0)[0] if properties.isActive(key) else 0.0

        text_format = settings.format()
        size = self._metres(text_format.size(), text_format.sizeUnit())
        style = self.drawing.style(*FONTS[text_format.font().bold()])
        for feature in features:
            text = str(self._evaluate(content, context, feature) or "").strip()
            if not text:
                continue
            wrap = int(value(QgsPalLayerSettings.Property.AutoWrapLength, feature))
            if wrap > 0:
                text = QgsStringUtils.wordWrap(text, wrap, settings.useMaxLineLengthForAutoWrap)
            geometry = feature.geometry()
            if place is not None:  # yta
                points = self._evaluate(place, context, feature)
                spots = [((v.x(), v.y()), -value(QgsPalLayerSettings.Property.LabelRotation, feature), 5)
                         for v in points.vertices()] if points is not None else []
            elif layer.geometryType() == Qgis.GeometryType.Line:
                spots = self._beside_lines(feature, geometry, size)
            else:
                gap = self._metres(settings.dist, settings.distUnits)
                spots = [((v.x() + gap, v.y() + gap), 0.0, 7) for v in geometry.vertices()]
            if spots:
                target = self.drawing.layer(PREFIX + name, _rgb(text_format.color()))
            for point, rotation, attachment in spots:
                self.drawing.text(target, text, point, size * CAP_HEIGHT, style, rotation, attachment)

    @staticmethod
    def _beside_lines(feature: QgsFeature, geometry: QgsGeometry, size: float):
        """Texten till en egenskapslinje: där användaren flyttat den, annars intill linjens mitt och längs med den."""
        x, y = feature["label_x"], feature["label_y"]
        if x and y:
            return [((float(x), float(y)), 0.0, 5)]
        spots = []
        for line in _lines(geometry):
            (px, py), angle = line.at(line.length / 2)
            if not -90 < angle <= 90:  # aldrig upp och ned
                angle += 180 if angle <= -90 else -180
            normal = math.radians(angle + 90)
            spots.append(((px + size * math.cos(normal), py + size * math.sin(normal)), angle, 5))
        return spots

    # -- allt ---------------------------------------------------------------------------
    def run(self) -> Drawing:
        """I kartans ritordning, underifrån: i CAD ligger det som skrivs sist överst."""
        scale = self.per_mm * 1000
        self.fills("anvandning_yta", is_use=True)
        self.fills("egenskap_yta", is_use=False)
        self.outlines("anvandning_yta", symbology.use_outlines(self.style, self.layers, scale))
        self.outlines("egenskap_yta", symbology.property_outlines(self.style, self.layers, scale))
        for feature in self._features("detaljplan"):
            boundary = self.style.symbol("Planområdesgräns")
            symbology._tidy(boundary)
            rings = [_Line(ring) for rings in rings_of(feature.geometry()) for ring in rings]
            self.line_symbol("Planområdesgräns", boundary, rings)
        self.line_objects("egenskap_linje")
        self.point_objects("egenskap_punkt")
        self.texts("egenskap_yta", "Beteckning egenskap")
        self.texts("egenskap_linje", "Beteckning egenskap")
        self.texts("egenskap_punkt", "Beteckning egenskap")
        self.texts("anvandning_yta", "Beteckning användning")
        return self.drawing


def _dashes(line: _Line, pattern: list[float], offset: float) -> Iterator[list[Point]]:
    """Strecken i en streckad linje, med mönstrets början förskjuten ``offset``."""
    position = -(offset % sum(pattern))
    while position < line.length:
        for index, size in enumerate(pattern):
            start, end = max(position, 0.0), min(position + size, line.length)
            if index % 2 == 0 and end - start > 1e-6:
                yield line.between(start, end)
            position += size


def build(layers: dict[str, QgsVectorLayer], scale: float) -> Drawing:
    """Plankartan som en DXF-ritning. ``layers``: planens lager (tabellnamn -> lager), ``scale``: referensskalans nämnare.
    Kastar ``DxfError``."""
    crs = layers["detaljplan"].crs() if "detaljplan" in layers else None
    if crs is not None and crs.isValid() and crs.mapUnits() != Qgis.DistanceUnit.Meters:
        raise DxfError("Planens koordinatsystem är inte i meter.")
    return _Exporter(layers, scale).run()


def export(layers: dict[str, QgsVectorLayer], scale: float, path: Path) -> Drawing:
    """Skriver plankartan till ``path``. Kastar ``DxfError``."""
    drawing = build(layers, scale)
    try:
        drawing.save(Path(path))
    except OSError as exc:
        raise DxfError(f"Kunde inte skriva {Path(path).name}: {exc}") from exc
    return drawing
