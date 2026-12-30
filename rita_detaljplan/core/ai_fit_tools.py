"""AI-assistentens verktyg för att passa in en plankarta ur en pdf eller en inskannad bild på sin plats i QGIS.

AI:n läser av några passpunkter. Pluginet räknar (se ``core.pdf_fit``), säger hur stort felet är i varje punkt, finjusterar mot
gränserna i ett lager och lägger kartan under planen. Därefter kan ytor ritas med läget på pdf-sidan i stället för koordinater, så
att AI:n inte behöver räkna själv."""
from __future__ import annotations

import math
import re
import tempfile
from pathlib import Path
from typing import Callable, Optional

from qgis.core import (Qgis, QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsCsException, QgsFeatureRequest, QgsGeometry, QgsPointXY,
                       QgsRasterLayer, QgsRectangle, QgsVectorLayer)
from qgis.PyQt.QtCore import QPointF, Qt
from qgis.PyQt.QtGui import QColor, QImage, QPainter, QPen, QPolygonF
from qgis.PyQt.QtWidgets import QApplication

from . import pdf_page
from .ai_window_tools import ToolError

_NUMBER, _YES = {"type": "number"}, {"type": "string", "enum": ["ja"]}
FIT_TOOL = {
    "name": "passa_in_karta",
    "description": "Passar in en plankarta ur en pdf eller inskannad bild på sin plats i QGIS. Pluginet räknar ut skala, vridning och felet i "
                   "varje passpunkt. Med lager finjusteras kartan automatiskt mot lagrets linjer, och det är nästan alltid mycket bättre än "
                   "passpunkterna ensamma. Kartan läggs som bakgrund under planen. Därefter kan rita, andra_form och dela ta punkter i procent av "
                   "sidan (i_pdf), och visa_pdf kan rita lagrets linjer ovanpå kartan (linjer).",
    "input_schema": {"type": "object", "properties": {
        "punkter": {"type": "array", "description": "Minst 3, helst 5 till 8, passpunkter runt hela kartan. Utelämna dem för att bara finjustera en "
                                                    "inpassning som redan finns.",
                    "items": {"type": "object", "properties": {
                        "sida_x": {**_NUMBER, "description": "Procent av sidans bredd från vänster, som i visa_pdf, med två decimaler."},
                        "sida_y": {**_NUMBER, "description": "Procent av sidans höjd uppifrån, med två decimaler."},
                        "ost": {**_NUMBER, "description": "Koordinaten österut i meter. På äldre kartor heter den ofta y."},
                        "norr": {**_NUMBER, "description": "Koordinaten norrut i meter. På äldre kartor heter den ofta x."},
                        "namn": {"type": "string", "description": "Vad punkten är, t.ex. \"nordöstra hörnet av 1:19\"."}},
                        "required": ["sida_x", "sida_y", "ost", "norr"], "additionalProperties": False}},
        "epsg": {**_NUMBER, "description": "Koordinatsystemet för ost och norr, om det inte är planens, t.ex. 3021 för RT 90 2,5 gon V."},
        "lager": {"type": "array", "items": {"type": "string"},
                  "description": "Id från las_lager för vektorlager med linjer som också finns på kartan: först fastighetsgränser."},
        "fil": {"type": "string", "description": "Namnet på en fil som visats med visa_pdf. Utelämna den för den senaste."},
        "sida": {**_NUMBER, "description": "Sidans nummer, 1 om inget anges."}},
        "required": [], "additionalProperties": False}}
IN_PDF = {**_YES, "description": "ja: koordinater är [x, y] i procent av pdf-sidan, som i visa_pdf, med två decimaler. Kräver att kartan är "
                                 "inpassad med passa_in_karta."}
SNAP_TO = {"type": "string", "description": "Id från las_lager för ett lager, t.ex. fastighetsgränser. Punkter som ligger intill lagrets brytpunkter "
                                            "eller linjer läggs exakt på dem."}
PLACED = "detaljplan_ngp/inpassad_karta"  # märker bakgrunden, så att en ny inpassning ersätter den gamla
FAR = 50_000  # m: så långt från planen är koordinaterna säkert fel
MAX_LINES = 20_000
SNAP_MM = 1.0  # så långt på kartan får en punkt flyttas till en gräns
RASTER_DOT = 0.0127  # cm, 200 punkter per tum


def _metres(value: float) -> str:
    return f"{value:.2f}".replace(".", ",") + " m"


class FitTools:
    """Del av ``ai_tools.PlanTools``."""

    @property
    def fits(self) -> dict[tuple[str, int], dict]:
        """Per fil och sida: inpassningen, planens koordinatsystem och lagren den finjusterades mot."""
        return self.__dict__.setdefault("_fits", {})

    def _sheet(self, fil: str, sida: float) -> tuple[str, int]:
        path = (self.pdf_files.get(fil) or (fil if fil in self.pdf_files.values() else "")) if fil else self.pdf_path
        if not path or not Path(path).is_file():
            raise ToolError("Visa kartan med visa_pdf först" + (f": {fil} är inte vald." if fil else "."))
        try:
            pages = pdf_page.page_count(path)
        except pdf_page.PdfError as exc:
            raise ToolError(str(exc)) from exc
        if sida != int(sida) or not 1 <= sida <= pages:
            raise ToolError(f"{Path(path).name} har {pages} {'sida' if pages == 1 else 'sidor'}.")
        return path, int(sida)

    def _plan_crs(self) -> QgsCoordinateReferenceSystem:
        layer = self.controller.layer("detaljplan")
        if layer is None:
            raise ToolError("Ingen detaljplan är öppen.")
        return layer.crs()

    def _passa_in_karta(self, punkter: Optional[list] = None, epsg: Optional[float] = None, lager: Optional[list] = None, fil: str = "",
                        sida: float = 1) -> Callable[[], str]:
        try:
            from . import pdf_fit  # behöver numpy, som bara används här
        except ImportError as exc:
            raise ToolError("Inpassningen behöver numpy, som saknas i den här installationen av QGIS.") from exc
        crs = self._plan_crs()
        path, page = self._sheet(fil, sida)
        layers = [self._line_layer(reference) for reference in lager or []]
        lines, known = [], self.fits.get((path, page))
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            wide, high = pdf_page.size(path, page)
            if punkter:
                sheet, ground = self._pairs(punkter, epsg, crs, wide, high)
                fit = pdf_fit.from_points(sheet, ground)
                large = pdf_fit.enlargement(fit.scale, max(wide, high))
                if large > 1:  # räkna i kartans verkliga centimeter
                    wide, high = wide / large, high / large
                    sheet = [(x / large, y / large) for x, y in sheet]
                    fit = pdf_fit.from_points(sheet, ground)
                self._near(fit, crs, wide, high)
                lines += self._point_lines(punkter, fit, pdf_fit.suspect(sheet, ground))
            elif known is None or known["crs"] != crs:
                raise ToolError("Ange passpunkter: kartan är inte inpassad än.")
            elif not layers:
                raise ToolError("Ange punkter, lager eller båda.")
            else:
                fit, large, (wide, high) = known["fit"], known["large"], known["size"]
            refined = False
            if layers:
                reference = self._reference(layers, fit, crs, wide, high)
                try:
                    if not reference:
                        raise pdf_fit.FitError("Lagret har inga linjer där kartan ligger.")
                    grey, dot = pdf_page.grey(path, page, pdf_fit.DOT * large)
                    better = pdf_fit.refine(fit, grey, dot / large, reference)
                    corners = [(wide * x, high * y) for x in (0.2, 0.8) for y in (0.2, 0.8)]
                    moved = max(math.dist(a, b) for a, b in zip(fit.to_map(corners), better.to_map(corners)))
                    fit, refined = better, True
                    names = ", ".join(layer.name() for layer in layers)
                    lines.append(f"Finjusterad mot {names}: {fit.share:.0%} av linjerna ligger på ett streck på kartan, med ett fel på ungefär "
                                 f"{_metres(fit.typical)}. Kartan flyttades högst {_metres(moved)}.")
                    if fit.partly:
                        lines.append("Många gränser har ändrats sedan kartan ritades. Läget bygger på dem som finns kvar och på passpunkterna, och är "
                                     "osäkrare där gränserna är nya. Säg det till användaren, och kontrollera kartan även där.")
                except pdf_fit.FitError as exc:
                    lines.append(f"FINJUSTERINGEN GICK INTE: {exc} Kartan ligger kvar efter passpunkterna. Kontrollera dem i förstorade delar, "
                                 "eller välj ett annat lager.")
            state = {"fit": fit, "crs": crs, "layers": [layer.id() for layer in layers] or (known or {}).get("layers", []), "refined": refined,
                     "size": (wide, high), "large": large}
            name = self._show_placed(path, page, fit, crs, large)
        except (pdf_fit.FitError, pdf_page.PdfError) as exc:
            raise ToolError(str(exc)) from exc
        finally:
            QApplication.restoreOverrideCursor()
        self.fits[path, page] = state
        self.did = f"Passade in {Path(path).name}"
        turned = f"{abs(fit.turned):.1f} grader {'moturs' if fit.turned < 0 else 'medurs'}".replace(".", ",")
        lines.insert(0, f"Kartan är inpassad och ligger som {name} under planen. Skala på sidan 1:{fit.scale:.0f}, norr är vriden {turned} "
                        "från sidans överkant. Stämmer inte skalan med den som står på kartan är sidan förminskad, eller så är en passpunkt fel.")
        if large > 1:
            lines.append("Filen är sparad med fel upplösning, så sidan är större än papperskartan. Det är inräknat i skalan.")
        if not refined:
            lines.append("Finjustera med lager om projektet har fastighetsgränser." if not layers else "")
        lines.append("Kontrollera nu med visa_pdf och linjer \"ja\", i minst två förstorade delar långt från varandra, innan du ritar.")
        return lambda: "\n".join(line for line in lines if line)

    # -- passpunkterna ---------------------------------------------------------------------------
    @staticmethod
    def _pairs(punkter: list, epsg: Optional[float], crs, wide: float, high: float) -> tuple[list, list]:
        transform = None
        if epsg is not None:
            other = QgsCoordinateReferenceSystem(f"EPSG:{int(epsg)}")
            if epsg != int(epsg) or not other.isValid() or other.isGeographic():
                raise ToolError("epsg ska vara ett koordinatsystem i meter, till exempel 3021 för RT 90 2,5 gon V.")
            transform = QgsCoordinateTransform(other, crs, QgsCoordinateTransform().context())
        sheet, ground = [], []
        for place, data in enumerate(punkter, 1):
            keys = ("sida_x", "sida_y", "ost", "norr")
            if (not isinstance(data, dict) or set(data) - {*keys, "namn"}
                    or not all(isinstance(data.get(k), (int, float)) and not isinstance(data[k], bool) and math.isfinite(data[k]) for k in keys)):
                raise ToolError(f"Passpunkt {place} ska ha sida_x, sida_y, ost och norr.")
            if not (0 <= data["sida_x"] <= 100 and 0 <= data["sida_y"] <= 100):
                raise ToolError(f"Passpunkt {place}: sida_x och sida_y är procent av sidan, 0 till 100.")
            point = QgsPointXY(data["ost"], data["norr"])
            if transform is not None:
                try:
                    point = transform.transform(point)
                except QgsCsException as exc:
                    raise ToolError(f"Passpunkt {place} går inte att räkna om. Är ost och norr omkastade?") from exc
            sheet.append((data["sida_x"] / 100 * wide, data["sida_y"] / 100 * high))
            ground.append((point.x(), point.y()))
        return sheet, ground

    def _near(self, fit, crs, wide: float, high: float) -> None:
        """Koordinaterna ska hamna vid planen, eller vid lagren i projektet om inget är ritat."""
        middle = QgsPointXY(*fit.to_map([(wide / 2, high / 2)])[0])
        boxes = []
        plan = self.controller.layer("detaljplan")
        if plan.featureCount():
            boxes = [plan.extent()]
        for layer in self._layers().values() if not boxes else ():
            if isinstance(layer, QgsVectorLayer) and layer.isSpatial() and layer.featureCount() and not layer.extent().isEmpty():
                try:
                    boxes.append(QgsCoordinateTransform(layer.crs(), crs, self.controller.project).transformBoundingBox(layer.extent()))
                except QgsCsException:
                    continue
        if boxes and min(QgsRectangle(box).distance(middle) for box in boxes) > FAR:
            raise ToolError("Kartan hamnar långt från planen och projektets lager. Kontrollera att ost och norr inte är omkastade, att inga siffror "
                            "saknas i koordinaterna och att epsg är kartans koordinatsystem.")

    @staticmethod
    def _point_lines(punkter: list, fit, wrong: Optional[int]) -> list[str]:
        lines = []
        if fit.affine:
            lines.append("Papperet har krympt olika åt olika håll. Det är inräknat.")
        for place, (data, error) in enumerate(zip(punkter, fit.errors), 1):
            lines.append(f"Passpunkt {place}{' ' + str(data['namn'])[:60] if data.get('namn') else ''}: fel {_metres(error)}")
        if len(punkter) < 3:
            lines.append("Med två passpunkter syns inte felen. Lägg till fler.")
        else:
            on_map = f"{fit.typical / fit.scale * 1000:.1f}".replace(".", ",")
            lines.append(f"Väntat fel mellan passpunkterna: ungefär {_metres(fit.typical)}, {on_map} mm på kartan.")
        if wrong is not None:
            lines.append(f"PASSPUNKT {wrong + 1} STÄMMER INTE med de andra. Läs den igen, eller ta bort den: gränsen kan ha ändrats sedan kartan ritades.")
        elif len(punkter) > 2 and fit.typical / fit.scale * 1000 > 1.5:
            lines.append("Felet är stort. Läs passpunkterna igen i förstorade delar.")
        return lines

    # -- lagret ----------------------------------------------------------------------------------
    def _line_layer(self, reference: object) -> QgsVectorLayer:
        layer = self._layers().get(str(reference))
        if not isinstance(layer, QgsVectorLayer) or not layer.isValid() or layer.geometryType() not in (
                Qgis.GeometryType.Line, Qgis.GeometryType.Polygon):
            raise ToolError("lager ska vara ett vektorlager med linjer eller ytor. Lista lagren med las_lager.")
        return layer

    def _reference(self, layers: list, fit, crs, wide: float, high: float) -> list[list[tuple[float, float]]]:
        """Lagrens linjer inom kartans sida, i planens koordinatsystem. En gräns som två fastigheter delar tas med en gång."""
        corners = fit.to_map([(0, 0), (wide, 0), (0, high), (wide, high)])
        box = QgsRectangle(*corners.min(axis=0), *corners.max(axis=0))
        found: dict[tuple, list] = {}
        for layer in layers:
            for geometry in self._near_features(layer, box, crs):
                for start, end in self._pieces(geometry):
                    found.setdefault(tuple(sorted((tuple(round(v, 1) for v in start), tuple(round(v, 1) for v in end)))), [start, end])
                if len(found) > MAX_LINES:
                    raise ToolError("Lagret har för många linjer här. Välj ett lager med bara fastighetsgränser.")
        return list(found.values())

    def _near_features(self, layer: QgsVectorLayer, box: QgsRectangle, crs):
        transform = QgsCoordinateTransform(layer.crs(), crs, self.controller.project)
        try:
            inside = transform.transformBoundingBox(box, Qgis.TransformDirection.Reverse)
        except QgsCsException as exc:
            raise ToolError(f"Koordinatsystemet i {layer.name()} går inte att räkna om till planens.") from exc
        for feature in layer.getFeatures(QgsFeatureRequest().setFilterRect(inside)):
            geometry = QgsGeometry(feature.geometry())
            try:
                if not geometry.isNull() and geometry.transform(transform) == 0:
                    yield geometry
            except QgsCsException:
                continue

    @staticmethod
    def _pieces(geometry: QgsGeometry):
        for part in geometry.asGeometryCollection():
            part.convertToStraightSegment()
            if part.type() == Qgis.GeometryType.Polygon:
                chains = part.asPolygon()
            elif part.type() == Qgis.GeometryType.Line:
                chains = [part.asPolyline()]
            else:
                continue
            for chain in chains:
                for start, end in zip(chain, chain[1:]):
                    yield (start.x(), start.y()), (end.x(), end.y())

    # -- bakgrunden ------------------------------------------------------------------------------
    def _show_placed(self, path: str, page: int, fit, crs, large: float) -> str:
        """Lägger kartan underst i lagerlistan. Den förra inpassningen av samma sida tas bort."""
        project = self.controller.project
        key = f"{Path(path).name}|{page}"
        stem = re.sub(r"[^\w\-]+", "_", Path(path).stem)[:60] + (f"_sida{page}" if page > 1 else "") + "_inpassad"
        old = [(layer.id(), layer.source()) for layer in project.mapLayers().values() if layer.customProperty(PLACED) == key]
        project.removeMapLayers([layer_id for layer_id, _ in old])
        folder = Path(project.homePath()) if project.homePath() else Path(tempfile.gettempdir())
        for _, source in old:  # bara filer som pluginet självt har skapat
            try:
                if Path(source).name.startswith(stem) and Path(source).suffix == ".tif":
                    Path(source).unlink(missing_ok=True)
            except OSError:
                pass  # QGIS håller filen: då får den nya ett annat namn
        target, number = folder / f"{stem}.tif", 2
        while target.exists():
            target, number = folder / f"{stem}_{number}.tif", number + 1
        matrix = fit.matrix.copy()
        matrix[:, :2] /= large  # sidans centimeter
        try:
            pdf_page.save_placed(path, page, RASTER_DOT * large, matrix, crs.toWkt(), str(target))
        except RuntimeError as exc:
            raise ToolError(f"Kartan gick inte att spara i {folder}: {exc}") from exc
        layer = QgsRasterLayer(str(target), target.stem)
        if not layer.isValid():
            raise ToolError(f"Kartan gick inte att visa: {target}")
        layer.setCrs(crs)
        layer.setCustomProperty(PLACED, key)
        project.addMapLayer(layer, False)
        project.layerTreeRoot().insertLayer(-1, layer)
        return target.stem

    # -- linjerna ovanpå kartan ------------------------------------------------------------------
    def _overlay(self, path: str, page: int, part: list) -> Callable[[QImage], None]:
        """Ritar lagrets linjer (röda) och det som är ritat i planen (blått) på delen av sidan."""
        state = self._fit_of(path, page)
        fit, crs, (wide, high) = state["fit"], state["crs"], state["size"]
        left, top, right, bottom = (part[0] / 100 * wide, part[1] / 100 * high, part[2] / 100 * wide, part[3] / 100 * high)
        corners = fit.to_map([(left, top), (right, top), (left, bottom), (right, bottom)])
        box = QgsRectangle(*corners.min(axis=0), *corners.max(axis=0))
        reference = [layer for layer in (self._layers().get(i) for i in state["layers"]) if isinstance(layer, QgsVectorLayer)]
        plan = [layer for layer in (self.controller.layer(t) for t in ("egenskap_yta", "anvandning_yta", "detaljplan")) if layer is not None]

        def draw(image: QImage) -> None:
            painter = QPainter(image)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            try:
                for layers, color in ((plan, QColor(0, 90, 255)), (reference, QColor(255, 0, 0))):
                    painter.setPen(QPen(color, 1.6))
                    for layer in layers:
                        for geometry in self._near_features(layer, box, crs):
                            for piece in self._pieces(geometry):
                                ends = [QPointF((u - left) / (right - left) * image.width(), (v - top) / (bottom - top) * image.height())
                                        for u, v in fit.to_sheet(piece)]
                                painter.drawPolyline(QPolygonF(ends))
            finally:
                painter.end()
        return draw

    def _fit_of(self, path: str, page: int) -> dict:
        state = self.fits.get((path, page))
        if state is None or state["crs"] != self._plan_crs():
            raise ToolError("Kartan är inte inpassad än. Använd passa_in_karta.")
        return state

    # -- punkter ur kartan -----------------------------------------------------------------------
    def _placed_points(self, koordinater: list, i_pdf: str = "", fast_vid: str = "") -> list[QgsPointXY]:
        points = self._points(koordinater)
        reach = 1.0
        if i_pdf:
            state = next((s for (path, page), s in self.fits.items() if (path, page) == (self.pdf_path, self.pdf_shown)), None)
            if state is None:
                raise ToolError("Sidan som visades senast med visa_pdf är inte inpassad. Använd passa_in_karta, eller visa rätt sida.")
            if state["crs"] != self._plan_crs():
                raise ToolError("Kartan är inpassad i en annan plan. Passa in den igen.")
            if any(not (0 <= p.x() <= 100 and 0 <= p.y() <= 100) for p in points):
                raise ToolError("Med i_pdf är koordinaterna procent av sidan, 0 till 100.")
            wide, high = state["size"]
            placed = state["fit"].to_map([(p.x() / 100 * wide, p.y() / 100 * high) for p in points])
            points = [QgsPointXY(x, y) for x, y in placed]
            reach = min(max(state["fit"].scale / 1000 * SNAP_MM, 0.5), 2.0)
        return self._on_borders(points, self._line_layer(fast_vid), reach) if fast_vid else points

    def _on_borders(self, points: list[QgsPointXY], layer: QgsVectorLayer, reach: float) -> list[QgsPointXY]:
        box = QgsRectangle(min(p.x() for p in points), min(p.y() for p in points), max(p.x() for p in points), max(p.y() for p in points))
        box.grow(reach)
        borders = list(self._near_features(layer, box, self._plan_crs()))
        result, longest, loose = [], 0.0, []
        for number, point in enumerate(points, 1):
            corner = min((g.closestVertex(point) for g in borders), key=lambda hit: hit[4], default=None)
            side = min((g.closestSegmentWithContext(point) for g in borders), key=lambda hit: hit[0], default=None)
            if corner is not None and 0 <= corner[4] <= reach ** 2:
                target = QgsPointXY(corner[0])
            elif side is not None and 0 <= side[0] <= reach ** 2:
                target = QgsPointXY(side[1])
            else:
                target = point
                loose.append(str(number))
            longest = max(longest, point.distance(target))
            result.append(target)
        note = f"{len(points) - len(loose)} av {len(points)} punkter lades på {layer.name()}, högst {_metres(longest)} bort."
        if loose:
            note += f" Punkt {', '.join(loose[:30])} har ingen gräns inom {_metres(reach)} och ligger där du satte den."
        self._notes.append(note)
        return result
