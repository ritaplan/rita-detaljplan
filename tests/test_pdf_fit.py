"""Inpassningen av en plankarta: passpunkter, finjustering mot fastighetsgränser, och att rita efter kartan."""
import math
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np  # noqa: E402

from test_ai_assistant import AiCase  # noqa: E402

from qgis.core import QgsFeature, QgsGeometry, QgsPointXY, QgsRectangle, QgsVectorLayer  # noqa: E402
from qgis.PyQt.QtCore import QPointF  # noqa: E402
from qgis.PyQt.QtGui import QColor, QImage, QPainter, QPen  # noqa: E402
from rita_detaljplan.core import pdf_fit, pdf_page  # noqa: E402
from rita_detaljplan.core.ai_fit_tools import PLACED  # noqa: E402
from rita_detaljplan.core.ai_tools import ToolError  # noqa: E402

EAST, NORTH = 150000.0, 6580000.0
TURN = math.radians(3)  # kartans norr är vriden mot sidan
WIDE, HIGH = 3000, 2100  # bildpunkter, 300 per tum: 25,4 x 17,8 cm


def to_page(x, y):
    """Meter -> bildpunkter. Skala 1:1000, planen mitt på sidan."""
    east, north = x - EAST - 60, y - NORTH - 40
    u, v = east * math.cos(TURN) - north * math.sin(TURN), -(east * math.sin(TURN) + north * math.cos(TURN))
    dots = 300 / 2.54 / 10  # per meter i skala 1:1000
    return WIDE / 2 + u * dots, HIGH / 2 + v * dots


def parcels():
    """Tomter av olika storlek på två sidor om en gata: inget läge liknar ett annat."""
    lines, east, widths = [], 0.0, (18, 25, 21, 30, 17)
    for width in widths:
        for south, north in ((0, 33), (43, 80)):
            corners = [(east, south), (east + width, south), (east + width, north), (east, north), (east, south)]
            lines += [[(EAST + x, NORTH + y) for x, y in pair] for pair in zip(corners, corners[1:])]
        east += width
    return lines


def percent(x, y, off=(0, 0)):
    u, v = to_page(x, y)
    return [round(100 * (u + off[0]) / WIDE, 2), round(100 * (v + off[1]) / HIGH, 2)]


def draw_map(path):
    image = QImage(WIDE, HIGH, QImage.Format.Format_RGB888)
    image.fill(QColor(238, 226, 200))  # gulnat papper
    painter = QPainter(image)
    painter.fillRect(300, 200, 1200, 1500, QColor(225, 200, 110))
    painter.setPen(QPen(QColor(40, 40, 40), 4))
    for start, end in parcels():
        painter.drawLine(QPointF(*to_page(*start)), QPointF(*to_page(*end)))
    painter.setPen(QPen(QColor(60, 60, 60), 3))
    for n in range(14):  # nivåkurvor och hus som inte finns i lagret
        painter.drawArc(200 + 170 * n, 300 + 60 * (n % 5), 420, 260, 16 * 20 * n, 16 * 130)
        painter.drawRect(420 + 150 * n, 520 + 700 * (n % 2), 70, 50)
    painter.end()
    assert image.save(path)


CORNERS = [(EAST, NORTH), (EAST + 111, NORTH), (EAST + 111, NORTH + 80), (EAST, NORTH + 80), (EAST + 43, NORTH + 33)]


class FitCase(AiCase):
    def setUp(self):
        super().setUp()
        self.folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.folder.cleanup)
        self.path = str(Path(self.folder.name) / "Plankarta 59.png")
        draw_map(self.path)
        self.project = self.controller.project
        self.project.setFileName(str(Path(self.folder.name) / "plan.qgz"))
        self.addCleanup(self.project.setFileName, "")
        self.layer = self.lines(parcels())
        self.addCleanup(lambda: self.project.removeMapLayers([i for i, la in self.project.mapLayers().items() if la.customProperty(PLACED)]))
        self.run_tool("visa_pdf", fil=self.path)

    def lines(self, chains, name="Gränser"):
        crs = self.layers["detaljplan"].crs().authid()
        layer = QgsVectorLayer(f"LineString?crs={crs}&field=beteckning:string", name, "memory")
        features = []
        for number, chain in enumerate(chains, 1):
            feature = QgsFeature(layer.fields())
            feature.setGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(*p) for p in chain]))
            feature["beteckning"] = f"Kvarn 1:{number}"
            features.append(feature)
        layer.dataProvider().addFeatures(features)
        self.project.addMapLayer(layer)
        self.addCleanup(self.project.removeMapLayer, layer.id())
        return layer

    def points(self, *offsets):
        """Passpunkter, avlästa så här många bildpunkter fel. 12 bildpunkter är en meter."""
        offsets = offsets or ((0, 0),) * len(CORNERS)
        return [{"sida_x": percent(*c, off)[0], "sida_y": percent(*c, off)[1], "ost": c[0], "norr": c[1]} for c, off in zip(CORNERS, offsets)]

    def miss(self):
        """Största felet i meter i hörnen."""
        state = next(iter(self.tools.fits.values()))
        wide, high = state["size"]
        return max(math.dist(state["fit"].to_map([(u / WIDE * wide, v / HIGH * high)])[0], c) for c in CORNERS for u, v in [to_page(*c)])


SLOPPY = ((25, 14), (-20, 22), (18, -25), (24, 20), (-12, 26))


class ToolTests(FitCase):
    def test_points_give_scale_turn_and_a_background_under_the_plan(self):
        answer = self.run_tool("passa_in_karta", punkter=self.points())
        self.assertRegex(answer, r"Skala på sidan 1:(1000|999|1001)")
        self.assertIn("norr är vriden 3,0 grader moturs", answer)
        self.assertLess(self.miss(), 0.05)
        placed = [la for la in self.project.mapLayers().values() if la.customProperty(PLACED)]
        self.assertEqual([la.name() for la in placed], ["Plankarta_59_inpassad"])
        self.assertTrue(placed[0].extent().contains(QgsPointXY(*CORNERS[0])))
        self.assertEqual(self.project.layerTreeRoot().children()[-1].layerId(), placed[0].id())

    def test_the_lines_correct_points_that_were_read_two_metres_wrong(self):
        self.run_tool("passa_in_karta", punkter=self.points(*SLOPPY))
        before = self.miss()
        answer = self.run_tool("passa_in_karta", lager=[self.layer.id()])
        self.assertIn("Finjusterad mot Gränser", answer)
        self.assertGreater(before, 1.0)
        self.assertLess(self.miss(), 0.15)
        # den förra bakgrunden ersattes
        self.assertEqual(sum(bool(la.customProperty(PLACED)) for la in self.project.mapLayers().values()), 1)
        self.assertEqual(len(list(Path(self.folder.name).glob("*.tif"))), 1)

    def test_a_layer_that_does_not_match_leaves_the_points_in_charge(self):
        other = [[(EAST + 7 + 9.3 * n, NORTH + 3 + 5 * (n % 3)), (EAST + 20 + 9.3 * n, NORTH + 60 - 4 * n)] for n in range(10)]
        answer = self.run_tool("passa_in_karta", punkter=self.points(), lager=[self.lines(other, "Annat").id()])
        self.assertIn("FINJUSTERINGEN GICK INTE", answer)
        self.assertLess(self.miss(), 0.05)

    def test_new_borders_in_a_part_of_the_map_are_left_out(self):
        kept = [pair for pair in parcels() if max(x for x, _ in pair) <= EAST + 64]
        new = [[(EAST + 70 + 13 * n + 4 * m, NORTH - 30 + 23 * m), (EAST + 79 + 13 * n + 4 * m, NORTH - 12 + 23 * m)] for n in range(6) for m in range(6)]
        new += [[(EAST - 60 + 11 * n, NORTH + 95 + 6 * m), (EAST - 50 + 11 * n, NORTH + 99 + 6 * m)] for n in range(8) for m in range(3)]
        layer = self.lines(kept + new)
        answer = self.run_tool("passa_in_karta", punkter=self.points((6, 5), (-4, 7), (7, -3), (3, 6), (-5, 4)), lager=[layer.id()])
        self.assertIn("Många gränser har ändrats", answer)
        self.assertLess(self.miss(), 0.5)

    def test_a_scan_with_the_wrong_resolution_is_measured_as_the_paper_map(self):
        smaller = mock.patch.object(pdf_page, "SCAN_DPI", 72)  # sidan blir 106 cm i stället för 25
        smaller.start()
        self.addCleanup(smaller.stop)
        answer = self.run_tool("passa_in_karta", punkter=self.points(*SLOPPY), lager=[self.layer.id()])
        self.assertIn("fel upplösning", answer)
        self.assertRegex(answer, r"Skala på sidan 1:(100\d|99\d)")
        self.assertIn("Finjusterad mot Gränser", answer)
        self.assertLess(self.miss(), 0.15)
        placed = next(la for la in self.project.mapLayers().values() if la.customProperty(PLACED))
        self.assertAlmostEqual(placed.extent().width(), 263, delta=3)
        self.assertIn("Finjusterad", self.run_tool("passa_in_karta", lager=[self.layer.id()]))
        self.assertLess(self.miss(), 0.15)

    def test_borders_outside_the_points_do_not_stop_the_fit(self):
        lines, chance = parcels(), np.random.default_rng(3)
        for _ in range(4000):
            x, y = chance.uniform(-65, 185), chance.uniform(-45, 125)
            if not (-20 < x < 131 and -20 < y < 100):
                lines.append([(EAST + x, NORTH + y), (EAST + x + chance.uniform(-6, 6), NORTH + y + chance.uniform(-6, 6))])
        answer = self.run_tool("passa_in_karta", punkter=self.points((9, 5), (-8, 9), (7, -9), (9, 6), (-5, 9)), lager=[self.lines(lines).id()])
        self.assertNotIn("Många gränser har ändrats", answer)
        self.assertTrue(next(iter(self.tools.fits.values()))["refined"])
        self.assertLess(self.miss(), 0.3)

    def test_a_fit_that_shrinks_the_map_is_refused(self):
        def shrunk(sheet, start):
            return start * 0.5, False, 0.95, np.ones(len(sheet.design), bool)
        with mock.patch.object(pdf_fit, "_unchanged", shrunk):
            answer = self.run_tool("passa_in_karta", punkter=self.points(), lager=[self.layer.id()])
        self.assertIn("helt annan skala", answer)
        self.assertLess(self.miss(), 0.05)

    def test_a_point_that_is_wrong_is_named(self):
        points = self.points()
        points[1]["ost"] += 14
        self.assertIn("PASSPUNKT 2 STÄMMER INTE", self.run_tool("passa_in_karta", punkter=points))

    def test_swapped_coordinates_and_garbage_are_errors(self):
        self.draw("detaljplan", QgsGeometry.fromRect(QgsRectangle(EAST, NORTH, EAST + 50, NORTH + 50)).asWkt())
        swapped = [{**p, "ost": p["norr"], "norr": p["ost"]} for p in self.points()]
        for data in ({"punkter": swapped}, {}, {"lager": [self.layer.id()]}, {"punkter": self.points()[:1]},
                     {"punkter": [{"sida_x": 1}]}, {"punkter": self.points(), "epsg": 4326}, {"punkter": self.points(), "sida": 2},
                     {"punkter": self.points(), "lager": ["finns_inte"]}):
            with self.assertRaises(ToolError, msg=str(data)[:80]):
                self.run_tool("passa_in_karta", **data)
        self.assertEqual(self.tools.fits, {})

    def test_an_area_is_drawn_from_the_page_and_put_on_the_borders(self):
        with self.assertRaises(ToolError):
            self.run_tool("rita", sort="planomrade", koordinater=[[1, 1], [9, 1], [9, 9]], i_pdf="ja")
        self.run_tool("passa_in_karta", punkter=self.points(), lager=[self.layer.id()])
        read = [percent(*c, off) for c, off in zip(CORNERS[:4], ((6, -5), (-7, 4), (5, 6), (-4, -6)))]  # en halv meter fel
        answer = self.run_tool("rita", sort="planomrade", koordinater=read, i_pdf="ja", fast_vid=self.layer.id())
        self.assertIn("4 av 4 punkter lades på Gränser", answer)
        area = next(self.layers["detaljplan"].getFeatures()).geometry()
        for corner in CORNERS[:4]:
            self.assertLess(area.closestVertex(QgsPointXY(*corner))[4], 0.001 ** 2)

    def test_the_whole_path_names_the_file(self):
        self.run_tool("visa_pdf", fil=self.path)
        self.assertIn("inpassad", self.run_tool("passa_in_karta", punkter=self.points(), fil=self.path))

    def test_the_lines_are_drawn_on_the_page(self):
        with self.assertRaises(ToolError):
            self.run_tool("visa_pdf", linjer="ja")
        self.run_tool("passa_in_karta", punkter=self.points(), lager=[self.layer.id()])
        self.run_tool("visa_pdf")
        plain = self.tools.image["data"]
        self.assertIn("Rött är linjerna", self.run_tool("visa_pdf", linjer="ja"))
        self.assertNotEqual(self.tools.image["data"], plain)

    def test_borders_are_found_by_name_and_before_the_plan_area_is_drawn(self):
        with self.assertRaises(ToolError):
            self.run_tool("las_lager", lager=self.layer.id())
        self.assertEqual(self.run_tool("las_lager", lager=self.layer.id(), sok="kvarn 1:12").count("beteckning"), 1)
        near = self.run_tool("las_lager", lager=self.layer.id(), mitt=[EAST, NORTH], avstand=5, kort="ja")
        self.assertIn("150000.00 6580000.00", near)
        self.assertNotIn("beteckning", near)


class PageTests(unittest.TestCase):
    def test_a_pdf_and_an_image_give_the_page_in_grey(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            path = str(Path(folder) / "karta.png")
            draw_map(path)
            grey, dot = pdf_page.grey(path, 1, pdf_fit.DOT)
            wide, high = pdf_page.size(path, 1)
            self.assertEqual(grey.shape, (round(high / dot), round(wide / dot)))
            self.assertLess(grey.min(), 90)
            self.assertGreater(np.median(grey), 180)


if __name__ == "__main__":
    unittest.main()
