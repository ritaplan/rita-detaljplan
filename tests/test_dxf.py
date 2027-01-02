"""DXF-exporten: filens uppbyggnad (utan QGIS) och att plankartans symboler, lager och texter följer med (kräver QGIS)."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from plan_case import HAVE_QGIS, INSIDE, LEFT, LINE_INSIDE, PLAN, RIGHT, PlanCase  # noqa: E402
from rita_detaljplan.core import dxf  # noqa: E402

if HAVE_QGIS:
    from qgis.core import QgsGeometry
    from osgeo import ogr
    from rita_detaljplan.core import export_boundary, export_dxf, symbology

PRICKMARK = "Marken får inte förses med byggnad/byggnadsverk"
KORSMARK = "Marken får endast förses med viss typ av byggnadsverk"


def tags(text):
    lines = text.splitlines()
    return list(zip((line.strip() for line in lines[::2]), lines[1::2]))


def objects(text, section="ENTITIES"):
    """Objekten i en del av filen: [(typ, [(kod, värde), ...]), ...]."""
    found, inside = [], False
    for code, value in tags(text):
        if code == "2" and value == section and found == []:
            inside = True
        elif inside and (code, value) == ("0", "ENDSEC"):
            break
        elif inside and code == "0":
            found.append((value, []))
        elif inside and found:
            found[-1][1].append((code, value))
    return found


def first(entity, code):
    return next((value for c, value in entity[1] if c == code), None)


class DrawingTests(unittest.TestCase):
    def sample(self):
        drawing = dxf.Drawing()
        line = drawing.linetype("STRECK", [2.0, 1.0], "Streck")
        layer = drawing.layer("Gräns å/ä", (255, 0, 0), line, 0.5)
        drawing.polyline(layer, [(0, 0), (10, 0), (10, 5)], True, width_mm=0.5)
        block = drawing.block("RING", lambda d: d.polyline("0", [(-1, 0), (1, 0)], True, [1, 1]))
        drawing.insert(layer, block, (3, 4), 30)
        drawing.row(layer, block, (0, 0), 90, 2.0)
        drawing.fill(layer, [[(0, 0), (10, 0), (10, 5), (0, 0)]])
        drawing.text(layer, "e₁₂ {a}\nb", (1, 2), 2.5, drawing.style("Rita", "arial.ttf"))
        return drawing

    def test_every_handle_is_unique_and_every_owner_exists(self):
        text = self.sample().content()
        pairs = [pair for pair in tags(text) if pair[0] != "999"]
        start = pairs.index(("2", "TABLES"))
        handles = [value for code, value in pairs[start:] if code in ("5", "105")]
        self.assertEqual(len(handles), len(set(handles)))
        owners = {value for code, value in pairs[start:] if code == "330"} - {"0"}
        self.assertLessEqual(owners, set(handles))
        seed = next(pairs[i + 1][1] for i, pair in enumerate(pairs) if pair == ("9", "$HANDSEED"))
        self.assertGreater(int(seed, 16), max(int(h, 16) for h in handles))

    def test_all_places_in_the_template_are_filled(self):
        self.assertNotIn("@", dxf.Drawing().content())
        for name in ("HEADER", "LTYPE", "LAYER", "STYLE", "BLOCK_RECORD", "BLOCKS", "ENTITIES"):
            self.assertEqual(dxf.TEMPLATE.read_text(encoding="utf-8").count(f"999\n@{name}@\n"), 1, name)

    def test_layer_names_keep_swedish_letters_but_no_forbidden_characters(self):
        self.assertEqual(dxf.layer_name("Användning B/C*"), "Användning B-C-")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "a.dxf"
            self.sample().save(path)
            self.assertIn("Gräns å-ä", path.read_bytes().decode("utf-8"))

    def test_digits_in_a_designation_are_lowered_and_special_characters_are_escaped(self):
        self.assertEqual(dxf.mtext("e₁₂"), "e{\\H0.7x;\\S^ 12;}")
        self.assertEqual(dxf.mtext("a{b}\\\nc"), "a\\{b\\}\\\\\\Pc")
        self.assertEqual(dxf.mtext("a\r\n\tb\x00"), "a\\P b")

    def test_black_follows_the_background_and_other_colours_are_exact(self):
        layers = {first(o, "2"): o for o in objects(self.sample().content(), "TABLES") if o[0] == "LAYER"}
        self.assertEqual(first(layers["Gräns å-ä"], "420"), str(255 << 16))
        self.assertEqual(first(layers["0"], "62"), "7")

    def test_a_long_row_is_few_objects_but_has_every_marker(self):
        text = self.sample().content()
        inserts = {}  # block -> det som ligger i det
        name = None
        for kind, pairs in objects(text, "BLOCKS"):
            if kind == "BLOCK":
                self.assertIsNone(name, "ett block får inte börja inne i ett annat")
                name = first((kind, pairs), "2")
                inserts[name] = []
            elif kind == "ENDBLK":
                name = None
            elif kind == "INSERT":
                inserts[name].append((float(first((kind, pairs), "10")), first((kind, pairs), "2")))

        def places(block, x):
            return [x] if block == "RING" else [p for at, inner in inserts[block] for p in places(inner, x + at)]

        row = [e for e in objects(text) if e[0] == "INSERT"][1:]
        self.assertLess(len(row), 10)
        found = sorted(p for e in row for p in places(first(e, "2"), float(first(e, "10"))))
        self.assertEqual(found, [2.0 * i for i in range(90)])

    def test_rows_go_through_the_area_but_not_through_its_holes(self):
        square = [(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)]
        hole = [(4, 4), (6, 4), (6, 6), (4, 6), (4, 4)]
        found = [(y, left, right) for _index, y, left, right in dxf.rows([square, hole], 4, 1)]
        self.assertEqual(found, [(1, 0, 10), (5, 0, 4), (5, 6, 10), (9, 0, 10)])
        self.assertEqual(len(list(dxf.rows([[(0, 0), (5, 5), (0, 10)]], 5, 0))), 2, "en linje genom ett hörn räknas en gång")

    def test_ezdxf_finds_no_errors(self):
        try:
            import ezdxf
        except ImportError:
            self.skipTest("ezdxf finns inte")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "a.dxf"
            self.sample().save(path)
            audit = ezdxf.readfile(path).audit()
        self.assertEqual([e.message for e in [*audit.errors, *audit.fixes]], [])


@unittest.skipUnless(HAVE_QGIS, "QGIS Python behövs")
class ExportTests(PlanCase):
    def use(self, wkt, label, colour="Gul"):
        self.add("anvandning_yta", wkt, bestammelser=1, beteckning=label, farg=colour)

    def export(self, scale=1000):
        self.text = export_dxf.build(self.layers, scale).content()
        return objects(self.text)

    def on(self, entities, layer, kind=None):
        return [e for e in entities if first(e, "8") == "DP_" + layer and kind in (None, e[0])]

    def test_each_kind_of_boundary_is_on_its_own_layer_and_a_shared_edge_is_drawn_once(self):
        self.add("detaljplan", PLAN)
        self.use(LEFT, "B")
        self.use(RIGHT, "GATA", "Ljusgrå")
        found = self.export()
        self.assertEqual(len(self.on(found, "Planområdesgräns", "LWPOLYLINE")), 1)
        uses = self.on(found, "Användningsgräns", "LWPOLYLINE")
        self.assertEqual(len(uses), 1, "bara gränsen mellan användningarna: resten är planområdesgräns")
        self.assertEqual([round(float(v)) for c, v in uses[0][1] if c == "10"], [50, 50])

    def test_the_fill_has_the_colour_of_the_use_and_a_layer_for_each_designation(self):
        self.use(LEFT, "B")
        self.use(RIGHT, "GATA", "Ljusgrå")
        self.export()
        layers = {first(o, "2"): o for o in objects(self.text, "TABLES") if o[0] == "LAYER"}
        for name, colour in (("B", "Gul"), ("GATA", "Ljusgrå")):
            r, g, b = symbology.FARGER[colour]
            self.assertEqual(first(layers["DP_Användning " + name], "420"), str(r << 16 | g << 8 | b))

    def test_a_pattern_is_one_block_for_each_area(self):
        """Inte en skraffering: LibreCAD och QCAD läser inte mönster som beskrivs i filen."""
        for symbol, layer in ((PRICKMARK, "Prickmark"), (KORSMARK, "Korsmark")):
            with self.subTest(layer):
                self.add("egenskap_yta", INSIDE, bestammelser=1, symbol=symbol, beteckning="")
                found = self.on(self.export(), layer)
                self.assertEqual([e[0] for e in found], ["INSERT"])
        self.assertEqual({first(e, "2") for e in objects(self.text) if e[0] == "HATCH"} - {"SOLID"}, set())

    def test_the_boundaries_have_line_types_that_other_programs_know(self):
        self.add("detaljplan", PLAN)
        self.use(LEFT, "B")
        self.use(RIGHT, "GATA", "Ljusgrå")
        self.add("egenskap_yta", INSIDE, bestammelser=1, beteckning="e1")
        self.export()
        layers = {first(o, "2"): first(o, "6") for o in objects(self.text, "TABLES") if o[0] == "LAYER"}
        defined = {first(o, "2") for o in objects(self.text, "TABLES") if o[0] == "LTYPE"}
        for name, linetype in export_dxf.LINETYPES.items():
            self.assertEqual(layers["DP_" + name], linetype)
            self.assertIn(linetype, defined, "måtten följer med i filen")

    def test_every_symbol_in_the_map_has_a_layer(self):
        self.assertEqual(set(export_dxf.FILL_LAYERS), {*symbology.AREA_SYMBOLS, symbology.UNASSIGNED})
        self.assertEqual(set(export_dxf.LINE_LAYERS), {*symbology.LINE_SYMBOLS, symbology.UNASSIGNED})

    def test_all_kinds_of_objects_can_be_exported(self):
        # var för sig: av två gränser på samma plats ritas bara den ena
        for n, symbol in enumerate((*symbology.AREA_SYMBOLS, "Fastighetsindelning", symbology.SLOPE_SYMBOL), 1):
            box = QgsGeometry.fromWkt(INSIDE)
            box.translate(40 * n, 0)
            self.add("egenskap_yta", box.asWkt(), bestammelser=1, symbol=symbol, beteckning="e1")
        self.add("egenskap_yta", INSIDE, bestammelser=1, sekundar=1, beteckning="e2")
        self.add("egenskap_yta", INSIDE)
        for symbol in (*symbology.LINE_SYMBOLS, ""):
            self.add("egenskap_linje", LINE_INSIDE, bestammelser=1, symbol=symbol)
        self.add("egenskap_linje", LINE_INSIDE)
        self.add("egenskap_punkt", "MultiPoint((20 20))")
        found = self.export()
        for layer in ("Fastighetsindelning", "Lutningspil", "Sekundär egenskapsgräns", "Saknar bestämmelse", "Utfartsförbud",
                      "Stängsel", "Egenskapslinje", "Ringprickad mark"):
            self.assertTrue(self.on(found, layer), layer)
        blocks = {first(o, "2") for o in objects(self.text, "BLOCKS") if o[0] == "BLOCK"}
        self.assertLessEqual({first(e, "2") for e in found if e[0] == "INSERT"}, blocks)

    def test_a_moved_and_turned_text_stands_where_the_user_put_it(self):
        self.add("egenskap_yta", INSIDE, bestammelser=1, beteckning="e1", label_x=12.0, label_y=13.0, label_rot=30.0)
        text, = self.on(self.export(), "Beteckning egenskap", "MTEXT")
        self.assertEqual((first(text, "10"), first(text, "20"), first(text, "50")), ("12", "13", "330"))
        self.assertIn("e{\\H0.7x;\\S^ 1;}", first(text, "1"))

    def test_a_height_is_written_beside_its_point(self):
        self.add("egenskap_punkt", "MultiPoint((20 20))", bestammelser=1, beteckning="+31,8")
        text, = self.on(self.export(), "Beteckning egenskap", "MTEXT")
        self.assertEqual(first(text, "1"), "+31,8")

    def test_sizes_follow_the_scale(self):
        self.use(LEFT, "B")
        heights = [float(first(self.on(self.export(scale), "Beteckning användning")[0], "40")) for scale in (500, 1000)]
        self.assertAlmostEqual(heights[1], 2 * heights[0])

    def test_a_hole_in_an_area_is_left_empty(self):
        self.use("MultiPolygon(((0 0, 50 0, 50 50, 0 50, 0 0), (10 10, 20 10, 20 20, 10 20, 10 10)))", "B")
        hatch, = self.on(self.export(), "Användning B", "HATCH")
        self.assertEqual(first(hatch, "91"), "2")

    def test_helper_layers_are_left_out(self):
        self.add("detaljplan", PLAN)
        before = len(self.export())
        self.add("hjalplinje", LINE_INSIDE)
        self.assertEqual(len(self.export()), before)

    def test_an_unwritable_file_is_explained(self):
        self.add("detaljplan", PLAN)
        with self.assertRaisesRegex(export_dxf.DxfError, "Kunde inte skriva"):
            export_dxf.export(self.layers, 1000, self.dir / "saknas" / "a.dxf")


if HAVE_QGIS:
    import rita_detaljplan
    from test_toolbar import GuiCase
else:
    GuiCase = unittest.TestCase


@unittest.skipUnless(HAVE_QGIS, "QGIS Python behövs")
class MenuTests(GuiCase):
    def setUp(self):
        super().setUp()
        self.plugin = rita_detaljplan.classFactory(self.iface)
        self.plugin.initGui()
        self.addCleanup(self.plugin.unload)

    def test_the_menu_saves_the_active_plan(self):
        self.add("detaljplan", PLAN)
        action = next(a for a in self.plugin.actions if a.text() == "Exportera plankartan till DXF…")
        target = self.dir / "karta.dxf"
        with mock.patch("rita_detaljplan.plugin.QFileDialog.getSaveFileName", return_value=(str(target), "")):
            action.trigger()
        self.assertIn("DP_Planområdesgräns", target.read_text(encoding="utf-8"))

    def test_nothing_is_saved_when_the_user_cancels(self):
        self.add("detaljplan", PLAN)
        with mock.patch("rita_detaljplan.plugin.QFileDialog.getSaveFileName", return_value=("", "")), \
                mock.patch("rita_detaljplan.plugin.export_dxf.export") as export:
            self.assertIsNone(self.plugin.export_dxf())
        export.assert_not_called()

    def save_boundary(self, name, kind=""):
        target = self.dir / name
        with mock.patch("rita_detaljplan.plugin.QFileDialog.getSaveFileName", return_value=(str(target), kind)):
            return self.plugin.export_boundary()

    def test_the_boundary_is_saved_as_a_shape_with_every_file_and_the_name_lantmateriet_wants(self):
        self.add("detaljplan", "MultiPolygon(((0 0, 100 0, 100 100, 0 100, 0 0),(40 40, 60 40, 60 60, 40 60, 40 40)))",
                 namn="Kv Åsnan", beteckning="DP 1")
        path = self.save_boundary("grans.shp")
        self.assertEqual([p.suffix for p in export_boundary.files_of(path)], list(export_boundary.SHAPE_PARTS))
        source = ogr.Open(str(path))
        layer = source.GetLayer(0)
        feature = layer.GetNextFeature()
        self.assertEqual((layer.GetFeatureCount(), feature["TYP"], feature["PLANNAMN"], feature["BETECKNING"]),
                         (1, "DETALJPLANEGRÄNS", "Kv Åsnan", "DP 1"))
        self.assertAlmostEqual(feature.GetGeometryRef().GetArea(), 9600)
        self.assertIn("SWEREF99", layer.GetSpatialRef().GetName().replace(" ", ""))
        self.assertTrue(any(".shx" in m for m in self.messages()), self.messages())

    def test_the_boundary_as_dxf_is_one_closed_line_for_each_ring_and_nothing_else(self):
        self.add("detaljplan", "MultiPolygon(((0 0, 100 0, 100 100, 0 100, 0 0),(40 40, 60 40, 60 60, 40 60, 40 40)))")
        self.add("anvandning_yta", LEFT)
        found = objects(self.save_boundary("grans.dxf").read_text(encoding="utf-8"))
        self.assertEqual([(kind, first((kind, rest), "8"), first((kind, rest), "70")) for kind, rest in found],
                         [("LWPOLYLINE", "DETALJPLANEGRÄNS", "129")] * 2)

    def test_a_name_without_an_extension_gets_the_chosen_format_but_never_overwrites(self):
        self.add("detaljplan", PLAN)
        self.assertEqual(self.save_boundary("grans", "DXF (*.dxf)").name, "grans.dxf")
        self.assertIsNone(self.save_boundary("grans", "DXF (*.dxf)"))
        self.assertEqual(self.save_boundary("grans").name, "grans.shp")

    def test_a_boundary_that_cannot_be_written_is_reported(self):
        self.add("detaljplan", PLAN)
        for name in ("saknas/a.shp", "saknas/a.dxf"):
            self.assertIsNone(self.save_boundary(name))
        self.assertEqual(sum("Kunde inte spara planområdesgränsen" in m for m in self.messages()), 2, self.messages())

    def test_the_dialog_for_delivery_and_export_leads_to_both(self):
        from rita_detaljplan.gui.ngp_dialog import BOUNDARY, DXF
        self.add("detaljplan", PLAN)
        toolbar = self.plugin.toolbar
        for choice, name in ((BOUNDARY, "b.shp"), (DXF, "k.dxf")):
            target = self.dir / name
            with mock.patch.object(toolbar, "_ask_ngp", return_value=choice), \
                    mock.patch("rita_detaljplan.plugin.QFileDialog.getSaveFileName", return_value=(str(target), "")):
                self.assertTrue(toolbar.deliver())
            self.assertTrue(target.exists())


if __name__ == "__main__":
    unittest.main()
