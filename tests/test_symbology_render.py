"""Renderar planlagren och kontrollerar att symbologin ser ut som avsett (kräver QGIS)."""
import re
import sys
import unittest
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from plan_case import HAVE_QGIS, INSIDE, LEFT, LINE_INSIDE, PLAN, RIGHT, PlanCase  # noqa: E402

if HAVE_QGIS:
    from qgis.core import (QgsCoordinateReferenceSystem, QgsExpression, QgsExpressionContext,
                          QgsExpressionContextUtils, QgsFillSymbol, QgsGeometryGeneratorSymbolLayer, QgsLayoutExporter,
                          QgsLayoutItemMap, QgsLayoutSize,
                          QgsMapRendererParallelJob, QgsMapSettings, QgsPrintLayout, QgsProject, QgsRectangle,
                          QgsRenderContext, QgsSimpleLineSymbolLayer, QgsSingleSymbolRenderer, QgsUnitTypes)
    from qgis.PyQt.QtCore import QEventLoop, QPointF, QSize, QTimer
    from qgis.PyQt.QtGui import QColor, QImage, QPainter, QPolygonF
    from rita_detaljplan.core import catalog as cat
    from rita_detaljplan.core.project import find_plan_group, restyle, upgrade_symbology
    from rita_detaljplan.core.symbology import (FARGER, NO_COLOUR_NAMES, MIN_DASH_GAP, _clean_dash_pattern, _tidy, has_fragile_dashes,
                                                load_style)

SIZE = 120
EXTENT = (-10, -10, 110, 110)


def is_dark(color):
    return color.alpha() > 0 and color.red() < 100 and color.green() < 100


def is_orange(color):
    return color.alpha() > 0 and color.red() > 150 and color.green() < 170 and color.blue() < 100


class RenderCase(PlanCase):
    def render(self, layers, extent=EXTENT, size=SIZE, reference=None, dpi=None):
        settings = QgsMapSettings()
        settings.setLayers(layers)
        settings.setDestinationCrs(QgsCoordinateReferenceSystem("EPSG:3006"))  # meter: skalan blir rimlig
        settings.setExtent(QgsRectangle(*extent))
        settings.setOutputSize(QSize(size, size))
        if dpi:
            settings.setOutputDpi(dpi)
        settings.setBackgroundColor(QColor(255, 255, 255))
        # Symbolerna dimensioneras för en referensskala. Om inget annat anges renderas i just den skalan, så att
        # linjer och texter får sin ordinarie storlek oavsett hur litet provet är.
        restyle(QgsProject.instance(), reference or settings.scale())
        job = QgsMapRendererParallelJob(settings)
        # Vänta med en händelseslinga, som kartfönstret gör. waitForFinished() blockerar huvudtråden, och uttryck som
        # hämtar objekt från andra lager (aggregate) kan behöva den: det ger dödläge.
        loop = QEventLoop()
        job.finished.connect(loop.quit)
        QTimer.singleShot(20000, loop.quit)
        job.start()
        loop.exec()
        self.assertFalse(job.isActive(), "renderingen blev inte klar")
        return job.renderedImage()

    def in_map_order(self, tables):
        """Lagren i den ordning de ritas (översta i lagerträdet först), som QgsMapSettings vill ha dem."""
        order = [n.layer() for n in QgsProject.instance().layerTreeRoot().findLayers()]
        wanted = [self.layers[t] for t in tables]
        return [layer for layer in order if layer in wanted]

    def set_attr(self, table, name, value):
        layer = self.layers[table]
        layer.changeAttributeValue(layer.allFeatureIds()[0], layer.fields().indexOf(name), value)

    @staticmethod
    def rgb(color):
        return color.red(), color.green(), color.blue()

    @staticmethod
    def count(image, predicate):
        return sum(1 for x in range(SIZE) for y in range(SIZE) if predicate(image.pixelColor(x, y)))


@unittest.skipUnless(HAVE_QGIS, "QGIS Python behövs")
class UseTests(RenderCase):
    def assigned_use(self, wkt=PLAN, farg="Gul"):
        self.add("anvandning_yta", wkt)
        self.set_attr("anvandning_yta", "bestammelser", 1)
        self.set_attr("anvandning_yta", "farg", farg)

    def test_a_use_is_filled_with_the_colour_of_its_boverket_colour_name(self):
        self.assigned_use()
        centre = self.render(self.in_map_order(["anvandning_yta"])).pixelColor(60, 60)
        self.assertEqual(self.rgb(centre), FARGER["Gul"])

    def test_different_colour_names_give_different_fills(self):
        self.assigned_use()
        colours = set()
        for name in ("Gul", "Blå", "Röd", "Ljusgrön"):
            self.set_attr("anvandning_yta", "farg", name)
            colours.add(self.rgb(self.render(self.in_map_order(["anvandning_yta"])).pixelColor(60, 60)))
        self.assertEqual(len(colours), 4)

    def test_every_colour_name_in_the_catalog_has_a_colour(self):
        bundled = cat.Catalog.load(ROOT / "rita_detaljplan" / "data" / "planbestammelsekatalog.json")
        names = {e.farg for e in bundled.entries if e.farg} - set(NO_COLOUR_NAMES)
        self.assertLessEqual(names, set(FARGER), f"färg saknas för: {sorted(names - set(FARGER))}")

    def test_a_use_has_its_own_boundary_line(self):
        self.assigned_use(INSIDE)
        image = self.render(self.in_map_order(["anvandning_yta"]))
        self.assertGreater(self.count(image, is_dark), 30, "användningsgränsen ritas")
        self.assertFalse(is_dark(image.pixelColor(35, 60)), "insidan är fylld med färg, inte svart")

    def test_a_use_without_a_provision_is_hatched_so_it_stands_out(self):
        self.add("anvandning_yta", PLAN)  # ingen bestämmelse tilldelad
        image = self.render(self.in_map_order(["anvandning_yta"]))
        self.assertGreater(self.count(image, is_orange), 100, "snedstrecket ska synas")
        colours = {self.rgb(image.pixelColor(x, 60)) for x in range(20, 100)}
        self.assertGreater(len(colours), 1, "ytan är strimmig, inte enfärgad")


@unittest.skipUnless(HAVE_QGIS, "QGIS Python behövs")
class HierarchyTests(RenderCase):
    def test_the_plan_area_is_on_top_and_the_property_patterns_are_drawn_over_the_use_fill(self):
        order = [n.layer().name() for n in QgsProject.instance().layerTreeRoot().findLayers()]
        plan, use, prop = (order.index(n) for n in ("Detaljplan (planområde)", "Användning (yta)", "Egenskap (yta)"))
        self.assertLess(plan, prop)
        self.assertLess(prop, use)

    def test_where_edges_coincide_the_higher_layer_decides_how_the_line_looks(self):
        """Planområdet och användningen har samma kant: kantlinjen ska bli minst lika tjock som den tjockaste."""
        self.add("detaljplan", PLAN)
        self.add("anvandning_yta", PLAN)
        self.set_attr("anvandning_yta", "bestammelser", 1)
        self.set_attr("anvandning_yta", "farg", "Gul")

        def line_width(tables):
            image = self.render(self.in_map_order(tables), extent=(-2, -2, 102, 102))
            y = SIZE // 2
            return sum(1 for x in range(0, 15) if is_dark(image.pixelColor(x, y)))

        plan_only, use_only = line_width(["detaljplan"]), line_width(["anvandning_yta"])
        both = line_width(["detaljplan", "anvandning_yta"])
        self.assertGreater(plan_only, use_only, "planområdesgränsen är tjockare än användningsgränsen")
        self.assertGreaterEqual(both, plan_only, "den högsta bestämmelsen syns där linjerna sammanfaller")

    def test_a_property_pattern_is_drawn_over_the_use_colour(self):
        """Egenskapens mönster ligger ovanpå användningens färg: prickmarkens prickar syns mot den."""
        self.add("anvandning_yta", PLAN)
        self.set_attr("anvandning_yta", "bestammelser", 1)
        self.set_attr("anvandning_yta", "farg", "Gul")
        self.add("egenskap_yta", INSIDE, bestammelser=1,
                 symbol="Marken får inte förses med byggnad/byggnadsverk")
        size = 300  # prickarna är små: rendera ett litet område i hög upplösning
        image = self.render(self.in_map_order(["anvandning_yta", "egenskap_yta"]), extent=(14, 14, 36, 36), size=size)
        inside = [self.rgb(image.pixelColor(x, y)) for x in range(size) for y in range(size)]
        yellow = FARGER["Gul"]
        dots = [c for c in inside if sum(c) < sum(yellow) - 150]
        self.assertGreater(len(dots), 10, "prickarna syns")
        self.assertGreater(sum(1 for c in inside if c == yellow), len(inside) // 2, "resten har användningens färg")


@unittest.skipUnless(HAVE_QGIS, "QGIS Python behövs")
class SecondaryBoundaryTests(RenderCase):
    """Sekundär egenskapsgräns (streck och plustecken) ritas ovanpå en vanlig egenskapsgräns som sammanfaller."""
    PLAN_WKT = "MultiPolygon(((0 0, 100 0, 100 100, 0 100, 0 0)))"
    BOX = "MultiPolygon(((30 30, 70 30, 70 70, 30 70, 30 30)))"

    def dark_pixels(self, secondary_flags):
        for table in ("detaljplan", "anvandning_yta", "egenskap_yta"):
            layer = self.layers[table]
            layer.deleteFeatures(layer.allFeatureIds())
        self.add("detaljplan", self.PLAN_WKT)
        self.add("anvandning_yta", self.PLAN_WKT, bestammelser=1, farg="Gul", beteckning="BC")
        for flag in secondary_flags:
            self.add("egenskap_yta", self.BOX, bestammelser=1, beteckning="", sekundar=flag)
        image = self.render(self.in_map_order(["anvandning_yta", "egenskap_yta"]), extent=(-5, -5, 105, 105), size=440)
        return {(x, y) for x in range(440) for y in range(440) if is_dark(image.pixelColor(x, y))}

    def test_a_secondary_area_gets_a_different_line_than_a_normal_one(self):
        normal, secondary = self.dark_pixels([0]), self.dark_pixels([1])
        self.assertTrue(normal and secondary, "båda ritar en kantlinje")
        self.assertNotEqual(normal, secondary, "streck och plustecken skiljer sig från streck, punkt, punkt")

    def test_a_coinciding_secondary_and_normal_boundary_are_both_drawn_on_top_of_each_other(self):
        normal, secondary, both = self.dark_pixels([0]), self.dark_pixels([1]), self.dark_pixels([0, 1])
        self.assertLessEqual(normal | secondary, both, "ingen av gränserna döljs av den andra")

    def test_two_normal_areas_sharing_an_edge_still_draw_it_only_once(self):
        one = self.dark_pixels([0])
        self.add("egenskap_yta", self.BOX, bestammelser=1, beteckning="", sekundar=0)
        self.assertEqual(one, self.dark_pixels([0, 0]), "delad kant ritas en gång (som förut)")

    def test_the_boundary_expression_only_hides_areas_of_the_same_kind(self):
        from rita_detaljplan.core import symbology
        expression = symbology.hierarchical_boundary(self.layers, "egenskap_yta", ("detaljplan",), same_kind=True)
        self.assertIn("sekundar", expression)
        self.assertNotIn("sekundar", symbology.hierarchical_boundary(self.layers, "egenskap_yta", ("detaljplan",)))


def legacy_boundary(layers, own_table, higher_tables, same_kind=False):
    """Kantlinjeuttrycket som det var före 0.1.77: räknar mot alla ytor i planen för varje yta (aggregate med filter på
    @parent). Behålls här som facit: det nya uttrycket (bara grannytor) ska rita exakt samma bild, snabbare."""
    from rita_detaljplan.core import symbology
    empty = symbology._EMPTY
    own_filter = "\"objektidentitet\" < attribute(@parent, 'objektidentitet')"
    if same_kind:
        own_filter += " AND coalesce(\"sekundar\", 0) = coalesce(attribute(@parent, 'sekundar'), 0)"
    hidden = [f"coalesce(boundary(aggregate('{layers[table].id()}', 'collect', $geometry)), {empty})"
              for table in higher_tables if table in layers]
    hidden.append(f"coalesce(boundary(aggregate('{layers[own_table].id()}', 'collect', $geometry, "
                  f"filter:={own_filter})), {empty})")
    plan = layers["detaljplan"]
    tolerance = (f"min({symbology.COINCIDENCE_TOLERANCE}, max(0.000001, 0.0005 * "
                 f"sqrt(coalesce(aggregate('{plan.id()}', 'sum', $area), 1000000))))")
    return f"difference(boundary($geometry), buffer(collect_geometries({', '.join(hidden)}), {tolerance}))"


@unittest.skipUnless(HAVE_QGIS, "QGIS Python behövs")
class BoundaryExpressionTests(RenderCase):
    """Det nya kantlinjeuttrycket (bara grannytor, snabbt) ritar samma bild som det gamla (alla ytor, långsamt)."""
    PLAN_WKT = "MultiPolygon(((0 0, 100 0, 100 100, 0 100, 0 0)))"

    @staticmethod
    def box(x0, y0, x1, y1):
        return f"MultiPolygon((({x0} {y0}, {x1} {y0}, {x1} {y1}, {x0} {y1}, {x0} {y0})))"

    def scene(self):
        self.add("detaljplan", self.PLAN_WKT)
        # fyra användningsytor som delar kanter, en med en smal glugg (0,03 m, under toleransen) mot grannen, och en
        # som ligger helt inuti en annan
        for wkt in (self.box(0, 0, 50, 50), self.box(50, 0, 100, 50), self.box(0, 50, 50, 100),
                    self.box(50.03, 50, 100, 100), self.box(10, 10, 30, 30)):
            self.add("anvandning_yta", wkt, bestammelser=1, farg="Gul", beteckning="")
        # egenskapsytor: två som delar en kant, en som överlappar, en sekundär som ligger på en vanlig
        for wkt, secondary in ((self.box(20, 20, 60, 40), 0), (self.box(60, 20, 80, 40), 0), (self.box(40, 30, 70, 70), 0),
                               (self.box(20, 20, 60, 40), 1)):
            self.add("egenskap_yta", wkt, bestammelser=1, beteckning="", sekundar=secondary)

    def render_scene(self, boundary=None):
        from unittest import mock
        from rita_detaljplan.core import symbology
        order = self.in_map_order(["detaljplan", "anvandning_yta", "egenskap_yta"])
        if boundary is None:
            return self.render(order, extent=(-5, -5, 105, 105), size=400)
        with mock.patch.object(symbology, "hierarchical_boundary", boundary):
            return self.render(order, extent=(-5, -5, 105, 105), size=400)

    @staticmethod
    def differing_pixels(a, b):
        count = 0
        for x in range(a.width()):
            for y in range(a.height()):
                p, q = a.pixelColor(x, y), b.pixelColor(x, y)
                if abs(p.red() - q.red()) + abs(p.green() - q.green()) + abs(p.blue() - q.blue()) > 24:
                    count += 1
        return count

    def test_the_new_expression_draws_the_same_picture_as_the_old_one(self):
        self.scene()
        old = self.render_scene(legacy_boundary)
        new = self.render_scene()
        self.assertGreater(self.count_dark(new), 200, "kantlinjer ritas i provet")
        self.assertEqual(self.differing_pixels(old, new), 0)

    @staticmethod
    def count_dark(image):
        return sum(1 for x in range(image.width()) for y in range(image.height()) if is_dark(image.pixelColor(x, y)))

    def test_the_expression_does_not_look_up_every_area_for_each_area(self):
        # ett aggregate med filter som beror på @parent görs om för varje yta (och för en databas: en fråga per yta);
        # grannarna slås i stället upp med ett lokalt spatialt index. Se symbology.hierarchical_boundary.
        from rita_detaljplan.core import symbology
        for same_kind in (False, True):
            expression = symbology.hierarchical_boundary(self.layers, "egenskap_yta", ("detaljplan",), same_kind)
            self.assertNotIn("@parent", expression)
            self.assertIn("overlay_nearest", expression)
            self.assertIn("cache:=true", expression)


@unittest.skipUnless(HAVE_QGIS, "QGIS Python behövs")
class SharedEdgeTests(RenderCase):
    """Varje delad kant ritas exakt en gång, också när ytornas fid inte börjar på 1 (efter borttagna ytor)."""
    GENERATORS = {"anvandning_yta": 1, "egenskap_yta": 2}  # kantlinjer att räkna: vanlig och (egenskap) sekundär gräns

    def areas_with_fid_from_3(self, table, lowest_first, **attrs):
        """Nio rutor i två kolumner, sparade, där de två första sedan tas bort: kvar är fid 3 till 9. Varje ruta delar
        kant med både nästa fid och nästa igen."""
        self.add("detaljplan", "MultiPolygon(((-10 -10, 110 -10, 110 110, -10 110, -10 -10)))")
        layer = self.layers[table]
        for number in range(9):
            x, y = 20 * (number % 2), 20 * (number // 2)
            order = number if lowest_first else 9 - number
            self.add(table, BoundaryExpressionTests.box(x, y, x + 20, y + 20), bestammelser=1, beteckning="",
                     objektidentitet=f"00000000-0000-4000-8000-{order:012d}", **attrs)
        self.assertTrue(layer.commitChanges(), layer.commitErrors())
        layer.startEditing()
        self.assertTrue(layer.deleteFeatures([1, 2]))
        self.assertTrue(layer.commitChanges(), layer.commitErrors())
        self.assertEqual(sorted(layer.allFeatureIds()), [3, 4, 5, 6, 7, 8, 9])

    def drawn_edges(self, table):
        """Kantlinjerna som lagrets egen renderare räknar fram, en lista med geometrier."""
        layer = self.layers[table]
        context = QgsExpressionContext(QgsExpressionContextUtils.globalProjectLayerScopes(layer))
        categories = layer.renderer().categories()  # kopior: hålls kvar medan symbolen läses
        symbol = categories[-1].symbol()
        expressions = [s.geometryExpression() for s in symbol.symbolLayers()
                       if isinstance(s, QgsGeometryGeneratorSymbolLayer) and "overlay_nearest" in s.geometryExpression()]
        drawn = []
        for text in expressions[:self.GENERATORS[table]]:
            expression = QgsExpression(text)
            self.assertTrue(expression.prepare(context), expression.parserErrorString())
            for feature in layer.getFeatures():
                context.setFeature(feature)
                geometry = expression.evaluate(context)
                self.assertFalse(expression.hasEvalError(), expression.evalErrorString())
                drawn.append(geometry)
        return drawn

    def assert_every_shared_edge_is_drawn_once(self, table):
        areas = self.features(table)
        drawn = self.drawn_edges(table)
        shared = 0
        for index, a in enumerate(areas):
            for b in areas[index + 1:]:
                edge = a.geometry().intersection(b.geometry())
                if edge.length() < 1:
                    continue  # rör inte vid varandra, eller bara i ett hörn
                shared += 1
                near = edge.buffer(0.01, 4)
                length = sum(near.intersection(line).length() for line in drawn)
                # toleransen kortar kanten några centimeter i hörnen
                self.assertAlmostEqual(length / edge.length(), 1, delta=0.02, msg=f"{table}: kanten {a.id()}/{b.id()}")
        self.assertEqual(shared, 8)

    def test_shared_use_edges_are_drawn_once_with_the_lowest_identity_first(self):
        self.areas_with_fid_from_3("anvandning_yta", True, farg="Gul")
        self.assert_every_shared_edge_is_drawn_once("anvandning_yta")

    def test_shared_use_edges_are_drawn_once_with_the_lowest_identity_last(self):
        self.areas_with_fid_from_3("anvandning_yta", False, farg="Gul")
        self.assert_every_shared_edge_is_drawn_once("anvandning_yta")

    def test_shared_property_edges_are_drawn_once_with_the_lowest_identity_first(self):
        self.areas_with_fid_from_3("egenskap_yta", True, sekundar=0)
        self.assert_every_shared_edge_is_drawn_once("egenskap_yta")

    def test_shared_property_edges_are_drawn_once_with_the_lowest_identity_last(self):
        self.areas_with_fid_from_3("egenskap_yta", False, sekundar=0)
        self.assert_every_shared_edge_is_drawn_once("egenskap_yta")

    def test_shared_secondary_property_edges_are_drawn_once_with_the_lowest_identity_first(self):
        self.areas_with_fid_from_3("egenskap_yta", True, sekundar=1)
        self.assert_every_shared_edge_is_drawn_once("egenskap_yta")

    def test_shared_secondary_property_edges_are_drawn_once_with_the_lowest_identity_last(self):
        self.areas_with_fid_from_3("egenskap_yta", False, sekundar=1)
        self.assert_every_shared_edge_is_drawn_once("egenskap_yta")

    def test_a_project_saved_with_the_old_edges_is_restyled_when_opened(self):
        from unittest import mock
        from rita_detaljplan.core import symbology
        for table in ("anvandning_yta", "egenskap_yta"):
            layer = self.layers[table]
            self.assertTrue(symbology.has_fid_independent_edges(layer, table), table)
            with mock.patch.object(symbology, "_NO_SOURCE_LAYER", "("):  # som uttrycket var till och med 0.2.6
                restyle(QgsProject.instance(), 1000)
            self.assertFalse(symbology.has_fid_independent_edges(layer, table), table)
            self.assertTrue(upgrade_symbology(QgsProject.instance()), f"{table} ritas om")
            self.assertTrue(symbology.has_fid_independent_edges(layer, table), table)
        self.assertFalse(upgrade_symbology(QgsProject.instance()), "ritas inte om igen")


@unittest.skipUnless(HAVE_QGIS, "QGIS Python behövs")
class RotationRenderTests(RenderCase):
    """Steg för steg från fältet ``label_rot`` till texten på kartan: grader medurs, runt textens mitt."""

    def labels_with(self, rotation):
        self.add("detaljplan", PLAN)
        self.add("anvandning_yta", PLAN, beteckning="BCDEFGH", label_x=50.0, label_y=50.0, label_rot=rotation)
        restyle(QgsProject.instance(), 1000)
        settings = QgsMapSettings()
        settings.setLayers([self.layers["anvandning_yta"]])
        settings.setDestinationCrs(QgsCoordinateReferenceSystem("EPSG:3006"))
        settings.setExtent(QgsRectangle(0, 0, 100, 100))
        settings.setOutputSize(QSize(600, 600))
        settings.setBackgroundColor(QColor(255, 255, 255))
        job = QgsMapRendererParallelJob(settings)
        loop = QEventLoop()
        job.finished.connect(loop.quit)
        QTimer.singleShot(20000, loop.quit)
        job.start()
        loop.exec()
        self.assertFalse(job.isActive(), "renderingen blev inte klar")
        results = job.takeLabelingResults()
        self.assertIsNotNone(results)
        return results.allLabels()

    @staticmethod
    def direction(position):
        """Textens riktning i grader moturs (matematiskt), ur kanten mellan dess två första hörn."""
        import math
        a, b = position.cornerPoints[0], position.cornerPoints[1]
        return math.degrees(math.atan2(b.y() - a.y(), b.x() - a.x()))

    def test_a_text_without_an_angle_is_horizontal(self):
        (label,) = self.labels_with(None)
        self.assertAlmostEqual(self.direction(label), 0.0, delta=0.5)

    def test_a_positive_angle_turns_the_text_clockwise_around_its_middle(self):
        (flat,) = self.labels_with(None)
        for table in ("detaljplan", "anvandning_yta"):
            self.layers[table].rollBack()
            self.layers[table].startEditing()
        (turned,) = self.labels_with(30.0)
        self.assertAlmostEqual(self.direction(turned), -30.0, delta=0.5, msg="medurs ser ut som minus i kartans koordinater")
        self.assertAlmostEqual(turned.width, flat.width, delta=0.01, msg="textens verkliga storlek ändras inte")
        self.assertAlmostEqual(turned.height, flat.height, delta=0.01)
        self.assertGreater(turned.labelRect.height(), 3 * flat.labelRect.height(), "den omslutande rutan blir högre")
        self.assertAlmostEqual(turned.labelRect.center().x(), flat.labelRect.center().x(), delta=0.1,
                               msg="den vrids runt sin mitt")
        self.assertAlmostEqual(turned.labelRect.center().y(), flat.labelRect.center().y(), delta=0.1)


@unittest.skipUnless(HAVE_QGIS, "QGIS Python behövs")
class SlopeArrowTests(RenderCase):
    """Största och minsta lutning ritas som en pil under ytans text, åt det håll textens vinkel (``label_rot``) anger."""
    AREA = "MultiPolygon(((0 0, 100 0, 100 100, 0 100, 0 0)))"
    SIZE_PX = 400

    def drawn(self, symbol="Största/minsta lutning", rotation=None, **attrs):
        """De mörka bildpunkterna i ytans mitt (kanterna ligger utanför fönstret), utan texten."""
        for table in list(self.layers):
            layer = self.layers[table]
            if layer.isEditable():
                layer.selectAll()
                layer.deleteSelectedFeatures()
        self.add("detaljplan", "MultiPolygon(((-20 -20, 120 -20, 120 120, -20 120, -20 -20)))")
        self.add("egenskap_yta", self.AREA, beteckning="1:20", symbol=symbol, bestammelser=1, label_rot=rotation, **attrs)
        restyle(QgsProject.instance(), 1000)
        self.layers["egenskap_yta"].setLabelsEnabled(False)  # bara pilen: testmiljön har inga typsnitt, texten blir block
        settings = QgsMapSettings()
        settings.setLayers(self.in_map_order(["detaljplan", "egenskap_yta"]))
        settings.setDestinationCrs(QgsCoordinateReferenceSystem("EPSG:3006"))
        settings.setExtent(QgsRectangle(-10, -10, 110, 110))
        settings.setOutputSize(QSize(self.SIZE_PX, self.SIZE_PX))
        settings.setBackgroundColor(QColor(255, 255, 255))
        job = QgsMapRendererParallelJob(settings)
        loop = QEventLoop()
        job.finished.connect(loop.quit)
        QTimer.singleShot(20000, loop.quit)
        job.start()
        loop.exec()
        self.assertFalse(job.isActive(), "renderingen blev inte klar")
        image = job.renderedImage()
        lo, hi = int(self.SIZE_PX * 0.2), int(self.SIZE_PX * 0.8)
        return [(x, y) for x in range(lo, hi) for y in range(lo, hi) if image.pixelColor(x, y).red() < 200]  # tunn linje: delvis täckta bildpunkter räknas

    @staticmethod
    def head_side(points, axis):
        """Åt vilket håll pilspetsen sitter: den ände av pilen där det finns flest mörka bildpunkter (spetsen är bredare än
        skaftet). ``axis`` 0 = vågrät, 1 = lodrät. Returnerar -1 (minst koordinat) eller 1 (störst)."""
        values = sorted(p[axis] for p in points)
        low, high = values[0], values[-1]
        span = max(1, high - low)
        near_low = sum(1 for v in values if v - low < span * 0.2)
        near_high = sum(1 for v in values if high - v < span * 0.2)
        return -1 if near_low > near_high else 1

    def test_an_area_with_the_slope_symbol_gets_an_arrow_and_other_areas_do_not(self):
        self.assertGreater(len(self.drawn()), 50, "pilen ritas")
        self.assertEqual(len(self.drawn(symbol="Fastighetsindelning")), 0, "andra ytor får ingen pil")
        self.assertEqual(len(self.drawn(symbol=None)), 0)

    def test_the_arrow_points_right_when_the_text_has_not_been_turned(self):
        points = self.drawn()
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        self.assertGreater(max(xs) - min(xs), 4 * (max(ys) - min(ys)), "pilen är vågrät")
        self.assertEqual(self.head_side(points, 0), 1, "spetsen sitter till höger")

    def test_the_arrow_follows_the_angle_of_the_text_in_all_four_directions(self):
        right, down, left, up = (self.drawn(rotation=a) for a in (None, 90.0, 180.0, 270.0))
        self.assertEqual(self.head_side(right, 0), 1)
        self.assertEqual(self.head_side(left, 0), -1, "180 grader: åt vänster")
        self.assertEqual(self.head_side(down, 1), 1, "90 grader medurs: nedåt (bildens y växer nedåt)")
        self.assertEqual(self.head_side(up, 1), -1, "270 grader: uppåt")
        for points in (down, up):
            xs, ys = [p[0] for p in points], [p[1] for p in points]
            self.assertGreater(max(ys) - min(ys), 4 * (max(xs) - min(xs)), "pilen är lodrät")

    def test_the_arrow_is_under_the_text_and_the_text_is_never_upside_down(self):
        # Texten står rätt för varje riktning: en pil åt vänster har ändå texten rättvänd ovanför sig.
        from rita_detaljplan.core import symbology
        angle = symbology._slope_text_angle()
        for given, shown in ((None, 0), (0, 0), (45, 45), (90, -90), (180, 0), (225, 45), (270, -90), (315, 315)):
            expression = QgsExpression(angle.replace('"label_rot"', str(given) if given is not None else "NULL"))
            result = expression.evaluate()
            self.assertAlmostEqual((result + 360) % 360, shown % 360, msg=f"{given}")

    def test_a_project_saved_without_the_arrow_is_redrawn_when_opened(self):
        from rita_detaljplan.core import symbology
        layer = self.layers["egenskap_yta"]
        self.assertTrue(symbology.has_slope_arrow(layer, "egenskap_yta"))
        layer.setRenderer(QgsSingleSymbolRenderer(QgsFillSymbol.createSimple({"color": "0,0,0,0"})))
        self.assertFalse(symbology.has_slope_arrow(layer, "egenskap_yta"), "en äldre renderare saknar pilen")
        self.assertTrue(upgrade_symbology(QgsProject.instance()), "projektet ritas om")
        self.assertTrue(symbology.has_slope_arrow(self.layers["egenskap_yta"], "egenskap_yta"))
        self.assertFalse(upgrade_symbology(QgsProject.instance()), "och ritas inte om igen")


@unittest.skipUnless(HAVE_QGIS, "QGIS Python behövs")
class FixedLabelPositionTests(RenderCase):
    """Texterna står på samma ställe oavsett vilken del av kartan som syns."""
    USE = "MultiPolygon(((0 0, 100 0, 100 40, 40 40, 40 100, 0 100, 0 0)))"  # L-formad: placeringen har något att välja på
    PROPERTIES = {"e1": "MultiPolygon(((5 5, 60 5, 60 35, 5 35, 5 5)))",
                  "a1": "MultiPolygon(((5 45, 35 45, 35 95, 5 95, 5 45)))"}

    def label_positions(self, extent):
        settings = QgsMapSettings()
        settings.setLayers([self.layers["anvandning_yta"], self.layers["egenskap_yta"]])
        settings.setDestinationCrs(QgsCoordinateReferenceSystem("EPSG:3006"))
        settings.setExtent(QgsRectangle(*extent))
        settings.setOutputSize(QSize(600, 600))
        settings.setBackgroundColor(QColor(255, 255, 255))
        restyle(QgsProject.instance(), 1000)
        job = QgsMapRendererParallelJob(settings)
        loop = QEventLoop()
        job.finished.connect(loop.quit)
        QTimer.singleShot(20000, loop.quit)
        job.start()
        loop.exec()
        self.assertFalse(job.isActive(), "renderingen blev inte klar")
        results = job.takeLabelingResults()
        self.assertIsNotNone(results)
        return {label.labelText: (round(label.labelRect.center().x(), 1), round(label.labelRect.center().y(), 1))
                for label in results.allLabels()}

    def test_a_text_does_not_move_when_the_map_is_panned_or_zoomed(self):
        self.add("detaljplan", PLAN)
        self.add("anvandning_yta", self.USE, beteckning="BCDEFGH")
        for name, wkt in self.PROPERTIES.items():
            self.add("egenskap_yta", wkt, beteckning=name)
        whole = self.label_positions((-10, -10, 110, 110))
        self.assertEqual(set(whole), {"BCDEFGH", "e₁", "a₁"}, "alla tre texterna ritas")
        # utsnitt som klipper ytorna på olika sätt: avskuret till höger, avskuret till vänster, inzoomat, utzoomat
        for extent in ((-10, -10, 70, 110), (30, -10, 110, 110), (20, 20, 60, 60), (-30, -30, 130, 130)):
            shown = self.label_positions(extent)
            for text, position in shown.items():
                self.assertEqual(position, whole[text], f"{text} flyttade sig i utsnittet {extent}")

    def test_a_text_moved_by_hand_stays_put_when_its_position_is_outside_the_view(self):
        # QGIS ignorerar ett datadefinierat textläge som ligger utanför kartutsnittet och lägger då texten på ytans
        # automatiska plats: en flyttad text hoppade när man zoomade in på ytan
        square = "MultiPolygon(((0 0, 400 0, 400 400, 0 400, 0 0)))"
        self.add("detaljplan", "MultiPolygon(((-100 -100, 500 -100, 500 500, -100 500, -100 -100)))")
        self.add("anvandning_yta", square, beteckning="B", label_x=50.0, label_y=60.0)
        self.add("egenskap_yta", square, beteckning="e1", label_x=330.0, label_y=340.0)
        whole = self.label_positions((-20, -20, 420, 420))
        for text, wanted in (("B", (50.0, 60.0)), ("e₁", (330.0, 340.0))):
            self.assertAlmostEqual(whole[text][0], wanted[0], delta=1.0, msg="den flyttade texten står på sitt läge")
            self.assertAlmostEqual(whole[text][1], wanted[1], delta=1.0, msg="den flyttade texten står på sitt läge")
        for extent in ((150, 150, 300, 300), (100, 100, 250, 250), (200, 0, 400, 200)):  # lägena syns inte i utsnittet
            shown = self.label_positions(extent)
            for text, position in shown.items():
                self.assertEqual(position, whole[text], f"{text} flyttade sig i utsnittet {extent}")


@unittest.skipUnless(HAVE_QGIS, "QGIS Python behövs")
class MultiPartLabelTests(RenderCase):
    """En yta i flera delar (en bestämmelse på flera skilda ytor) får beteckningen på varje del."""
    PARTS = "MultiPolygon(((0 0, 40 0, 40 100, 0 100, 0 0)),((60 0, 100 0, 100 100, 60 100, 60 0)))"
    PLAN_AREA = "MultiPolygon(((-30 -30, 130 -30, 130 130, -30 130, -30 -30)))"

    def render_job(self, tables, size=480):
        restyle(QgsProject.instance(), 1000)
        settings = QgsMapSettings()
        settings.setLayers(self.in_map_order(tables))
        settings.setDestinationCrs(QgsCoordinateReferenceSystem("EPSG:3006"))
        settings.setExtent(QgsRectangle(-10, -10, 110, 110))  # 4 bildpunkter per meter
        settings.setOutputSize(QSize(size, size))
        settings.setBackgroundColor(QColor(255, 255, 255))
        job = QgsMapRendererParallelJob(settings)
        loop = QEventLoop()
        job.finished.connect(loop.quit)
        QTimer.singleShot(20000, loop.quit)
        job.start()
        loop.exec()
        self.assertFalse(job.isActive(), "renderingen blev inte klar")
        return job

    def texts(self, tables=("anvandning_yta", "egenskap_yta", "egenskap_linje")):
        results = self.render_job(list(tables)).takeLabelingResults()
        return sorted((label.labelText, round(label.labelRect.center().x()), round(label.labelRect.center().y()))
                      for label in results.allLabels())

    def evaluate(self, expression, wkt, **attrs):
        from qgis.core import QgsExpressionContext, QgsExpressionContextUtils
        layer = self.layers["egenskap_yta"]
        feature = self.add("egenskap_yta", wkt, **attrs)
        context = QgsExpressionContext(QgsExpressionContextUtils.globalProjectLayerScopes(layer))
        context.setFeature(feature)
        parsed = QgsExpression(expression)
        value = parsed.evaluate(context)
        self.assertFalse(parsed.hasEvalError(), parsed.evalErrorString())
        return value

    def test_every_part_of_a_use_and_of_a_property_gets_the_designation(self):
        self.add("detaljplan", self.PLAN_AREA)
        self.add("anvandning_yta", self.PARTS, beteckning="B")
        self.add("egenskap_yta", "MultiPolygon(((5 5, 35 5, 35 25, 5 25, 5 5)),((65 5, 95 5, 95 25, 65 25, 65 5)))",
                 beteckning="e1")
        self.assertEqual(self.texts(), [("B", 20, 50), ("B", 80, 50), ("e₁", 20, 15), ("e₁", 80, 15)])

    def test_an_area_in_one_part_gets_one_text(self):
        self.add("detaljplan", self.PLAN_AREA)
        self.add("anvandning_yta", "MultiPolygon(((0 0, 40 0, 40 100, 0 100, 0 0)))", beteckning="B")
        self.assertEqual(self.texts(), [("B", 20, 50)])

    def test_a_text_moved_by_hand_replaces_the_text_of_the_nearest_part_only(self):
        self.add("detaljplan", self.PLAN_AREA)
        self.add("anvandning_yta", self.PARTS, beteckning="B", label_x=90.0, label_y=80.0)  # i den högra delen
        self.assertEqual(self.texts(), [("B", 20, 50), ("B", 90, 80)])

    def test_a_text_moved_outside_the_area_belongs_to_the_nearest_part(self):
        self.add("detaljplan", self.PLAN_AREA)
        self.add("anvandning_yta", self.PARTS, beteckning="B", label_x=-5.0, label_y=80.0)  # utanför den vänstra
        self.assertEqual(self.texts(), [("B", -5, 80), ("B", 80, 50)])

    def test_every_part_of_a_property_line_gets_the_designation(self):
        self.add("detaljplan", self.PLAN_AREA)
        self.add("egenskap_linje", "MultiLineString((5 50, 35 50),(65 50, 95 50))", beteckning="m1")
        self.assertEqual([(text, x) for text, x, _y in self.texts()], [("m₁", 20), ("m₁", 80)])

    def test_a_moved_text_of_a_line_in_several_parts_ends_up_at_the_new_place(self):
        self.add("detaljplan", self.PLAN_AREA)
        self.add("egenskap_linje", "MultiLineString((5 50, 35 50),(65 50, 95 50))", beteckning="m1", label_x=80.0,
                 label_y=80.0)
        found = self.texts()
        self.assertTrue(found, "texten ritas")
        self.assertEqual({(x, y) for _text, x, y in found}, {(80, 80)}, found)

    def test_the_leader_line_goes_into_the_part_nearest_to_the_moved_text(self):
        from qgis.core import QgsGeometry
        from rita_detaljplan.core import symbology
        big = "((0 0, 60 0, 60 60, 0 60, 0 0))"  # ytans innersta punkt ligger i den stora delen
        small = "((80 0, 90 0, 90 10, 80 10, 80 0))"
        line = self.evaluate(symbology._leader_geometry(3.5, 3.5, 0.4), f"MultiPolygon({big},{small})",
                             beteckning="e1", label_x=110.0, label_y=5.0)
        start = QgsGeometry.fromPointXY(line.asPolyline()[0])
        self.assertTrue(QgsGeometry.fromWkt(f"Polygon{small}").contains(start), line.asWkt(1))

    def test_a_property_is_wrapped_to_fit_the_narrowest_part(self):
        from qgis.core import QgsPalLayerSettings
        settings = self.layers["egenskap_yta"].labeling().settings()
        props = settings.dataDefinedProperties()
        wrap = props.property(QgsPalLayerSettings.Property.AutoWrapLength).expressionString()
        wide = "((0 0, 400 0, 400 20, 0 20, 0 0))"
        narrow = "((500 0, 540 0, 540 20, 500 20, 500 0))"
        both = self.evaluate(wrap, f"MultiPolygon({wide},{narrow})", beteckning="e1")
        alone = self.evaluate(wrap, f"MultiPolygon({narrow})", beteckning="e1")
        self.assertEqual(both, alone)
        self.assertLess(both, self.evaluate(wrap, f"MultiPolygon({wide})", beteckning="e1"))

    def test_every_part_with_a_slope_gets_its_own_arrow(self):
        self.add("detaljplan", self.PLAN_AREA)
        self.add("egenskap_yta", self.PARTS, beteckning="1:20", symbol="Största/minsta lutning", bestammelser=1)
        restyle(QgsProject.instance(), 1000)
        self.layers["egenskap_yta"].setLabelsEnabled(False)  # bara pilen: testmiljön har inga typsnitt
        image = self.render_job(["egenskap_yta"]).renderedImage()

        def dark(x_from, x_to):  # mörka bildpunkter i mitten av en del, långt från dess kanter
            return sum(1 for x in range((x_from + 10) * 4, (x_to + 10) * 4) for y in range(160, 320)
                       if image.pixelColor(x, y).red() < 200)

        self.assertGreater(dark(8, 32), 20, "pilen i den vänstra delen")
        self.assertGreater(dark(68, 92), 20, "pilen i den högra delen")
        self.assertEqual(dark(44, 56), 0, "ingen pil mellan delarna")

    def test_a_project_saved_with_one_text_for_all_parts_is_restyled_once_when_it_is_opened(self):
        from qgis.core import QgsReadWriteContext, QgsVectorLayerSimpleLabeling, QgsAbstractVectorLayerLabeling
        from qgis.PyQt.QtXml import QDomDocument
        from rita_detaljplan.core import symbology
        restyle(QgsProject.instance(), 1000)
        self.assertFalse(upgrade_symbology(QgsProject.instance()), "en ny plan har redan text på varje del")
        for table in ("anvandning_yta", "egenskap_yta", "egenskap_linje"):
            layer = self.layers[table]
            # sparat och inläst igen (som i en projektfil) ska inställningen finnas kvar
            document = QDomDocument("labeling")
            labeling = layer.labeling()
            element = labeling.save(document, QgsReadWriteContext())
            document.appendChild(element)
            layer.setLabeling(QgsAbstractVectorLayerLabeling.create(element, QgsReadWriteContext()))
            self.assertTrue(symbology.has_labels_per_part(layer, table), table)
            settings = layer.labeling().settings()  # så som en äldre version sparade texterna
            if table == "egenskap_linje":
                settings.labelPerPart = False
            else:
                settings.geometryGenerator = ('make_point(coalesce("label_x", x(centroid($geometry))), '
                                              'coalesce("label_y", y(centroid($geometry))))')
            layer.setLabeling(QgsVectorLayerSimpleLabeling(settings))
            self.assertFalse(symbology.has_labels_per_part(layer, table), table)
            self.assertTrue(upgrade_symbology(QgsProject.instance()), f"{table} ritas om")
            self.assertTrue(symbology.has_labels_per_part(self.layers[table], table), table)
            self.assertFalse(upgrade_symbology(QgsProject.instance()), "bara en gång")


@unittest.skipUnless(HAVE_QGIS, "QGIS Python behövs")
class LabelTests(RenderCase):
    def settings(self, table):
        return self.layers[table].labeling().settings()

    def test_the_texts_of_areas_have_a_rotation_from_the_label_rot_field_but_lines_and_points_do_not(self):
        from qgis.core import QgsPalLayerSettings
        rotation = QgsPalLayerSettings.Property.LabelRotation
        for table in ("anvandning_yta", "egenskap_yta"):
            labeling = self.layers[table].labeling()  # mellanleden i variabler: temporära PyQGIS-objekt kraschar
            settings = labeling.settings()
            props = settings.dataDefinedProperties()
            self.assertTrue(props.isActive(rotation), table)
            # en yta med lutningspil får en egen vinkel (se SlopeArrowTests), alla andra den lagrade
            self.assertIn('ELSE "label_rot" END', props.property(rotation).expressionString(), table)
        for table in ("egenskap_linje", "egenskap_punkt"):
            labeling = self.layers[table].labeling()
            settings = labeling.settings()
            props = settings.dataDefinedProperties()
            self.assertFalse(props.isActive(rotation), table)

    def test_digits_in_designations_are_shown_as_subscripts(self):
        from qgis.core import QgsExpression, QgsExpressionContext, QgsExpressionContextUtils
        layer = self.layers["egenskap_yta"]
        f = self.add("egenskap_yta", INSIDE, beteckning="e1 a12 R")
        context = QgsExpressionContext(QgsExpressionContextUtils.globalProjectLayerScopes(layer))
        context.setFeature(f)
        expression = QgsExpression(self.settings("egenskap_yta").fieldName)
        self.assertEqual(expression.evaluate(context), "e₁ a₁₂ R", expression.evalErrorString())
        self.assertEqual(f["beteckning"], "e1 a12 R", "lagrad beteckning är oförändrad")

    def test_a_slope_ratio_keeps_plain_digits_but_other_designations_are_still_subscripted(self):
        from qgis.core import QgsExpression, QgsExpressionContext, QgsExpressionContextUtils
        layer = self.layers["egenskap_yta"]
        f = self.add("egenskap_yta", INSIDE, beteckning="e1 1:20 a12 1:2,5")
        context = QgsExpressionContext(QgsExpressionContextUtils.globalProjectLayerScopes(layer))
        context.setFeature(f)
        expression = QgsExpression(self.settings("egenskap_yta").fieldName)
        self.assertEqual(expression.evaluate(context), "e₁ 1:20 a₁₂ 1:2,5", expression.evalErrorString())

    def test_a_missing_designation_gives_an_empty_label(self):
        from qgis.core import QgsExpression, QgsExpressionContext, QgsExpressionContextUtils
        f = self.add("egenskap_yta", INSIDE)
        context = QgsExpressionContext(QgsExpressionContextUtils.globalProjectLayerScopes(self.layers["egenskap_yta"]))
        context.setFeature(f)
        self.assertFalse(QgsExpression(self.settings("egenskap_yta").fieldName).evaluate(context))

    def test_the_use_text_is_clearly_larger_than_the_property_text(self):
        use, prop = self.settings("anvandning_yta"), self.settings("egenskap_yta")
        self.assertGreaterEqual(use.format().size(), 1.5 * prop.format().size())

    def test_the_property_label_is_placed_inside_its_own_area_and_yields_to_the_use_label(self):
        from qgis.core import Qgis, QgsPalLayerSettings
        prop, use = self.settings("egenskap_yta"), self.settings("anvandning_yta")
        self.assertEqual(prop.placement, Qgis.LabelPlacement.OverPoint, "på en fast punkt inne i den egna ytan")
        self.assertEqual(prop.placementSettings().overlapHandling(), Qgis.LabelOverlapHandling.AllowOverlapIfRequired)
        self.assertEqual(prop.quadOffset, QgsPalLayerSettings.QuadrantOver)
        self.assertEqual((prop.xOffset, prop.yOffset), (0, 0), "ingen förskjutning bort från den egna ytan")
        self.assertGreater(use.priority, prop.priority, "användningens text placeras först")

    def test_the_property_label_is_wrapped_to_the_area_or_to_the_text_box_the_user_made(self):
        from qgis.core import QgsPalLayerSettings
        wrap = QgsPalLayerSettings.Property.AutoWrapLength
        prop = self.settings("egenskap_yta")
        props = prop.dataDefinedProperties()  # mellanleden i variabler: temporära PyQGIS-objekt kraschar
        expression = props.property(wrap).expressionString()
        self.assertIn('"label_w"', expression, "en omformad textruta styr bredden")
        self.assertIn("bounds_width(@element)", expression, "annars ytans bredd (den smalaste delens)")
        self.assertTrue(prop.useMaxLineLengthForAutoWrap)
        use_settings = self.settings("anvandning_yta")
        use_props = use_settings.dataDefinedProperties()
        use = use_props.property(wrap)
        self.assertTrue(use.isActive(), "användningens text radbryts om användaren omformat textrutan")
        self.assertIn('"label_w"', use.expressionString())
        self.assertNotIn("bounds_width", use.expressionString(), "men aldrig efter ytans bredd")

    def test_a_use_label_wraps_only_when_the_text_box_has_been_reshaped(self):
        plan = "MultiPolygon(((0 0, 100 0, 100 60, 0 60, 0 0)))"
        self.add("detaljplan", plan)
        feature = self.add("anvandning_yta", plan, bestammelser=1, farg="Gul", beteckning="ABCDE FGHIJ")
        layers = self.in_map_order(["anvandning_yta"])

        def size():
            image = self.render(layers, extent=(-5, -5, 105, 65), size=440)
            dark = [(x, y) for x in range(440) for y in range(440) if is_dark(image.pixelColor(x, y))]
            return (max(x for x, _ in dark) - min(x for x, _ in dark), max(y for _, y in dark) - min(y for _, y in dark))

        width, height = size()
        layer = self.layers["anvandning_yta"]
        layer.changeAttributeValue(feature.id(), layer.fields().indexOf("label_w"), 8.0)
        narrow_width, narrow_height = size()
        self.assertLess(narrow_width, width, "en smal textruta ger smalare text")
        self.assertGreater(narrow_height, height, "och fler rader")

    def test_a_narrow_area_wraps_a_long_designation_onto_several_lines(self):
        from qgis.core import QgsExpression, QgsExpressionContext, QgsExpressionContextUtils, QgsPalLayerSettings
        layer = self.layers["egenskap_yta"]
        narrow = self.add("egenskap_yta", "MultiPolygon(((0 0, 12 0, 12 100, 0 100, 0 0)))", beteckning="e1 e2 f1")
        wide = self.add("egenskap_yta", "MultiPolygon(((0 0, 200 0, 200 100, 0 100, 0 0)))", beteckning="e1 e2 f1")
        prop = self.settings("egenskap_yta")
        expression = QgsExpression(prop.dataDefinedProperties().property(
            QgsPalLayerSettings.Property.AutoWrapLength).expressionString())

        def length(feature):
            context = QgsExpressionContext(QgsExpressionContextUtils.globalProjectLayerScopes(layer))
            context.setFeature(feature)
            return expression.evaluate(context)

        self.assertLess(length(narrow), length(wide))
        self.assertLess(length(narrow), len("e1 e2 f1"), "den smala ytan tvingar fram en radbrytning")
        layer.changeAttributeValue(narrow.id(), layer.fields().indexOf("label_w"), 40.0)
        self.assertGreater(length(layer.getFeature(narrow.id())), length(narrow), "en bredare textruta ger längre rader")

    def test_the_property_label_does_not_overlap_the_use_label_in_the_map(self):
        plan = "MultiPolygon(((0 0, 100 0, 100 60, 0 60, 0 0)))"
        self.add("detaljplan", plan)
        self.add("anvandning_yta", plan, bestammelser=1, farg="Gul", beteckning="BC")
        self.add("egenskap_yta", plan, bestammelser=1, beteckning="e1")
        image = self.render(self.in_map_order(["anvandning_yta", "egenskap_yta"]), extent=(-5, -5, 105, 65), size=440)
        columns = [x for x in range(440) if any(is_dark(image.pixelColor(x, y)) for y in range(440))]
        self.assertTrue(columns, "båda texterna ritas")
        blocks = 1 + sum(1 for a, b in zip(columns, columns[1:]) if b - a > 1)
        self.assertGreaterEqual(blocks, 2, "egenskapens text ligger vid sidan av användningens, inte över den")

    def test_the_use_label_is_central_forced_inside_always_shown_and_ahead_of_the_properties(self):
        use, prop = self.settings("anvandning_yta"), self.settings("egenskap_yta")
        self.assertTrue(use.centroidInside)
        self.assertTrue(use.displayAll)
        self.assertGreater(use.priority, prop.priority)
        self.assertFalse(prop.obstacleSettings().isObstacle())
        self.assertTrue(use.isExpression and prop.isExpression)
        self.assertTrue(self.settings("egenskap_linje").isExpression)

    def leader_layers(self, table):
        """Ledlinjens linjeskikt i varje kategoris symbol (ett per kategori)."""
        from qgis.core import QgsGeometryGeneratorSymbolLayer
        renderer = self.layers[table].renderer()  # måste hållas vid liv: symbolerna ger pekare in i den
        self.keep = getattr(self, "keep", [])
        self.keep.append(renderer)
        found = []
        categories = renderer.categories()  # också den måste hållas vid liv
        self.keep.append(categories)
        for category in categories:
            symbol = category.symbol()
            self.keep.append(symbol)
            found.append([layer for layer in symbol.symbolLayers()
                          if isinstance(layer, QgsGeometryGeneratorSymbolLayer) and "label_x" in layer.geometryExpression()
                          and "Största/minsta lutning" not in layer.geometryExpression()])  # pilen är inte en ledlinje
        return found

    def test_a_leader_line_is_a_thin_line_layer_that_appears_only_when_the_text_is_outside_its_area(self):
        for table in ("anvandning_yta", "egenskap_yta"):
            per_category = self.leader_layers(table)
            self.assertTrue(per_category, table)
            for layers in per_category:
                self.assertEqual(len(layers), 1, f"{table}: en ledlinje i varje kategori")
                self.assertIn("intersects", layers[0].geometryExpression())
                line = layers[0].subSymbol()
                self.assertIsNotNone(line, table)
                self.assertEqual(line.color().name(), "#000000", table)
                self.assertLessEqual(line.width(), 0.3, "tunn linje")
            settings = self.settings(table)  # måste hållas vid liv: callout() ger en pekare in i den
            self.assertFalse(settings.callout() is not None and settings.callout().enabled(),
                             "en callout ritas inte för en text med egen punkt som geometri")

    def leader(self, table, feature):
        """Ledlinjen (en geometri) för en yta, enligt uttrycket i ytans ledlinjeskikt."""
        from qgis.core import QgsExpression, QgsExpressionContext, QgsExpressionContextUtils, QgsGeometry
        expression = self.leader_layers(table)[0][0].geometryExpression()
        context = QgsExpressionContext(QgsExpressionContextUtils.globalProjectLayerScopes(self.layers[table]))
        context.setFeature(feature)
        query = QgsExpression(expression)
        result = query.evaluate(context)
        self.assertFalse(query.hasEvalError(), query.evalErrorString())
        return QgsGeometry(result)

    def test_there_is_no_leader_line_for_a_text_that_is_not_moved_or_is_moved_within_its_area(self):
        plan = "MultiPolygon(((0 0, 100 0, 100 60, 0 60, 0 0)))"
        self.assertTrue(self.leader("anvandning_yta", self.add("anvandning_yta", plan)).isEmpty())
        self.assertTrue(self.leader("anvandning_yta", self.add("anvandning_yta", plan, label_x=40.0, label_y=20.0)).isEmpty())

    def test_the_leader_line_ends_a_little_inside_the_area_not_on_its_boundary(self):
        from qgis.core import QgsGeometry, QgsPointXY
        plan = "MultiPolygon(((0 0, 100 0, 100 60, 0 60, 0 0)))"
        feature = self.add("anvandning_yta", plan, label_x=130.0, label_y=30.0)
        line = self.leader("anvandning_yta", feature)
        self.assertFalse(line.isEmpty())
        points = [QgsPointXY(v.x(), v.y()) for v in line.vertices()]
        x, y = points[0].x(), points[0].y()
        self.assertTrue(feature.geometry().contains(QgsGeometry.fromPointXY(points[0])), "ändpunkten ligger inne i ytan")
        boundary_distance = min(x, 100 - x, y, 60 - y)  # ytan är en rektangel 100 x 60 m
        self.assertAlmostEqual(boundary_distance, 3.5, delta=0.05, msg="3,5 mm (3,5 m i skala 1:1000) från gränsen")
        self.assertAlmostEqual(y, 30.0, delta=0.05, msg="rakt in från den närmaste punkten på gränsen")

    def test_the_leader_line_stops_outside_the_text_box_so_it_does_not_cross_the_text(self):
        plan = "MultiPolygon(((0 0, 100 0, 100 60, 0 60, 0 0)))"
        feature = self.add("anvandning_yta", plan, beteckning="BCDE", label_x=140.0, label_y=30.0)
        line = self.leader("anvandning_yta", feature)  # i en variabel: vertices() pekar in i geometrin, som annars hinner frigöras
        points = list(line.vertices())
        outer = points[-1]
        # textens halva bredd: 4 tecken, 6 m hög text (6 mm i skala 1:1000), 0,62 av storleken per tecken
        half_width = 4 * 6.0 * 0.62 / 2
        self.assertGreater(140.0 - outer.x(), half_width, "linjen slutar före textrutan")
        self.assertLess(140.0 - outer.x(), half_width + 2.0, "men inte långt före den")

    def test_the_leader_end_never_goes_deeper_than_the_middle_of_a_narrow_area(self):
        narrow = "MultiPolygon(((0 0, 100 0, 100 1, 0 1, 0 0)))"
        feature = self.add("egenskap_yta", narrow, label_x=50.0, label_y=30.0)
        line = self.leader("egenskap_yta", feature)  # i en variabel: vertices() pekar in i geometrin, som annars hinner frigöras
        start = list(line.vertices())[0]
        self.assertTrue(feature.geometry().buffer(0.01, 4).contains(
            __import__("qgis.core", fromlist=["QgsGeometry"]).QgsGeometry.fromPointXY(
                __import__("qgis.core", fromlist=["QgsPointXY"]).QgsPointXY(start.x(), start.y()))))
        self.assertLessEqual(abs(start.y() - 0.5), 0.5, "högst till ytans mitt")

    def test_the_line_layers_get_no_leader_line_at_all(self):
        settings = self.settings("egenskap_linje")
        self.assertFalse(settings.callout() is not None and settings.callout().enabled())

    def test_the_leader_line_is_visible_when_the_text_is_moved_outside_and_absent_when_it_is_not(self):
        plan = "MultiPolygon(((0 0, 100 0, 100 60, 0 60, 0 0)))"
        self.add("detaljplan", plan)
        self.add("anvandning_yta", "MultiPolygon(((10 10, 40 10, 40 40, 10 40, 10 10)))",
                bestammelser=1, farg="Gul", beteckning="BC")

        def label_pixels(image, columns):
            return sum(1 for x in columns for y in range(120) if is_dark(image.pixelColor(x, y)))

        before = self.render(self.in_map_order(["anvandning_yta"]), extent=(-5, -5, 105, 65), size=120)
        far_right_columns = range(100, 120)  # långt till höger om ytan (x > 80 m): inget ska synas där ännu
        self.assertEqual(label_pixels(before, far_right_columns), 0)

        self.set_attr("anvandning_yta", "label_x", 90.0)
        self.set_attr("anvandning_yta", "label_y", 25.0)
        after = self.render(self.in_map_order(["anvandning_yta"]), extent=(-5, -5, 105, 65), size=120)
        self.assertGreater(label_pixels(after, far_right_columns), 0,
                           "texten och ledlinjen till ytan syns nu långt till höger om ytan")


@unittest.skipUnless(HAVE_QGIS, "QGIS Python behövs")
class PatternTests(RenderCase):
    """Prickmark, plusmark och ringprickad mark, och linjen för fastighetsindelning."""

    def categories(self, table="egenskap_yta"):
        renderer = self.layers[table].renderer()
        return renderer, {c.value(): c for c in renderer.categories()}

    def test_no_symbol_is_clipped_to_the_map_canvas(self):
        for table in ("detaljplan", "anvandning_yta", "egenskap_yta", "egenskap_linje", "hjalplinje"):
            renderer = self.layers[table].renderer()
            categories = renderer.categories() if hasattr(renderer, "categories") else []
            symbols = [c.symbol() for c in categories] or [renderer.symbol()]
            for symbol in symbols:
                self.assertFalse(symbol.clipFeaturesToExtent(), table)

    def test_point_patterns_draw_whole_markers(self):
        from qgis.core import QgsPointPatternFillSymbolLayer, Qgis
        _, categories = self.categories()
        checked = 0
        for name in ("Marken får endast förses med byggnadsverk under mark",
                     "Marken får endast förses med viss typ av byggnadsverk",
                     "Marken får inte förses med byggnad/byggnadsverk"):
            symbol = categories[name].symbol()
            patterns = [l for l in symbol.symbolLayers() if isinstance(l, QgsPointPatternFillSymbolLayer)]
            self.assertEqual(len(patterns), 1, name)
            self.assertEqual(patterns[0].clipMode(), Qgis.MarkerClipMode.CentroidWithin, name)
            checked += 1
        self.assertEqual(checked, 3)

    def test_plus_ground_uses_a_cross_marker_not_a_font_glyph(self):
        from qgis.core import QgsFontMarkerSymbolLayer, QgsPointPatternFillSymbolLayer, QgsSimpleMarkerSymbolLayer, Qgis
        _, categories = self.categories()
        symbol = categories["Marken får endast förses med viss typ av byggnadsverk"].symbol()
        pattern = next(l for l in symbol.symbolLayers() if isinstance(l, QgsPointPatternFillSymbolLayer))
        markers = pattern.subSymbol().symbolLayers()
        self.assertFalse(any(isinstance(m, QgsFontMarkerSymbolLayer) for m in markers))
        self.assertTrue(any(isinstance(m, QgsSimpleMarkerSymbolLayer) and m.shape() == Qgis.MarkerShape.Cross
                            for m in markers))

    def test_patterns_are_drawn_and_rings_reach_the_edge_whole(self):
        plan = "MultiPolygon(((0 0, 60 0, 60 30, 0 30, 0 0)))"
        self.add("detaljplan", plan)
        self.add("anvandning_yta", plan, bestammelser=1, farg="Gul", beteckning="BC")
        self.add("egenskap_yta", "MultiPolygon(((3 3, 20 3, 20 27, 3 27, 3 3)))", bestammelser=1, beteckning="e1",
                 symbol="Marken får endast förses med byggnadsverk under mark")
        image = self.render(self.in_map_order(["detaljplan", "anvandning_yta", "egenskap_yta"]),
                            extent=(-2, -2, 62, 32), size=800, reference=1000, dpi=384)
        # ringar: mörka pixlar innanför ytan finns, men ingen ring är avskuren av kanten (inga mörka pixlar utanför x < 3)
        inside = sum(1 for x in range(int(3.3 / 64 * 800) + 12, int(19.7 / 64 * 800)) for y in range(300, 500)
                     if is_dark(image.pixelColor(x, y)))
        self.assertGreater(inside, 30)

    def test_the_line_for_property_division_is_a_layer_of_every_property_symbol_and_has_no_fill_of_its_own(self):
        _, categories = self.categories()
        self.assertNotIn("Fastighetsindelning", categories, "fastighetsindelning är ingen fyllning utan en kantlinje")
        for name in ("", "Marken får endast förses med viss typ av byggnadsverk"):
            symbol = categories[name].symbol()
            lines = [l.subSymbol().symbolLayer(0).layerType() for l in symbol.symbolLayers()
                     if l.layerType() == "GeometryGenerator"]
            self.assertIn("MarkerLine", lines, f"markörer längs linjen (inte streck) i {name!r}")
        self.assertEqual(categories[""].symbol().symbolLayer(0).color().alpha(), 0, "ingen fyllning")

    def test_property_division_markers_do_not_double_up_at_boundary_cuts(self):
        # placements var tidigare "Interval|LastVertex|FirstVertex": när kantlinjen delas upp i flera bitar (se
        # symbology.hierarchical_boundary – gemensamma kanter klipps bort) tvingade det fram en markör i varje
        # bits båda ändar, vilket gav två tvärställda fyrkanter tätt intill varandra där bitarna möttes. Bara
        # jämnt fördelade markörer (Interval) nu.
        from qgis.core import Qgis
        from rita_detaljplan.core import symbology
        style = symbology.load_style()
        symbol = style.symbol("Fastighetsindelning")  # måste hållas vid liv: symbolLayer() returnerar en referens in i den
        layer = symbol.symbolLayer(0)
        self.assertEqual(layer.layerType(), "MarkerLine")
        self.assertEqual(layer.placements(), Qgis.MarkerLinePlacement.Interval)

    def test_a_property_division_area_is_drawn_with_that_line_and_no_fill(self):
        plan = "MultiPolygon(((0 0, 60 0, 60 30, 0 30, 0 0)))"
        self.add("detaljplan", plan)
        self.add("anvandning_yta", plan, bestammelser=1, farg="Gul", beteckning="BC")
        self.add("egenskap_yta", "MultiPolygon(((10 5, 50 5, 50 25, 10 25, 10 5)))", bestammelser=1, beteckning="a1",
                 symbol="Fastighetsindelning")
        with_symbol = self.render(self.in_map_order(["detaljplan", "anvandning_yta", "egenskap_yta"]),
                                  extent=(-2, -2, 62, 32), size=800, reference=1000, dpi=384)
        self.set_attr("egenskap_yta", "symbol", None)
        plain = self.render(self.in_map_order(["detaljplan", "anvandning_yta", "egenskap_yta"]),
                            extent=(-2, -2, 62, 32), size=800, reference=1000, dpi=384)
        different = sum(1 for x in range(0, 800, 2) for y in range(0, 800, 2)
                        if with_symbol.pixelColor(x, y) != plain.pixelColor(x, y))
        self.assertGreater(different, 50, "linjen för fastighetsindelning skiljer sig från egenskapsgränsen")
        fill = with_symbol.pixelColor(250, 250)
        self.assertGreater(fill.red(), 200, "ytan fylls inte")

    def test_an_area_with_both_property_division_and_cross_ground_draws_both(self):
        # En yta kan ha flera grafiska bestämmelser: fastighetsindelningens kantlinje och korsmarkens mönster ritas båda,
        # oavsett vilken som lades till först (förut ritades bara den första bestämmelsens symbol).
        plan = "MultiPolygon(((0 0, 60 0, 60 30, 0 30, 0 0)))"
        area = "MultiPolygon(((10 5, 50 5, 50 25, 10 25, 10 5)))"
        cross = "Marken får endast förses med viss typ av byggnadsverk"
        self.add("detaljplan", plan)
        self.add("anvandning_yta", plan, bestammelser=1, farg="Gul", beteckning="BC")
        self.add("egenskap_yta", area, bestammelser=2, beteckning="a1 e1", symbol=cross)
        order = self.in_map_order(["detaljplan", "anvandning_yta", "egenskap_yta"])

        def drawn(symbols):
            self.set_attr("egenskap_yta", "symbol", symbols)
            return self.render(order, extent=(-2, -2, 62, 32), size=800, reference=1000, dpi=384)

        def differs(one, other, x_range, y_range):
            """Antal bildpunkter som skiljer sig i ett område (kartkoordinater). Bilden är kvadratisk: 64 enheter bred,
            centrerad på (30, 15)."""
            scale = one.width() / 64
            xs = range(int((x_range[0] + 2) * scale), int((x_range[1] + 2) * scale))
            ys = range(int(one.height() / 2 - (y_range[1] - 15) * scale), int(one.height() / 2 - (y_range[0] - 15) * scale))
            return sum(1 for x in xs for y in ys if one.pixelColor(x, y) != other.pixelColor(x, y))

        only_cross, only_division = drawn(cross), drawn("Fastighetsindelning")
        inside, edge = ((14, 46), (8, 22)), ((9.0, 11.0), (6, 24))
        self.assertGreater(differs(only_cross, only_division, *inside), 50, "korsmarken syns inne i ytan")
        self.assertGreater(differs(only_cross, only_division, *edge), 50, "fastighetsindelningens linje syns vid kanten")
        for symbols in ("Fastighetsindelning|" + cross, cross + "|Fastighetsindelning"):
            both = drawn(symbols)
            self.assertEqual(differs(both, only_cross, *inside), 0, f"korsmarkens mönster ritas fullt ut ({symbols})")
            self.assertGreater(differs(both, only_cross, *edge), 50, f"fastighetsindelningens linje saknas ({symbols})")
            self.assertGreater(differs(both, only_division, *inside), 50, f"korsmarkens mönster saknas ({symbols})")


@unittest.skipUnless(HAVE_QGIS, "QGIS Python behövs")
class ReferenceScaleTests(RenderCase):
    def styled(self, scale):
        from rita_detaljplan.core.project import restyle
        self.add("detaljplan", PLAN)
        self.add("anvandning_yta", PLAN, bestammelser=1, farg="Gul", beteckning="BC")
        self.assertTrue(restyle(QgsProject.instance(), scale))

    def test_every_renderer_gets_the_reference_scale(self):
        self.styled(2000)
        for table in ("detaljplan", "anvandning_yta", "egenskap_yta", "egenskap_linje", "hjalplinje"):
            self.assertEqual(self.layers[table].renderer().referenceScale(), 2000, table)

    def test_a_new_plan_uses_the_setting_which_defaults_to_1_1000(self):
        from qgis.core import QgsSettings
        from rita_detaljplan.core import settings
        QgsSettings().remove(settings.KEY_REFERENCE_SCALE)
        self.assertEqual(settings.reference_scale(), 1000)
        self.assertEqual(self.layers["detaljplan"].renderer().referenceScale(), 1000)

    def test_text_sizes_follow_the_reference_scale(self):
        """Textens storlek i kartan (meter) är textens storlek på papper gånger referensskalan."""
        from qgis.core import Qgis

        def meters():
            layer = self.layers["anvandning_yta"]
            fmt = layer.labeling().settings().format()
            self.assertEqual(fmt.sizeUnit(), Qgis.RenderUnit.Millimeters, "mm skalas med referensskalan, som linjerna")
            return fmt.size() * layer.renderer().referenceScale() / 1000

        self.styled(1000)
        small = meters()
        self.styled(2000)
        self.assertAlmostEqual(meters(), 2 * small)

    def test_text_changes_size_with_the_zoom_exactly_as_lines_do(self):
        """Regression: texten skalades två gånger när man zoomade (angiven i kartenheter och dessutom skalad med
        referensskalan), så den växte dubbelt så snabbt som kartan och linjerna."""
        from qgis.core import Qgis, QgsMapSettings, QgsRenderContext
        self.styled(1000)
        layer = self.layers["anvandning_yta"]
        fmt = layer.labeling().settings().format()
        ratios = []
        for scale in (500, 1000, 2000, 4000):
            settings = QgsMapSettings()
            settings.setDestinationCrs(QgsCoordinateReferenceSystem("EPSG:3006"))
            settings.setOutputDpi(96)
            metres_per_pixel = scale * 0.0254 / 96
            settings.setOutputSize(QSize(1000, 1000))
            settings.setExtent(QgsRectangle(0, 0, 1000 * metres_per_pixel, 1000 * metres_per_pixel))
            context = QgsRenderContext.fromMapSettings(settings)
            context.setSymbologyReferenceScale(layer.renderer().referenceScale())
            text = context.convertToPainterUnits(fmt.size(), fmt.sizeUnit())
            line = context.convertToPainterUnits(2.0, Qgis.RenderUnit.Points)
            ratios.append(text / line)
        for ratio in ratios:
            self.assertAlmostEqual(ratio, ratios[0], places=3, msg=f"kvoten text/linje ska vara lika i alla skalor: {ratios}")

    def test_lines_get_thicker_when_the_reference_scale_is_larger_at_the_same_view(self):
        self.add("detaljplan", PLAN)
        thin = self.count(self.render(self.in_map_order(["detaljplan"]), reference=500), is_dark)
        thick = self.count(self.render(self.in_map_order(["detaljplan"]), reference=4000), is_dark)
        self.assertGreater(thick, thin * 2)


@unittest.skipUnless(HAVE_QGIS, "QGIS Python behövs")
class CoincidingBoundaryTests(RenderCase):
    """Där gränslinjer sammanfaller ska bara den högsta ritas: inga dubbla linjer."""

    def add_with_id(self, table, wkt, oid, **attrs):
        return self.add(table, wkt, objektidentitet=oid, **attrs)

    def edge_pixels(self, tables, y=60):
        image = self.render(self.in_map_order(tables), extent=(-2, -2, 102, 102))
        return sum(1 for x in range(0, 12) if is_dark(image.pixelColor(x, y)))

    def test_a_tiny_plan_keeps_its_whole_use_boundary(self):
        """En plan på någon meter (ritad nära origo) får inte förlora kantlinjer till toleransen."""
        plan = "MultiPolygon(((0 0, 1 0, 1 1, 0 1, 0 0)))"
        left = "MultiPolygon(((0 0, 0.5 0, 0.5 1, 0 1, 0 0)))"
        self.add_with_id("detaljplan", plan, "p")
        self.add_with_id("anvandning_yta", left, "a", bestammelser=1, farg="Gul")
        image = self.render(self.in_map_order(["anvandning_yta"]), extent=(-0.02, -0.02, 1.02, 1.02), size=400)
        column = [image.pixelColor(200, y) for y in range(60, 340)]  # den delade kanten x = 0,5
        self.assertGreater(sum(1 for c in column if is_dark(c)), 60, "kanten mitt i planen ritas")

    def test_a_use_does_not_draw_the_part_of_its_boundary_that_the_plan_boundary_already_draws(self):
        self.add_with_id("detaljplan", PLAN, "plan")
        self.add_with_id("anvandning_yta", PLAN, "a", bestammelser=1, farg="Gul")
        self.assertEqual(self.edge_pixels(["anvandning_yta"]), 0, "användningsgränsen på planens kant ritas inte")
        self.assertGreater(self.edge_pixels(["detaljplan"]), 0, "planområdesgränsen ritas")

    def test_without_a_plan_area_the_use_draws_its_whole_boundary(self):
        self.add_with_id("anvandning_yta", PLAN, "a", bestammelser=1, farg="Gul")
        self.assertGreater(self.edge_pixels(["anvandning_yta"]), 0)

    def test_two_neighbouring_uses_draw_their_shared_edge_only_once(self):
        self.add_with_id("detaljplan", PLAN, "plan")
        self.add_with_id("anvandning_yta", "MultiPolygon(((0 0, 50 0, 50 100, 0 100, 0 0)))", "a", bestammelser=1, farg="Gul")
        self.add_with_id("anvandning_yta", "MultiPolygon(((50 0, 100 0, 100 100, 50 100, 50 0)))", "b", bestammelser=1, farg="Blå")
        expression = self.generated_expression("anvandning_yta")
        lengths = {f["objektidentitet"]: self.evaluate(expression, f).length() for f in self.features("anvandning_yta")}
        self.assertAlmostEqual(lengths["a"], 100, delta=0.5, msg="a (lägst id) ritar den gemensamma kanten")
        self.assertAlmostEqual(lengths["b"], 0, delta=0.5, msg="b ritar den inte en gång till")

    def shared_edge_width(self, left_id, right_id):
        """Bredd (pixlar, störst över raderna) på gränsen mellan två användningar som ritas av den med lägst id."""
        for table in ("anvandning_yta", "detaljplan"):
            self.layers[table].selectAll()
            self.layers[table].deleteSelectedFeatures()
        self.add_with_id("detaljplan", PLAN, "plan")
        self.add_with_id("anvandning_yta", LEFT, left_id, bestammelser=1, farg="Gul")
        self.add_with_id("anvandning_yta", RIGHT, right_id, bestammelser=1, farg="Blå")
        image = self.render(self.in_map_order(["anvandning_yta"]), extent=(40, 40, 60, 60), size=200, reference=1000)
        return max(sum(1 for x in range(80, 120) if is_dark(image.pixelColor(x, y))) for y in range(200))

    def test_the_shared_edge_between_uses_is_as_wide_whichever_neighbour_draws_it(self):
        """Regression: grannen som ritades sist täckte hälften av den gemensamma kanten med sin fyllning, så
        användningsgränsen blev lika smal som en egenskapsgräns, men bara för vissa ytor och först efter sparande
        (då ändras ordningen). Alla fyllningar ritas nu före alla kantlinjer."""
        left_draws = self.shared_edge_width("a", "b")
        right_draws = self.shared_edge_width("b", "a")
        self.assertEqual(left_draws, right_draws)
        outer = self.shared_edge_width("a", "b")
        self.assertGreaterEqual(outer, 6, "hela linjebredden syns, inte halva")

    def test_every_layer_draws_all_fills_before_all_outlines(self):
        from qgis.core import QgsFillSymbolLayer, QgsRenderContext
        for table in ("detaljplan", "anvandning_yta", "egenskap_yta"):
            renderer = self.layers[table].renderer()
            self.assertTrue(renderer.usingSymbolLevels(), table)
            for symbol in renderer.symbols(QgsRenderContext()):
                for layer in symbol.symbolLayers():
                    expected = 0 if isinstance(layer, QgsFillSymbolLayer) else 1
                    self.assertEqual(layer.renderingPass(), expected, (table, layer.layerType()))

    def test_a_project_saved_by_an_older_version_is_restyled_once_when_it_is_opened(self):
        from qgis.core import QgsRenderContext
        from rita_detaljplan.core.project import restyle, upgrade_symbology
        project = QgsProject.instance()
        self.assertFalse(upgrade_symbology(project), "en ny plan har redan den nuvarande symbologin")
        restyle(project, 2500)
        for table in ("detaljplan", "anvandning_yta", "egenskap_yta"):  # så som en äldre version sparade dem
            renderer = self.layers[table].renderer()
            renderer.setUsingSymbolLevels(False)
            for symbol in renderer.symbols(QgsRenderContext()):
                for layer in symbol.symbolLayers():
                    layer.setRenderingPass(0)
        self.assertTrue(upgrade_symbology(project))
        for table in ("detaljplan", "anvandning_yta", "egenskap_yta"):
            self.assertTrue(self.layers[table].renderer().usingSymbolLevels(), table)
            self.assertEqual(self.layers[table].renderer().referenceScale(), 2500, "planens egen skala behålls")
        self.assertFalse(upgrade_symbology(project), "bara en gång")

    def test_labels_saved_in_map_units_by_an_older_version_are_restyled_when_the_project_is_opened(self):
        from qgis.core import Qgis, QgsVectorLayerSimpleLabeling
        from rita_detaljplan.core.project import restyle, upgrade_symbology
        project = QgsProject.instance()
        restyle(project, 2000)
        layer = self.layers["anvandning_yta"]
        settings = layer.labeling().settings()
        fmt = settings.format()
        fmt.setSizeUnit(Qgis.RenderUnit.MapUnits)  # så som äldre versioner sparade texterna
        fmt.setSize(6 * 2.0)
        settings.setFormat(fmt)
        layer.setLabeling(QgsVectorLayerSimpleLabeling(settings))
        self.assertTrue(upgrade_symbology(project))
        restored = layer.labeling().settings().format()
        self.assertEqual(restored.sizeUnit(), Qgis.RenderUnit.Millimeters)
        self.assertEqual(layer.renderer().referenceScale(), 2000, "planens egen skala behålls")
        self.assertFalse(upgrade_symbology(project), "bara en gång")

    def test_a_property_hides_edges_shared_with_the_plan_and_the_use(self):
        self.add_with_id("detaljplan", PLAN, "plan")
        self.add_with_id("anvandning_yta", "MultiPolygon(((0 0, 50 0, 50 100, 0 100, 0 0)))", "u", bestammelser=1, farg="Gul")
        # egenskapsytan har två kanter på användningens/planens kanter (x=0 och y=0) och två fria kanter
        self.add_with_id("egenskap_yta", "MultiPolygon(((0 0, 30 0, 30 40, 0 40, 0 0)))", "e", bestammelser=1)
        feature = next(iter(self.layers["egenskap_yta"].getFeatures()))
        visible = self.evaluate(self.generated_expression("egenskap_yta"), feature)
        self.assertAlmostEqual(visible.length(), 30 + 40, delta=1.0, msg="bara de två fria kanterna ritas")

    def test_the_boundary_of_the_plan_itself_is_never_reduced(self):
        self.add_with_id("detaljplan", PLAN, "plan")
        self.add_with_id("anvandning_yta", PLAN, "a", bestammelser=1, farg="Gul")
        renderer = self.layers["detaljplan"].renderer()
        symbol = renderer.symbol()
        self.assertFalse(any(l.layerType() == "GeometryGenerator" for l in symbol.symbolLayers()))

    def generated_expression(self, table):
        renderer = self.layers[table].renderer()
        categories = renderer.categories()  # behåll referensen: symbolen ägs av kategorin (annars kraschar det)
        symbol = categories[0].symbol()
        generator = next(l for l in symbol.symbolLayers() if l.layerType() == "GeometryGenerator")
        return str(generator.geometryExpression())

    def evaluate(self, expression, feature):
        from qgis.core import QgsExpression, QgsExpressionContext, QgsExpressionContextUtils, QgsGeometry
        layer = next(l for l in self.layers.values() if l.getFeature(feature.id()).isValid()
                     and l.getFeature(feature.id())["objektidentitet"] == feature["objektidentitet"])
        context = QgsExpressionContext()
        context.appendScopes(QgsExpressionContextUtils.globalProjectLayerScopes(layer))
        context.setFeature(feature)
        result = QgsExpression(expression).evaluate(context)
        return result if isinstance(result, QgsGeometry) else QgsGeometry()


@unittest.skipUnless(HAVE_QGIS, "QGIS Python behövs")
class PropertyTests(RenderCase):
    def test_a_property_area_is_transparent_with_its_own_boundary(self):
        self.add("egenskap_yta", INSIDE, bestammelser=1)
        image = self.render(self.in_map_order(["egenskap_yta"]))
        self.assertEqual(self.rgb(image.pixelColor(35, 60)), (255, 255, 255), "insidan är genomskinlig")
        self.assertGreater(self.count(image, is_dark), 20, "egenskapsgränsen ritas")

    def test_a_property_without_a_provision_is_hatched(self):
        self.add("egenskap_yta", INSIDE)
        image = self.render(self.in_map_order(["egenskap_yta"]))
        self.assertGreater(self.count(image, is_orange), 30)

    def test_a_line_with_a_boverket_symbol_is_drawn(self):
        self.add("egenskap_linje", LINE_INSIDE, bestammelser=1, symbol="Utfart får inte finnas")
        image = self.render(self.in_map_order(["egenskap_linje"]))
        self.assertGreater(self.count(image, lambda c: c.red() < 200 or c.blue() < 200), 10)

    def test_a_line_without_a_provision_is_drawn_dashed_orange(self):
        self.add("egenskap_linje", LINE_INSIDE)
        image = self.render(self.in_map_order(["egenskap_linje"]))
        self.assertGreater(self.count(image, is_orange), 5)


@unittest.skipUnless(HAVE_QGIS, "QGIS Python behövs")
class LayerOrderForPdfTests(RenderCase):
    """En PDF med vektorutskrift har inga blandningslägen: användningens täckande färg döljer det som ligger under den.
    Egenskapernas mönster (prickmark, plusmark, snedstreck) måste därför ritas ovanpå användningen."""

    def test_only_the_use_layer_has_a_blend_mode_and_it_multiplies_with_the_base_map_under_the_plan(self):
        for layer in self.layers.values():
            if layer.isSpatial():
                expected = (QPainter.CompositionMode.CompositionMode_Multiply if layer.name() == "Användning (yta)"
                            else QPainter.CompositionMode.CompositionMode_SourceOver)
                self.assertEqual(layer.blendMode(), expected, layer.name())
                self.assertEqual(layer.featureBlendMode(), QPainter.CompositionMode.CompositionMode_SourceOver, layer.name())

    def test_the_base_map_under_the_plan_shows_through_the_use_colour(self):
        """Transparensen: en linje i grundkartan syns genom användningens färg (Multiplicera), som den alltid gjort."""
        from qgis.core import QgsFeature, QgsGeometry, QgsLineSymbol, QgsVectorLayer
        self.add("anvandning_yta", PLAN)
        self.set_attr("anvandning_yta", "bestammelser", 1)
        self.set_attr("anvandning_yta", "farg", "Gul")
        base = QgsVectorLayer("LineString?crs=EPSG:3006", "grund", "memory")
        feature = QgsFeature()
        feature.setGeometry(QgsGeometry.fromWkt("LINESTRING(20 0, 20 100)"))
        base.dataProvider().addFeatures([feature])
        base.renderer().setSymbol(QgsLineSymbol.createSimple({"color": "0,0,0", "width": "3", "width_unit": "Pixel"}))
        QgsProject.instance().addMapLayer(base, False)
        QgsProject.instance().layerTreeRoot().addLayer(base)  # under planens grupp
        image = self.render([self.layers["anvandning_yta"], base])
        row = [image.pixelColor(x, 60) for x in range(SIZE)]
        self.assertTrue(any(is_dark(c) for c in row[25:36]), "grundkartans linje syns genom den gula användningen")
        self.assertEqual(self.rgb(row[80]), FARGER["Gul"], "och användningen har sin färg där inget ligger under")

    def test_a_project_saved_by_an_older_version_gets_the_properties_over_the_use(self):
        project = QgsProject.instance()
        group = find_plan_group(project)
        use, prop = self.layers["anvandning_yta"], self.layers["egenskap_yta"]
        old = group.findLayer(prop.id())
        group.insertLayer(group.children().index(group.findLayer(use.id())) + 1, prop)  # som förut: användningen ovanför
        group.removeChildNode(old)
        order = lambda: [n.layer().name() for n in group.findLayers()]  # noqa: E731
        self.assertLess(order().index("Användning (yta)"), order().index("Egenskap (yta)"))
        self.assertTrue(upgrade_symbology(project))
        self.assertLess(order().index("Egenskap (yta)"), order().index("Användning (yta)"))
        self.assertEqual(use.blendMode(), QPainter.CompositionMode.CompositionMode_Multiply, "transparensen mot grundkartan finns kvar")
        self.assertFalse(upgrade_symbology(project), "andra gången finns inget att göra")


PDF_DASH = re.compile(rb"\[([^\]]*)\]\s*([\-\d.eE+]+)\s*d\b")


def pdf_dash_arrays(path):
    """Alla strecksatser (operatorn d) i en PDF, som listor med tal."""
    data = Path(path).read_bytes()
    found = []
    for match in re.finditer(rb"stream\r?\n", data):
        try:
            text = zlib.decompress(data[match.end():data.find(b"endstream", match.end())])
        except zlib.error:
            continue
        found += [[float(v) for v in m.group(1).split()] for m in PDF_DASH.finditer(text)]
    return found


@unittest.skipUnless(HAVE_QGIS, "QGIS Python behövs")
class DashPatternTests(RenderCase):
    """Streckade linjer ska inte ha luckor på noll längd: Acrobat godtar dem inte i en PDF ("Streckargument är ogiltiga")."""

    @staticmethod
    def render_line(symbol, length=600):
        image = QImage(length, 30, QImage.Format.Format_ARGB32)
        image.fill(0)
        painter = QPainter(image)
        context = QgsRenderContext.fromQPainter(painter)
        symbol.startRender(context)
        symbol.renderPolyline(QPolygonF([QPointF(0, 15), QPointF(length, 15)]), None, context)
        symbol.stopRender(context)
        painter.end()
        return image

    def test_the_stylebooks_plan_boundary_has_a_zero_length_gap_that_is_taken_away(self):
        original = load_style().symbol("Planområdesgräns")
        self.assertEqual(original.symbolLayer(0).customDashVector()[-1], 1e-06, "stilbiblioteket har luckan")
        cleaned = _tidy(original.clone())
        line = cleaned.symbolLayer(0)
        self.assertEqual(list(line.customDashVector()), [16, 4, 4, 4, 16, 4])
        self.assertEqual(line.dashPatternOffset(), 8, "mönstret börjar likadant som förut")

    def test_the_cleaned_boundary_is_drawn_like_the_original_pattern(self):
        original = load_style().symbol("Planområdesgräns")
        line = original.symbolLayer(0)
        line.setAlignDashPattern(False)  # det enda andra _tidy ändrar, så att bara luckan jämförs
        line.setTweakDashPatternOnCorners(False)
        before, after = self.render_line(original), self.render_line(_tidy(original.clone()))
        differing = sum(1 for x in range(before.width()) for y in range(before.height())
                        if before.pixel(x, y) != after.pixel(x, y))
        self.assertLess(differing, 40, "bara kantutjämningen vid skarvarna får skilja")

    def test_dashed_lines_are_not_aligned_to_the_line_since_qgis_then_writes_one_long_dash_array_per_line(self):
        self.add("detaljplan", PLAN)
        restyle(QgsProject.instance(), 1000)
        aligned = []

        def collect(symbol):
            for layer in symbol.symbolLayers():
                if isinstance(layer, QgsSimpleLineSymbolLayer) and layer.useCustomDashPattern():
                    aligned.append(layer.alignDashPattern() or layer.tweakDashPatternOnCorners())
                inner = layer.subSymbol() if hasattr(layer, "subSymbol") else None
                if inner is not None:
                    collect(inner)

        for layer in self.layers.values():
            renderer = layer.renderer() if layer.isSpatial() else None
            for symbol in (renderer.symbols(QgsRenderContext()) if renderer is not None else []):
                collect(symbol)
        self.assertTrue(aligned)
        self.assertFalse(any(aligned))

    def test_no_symbol_in_any_plan_layer_has_a_gap_shorter_than_the_limit(self):
        self.add("detaljplan", PLAN)
        restyle(QgsProject.instance(), 1000)
        gaps = []

        def collect(symbol):
            for layer in symbol.symbolLayers():
                if isinstance(layer, QgsSimpleLineSymbolLayer) and layer.useCustomDashPattern():
                    gaps.extend(list(layer.customDashVector())[1::2])
                inner = layer.subSymbol() if hasattr(layer, "subSymbol") else None
                if inner is not None:
                    collect(inner)

        for layer in self.layers.values():
            renderer = layer.renderer() if layer.isSpatial() else None
            for symbol in (renderer.symbols(QgsRenderContext()) if renderer is not None else []):
                collect(symbol)
        self.assertTrue(gaps, "inga streckade linjer hittades")
        self.assertGreaterEqual(min(gaps), MIN_DASH_GAP)

    def test_a_pattern_whose_only_gap_is_zero_becomes_a_solid_line(self):
        line = QgsSimpleLineSymbolLayer()
        line.setUseCustomDashPattern(True)
        line.setCustomDashVector([5.0, 1e-06])
        _clean_dash_pattern(line)
        self.assertFalse(line.useCustomDashPattern())

    def test_a_zero_gap_in_the_middle_joins_the_dashes_around_it(self):
        line = QgsSimpleLineSymbolLayer()
        line.setUseCustomDashPattern(True)
        line.setCustomDashVector([4.0, 2.0, 3.0, 0.0, 5.0, 2.0])
        _clean_dash_pattern(line)
        self.assertEqual(list(line.customDashVector()), [4.0, 2.0, 8.0, 2.0])
        self.assertEqual(line.dashPatternOffset(), 0)

    def test_a_project_with_the_old_aligned_dash_patterns_is_restyled_when_it_is_opened(self):
        self.add("detaljplan", PLAN)
        project = QgsProject.instance()
        plan = self.layers["detaljplan"]
        self.assertFalse(has_fragile_dashes(plan.renderer()))
        old = plan.renderer().clone()
        for symbol in old.symbols(QgsRenderContext()):
            line = symbol.symbolLayers()[-1].subSymbol().symbolLayer(0) if hasattr(symbol.symbolLayers()[-1], "subSymbol")                 and symbol.symbolLayers()[-1].subSymbol() else symbol.symbolLayers()[-1]
            line.setAlignDashPattern(True)
            line.setCustomDashVector([8.0, 4.0, 4.0, 4.0, 16.0, 4.0, 8.0, 1e-06])
        plan.setRenderer(old)
        self.assertTrue(has_fragile_dashes(plan.renderer()))
        self.assertTrue(upgrade_symbology(project))
        self.assertFalse(has_fragile_dashes(plan.renderer()))
        self.assertFalse(upgrade_symbology(project))

    def test_a_pdf_with_vector_output_has_no_dash_gap_that_acrobat_refuses(self):
        self.add("detaljplan", PLAN)
        self.add("anvandning_yta", LEFT, bestammelser=1, farg="Gul")
        self.add("egenskap_yta", INSIDE, bestammelser=1)
        self.add("egenskap_linje", LINE_INSIDE, bestammelser=1, symbol="Stängsel ska finnas")
        project = QgsProject.instance()
        restyle(project, 1000)
        layout = QgsPrintLayout(project)
        layout.initializeDefaults()
        item = QgsLayoutItemMap(layout)
        item.attemptResize(QgsLayoutSize(200, 200, QgsUnitTypes.LayoutMillimeters))
        item.setCrs(QgsCoordinateReferenceSystem("EPSG:3006"))
        item.setExtent(QgsRectangle(-5, -5, 105, 105))
        layout.addLayoutItem(item)
        settings = QgsLayoutExporter.PdfExportSettings()
        settings.forceVectorOutput = True
        out = self.dir / "plankarta.pdf"
        self.assertEqual(QgsLayoutExporter(layout).exportToPdf(str(out), settings), QgsLayoutExporter.ExportResult.Success)
        arrays = [a for a in pdf_dash_arrays(out) if a]
        self.assertTrue(arrays, "planen har streckade linjer i PDF:en")
        self.assertGreaterEqual(min(min(a) for a in arrays), 0.05, f"strecksats med lucka nära noll: {arrays}")
        self.assertLessEqual(max(len(a) for a in arrays), 6, "ett kort mönster, inte ett utrullat för hela linjen (Acrobat godtog som mest 6 tal)")


if __name__ == "__main__":
    unittest.main()
