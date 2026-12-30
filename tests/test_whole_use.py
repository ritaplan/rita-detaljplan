"""Beteckningen för en bestämmelse "inom användningsområdet" ligger på varje byggbar del av ett delat kvarter (se core.whole_use)."""
import unittest

from plan_case import HAVE_QGIS, LEFT, ROOT, filled, pick, pump
from test_controller import ControllerCase

if HAVE_QGIS:
    from qgis.core import (QgsCoordinateReferenceSystem, QgsGeometry, QgsMapRendererParallelJob,
                           QgsMapSettings, QgsProject, QgsRectangle)
    from qgis.PyQt.QtCore import QEventLoop, QSize, QTimer
    from rita_detaljplan.core import catalog as cat
    from rita_detaljplan.core.assignments import AssignmentError
    from rita_detaljplan.core import export_ngp, legend, validation
    from rita_detaljplan.core.project import restyle

PRICK, KORS, RING = "Marken får inte förses", "Marken får endast förses med viss", "Marken får endast förses med byggnadsverk"
CROSS = (0, 45, 50, 55)  # prickmark tvärs över kvarteret (0 0, 50 100)
SOUTH, NORTH = (0, 0, 50, 45), (0, 55, 50, 100)


def box(*c):
    x0, y0, x1, y1 = c
    return f"(({x0} {y0}, {x1} {y0}, {x1} {y1}, {x0} {y1}, {x0} {y0}))"


def multi(*boxes):
    return f"MultiPolygon({', '.join(box(*b) for b in boxes)})"


@unittest.skipUnless(HAVE_QGIS, "QGIS Python behövs")
class WholeUseCase(ControllerCase):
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
        self.entry = pick(self.bundled, layer="egenskap_yta",
                          contains="Största byggnadsarea är [utnyttjandegrad:decimaltal] % av fastighetsarean inom användningsområdet")
        pump()

    def add_whole(self, number="25", entry=None):
        entry = entry or self.entry
        row = self.controller.add_to_whole_use(self.use.id(), entry, filled(entry, number))
        pump()
        return row

    def shown(self):
        """Beteckningen på varje egenskapsyta och ytans storlek."""
        return sorted((f["beteckning"] or "", round(f.geometry().area())) for f in self.features("egenskap_yta"))

    def issues(self):
        return [i for i in validation.check_hierarchy(validation.collect(QgsProject.instance()))
                if "hela användningsområdet" in i.text]

    def old_plan(self):
        """En yta över hela kvarteret under prickmarken, som äldre versioner gjorde."""
        self.area_with(multi(CROSS), PRICK)
        fid = self.controller._modify(lambda: self.controller._add_area("egenskap_yta", QgsGeometry.fromWkt(LEFT)))
        self.controller._add_row("egenskap_yta", fid, self.entry, filled(self.entry, "25"), None, None, None)
        pump()
        return fid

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


class AddTests(WholeUseCase):
    def test_an_undivided_quarter_gets_one_area(self):
        self.add_whole()
        self.assertEqual(self.shown(), [("e1", 5000)])
        self.assertEqual(self.texts(), ["e₁"])

    def test_every_buildable_part_gets_it_and_the_dotted_ground_does_not(self):
        self.area_with(multi(CROSS), PRICK)
        self.area_with(multi(SOUTH))
        self.area_with(multi(NORTH))
        self.add_whole()
        self.assertEqual(self.shown(), [("", 500), ("e1 h1", 2250), ("e1 h1", 2250)])
        self.assertEqual(self.texts(), ["e₁ h₁", "e₁ h₁"])
        self.assertEqual(self.issues(), [])

    def test_a_part_without_an_area_of_its_own_gets_one(self):
        self.area_with(multi(CROSS), PRICK)
        self.area_with(multi(SOUTH))
        self.add_whole()
        self.assertEqual(self.shown(), [("", 500), ("e1", 2250), ("e1 h1", 2250)])

    def test_plus_marked_ground_gets_it_but_ring_marked_does_not(self):
        self.area_with(multi(SOUTH), KORS)
        self.area_with(multi(CROSS), RING)
        self.add_whole()
        self.assertEqual(self.shown(), [("", 500), ("e1", 2250), ("e1", 2250)])

    def test_a_secondary_area_does_not_divide_the_quarter(self):
        fid = self.area_with(multi(SOUTH))
        self.controller.set_secondary(fid, True)
        self.add_whole()
        self.assertEqual(self.shown(), [("e1", 5000), ("h1", 2250)])
        self.assertEqual(self.issues(), [])

    def test_a_narrow_strip_is_not_a_part(self):
        self.area_with(multi((0, 0.5, 50, 40)), PRICK)
        self.add_whole()
        self.assertEqual(self.shown(), [("", 1975), ("e1", 3000)])
        self.assertEqual(self.issues(), [])

    def test_a_second_provision_goes_on_the_same_areas(self):
        self.area_with(multi(CROSS), PRICK)
        self.area_with(multi(SOUTH))
        self.add_whole()
        other = pick(self.bundled, layer="egenskap_yta",
                     contains="Största bruttoarea är [exploatering:decimaltal] m² inom användningsområdet")
        self.add_whole("900", other)
        self.assertEqual(self.shown(), [("", 500), ("e1 e2", 2250), ("e1 e2 h1", 2250)])

    def test_adding_it_again_only_fills_what_is_missing(self):
        self.area_with(multi(CROSS), PRICK)
        self.add_whole()
        with self.assertRaises(AssignmentError):
            self.add_whole()
        north = next(f.id() for f in self.features("egenskap_yta") if f.geometry().boundingBox().yMinimum() > 50)
        self.layers["egenskap_yta"].deleteFeature(north)
        pump()
        self.assertEqual(len(self.issues()), 1)
        self.add_whole()
        self.assertEqual(self.shown(), [("", 500), ("e1", 2250), ("e1", 2250)])
        self.assertEqual(self.issues(), [])

    def test_a_quarter_of_only_dotted_ground_is_refused(self):
        self.area_with(LEFT, PRICK)
        with self.assertRaises(AssignmentError):
            self.add_whole()
        self.assertEqual(len(self.features("egenskap_yta")), 1)

    def test_an_area_on_two_uses_is_divided_at_the_use_boundary(self):
        self.add("anvandning_yta", multi((50, 0, 100, 100)))
        pump()
        self.area_with(multi((0, 0, 100, 45)))
        self.add_whole()
        self.assertEqual(self.shown(), [("e1", 2750), ("e1 h1", 2250), ("h1", 2250)])


class FollowTests(WholeUseCase):
    def test_new_dotted_ground_divides_the_area(self):
        self.add_whole()
        self.area_with(multi(CROSS), PRICK)
        self.assertEqual(self.shown(), [("", 500), ("e1", 2250), ("e1", 2250)])
        self.assertEqual(self.texts(), ["e₁", "e₁"])
        self.assertTrue(any("varje del" in w for w in self.warnings))

    def test_a_new_height_on_a_part_takes_the_provision_over(self):
        self.add_whole()
        self.area_with(multi(CROSS), PRICK)
        self.area_with(multi(SOUTH))
        self.area_with(multi(NORTH))
        self.assertEqual(self.shown(), [("", 500), ("e1 h1", 2250), ("e1 h1", 2250)])
        self.assertEqual(self.texts(), ["e₁ h₁", "e₁ h₁"])
        self.assertEqual(self.issues(), [])

    def test_enlarged_dotted_ground_is_cut_out(self):
        self.add_whole()
        fid = self.area_with(multi((0, 45, 30, 55)), PRICK)
        self.assertEqual(self.shown(), [("", 300), ("e1", 4700)])
        self.layers["egenskap_yta"].changeGeometry(fid, QgsGeometry.fromWkt(multi(CROSS)))
        pump()
        self.assertEqual(self.shown(), [("", 500), ("e1", 2250), ("e1", 2250)])

    def test_merging_the_parts_leaves_one_label(self):
        self.add_whole()
        prick = self.area_with(multi(CROSS), PRICK)
        layer = self.layers["egenskap_yta"]
        south, north = sorted((f for f in self.features("egenskap_yta") if f.id() != prick),
                              key=lambda f: f.geometry().boundingBox().yMinimum())
        layer.deleteFeatures([prick, north.id()])
        layer.changeGeometry(south.id(), QgsGeometry.fromWkt(LEFT))
        pump()
        self.assertEqual(self.shown(), [("e1", 5000)])
        self.assertEqual(self.texts(), ["e₁"])
        self.assertEqual(self.issues(), [])

    def test_removing_the_dotted_ground_leaves_a_part_that_the_check_reports(self):
        self.add_whole()
        prick = self.area_with(multi(CROSS), PRICK)
        self.layers["egenskap_yta"].deleteFeature(prick)
        pump()
        issue, = self.issues()
        self.assertEqual((issue.table, issue.severity), ("anvandning_yta", validation.WARNING))

    def test_an_area_with_provisions_of_its_own_is_not_divided(self):
        self.area_with(LEFT)
        self.add_whole()
        self.area_with(multi(CROSS), PRICK)
        self.assertEqual(self.shown(), [("", 500), ("e1 h1", 5000)])

    def test_everything_is_undone_in_one_step(self):
        from rita_detaljplan.core.undo import UndoHistory
        self.add_whole()
        history = UndoHistory(self.controller.unruled)
        self.addCleanup(history.deleteLater)
        history.watch({"plan": [v for v in self.layers.values()]})
        self.add("egenskap_yta", multi(CROSS))
        pump(0.05)
        before = self.shown()
        fid = min(f.id() for f in self.features("egenskap_yta"))
        entry = pick(self.bundled, layer="egenskap_yta", symbol=PRICK, variables=False)
        self.controller.add_bestammelse("egenskap_yta", fid, entry, [])
        pump(0.05)
        self.assertEqual(len(self.shown()), 3)
        history.undo("plan")
        pump(0.05)
        self.assertEqual(self.shown(), before)


class OldPlanTests(WholeUseCase):
    def test_the_check_offers_to_divide_a_plan_from_an_older_version(self):
        from rita_detaljplan.gui.validation_panel import ValidationPanel
        fid = self.old_plan()
        issue, = self.issues()
        self.assertEqual((issue.fid, issue.kind), (fid, validation.WHOLE_USE_KIND))
        panel = ValidationPanel(self.issues, lambda issue: None, divide=self.controller.divide_whole_uses)
        self.addCleanup(panel.deleteLater)
        panel.list.setCurrentRow(0)
        self.assertTrue(panel.btn_divide.isEnabled())
        panel.btn_divide.click()
        self.assertEqual(self.shown(), [("", 500), ("e1", 2250), ("e1", 2250)])
        self.assertEqual(panel.issues, [])
        self.assertTrue(panel.btn_divide.isHidden())

    def test_adding_another_provision_divides_it_too(self):
        self.old_plan()
        self.add_whole("40")
        self.assertEqual(self.shown(), [("", 500), ("e1 e2", 2250), ("e1 e2", 2250)])


class OutputTests(WholeUseCase):
    def test_the_legend_has_one_line_and_the_delivery_the_same_text_on_every_part(self):
        self.area_with(multi(CROSS), PRICK)
        self.area_with(multi(SOUTH))
        self.add_whole()
        data = validation.collect(QgsProject.instance())
        lines = [e for s in legend.build(data.rows) for e in s.entries if "byggnadsarea" in e.text]
        self.assertEqual(len(lines), 1)
        features = [f for f in export_ngp.export_plan(data)["features"] if "Största byggnadsarea" in str(f)]
        self.assertEqual(len(features), 2)
        self.assertEqual([i for i in validation.check_labels(data)], [])

    def test_the_texts_do_not_stand_on_the_label_of_the_use(self):
        self.area_with(multi((0, 0, 50, 20)), PRICK)
        self.area_with(multi((0, 20, 50, 80)))
        self.add_whole()
        self.drawn()
        use = next(p.labelRect for p in self.labels if p.layerID == self.layers["anvandning_yta"].id())
        own = [p for p in self.labels if p.layerID == self.layers["egenskap_yta"].id()]
        self.assertEqual(sorted(p.labelText for p in own), ["e₁", "e₁ h₁"])
        self.assertFalse(any(p.labelRect.intersects(use.buffered(-0.1)) for p in own))


if __name__ == "__main__":
    unittest.main()
