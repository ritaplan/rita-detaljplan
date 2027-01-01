"""Ytor av linjer som sluter sig, för importen av ritningar från CAD (se ``core.importer``).

I en CAD-ritning är en yta ofta bara sin gräns: en sluten polylinje, eller flera linjer som möts. Här blir

  * varje sluten linje en yta med sin egen kontur, också när en annan sluten linje ligger inuti den;
  * de ytor som linjerna bildar tillsammans egna ytor, när minst en del av gränsen är en öppen linje.

En linje som helt och hållet är gräns till ytorna behövs inte längre som linje. Alla andra blir kvar. Linjer som inte möts
på en millimeter när sluter ingen yta: pluginet gissar inte vad som var menat."""
from __future__ import annotations

from typing import Iterable

from qgis.core import Qgis, QgsGeometry, QgsGeometryParameters

GRID = 0.001  # meter: så nära måste linjerna mötas, och så noga levereras planen
NEAR = 2 * GRID  # en gräns som har avrundats till rutnätet ligger så här nära den ursprungliga linjen
SAME_AREA = 0.001  # andel av ytan som får skilja när två ytor räknas som samma


def _area_of(line: QgsGeometry) -> QgsGeometry | None:
    """Ytan innanför en sluten linje, eller None om linjen är öppen, korsar sig själv eller saknar yta."""
    points = line.asPolyline()
    if len(points) < 4 or points[0].distance(points[-1]) > GRID:
        return None
    points[-1] = points[0]
    area = QgsGeometry.fromPolygonXY([points])
    return area if area.area() > GRID and area.isGeosValid() else None


def _prepared(lines: list[QgsGeometry]):
    """(geometrin, motorn) för att fråga vilka linjer som ligger på ``lines``. Geometrin måste leva så länge som motorn."""
    zone = QgsGeometry.unaryUnion(lines).buffer(NEAR, 4)
    engine = QgsGeometry.createGeometryEngine(zone.constGet())
    engine.prepareGeometry()
    return zone, engine


def _same(first: QgsGeometry, second: QgsGeometry) -> bool:
    if not first.boundingBox().intersects(second.boundingBox()):
        return False
    return first.symDifference(second).area() <= SAME_AREA * max(first.area(), second.area())


def _boundary(area: QgsGeometry) -> QgsGeometry:
    return QgsGeometry(area.constGet().boundary())


def areas_from_lines(lines: Iterable[QgsGeometry], known: Iterable[QgsGeometry] = ()
                     ) -> tuple[list[QgsGeometry], list[QgsGeometry]]:
    """(ytorna som linjerna bildar, linjerna som blir kvar). ``known`` är ytor som redan finns, till exempel
    skrafferingar: en likadan yta görs inte en gång till."""
    parts = [part for line in lines for part in line.asGeometryCollection() if part.type() == Qgis.GeometryType.Line]
    areas, closed, open_lines = [], [], []
    for part in parts:
        area = _area_of(part)
        if area is None:
            open_lines.append(part)
        else:
            areas.append(area)
            closed.append(part)
    if open_lines:
        faces = _faces(parts, closed)
        if faces:
            _zone, engine = _prepared([_boundary(face) for face in faces])
            open_lines = [line for line in open_lines if not engine.contains(line.constGet())]
            areas += faces
    found: list[QgsGeometry] = []
    known = list(known)
    for area in areas:
        if not any(_same(area, other) for other in (*known, *found)):
            found.append(area)
    return found, open_lines


def _faces(lines: list[QgsGeometry], closed: list[QgsGeometry]) -> list[QgsGeometry]:
    """Ytorna som linjerna bildar tillsammans, utom dem som bara har slutna linjer till gräns."""
    parameters = QgsGeometryParameters()
    parameters.setGridSize(GRID)
    network = QgsGeometry.unaryUnion(lines, parameters)
    if network.isNull() or network.isEmpty():
        return []
    faces = [face for face in QgsGeometry.polygonize([network]).asGeometryCollection()
             if face.type() == Qgis.GeometryType.Polygon and face.area() > GRID]
    if closed and faces:
        _zone, engine = _prepared(closed)
        boundaries = [_boundary(face) for face in faces]  # måste leva medan motorn läser dem
        faces = [face for face, line in zip(faces, boundaries) if not engine.contains(line.constGet())]
    return faces
