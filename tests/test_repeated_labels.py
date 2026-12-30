"""Beteckningen för en bestämmelse "inom användningsområdet" upprepas i varje byggbar del av ett delat kvarter."""
import unittest
from pathlib import Path

from plan_case import HAVE_QGIS, LEFT, ROOT, filled, pick, pump
from test_controller import ControllerCase

if HAVE_QGIS:
    from qgis.core import (QgsCoordinateReferenceSystem, QgsExpressionContextUtils, QgsGeometry, QgsLayout,
                           QgsLayoutExporter, QgsLayoutItemMap, QgsLayoutPoint, QgsLayoutSize, QgsMapRendererParallelJob,
                           QgsMapSettings, QgsPointXY, QgsProject, QgsRectangle)
    from qgis.PyQt.QtCore import QEventLoop, QSize, QTimer
    from rita_detaljplan.core import catalog as cat
    from rita_detaljplan.core import export_ngp, legend, repeated_labels, symbology, validation
    from rita_detaljplan.core.project import restyle, upgrade_symbology

PRICK, KORS, RING = "Marken får inte förses", "Marken får endast förses med viss", "Marken får endast förses med byggnadsverk"
CROSS = (0, 45, 50, 55)  # prickmark tvärs över kvarteret (0 0, 50 100)
SOUTH, NORTH = (0, 0, 50, 45), (0, 55, 50, 100)


def box(*c):
    x0, y0, x1, y1 = c
    return f"(({x0} {y0}, {x1} {y0}, {x1} {y1}, {x0} {y1}, {x0} {y0}))"


def multi(*boxes):
    return f"MultiPolygon({', '.join(box(*b) for b in boxes)})"


@unittest.skipUnless(HAVE_QGIS, "QGIS Python behövs")
class RepeatedCase(ControllerCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.bundled = cat.Catalog.load(ROOT / "rita_detaljplan" / "data" / "planbestammelsekatalog.json")

    def setUp(self):
        super().setUp()
        restyle(QgsProject.instance(), 500)
        self.use, = self.build_plan(uses=(LEFT,))
        self.assign("anvandning_yta", self.use, pick(self.bundled, kod=None, layer="anvandning_yta", contains="Bostäder",
                                                     form="Kvartersmark"))
        entry = pick(self.bundled, layer="egenskap_yta",
                     contains="Största byggnadsarea är [utnyttjandegrad:decimaltal] % av fastighetsarean inom användningsområdet")
        self.controller.add_to_whole_use(self.use.id(), entry, filled(entry, "25"))
        self.whole = self.features("egenskap_yta")[0].id()
        pump()

    def area_with(self, wkt, *symbol, height=None):
        """En egenskapsyta med prickmark eller annan symbol, eller en högsta höjd (h1)."""
        self.add("egenskap_yta", wkt)
        pump()
        fid = max((f for f in self.features("egenskap_yta")), key=lambda f: -f.id()).id()
        entry = pick(self.bundled, layer="egenskap_yta", symbol=symbol[0], variables=False if symbol[0] != KORS else None) \
            if symbol else pick(self.bundled, layer="egenskap_yta", contains="Högsta nockhöjd är", form="Kvartersmark")
        self.controller.add_bestammelse("egenskap_yta", fid, entry, filled(entry, height or "8"))
        pump()
        return fid

    def entry(self, fid):
        layer = self.layers["egenskap_yta"]
        return repeated_labels.shown(layer, layer.getFeature(fid)["objektidentitet"])

    def drawn(self, scale=500):
        """Texterna som QGIS faktiskt ritar för egenskapsytorna: (text, mittpunkt)."""
        restyle(QgsProject.instance(), scale)
        settings = QgsMapSettings()
        settings.setLayers([self.layers["egenskap_yta"], self.layers["anvandning_yta"]])
        settings.setDestinationCrs(QgsCoordinateReferenceSystem("EPSG:3006"))
        settings.setExtent(QgsRectangle(-10, -10, 110, 110))
        settings.setOutputSize(QSize(900, 900))
        job = QgsMapRendererParallelJob(settings)
        loop = QEventLoop()
        job.finished.connect(loop.quit)
        QTimer.singleShot(20000, loop.quit)
        job.start()
        loop.exec()
        self.image = job.renderedImage()
        results = job.takeLabelingResults()
        self.labels = [p for p in results.allLabels() if not p.isUnplaced]
        found = [(p.labelText, p.labelRect.center()) for p in self.labels
                 if p.layerID == self.layers["egenskap_yta"].id()]
        return sorted(found, key=lambda f: (f[1].y(), f[1].x()))

    def texts(self):
        return [text for text, _ in self.drawn()]


class RepeatTests(RepeatedCase):
    def test_an_undivided_quarter_has_the_label_once_as_before(self):
        self.assertIsNone(self.entry(self.whole))
        self.assertEqual(self.texts(), ["e₁"])
        self.area_with(multi((0, 0, 50, 6)), PRICK)  # prickmark längs kanten delar inte kvarteret
        self.assertIsNone(self.entry(self.whole))
        self.assertEqual(self.texts(), ["e₁"])

    def test_every_buildable_part_shows_the_label_and_the_dotted_ground_does_not(self):
        self.area_with(multi(CROSS), PRICK)
        found = self.drawn()
        self.assertEqual([t for t, _ in found], ["e₁", "e₁"])
        self.assertLess(found[0][1].y(), 45)
        self.assertGreater(found[1][1].y(), 55)

    def test_the_label_joins_the_label_of_the_part(self):
        self.area_with(multi(CROSS), PRICK)
        self.area_with(multi(SOUTH))
        self.assertEqual(sorted(self.texts()), ["e₁", "e₁ h₁"], "den norra delen har ingen egen beteckning")
        self.area_with(multi(NORTH))
        self.assertEqual(self.texts(), ["e₁ h₁", "e₁ h₁"])

    def test_one_area_in_two_parts_shows_both_labels_on_both(self):
        self.area_with(multi(CROSS), PRICK)
        self.area_with(multi(SOUTH, NORTH))
        self.assertEqual(self.texts(), ["e₁ h₁", "e₁ h₁"])

    def test_a_property_that_lies_under_the_dotted_ground_keeps_its_one_text(self):
        height = self.area_with(LEFT)  # h1 på hela kvarteret, prickmark ovanpå
        self.controller.move_label("egenskap_yta", height, QgsPointXY(25, 20))
        self.area_with(multi(CROSS), PRICK)
        self.assertEqual(self.texts(), ["e₁ h₁", "e₁"])

    def test_a_property_that_also_lies_in_another_quarter_does_not_carry_the_label_there(self):
        self.add("anvandning_yta", multi((50, 0, 100, 100)))
        pump()
        self.area_with(multi(CROSS), PRICK)
        self.area_with(multi(SOUTH, (60, 0, 90, 45)))
        found = self.drawn()
        self.assertEqual(sorted(t for t, _ in found), ["e₁", "e₁", "h₁", "h₁"])
        self.assertTrue(all(p.x() < 50 for t, p in found if t == "e₁"))

    def test_plus_marked_ground_is_a_part_of_its_own(self):
        self.area_with(multi(SOUTH), KORS)
        found = self.drawn()
        self.assertEqual([t for t, _ in found], ["e₁", "e₁"], "komplementbyggnader räknas in i byggnadsarean")
        self.assertLess(found[0][1].y(), 45)

    def test_ground_for_building_below_ground_only_gets_no_label(self):
        self.area_with(multi(CROSS), RING)
        self.assertFalse(any(45 < p.y() < 55 for _, p in self.drawn()))
        self.assertEqual(len(self.labels), 3, "användningen och en text på var sida")

    def test_a_secondary_boundary_does_not_divide_the_quarter(self):
        fid = self.area_with(multi(SOUTH))
        self.assertIsNotNone(self.entry(self.whole))
        self.controller.set_secondary(fid, True)
        pump()
        self.assertIsNone(self.entry(self.whole))

    def test_a_strip_too_narrow_to_build_on_is_not_a_part(self):
        self.area_with(multi((0, 0.5, 50, 40)), PRICK)  # en halv meter söder om prickmarken
        self.assertIsNone(self.entry(self.whole))

    def test_the_label_of_the_part_is_not_repeated_when_the_user_already_did(self):
        self.area_with(multi(CROSS), PRICK)
        fid = self.area_with(multi(SOUTH))
        self.controller.copy_bestammelser("egenskap_yta", self.whole, fid)
        pump()
        self.assertEqual([text.split().count("e₁") for text in self.texts()], [1, 1])

    def test_the_texts_do_not_stand_on_the_label_of_the_use(self):
        for scale in (500, 1000):
            restyle(QgsProject.instance(), scale)
            self.controller.reset_label("egenskap_yta", self.whole)
            self.area_with(multi((0, 0, 50, 20)), PRICK)
            self.area_with(multi((0, 20, 50, 60)))
            pump()
            self.drawn(scale)
            use = next(p.labelRect for p in self.labels if p.layerID == self.layers["anvandning_yta"].id())
            for label in self.labels:
                if label.layerID == self.layers["egenskap_yta"].id():
                    self.assertFalse(label.labelRect.intersects(use), (scale, label.labelText))
            self.layers["egenskap_yta"].deleteFeatures([f.id() for f in self.features("egenskap_yta")
                                                        if f.id() != self.whole])
            pump()

    def test_a_longer_text_that_reaches_the_label_of_the_use_gets_another_place(self):
        fid = self.area_with(multi((0, 0, 50, 60)))
        use = QgsGeometry.fromWkt(LEFT).centroid().asPoint()
        self.controller.move_label("egenskap_yta", fid, QgsPointXY(use.x() + 5.0, use.y()))  # precis intill "B"
        self.area_with(multi((0, 60, 50, 70)), PRICK)
        found = self.drawn()
        label = next(p.labelRect for p in self.labels if p.layerID == self.layers["anvandning_yta"].id())
        shared = next(p.labelRect for p in self.labels if p.labelText == "e₁ h₁")
        self.assertEqual([t for t, _ in found], ["e₁ h₁", "e₁"])
        self.assertFalse(shared.intersects(label))


class FollowTests(RepeatedCase):
    def test_merging_the_quarter_to_one_part_leaves_one_label(self):
        fid = self.area_with(multi(CROSS), PRICK)
        self.assertEqual(len(self.texts()), 2)
        self.layers["egenskap_yta"].deleteFeature(fid)
        pump()
        self.assertIsNone(self.entry(self.whole))
        self.assertEqual(self.texts(), ["e₁"])

    def test_reshaping_and_undoing_updates_the_texts(self):
        fid = self.area_with(multi(CROSS), PRICK)
        layer = self.layers["egenskap_yta"]
        layer.beginEditCommand("form")
        layer.changeGeometry(fid, QgsGeometry.fromWkt(multi((0, 45, 30, 55))))  # öppet i öster: en enda del
        layer.endEditCommand()
        pump()
        self.assertEqual(len(self.texts()), 1)
        layer.undoStack().undo()
        pump()
        self.assertEqual(len(self.texts()), 2)

    def test_removing_the_provision_removes_the_texts(self):
        self.area_with(multi(CROSS), PRICK)
        self.controller.remove_bestammelse(self.controller.rows_of("egenskap_yta", self.whole)[0]["_fid"])
        pump()
        self.assertEqual(self.texts(), [])

    def test_a_saved_project_from_an_older_version_gets_the_texts_when_it_is_opened(self):
        self.area_with(multi(CROSS), PRICK)
        layer = self.layers["egenskap_yta"]
        labeling = layer.labeling()
        settings = labeling.settings()
        settings.geometryGenerator = symbology._in_each_part(symbology._TEXT_POINT)
        layer.setLabeling(type(labeling)(settings))
        self.assertTrue(upgrade_symbology(QgsProject.instance()))
        self.assertTrue(symbology.has_repeated_texts(layer, "egenskap_yta"))
        self.assertFalse(upgrade_symbology(QgsProject.instance()))

    def test_the_texts_are_saved_in_the_project(self):
        self.area_with(multi(CROSS), PRICK)
        project = QgsProject.instance()
        before = self.entry(self.whole)
        for layer in self.layers.values():
            layer.commitChanges()
        pump()
        path = str(Path(self._tmp.name) / "p.qgz")
        self.assertTrue(project.write(path))
        other = QgsProject()
        self.assertTrue(other.read(path))
        layer = next(v for v in other.mapLayers().values() if v.name() == self.layers["egenskap_yta"].name())
        self.assertEqual(repeated_labels.shown(layer, next(iter(layer.getFeatures(f'"fid" = {self._saved_fid()}')))
                                               ["objektidentitet"]), before)

    def _saved_fid(self):
        return min(f.id() for f in self.features("egenskap_yta"))


class MoveTests(RepeatedCase):
    def setUp(self):
        super().setUp()
        self.area_with(multi(CROSS), PRICK)
        self.warnings.clear()

    def test_moving_one_text_leaves_the_other(self):
        self.assertIsNotNone(self.controller.move_label("egenskap_yta", self.whole, QgsPointXY(10, 90)))
        pump()
        after = self.drawn()
        self.assertEqual(len(after), 2)
        self.assertAlmostEqual(after[1][1].x(), 10, delta=0.5)
        self.assertAlmostEqual(after[1][1].y(), 90, delta=0.5)
        self.assertLess(after[0][1].y(), 45)

    def test_a_text_can_not_be_put_in_the_dotted_ground(self):
        before = self.drawn()
        self.assertIsNone(self.controller.move_label("egenskap_yta", self.whole, QgsPointXY(25, 50)))
        pump()
        self.assertEqual(len(self.warnings), 1)
        self.assertEqual([t for t, _ in self.drawn()], [t for t, _ in before])

    def test_a_text_outside_the_quarter_gets_a_line_to_the_part_and_not_to_the_dotted_ground(self):
        self.controller.move_label("egenskap_yta", self.whole, QgsPointXY(70, 60))
        pump()
        found = self.drawn()
        self.assertEqual(len(found), 2)
        line = QgsGeometry.fromWkt(self.entry(self.whole)["l"])
        end = line.asPolyline()[0]
        self.assertGreater(end.y(), 55, "ledlinjen slutar i den norra delen")
        self.assertLess(end.x(), 50)

    def test_moving_the_shared_text_moves_both_labels(self):
        fid = self.area_with(multi(NORTH))
        self.assertIsNotNone(self.controller.move_label("egenskap_yta", fid, QgsPointXY(12, 88)))
        pump()
        text, at = self.drawn()[-1]
        self.assertEqual(text, "e₁ h₁")
        self.assertAlmostEqual(at.x(), 12, delta=0.5)


class OutputTests(RepeatedCase):
    def test_the_provision_is_still_one_area_one_row_and_one_line_in_the_legend(self):
        self.area_with(multi(CROSS), PRICK)
        self.area_with(multi(SOUTH))
        self.area_with(multi(NORTH))
        all_rows = rows_of(QgsProject.instance())
        whole = [r for r in all_rows if cat.is_whole_use_text(r["bestammelseformulering"])]
        self.assertEqual(len(whole), 1)
        area = next(f for f in self.features("egenskap_yta") if f["objektidentitet"] == whole[0]["yta"])
        self.assertEqual(area["beteckning"], "e1", "bara visningen ändras")
        self.assertTrue(all(f["beteckning"] in ("e1", "h1", None) or not f["beteckning"]
                            for f in self.features("egenskap_yta")))
        text = [e for s in legend.build(all_rows) for e in s.entries if "byggnadsarea" in e.text]
        self.assertEqual(len(text), 1)

    def test_the_delivery_is_the_same_with_and_without_the_repeated_texts(self):
        self.area_with(multi(CROSS), PRICK)
        self.area_with(multi(SOUTH))
        self.assertIsNotNone(self.entry(self.whole))
        with_texts = self.exported()
        QgsExpressionContextUtils.setLayerVariable(self.layers["egenskap_yta"], repeated_labels.VARIABLE, "")
        self.assertEqual(self.exported(), with_texts)
        self.assertEqual(str(with_texts).count("Största byggnadsarea"), 1)

    def exported(self):
        return export_ngp.export_plan(validation.collect(QgsProject.instance()))

    def test_the_layout_shows_the_same_texts_as_the_map(self):
        self.area_with(multi(CROSS), PRICK)
        self.area_with(multi(SOUTH))
        in_map = sorted(self.texts())
        layout = QgsLayout(QgsProject.instance())
        layout.initializeDefaults()
        item = QgsLayoutItemMap(layout)
        item.attemptMove(QgsLayoutPoint(5, 5))
        item.attemptResize(QgsLayoutSize(200, 200))
        item.setCrs(QgsCoordinateReferenceSystem("EPSG:3006"))
        item.setLayers([self.layers["egenskap_yta"], self.layers["anvandning_yta"]])
        item.setExtent(QgsRectangle(0, 0, 100, 100))
        layout.addLayoutItem(item)
        exporter = QgsLayoutExporter(layout)
        path = str(Path(self._tmp.name) / "karta.pdf")
        settings = QgsLayoutExporter.PdfExportSettings()
        settings.forceVectorOutput = True
        self.assertEqual(exporter.exportToPdf(path, settings), QgsLayoutExporter.ExportResult.Success)
        results = exporter.labelingResults()
        own = self.layers["egenskap_yta"].id()
        found = sorted(p.labelText for r in results.values() for p in r.allLabels() if p.layerID == own and not p.isUnplaced)
        self.assertEqual(found, in_map)


def rows_of(project):
    from rita_detaljplan.core.assignments import read_rows
    return read_rows(project)


if __name__ == "__main__":
    unittest.main()
