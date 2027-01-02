"""Exporterar planområdesgränsen som en egen fil, till Lantmäteriets registrering av planen.

När en plan har fått laga kraft vill Lantmäteriet ha gränsen som Shape, DXF eller DWG. Filen ska bara innehålla gränsen, och
den ska heta DETALJPLANEGRÄNS (Lantmäteriets leveransinstruktion för digitala planleveranser, 2026-06-16).

  * **Shape:** planområdet som en yta, med namnet, planens namn och beteckning som attribut. Koordinatsystemet följer med i
    ``.prj``-filen.
  * **DXF:** en sluten polylinje för varje ring, på lagret DETALJPLANEGRÄNS. Formatet har ingen plats för koordinatsystemet.
"""
from __future__ import annotations

from pathlib import Path

from qgis.core import (QgsCoordinateReferenceSystem, QgsCoordinateTransformContext, QgsFeature, QgsField, QgsFields,
                       QgsGeometry, QgsPointXY, QgsVectorFileWriter, Qgis)
from qgis.PyQt.QtCore import QMetaType

from . import export_dxf
from .dxf import Drawing

NAME = "DETALJPLANEGRÄNS"
SHAPE, DXF = ".shp", ".dxf"
SHAPE_PARTS = (".shp", ".shx", ".dbf", ".prj", ".cpg")  # alla ska följa med när filen skickas
LINE_MM = 0.5
TEXT_BYTES = 254  # längsta texten i ett attribut i Shape


class BoundaryError(Exception):
    """Planområdesgränsen går inte att exportera."""


def files_of(path: Path) -> list[Path]:
    """Filerna som hör till exporten: en DXF, eller alla delar av en Shape."""
    path = Path(path)
    if path.suffix.lower() != SHAPE:
        return [path]
    return [part for part in (path.with_suffix(suffix) for suffix in SHAPE_PARTS) if part.exists()]


def export(geometry: QgsGeometry, crs: QgsCoordinateReferenceSystem, path: Path, name: str = "", label: str = "") -> list[Path]:
    """Skriver gränsen till ``path`` (.shp eller .dxf) och returnerar filerna. ``name`` och ``label``: planens namn och
    beteckning. Kastar ``BoundaryError``."""
    path = Path(path)
    parts = list(export_dxf.rings_of(geometry)) if geometry is not None and not geometry.isEmpty() else []
    if not parts:
        raise BoundaryError("Planområdet är inte ritat.")
    if path.suffix.lower() == DXF:
        _write_dxf(parts, path)
    elif path.suffix.lower() == SHAPE:
        _write_shape(parts, crs, path, name, label)
    else:
        raise BoundaryError("Välj Shape (.shp) eller DXF (.dxf).")
    return files_of(path)


def _write_dxf(parts: list, path: Path) -> None:
    drawing = Drawing()
    layer = drawing.layer(NAME, width_mm=LINE_MM)
    for rings in parts:
        for ring in rings:
            drawing.polyline(layer, ring[:-1], closed=True)
    try:
        drawing.save(path)
    except OSError as exc:
        raise BoundaryError(f"Kunde inte skriva {path.name}: {exc}") from exc


def _short(text: str) -> str:
    return (text or "").encode("utf-8")[:TEXT_BYTES].decode("utf-8", "ignore")


def _write_shape(parts: list, crs: QgsCoordinateReferenceSystem, path: Path, name: str, label: str) -> None:
    fields = QgsFields()
    for field in ("TYP", "PLANNAMN", "BETECKNING"):  # högst tio tecken i Shape
        fields.append(QgsField(field, QMetaType.Type.QString, len=TEXT_BYTES))
    options = QgsVectorFileWriter.SaveVectorOptions()
    options.driverName = "ESRI Shapefile"
    options.fileEncoding = "UTF-8"
    writer = QgsVectorFileWriter.create(str(path), fields, Qgis.WkbType.MultiPolygon, crs, QgsCoordinateTransformContext(),
                                        options)
    try:
        if writer.hasError() != QgsVectorFileWriter.WriterError.NoError:
            raise BoundaryError(f"Kunde inte skriva {path.name}: {writer.errorMessage()}")
        feature = QgsFeature(fields)
        feature.setAttributes([NAME, _short(name), _short(label)])
        feature.setGeometry(QgsGeometry.fromMultiPolygonXY(
            [[[QgsPointXY(x, y) for x, y in ring] for ring in rings] for rings in parts]))
        if not writer.addFeature(feature):
            raise BoundaryError(f"Kunde inte skriva {path.name}: {writer.errorMessage()}")
    finally:
        del writer  # skriver klart och stänger filerna
