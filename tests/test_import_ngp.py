"""Tolkningen av en leverans (import_ngp.parse), och att den kan skrivas till en ny plan (kräver QGIS för geometrin)."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from plan_case import HAVE_QGIS, INSIDE, PLAN, PlanCase, pick, pump  # noqa: E402

if HAVE_QGIS:
    from rita_detaljplan.controller import PlanController
    from rita_detaljplan.core import import_ngp as im


def polygon(coords):
    return {"geometri": {"typ": "yta", "position": {"type": "Polygon", "coordinates": [coords]}}}


def linestring(coords):
    return {"geometri": {"typ": "linje", "position": {"type": "LineString", "coordinates": coords}}}


SQUARE = [[0, 0], [10, 0], [10, 10], [0, 10], [0, 0]]
OTHER_SQUARE = [[20, 0], [30, 0], [30, 10], [20, 10], [20, 0]]
LINE = [[0, 0], [10, 0]]
AREA_PERCENT = "DP_KM_Eg_Utnytt_StorstaAreaProc_ByggnadsEgen"
UUID_A, UUID_B = "11111111-2222-3333-4444-555555555555", "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
INSIDE_SQUARE = [[2, 2], [8, 2], [8, 8], [2, 8], [2, 2]]

PLAN_FEATURE = {"type": "Feature", "geometry": None, "properties": {
    "feature:typ": "detaljplan", "objektidentitet": "plan-1", "kommun": "Eskilstuna", "namn": "Kv Väktaren",
    "syfte": "Bostäder", "status": "samråd", "typ": "detaljplan", "beteckning": "DP 2026:1",
    "plangeometri": [polygon(SQUARE)],
}}


def use_feature(coords=SQUARE, ref="DP_KM_J2", **extra):
    return {"type": "Feature", "geometry": None, "properties": {
        "feature:typ": "användningsbestämmelse", "objektidentitet": f"row-{id(coords)}",
        "planbestammelsekatalogreferens": ref, "bestammelseformulering": "Bostäder", "bestammelsegeometri": [polygon(coords)],
        **extra,
    }}


def collection(*features):
    return {"type": "FeatureCollection", "feature:mediatyp": "x", "features": [PLAN_FEATURE, *features]}


@unittest.skipUnless(HAVE_QGIS, "QGIS Python behövs")
class ParseTests(unittest.TestCase):
    def test_a_collection_without_a_plan_feature_is_rejected(self):
        with self.assertRaises(im.ImportError_):
            im.parse({"type": "FeatureCollection", "features": []})

    def test_something_that_is_not_a_feature_collection_is_rejected(self):
        with self.assertRaises(im.ImportError_):
            im.parse({"type": "Feature"})

    def test_a_plan_without_geometry_is_rejected(self):
        broken = {"type": "FeatureCollection", "features": [
            {"type": "Feature", "geometry": None, "properties": {"feature:typ": "detaljplan"}}]}
        with self.assertRaises(im.ImportError_):
            im.parse(broken)

    def test_the_plan_attributes_are_read(self):
        plan = im.parse(collection())
        self.assertEqual((plan.attrs["kommun"], plan.attrs["namn"], plan.attrs["status"]),
                         ("Eskilstuna", "Kv Väktaren", "samråd"))
        self.assertAlmostEqual(plan.geometry.area(), 100.0)

    def test_two_provisions_on_the_same_geometry_become_one_area(self):
        plan = im.parse(collection(use_feature(), use_feature(ref="DP_KM_B1")))
        self.assertEqual(len(plan.areas), 1)
        self.assertEqual(plan.areas[0].table, "anvandning_yta")
        self.assertEqual([p.catalog_id for p in plan.areas[0].provisions], ["DP_KM_J2", "DP_KM_B1"])

    def test_provisions_on_different_geometries_become_different_areas(self):
        plan = im.parse(collection(use_feature(SQUARE), use_feature(OTHER_SQUARE)))
        self.assertEqual(len(plan.areas), 2)
        self.assertAlmostEqual(sum(a.geometry.area() for a in plan.areas), 200.0)

    def test_a_property_area_is_told_apart_from_a_property_line(self):
        area_feature = {"type": "Feature", "geometry": None, "properties": {
            "feature:typ": "egenskapsbestämmelse", "planbestammelsekatalogreferens": "DP_KM_E1",
            "bestammelseformulering": "e1", "bestammelsegeometri": [polygon(SQUARE)]}}
        line_feature = {"type": "Feature", "geometry": None, "properties": {
            "feature:typ": "egenskapsbestämmelse", "planbestammelsekatalogreferens": "DP_KM_UTFART",
            "bestammelseformulering": "Utfart", "bestammelsegeometri": [linestring(LINE)]}}
        plan = im.parse(collection(area_feature, line_feature))
        self.assertEqual({a.table for a in plan.areas}, {"egenskap_yta", "egenskap_linje"})

    def line_provision(self, *lines):
        return {"type": "Feature", "geometry": None, "properties": {
            "feature:typ": "egenskapsbestämmelse", "planbestammelsekatalogreferens": "DP_KM_UTFART",
            "bestammelseformulering": "Utfartsförbud", "bestammelsegeometri": [linestring(c) for c in lines]}}

    def test_a_line_shorter_than_a_millimeter_is_dropped_but_the_rest_of_the_provision_is_kept(self):
        """NGP har utfartsförbud med delar som bara är några tusendels millimeter långa. De blir en punkt när exporten
        avrundar till millimeter, och en bestämmelse utan geometri går inte att leverera."""
        tiny = [[141435.82121705913, 6568622.008482263], [141435.82121753102, 6568622.00848467]]
        plan = im.parse(collection(self.line_provision(LINE, tiny)))
        self.assertEqual(len(plan.areas), 1)
        self.assertAlmostEqual(plan.areas[0].geometry.length(), 10.0)

    def test_a_provision_with_only_lines_shorter_than_a_millimeter_is_skipped_with_a_warning(self):
        tiny = [[141435.82121705913, 6568622.008482263], [141435.82121753102, 6568622.00848467]]
        plan = im.parse(collection(self.line_provision(tiny)))
        self.assertEqual(plan.areas, [])
        self.assertTrue(any("mindre än en millimeter" in w for w in plan.warnings), plan.warnings)

    def test_a_sliver_area_that_collapses_at_a_millimeter_is_dropped(self):
        sliver = [[100, 100], [100.0004, 100], [100.0002, 100.0003], [100, 100]]
        feature = use_feature(ref="DP_KM_E1")
        feature["properties"]["feature:typ"] = "egenskapsbestämmelse"
        feature["properties"]["bestammelsegeometri"].append(polygon(sliver))
        plan = im.parse(collection(feature))
        self.assertAlmostEqual(plan.areas[0].geometry.area(), 100.0)

    def test_a_single_decision_document_outside_a_list_is_read(self):
        plan_feature = json.loads(json.dumps(PLAN_FEATURE))
        plan_feature["properties"]["beslutsinformation"] = [{
            "beslutstyp": "antagande av ny detaljplan", "datumAntagande": "2008-03-01",
            "beslutshandling": {"namn": "Plankarta", "referens": [{"identitet": "4f9f6968"}]}}]
        plan = im.parse({"type": "FeatureCollection", "features": [plan_feature]})
        self.assertEqual([d["roll"] for d in plan.documents], ["beslutshandling"])

    def test_a_secondary_property_boundary_is_detected(self):
        feature = use_feature(ref="DP_KM_E1")
        feature["properties"]["feature:typ"] = "egenskapsbestämmelse"
        feature["properties"]["sekundarEgenskapsgrans"] = True
        plan = im.parse(collection(feature))
        self.assertTrue(plan.areas[0].sekundar)

    def test_values_motive_and_optional_fields_are_carried_over(self):
        feature = use_feature()
        feature["properties"].update({
            "bestammelsevarde": [{"beskrivning": "hojd", "variabelvarde": "10", "vardetyp": "max", "enhet": "meter"}],
            "planbestammelsebeskrivning": {"motiv": "Bostäder behövs i området"},
            "giltighetstid": 24, "borjarGallaEfter": 6,
        })
        plan = im.parse(collection(feature))
        provision = plan.areas[0].provisions[0]
        self.assertEqual(provision.motiv, "Bostäder behövs i området")
        self.assertEqual(provision.values, [{"beskrivning": "hojd", "variabelvarde": "10", "vardetyp": "max",
                                            "enhet": "meter"}])
        self.assertEqual((provision.giltighetstid, provision.borjar_galla_efter), (24, 6))

    def test_a_feature_without_valid_geometry_is_skipped_with_a_warning(self):
        broken = use_feature()
        broken["properties"]["bestammelsegeometri"] = []
        plan = im.parse(collection(broken))
        self.assertEqual(plan.areas, [])
        self.assertTrue(any("hoppades över" in w for w in plan.warnings))

    def multi(self, kind, geometry_type, coordinates):
        return {"geometri": {"typ": kind, "position": {"type": geometry_type, "coordinates": coordinates}}}

    def property_feature(self, geometry, ref="DP_KM_E1", values=(), oid="aaaaaaaa-1", text="Största byggnadsarea"):
        return {"type": "Feature", "geometry": None, "properties": {
            "feature:typ": "egenskapsbestämmelse", "objektidentitet": oid, "planbestammelsekatalogreferens": ref,
            "bestammelseformulering": text, "bestammelsegeometri": [geometry], "bestammelsevarde": list(values)}}

    @staticmethod
    def number(value, name="area"):
        return {"datatyp": "decimaltal", "beskrivning": name, "variabelvarde": value, "vardetyp": "max", "enhet": "procent"}

    @staticmethod
    def word(value, name="typ"):
        return {"datatyp": "text", "beskrivning": name, "variabelvarde": value}

    def test_a_use_in_two_parts_is_read_as_one_area_in_two_parts(self):
        use = use_feature()
        use["properties"]["bestammelsegeometri"] = [self.multi("multiyta", "MultiPolygon", [[SQUARE], [OTHER_SQUARE]])]
        plan = im.parse(collection(use))
        self.assertEqual(plan.warnings, [])
        (area,) = plan.areas
        self.assertEqual((area.table, len(area.geometry.asMultiPolygon())), ("anvandning_yta", 2))
        self.assertAlmostEqual(area.geometry.area(), 200.0)

    def test_a_hole_in_a_part_of_a_multi_area_is_kept(self):
        hole = [[2, 2], [2, 4], [4, 4], [4, 2], [2, 2]]
        use = use_feature()
        use["properties"]["bestammelsegeometri"] = [self.multi("multiyta", "MultiPolygon", [[SQUARE, hole], [OTHER_SQUARE]])]
        self.assertAlmostEqual(im.parse(collection(use)).areas[0].geometry.area(), 196.0)

    def test_multi_properties_go_to_the_layer_of_their_kind(self):
        area = self.property_feature(self.multi("multiyta", "MultiPolygon", [[SQUARE], [OTHER_SQUARE]]))
        line = self.property_feature(self.multi("multilinje", "MultiLineString", [LINE, [[0, 5], [10, 5]]]), ref="L", oid="b")
        point = self.property_feature(self.multi("multipunkt", "MultiPoint", [[1, 1], [2, 2]]), ref="P", oid="c")
        plan = im.parse(collection(area, line, point))
        self.assertEqual(plan.warnings, [])
        self.assertEqual(sorted(a.table for a in plan.areas), ["egenskap_linje", "egenskap_punkt", "egenskap_yta"])
        by_table = {a.table: a.geometry for a in plan.areas}
        self.assertEqual(len(by_table["egenskap_linje"].asMultiPolyline()), 2)
        self.assertEqual(len(by_table["egenskap_punkt"].asMultiPoint()), 2)

    def test_the_height_of_a_multi_area_is_read_like_that_of_a_single_one(self):
        raised = [[[[x, y, 12.5] for x, y in SQUARE]], [[[x, y, 12.5] for x, y in OTHER_SQUARE]]]
        feature = self.property_feature(self.multi("multiyta", "MultiPolygon", raised))
        from rita_detaljplan.core import vertical
        feature["properties"]["vertikalAvgransning"] = vertical.UPWARD
        extent = im.parse(collection(feature)).areas[0].provisions[0].extent
        self.assertEqual((extent.lower, extent.upper), (None, 12.5))

    def test_a_skipped_provision_is_named_in_the_warning(self):
        broken = self.property_feature(self.multi("kurva", "Curve", []), oid="1234abcd-9999", text="Markreservat")
        (warning,) = im.parse(collection(broken)).warnings
        for part in ("Markreservat", "1234abcd", "kurva", "hoppades över"):
            self.assertIn(part, warning)

    def test_different_values_on_the_same_ground_are_warned_about_once(self):
        whole = self.property_feature(polygon(SQUARE), values=[self.number("25.0")], oid="1eddc2a4", text="Area 25 %")
        part = self.property_feature(polygon([[0, 0], [5, 0], [5, 10], [0, 10], [0, 0]]), values=[self.number("30.0")],
                                     oid="178da349", text="Area 30 %")
        other = self.property_feature(polygon([[5, 0], [10, 0], [10, 10], [5, 10], [5, 0]]), values=[self.number("30.0")],
                                      oid="cea39e7b", text="Area 30 %")
        warnings = im.parse(collection(whole, part, other)).warnings
        self.assertEqual(len(warnings), 1, warnings)
        for text in ("Olika värden", "100 m²", "Area 25 %", "1eddc2a4", "Area 30 %", "178da349"):
            self.assertIn(text, warnings[0])

    def test_neighbours_the_same_value_and_different_subjects_are_not_warned_about(self):
        left, right = polygon(SQUARE), polygon([[10, 0], [20, 0], [20, 10], [10, 10], [10, 0]])
        neighbours = [self.property_feature(left, values=[self.number("25")], oid="a"),
                      self.property_feature(right, values=[self.number("30")], oid="b")]
        self.assertEqual(im.parse(collection(*neighbours)).warnings, [], "delar bara en gräns")
        same = [self.property_feature(left, values=[self.number("30")], oid="a"),
                self.property_feature(left, values=[self.number("30.0")], oid="b")]
        self.assertEqual(im.parse(collection(*same)).warnings, [], "samma värde")
        subjects = [self.property_feature(left, values=[self.word("huvudbyggnad"), self.number("8")], oid="a"),
                    self.property_feature(left, values=[self.word("komplementbyggnad"), self.number("5")], oid="b")]
        self.assertEqual(im.parse(collection(*subjects)).warnings, [], "olika saker regleras")
        kinds = [self.property_feature(left, ref="E", values=[self.number("30")], oid="a"),
                 self.property_feature(left, ref="H", values=[self.number("8")], oid="b")]
        self.assertEqual(im.parse(collection(*kinds)).warnings, [], "olika bestämmelser")

    def test_heights_that_do_not_meet_are_not_in_conflict(self):
        low = [[[x, y, 3.0] for x, y in SQUARE]]
        high = [[[x, y, 6.0] for x, y in SQUARE]]
        from rita_detaljplan.core import vertical
        below = self.property_feature({"geometri": {"typ": "yta", "position": {"type": "Polygon", "coordinates": low}}},
                                      values=[self.number("25")], oid="a")
        below["properties"]["vertikalAvgransning"] = vertical.UPWARD  # upp till 3 m
        above = self.property_feature({"geometri": {"typ": "yta", "position": {"type": "Polygon", "coordinates": high}}},
                                      values=[self.number("30")], oid="b")
        above["properties"]["vertikalAvgransning"] = vertical.DOWNWARD  # från 6 m
        self.assertEqual(im.parse(collection(below, above)).warnings, [])

    def decided(self, decisions, *features):
        with_plan = {**PLAN_FEATURE, "properties": {**PLAN_FEATURE["properties"], "beslutsinformation": decisions}}
        return im.parse({"type": "FeatureCollection", "features": [with_plan, *features]})

    def test_every_decision_is_read_and_the_adoption_comes_first(self):
        plan = self.decided([{"diarienummerKommun": "KS 2", "beslutstyp": "antagande om ändring"}, {},
                             {"diarienummerKommun": "KS 1", "beslutstyp": "antagande av ny detaljplan"}])
        self.assertEqual([(d["nummer"], d["diarienummerKommun"]) for d in plan.decisions], [(1, "KS 1"), (2, "KS 2")])
        self.assertEqual(plan.decision["diarienummerKommun"], "KS 1")
        self.assertEqual(plan.warnings, [])

    def test_a_provision_knows_its_decisions_only_when_the_plan_has_several(self):
        feature = use_feature(objektidentitet=UUID_A)
        several = self.decided([{"diarienummerKommun": "KS 1", "planbestammelse": [UUID_A]},
                                {"diarienummerKommun": "KS 2", "planbestammelse": [UUID_A]}], feature)
        self.assertEqual(several.areas[0].provisions[0].beslut, "1; 2")
        single = self.decided([{"diarienummerKommun": "KS 1", "planbestammelse": [UUID_A]}], feature)
        self.assertIsNone(single.areas[0].provisions[0].beslut)
        self.assertNotIn("nummer", single.decision)

    def test_a_provision_given_twice_keeps_the_decisions_of_both(self):
        plan = self.decided([{"diarienummerKommun": "KS 1", "planbestammelse": [UUID_A]},
                             {"diarienummerKommun": "KS 2", "planbestammelse": [UUID_B]}],
                            use_feature(objektidentitet=UUID_A), use_feature(objektidentitet=UUID_B))
        self.assertEqual([p.beslut for p in plan.areas[0].provisions], ["1; 2"])

    def test_the_same_document_in_two_decisions_becomes_one_row(self):
        def handling(name):
            return {"innehall": ["plankarta"], "dokument": {"namn": name}}
        plan = self.decided([{"beslutshandling": [handling("Karta"), handling("Protokoll 1")]},
                             {"beslutshandling": [handling("Karta")]}])
        self.assertEqual([(d["namn"], d["beslut"]) for d in plan.documents], [("Karta", "1; 2"), ("Protokoll 1", "1")])

    def test_identity_and_version_are_read_but_only_when_the_identity_is_a_uuid(self):
        feature = use_feature(objektidentitet=UUID_A, objektversion=3, versionGiltigFran="2024-05-02T10:20:30Z")
        identity = im.parse(collection(feature)).areas[0].provisions[0].identity
        self.assertEqual((identity["objektidentitet"], identity["objektversion"]), (UUID_A, 3))
        self.assertTrue(identity["versionGiltigFran"].isValid())
        plan = im.parse(collection(use_feature(objektversion=3)))
        self.assertEqual((plan.identity, plan.areas[0].provisions[0].identity), ({}, {}))

    def test_documents_are_read_from_the_plan(self):
        properties = {**PLAN_FEATURE["properties"], "planbeskrivning": {"planbeskrivning": {"namn": "Beskrivning"}},
                     "beslutsinformation": [{"beslutshandling": [
                         {"innehall": ["plankarta", "beslutsprotokoll"], "dokument": {"namn": "Beslut"}}]}],
                     "planeringsunderlag": [{"huvudomrade": "geoteknik", "underlagstyp": "markundersokning",
                                             "underlag": {"namn": "Undersökning"}}]}
        with_plan = {**PLAN_FEATURE, "properties": properties}
        plan = im.parse({"type": "FeatureCollection", "features": [with_plan]})
        rolls = {d["roll"]: d for d in plan.documents}
        self.assertEqual(rolls["planbeskrivning"]["namn"], "Beskrivning")
        self.assertEqual(rolls["beslutshandling"]["innehall"], "plankarta; beslutsprotokoll")
        self.assertEqual(rolls["beslutshandling"]["namn"], "Beslut")
        self.assertEqual(rolls["planeringsunderlag"]["huvudomrade"], "geoteknik")


@unittest.skipUnless(HAVE_QGIS, "QGIS Python behövs")
class ReadFileTests(unittest.TestCase):
    """Filen läses som UTF-8 med eller utan BOM: några verktyg skriver en BOM först (två av 300 planer i NGP, dec 2026)."""

    def test_a_file_with_a_byte_order_mark_is_read(self):
        import json
        import tempfile

        from rita_detaljplan.json_transfer import read_delivery

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "plan.json"
            path.write_bytes(b"\xef\xbb\xbf" + json.dumps(collection(use_feature()), ensure_ascii=False).encode("utf-8"))
            data, plan = read_delivery(path)
        self.assertEqual(data["type"], "FeatureCollection")
        self.assertEqual(plan.attrs["namn"], "Kv Väktaren")


@unittest.skipUnless(HAVE_QGIS, "QGIS Python behövs")
class ControllerImportTests(PlanCase):
    """``PlanController.import_ngp`` (kräver en tom plan och den laddade katalogen)."""

    def setUp(self):
        super().setUp()
        self.errors, self.warnings = [], []
        self.controller = PlanController(self.errors.append, self.warnings.append)
        self.addCleanup(self.controller.detach)

    def test_importing_into_a_plan_that_already_has_an_area_is_refused(self):
        self.add("detaljplan", "MultiPolygon(((0 0, 10 0, 10 10, 0 10, 0 0)))")
        pump()
        with self.assertRaises(RuntimeError):
            self.controller.import_ngp(collection(), self.catalog)

    def test_an_unknown_catalog_reference_is_skipped_but_the_area_is_still_created(self):
        summary = self.controller.import_ngp(collection(use_feature(ref="DOES-NOT-EXIST")), self.catalog)
        self.assertEqual((summary.areas, summary.provisions, summary.skipped), (1, 0, 1))
        self.assertTrue(any("hoppades över" in w for w in summary.warnings))
        self.assertEqual(self.layers["anvandning_yta"].featureCount(), 1)
        self.assertEqual(self.layers["bestammelse"].featureCount(), 0)

    def test_a_known_reference_is_assigned_with_its_designation(self):
        entry = pick(self.catalog, "DP_KM_J2")
        summary = self.controller.import_ngp(collection(use_feature(ref=entry.id)), self.catalog)
        self.assertEqual((summary.areas, summary.provisions, summary.skipped), (1, 1, 0))
        self.assertEqual(self.warnings, [])
        (use,) = self.layers["anvandning_yta"].getFeatures()
        self.assertEqual(use["beteckning"], "J")
        self.assertEqual(self.layers["bestammelse"].featureCount(), 1)

    def test_the_plan_attributes_are_written(self):
        self.controller.import_ngp(collection(), self.catalog)
        self.assertEqual(self.controller.plan_values()["namn"], "Kv Väktaren")

    # -- planer ur NGP som inte följer pluginets regler för att rita (stickprov av 300 planer, dec 2026) -----------
    RIGHT = [[10, 0], [20, 0], [20, 10], [10, 10], [10, 0]]
    ACROSS = [[5, 2], [15, 2], [15, 8], [5, 8], [5, 2]]

    def prop(self, coords, kod, oid, values=None, text=None):
        entry = pick(self.catalog, kod or AREA_PERCENT)
        if kod is None:
            values = [{"datatyp": "decimaltal", "variabelvarde": "30", "beskrivning": "utnyttjandegrad",
                       "vardetyp": "max", "enhet": "procent"}]
            text = "Största byggnadsarea är 30 % av fastighetsarean."
        return {"type": "Feature", "geometry": None, "properties": {
            "feature:typ": "egenskapsbestämmelse", "objektidentitet": oid, "planbestammelsekatalogreferens": entry.id,
            "bestammelseformulering": text or entry.formulering, "bestammelsegeometri": [polygon(coords)],
            **({"bestammelsevarde": values} if values else {})}}

    def two_uses(self, *extra):
        housing = use_feature(SQUARE, ref=pick(self.catalog, "DP_KM_B2").id)
        flooding = use_feature(self.RIGHT, ref=pick(self.catalog, "DP_AP_Skydd_Oversvamning").id)
        plan = {**PLAN_FEATURE, "properties": {**PLAN_FEATURE["properties"],
                                               "plangeometri": [polygon([[0, 0], [20, 0], [20, 10], [0, 10], [0, 0]])]}}
        return self.controller.import_ngp({"type": "FeatureCollection", "features": [plan, housing, flooding, *extra]},
                                          self.catalog)

    def test_a_property_area_across_quarter_land_and_public_place_is_imported(self):
        summary = self.two_uses(self.prop(self.ACROSS, None, "p-1"))
        self.assertEqual((summary.provisions, summary.skipped, summary.kept), (3, 0, 0))

    def test_a_provision_without_its_form_underneath_is_kept_as_it_stands(self):
        from rita_detaljplan.controller import KEPT
        summary = self.two_uses(self.prop(INSIDE_SQUARE, "DP_AP_Eg_Markreservat_Spartrafik_Spartrafik", "p-1"))
        self.assertEqual((summary.provisions, summary.skipped, summary.kept), (3, 0, 1))
        line = next(line for line in summary.report if line.outcome == KEPT)
        self.assertIn("allmän plats", line.note)
        self.assertTrue(any("allmän plats" in issue.text for issue in self.controller.validate(self.catalog)))

    def test_a_provision_with_a_missing_value_is_kept_and_shown_by_the_check(self):
        summary = self.two_uses(self.prop(INSIDE_SQUARE, AREA_PERCENT, "p-1"))
        self.assertEqual((summary.provisions, summary.skipped, summary.kept), (3, 0, 1))
        self.assertEqual(self.layers["bestammelse"].featureCount(), 3)

    def test_the_same_provision_twice_on_the_same_land_is_read_once(self):
        kod = None
        summary = self.two_uses(self.prop(INSIDE_SQUARE, kod, "p-1"), self.prop(INSIDE_SQUARE, kod, "p-2"))
        self.assertEqual((summary.provisions, summary.skipped), (3, 0))
        self.assertTrue(any("två gånger" in w for w in summary.warnings), summary.warnings)

    def test_a_slope_delivered_as_a_point_is_kept_and_shown_by_the_check(self):
        entry = pick(self.catalog, "DP_KM_Eg_MarkensAnordOchVeg_Markforhallanden_StorstaLutning")
        self.assertFalse(entry.fits_layer("egenskap_punkt"))
        point = {"type": "Feature", "geometry": None, "properties": {
            "feature:typ": "egenskapsbestämmelse", "objektidentitet": "p-1", "planbestammelsekatalogreferens": entry.id,
            "bestammelseformulering": "Största lutning är 1:3.",
            "bestammelsevarde": [{"datatyp": "decimaltal", "variabelvarde": "1", "beskrivning": "lutning1"},
                                 {"datatyp": "decimaltal", "variabelvarde": "3", "beskrivning": "lutning2"}],
            "bestammelsegeometri": [{"geometri": {"typ": "punkt", "position": {"type": "Point",
                                                                             "coordinates": [5, 5]}}}]}}
        summary = self.two_uses(point)
        self.assertEqual((summary.provisions, summary.skipped, summary.kept), (3, 0, 1))
        self.assertEqual(self.layers["egenskap_punkt"].featureCount(), 1)
        self.assertTrue(any("annan typ av yta" in issue.text for issue in self.controller.validate(self.catalog)))

    def test_an_empty_decision_before_the_real_one_is_passed_over(self):
        plan = {**PLAN_FEATURE, "properties": {**PLAN_FEATURE["properties"], "beslutsinformation": [
            {"foregaendePlansBeteckning": []}, {"diarienummerKommun": "KS 2024/1"}]}}
        summary = self.controller.import_ngp({"type": "FeatureCollection", "features": [plan]}, self.catalog)
        self.assertEqual(self.controller.decision_values()["diarienummerKommun"], "KS 2024/1")
        self.assertFalse(any("beslut i leveransen" in w for w in summary.warnings), summary.warnings)

    def test_import_starts_an_edit_session_by_itself(self):
        for layer in self.layers.values():
            layer.rollBack()
        self.assertFalse(self.controller.editing)
        self.controller.import_ngp(collection(), self.catalog)
        self.assertTrue(self.controller.editing)


def in_crs(feature, epsg):
    """Samma bestämmelse eller plan, men med geometrin angiven i ett visst koordinatsystem (``koordinatsystemPlan``)."""
    properties = feature["properties"]
    for key in ("plangeometri", "bestammelsegeometri"):
        for description in properties.get(key) or []:
            description["geometri"]["koordinatsystemPlan"] = epsg
    return feature


# en kvadrat i Eskilstuna i SWEREF 99 16 30 (EPSG:3007), där filerna ofta ritas
SQUARE_3007 = [[151100.0, 6414800.0], [151200.0, 6414800.0], [151200.0, 6414900.0], [151100.0, 6414900.0],
               [151100.0, 6414800.0]]


def with_plan_in(epsg, coords):
    """En leverans där planen och en användningsyta ligger i ``epsg``."""
    import copy
    plan = copy.deepcopy(PLAN_FEATURE)
    plan["properties"]["plangeometri"] = [polygon(coords)]
    in_crs(plan, epsg)
    use = use_feature(coords)
    return {"type": "FeatureCollection", "feature:mediatyp": "x", "features": [plan, in_crs(use, epsg)]}


def old_entry(entry_id, typ, text, **extra):
    """En post från en äldre katalog: upphörd före 2020-10-01, ingen geometrityp."""
    from rita_detaljplan.core import catalog as cat
    return cat.CatalogEntry(id=entry_id, kod=extra.pop("kod", ""), formulering=text, typ=typ,
                            anvandningsform=extra.pop("anvandningsform", "Kvartersmark"), geometrityp="",
                            borjar_galla="2015-01-02", slutar_galla="2020-09-30", **extra)


def feature_of(kind, ref, text, coords=SQUARE, **extra):
    return {"type": "Feature", "geometry": None, "properties": {
        "feature:typ": kind, "objektidentitet": f"obj-{ref}-{len(text)}", "planbestammelsekatalogreferens": ref,
        "bestammelseformulering": text, "bestammelsegeometri": [polygon(coords)], **extra}}


@unittest.skipUnless(HAVE_QGIS, "QGIS Python behövs")
class OldCatalogImportTests(PlanCase):
    """En plan gjord med en äldre katalog: bestämmelserna behålls som de är (den gamla referensen och filens egen text),
    lagret avgörs av ytan och typen, och ingenting översätts till dagens katalog. Administrativa bestämmelser följer med."""

    def setUp(self):
        super().setUp()
        from rita_detaljplan.core import catalog as cat
        self.old_use = old_entry("11111111-1111-4111-8111-111111111111", "Användningsbestämmelse", "Bostäder", beteckning="B", farg="#ffd966",
                                 kod="DP_OLD_B")
        self.old_height = old_entry("22222222-2222-4222-8222-222222222222", "Egenskapsbestämmelse", "Högsta byggnadshöjd är 6,0 meter")
        self.admin = old_entry("33333333-3333-4333-8333-333333333333", "Administrativ bestämmelse", "Genomförandetiden är [antal:heltal] år",
                               anvandningsform="Planområdet")
        self.time = old_entry("44444444-4444-4444-8444-444444444444", "Administrativ bestämmelse",
                              "Genomförandetiden är [antal:heltal] år [text:text]", anvandningsform="Planområdet",
                              kod="DP_PO_Ad_Genomforande")
        self.catalog_with_old = cat.Catalog(self.catalog.release_id, self.catalog.release_name, self.catalog.published,
                                            [*self.catalog.entries, self.old_use, self.old_height, self.admin,
                                             self.time])
        self.errors, self.warnings = [], []
        self.controller = PlanController(self.errors.append, self.warnings.append)
        self.addCleanup(self.controller.detach)

    def import_old(self, *extra):
        return self.controller.import_ngp(collection(
            feature_of("användningsbestämmelse", "11111111-1111-4111-8111-111111111111", "Bostäder"),
            feature_of("egenskapsbestämmelse", "22222222-2222-4222-8222-222222222222", "Högsta byggnadshöjd är 6,0 meter",
                       bestammelsevarde=[{"datatyp": "decimaltal", "variabelvarde": "6,0", "beskrivning": "höjd",
                                          "vardetyp": "max", "enhet": "meter"}]),
            *extra), self.catalog_with_old)

    def rows(self):
        from rita_detaljplan.core import assignments
        return {r["planbestammelsekatalogreferens"]: r for r in assignments.read_rows(self.controller.project)}

    def test_an_old_use_and_an_old_property_are_carried_with_their_own_reference_and_text(self):
        summary = self.import_old()
        self.assertEqual((summary.provisions, summary.skipped, summary.old, summary.administrative), (2, 0, 2, 0))
        self.assertEqual(summary.warnings, ())
        rows = self.rows()
        self.assertEqual(rows["11111111-1111-4111-8111-111111111111"]["bestammelseformulering"], "Bostäder")
        self.assertEqual(rows["22222222-2222-4222-8222-222222222222"]["bestammelseformulering"], "Högsta byggnadshöjd är 6,0 meter")
        self.assertFalse(rows["22222222-2222-4222-8222-222222222222"]["avviker"], "filens egen text är inte en avvikelse från katalogen")
        self.assertIn("6,0", rows["22222222-2222-4222-8222-222222222222"]["bestammelsevarde"], "värdena behålls som de står i filen")

    def test_the_layer_is_decided_by_the_area_and_the_type_not_by_the_catalog(self):
        self.import_old()
        self.assertEqual(self.layers["anvandning_yta"].featureCount(), 1)
        self.assertEqual(self.layers["egenskap_yta"].featureCount(), 1)
        self.assertEqual(self.layers["bestammelse"].featureCount(), 2)

    def test_the_designation_colour_and_code_of_the_old_entry_follow_along(self):
        self.import_old()
        (use,) = self.layers["anvandning_yta"].getFeatures()
        self.assertEqual((use["beteckning"], use["farg"]), ("B", "#ffd966"))
        self.assertEqual(self.rows()["11111111-1111-4111-8111-111111111111"]["bestammelsekod"], "DP_OLD_B")

    def test_the_report_says_what_was_carried_without_translation(self):
        summary = self.import_old()
        self.assertEqual(len(summary.notes), 1)
        self.assertIn("2 bestämmelser från en äldre planbestämmelsekatalog behölls", summary.notes[0])
        self.assertIn("Högsta byggnadshöjd är 6,0 meter", summary.notes[0])
        self.assertIn("utan översättning", summary.notes[0])

    def test_nothing_is_guessed_an_unknown_reference_is_still_skipped(self):
        summary = self.controller.import_ngp(collection(
            feature_of("egenskapsbestämmelse", "finns-inte", "Okänd gammal bestämmelse")), self.catalog_with_old)
        self.assertEqual((summary.provisions, summary.skipped, summary.old), (0, 1, 0))

    def test_an_old_use_entry_on_a_property_object_is_refused_not_moved(self):
        summary = self.controller.import_ngp(collection(
            feature_of("egenskapsbestämmelse", "11111111-1111-4111-8111-111111111111", "Bostäder")), self.catalog_with_old)
        self.assertEqual((summary.provisions, summary.skipped), (0, 1))
        self.assertTrue(any("annan typ av yta" in w for w in summary.warnings), summary.warnings)

    def test_an_administrative_provision_is_carried_on_its_own_property_area(self):
        summary = self.import_old(feature_of("administrativ bestämmelse", "33333333-3333-4333-8333-333333333333", "Genomförandetiden är 5 år.",
                                             bestammelsevarde=[{"datatyp": "decimaltal", "variabelvarde": "5",
                                                                "beskrivning": "antal", "vardetyp": "exakt",
                                                                "enhet": "år"}],
                                             planbestammelsebeskrivning={"motiv": "Fem år räcker"}))
        self.assertEqual((summary.provisions, summary.skipped, summary.administrative), (3, 0, 1))
        self.assertEqual(len(summary.notes), 2)
        self.assertIn("1 administrativ bestämmelse behölls", summary.notes[1])
        row = self.rows()["33333333-3333-4333-8333-333333333333"]
        self.assertEqual((row["tabell"], row["bestammelseformulering"], row["motiv"]),
                         ("egenskap_yta", "Genomförandetiden är 5 år.", "Fem år räcker"))
        self.assertIn('"variabelvarde": "5"', row["bestammelsevarde"])

    def implementation_time(self, years="5", unit="år", **extra):
        return feature_of("administrativ bestämmelse", "44444444-4444-4444-8444-444444444444",
                          f"Genomförandetiden är {years} {unit} .",
                          bestammelsevarde=[{"datatyp": "decimaltal", "variabelvarde": years, "beskrivning": "antal",
                                             "vardetyp": "exakt", "enhet": unit}], reglerarDetaljplan="plan-1", **extra)

    def import_with_decision(self, decision, *extra):
        plan = {**PLAN_FEATURE, "properties": {**PLAN_FEATURE["properties"], "beslutsinformation": [decision]}}
        return self.controller.import_ngp({"type": "FeatureCollection", "features": [plan, *extra]},
                                          self.catalog_with_old)

    def test_the_administrative_implementation_time_is_not_added_a_second_time_to_the_plans_own(self):
        from rita_detaljplan.controller import FOLDED
        summary = self.import_with_decision({"genomforandetid": 60, "genomforandetidStartar": "2023-01-01"},
                                            self.implementation_time())
        self.assertEqual((summary.provisions, summary.folded, summary.skipped, summary.administrative), (0, 1, 0, 0))
        self.assertEqual(summary.areas, 0, "ytan fanns bara för genomförandetiden: ingen tom yta")
        self.assertEqual(self.layers["egenskap_yta"].featureCount(), 0)
        self.assertEqual(self.rows(), {})
        self.assertEqual(self.controller.decision_values()["genomforandetid"], 60)
        (line,) = summary.report
        self.assertEqual((line.outcome, line.old_code), (FOLDED, "DP_PO_Ad_Genomforande"))
        self.assertIn("står redan i planens uppgifter", line.note)
        self.assertEqual(summary.warnings, ())

    def test_an_implementation_time_the_plan_lacks_is_moved_to_the_plans_own_information(self):
        summary = self.import_with_decision({"diarienummerKommun": "KS 1"}, self.implementation_time("2"))
        self.assertEqual((summary.folded, summary.provisions), (1, 0))
        self.assertEqual(self.controller.decision_values()["genomforandetid"], 24)
        self.assertIn("fördes dit", summary.report[0].note)

    def test_an_implementation_time_is_moved_even_when_the_file_has_no_decision_at_all(self):
        summary = self.import_old(self.implementation_time("10"))
        self.assertEqual(summary.folded, 1)
        self.assertEqual(self.controller.decision_values()["genomforandetid"], 120)

    def test_a_different_implementation_time_keeps_the_plans_own_and_warns(self):
        summary = self.import_with_decision({"genomforandetid": 60}, self.implementation_time("3"))
        self.assertEqual(summary.folded, 1)
        self.assertEqual(self.controller.decision_values()["genomforandetid"], 60)
        self.assertTrue(any("skiljer sig" in w for w in summary.warnings), summary.warnings)

    def test_an_implementation_time_in_months_is_not_multiplied(self):
        self.import_with_decision({}, self.implementation_time("18", "månader"))
        self.assertEqual(self.controller.decision_values()["genomforandetid"], 18)

    def test_an_implementation_time_on_another_plan_is_carried_as_before(self):
        summary = self.import_old(feature_of(
            "administrativ bestämmelse", "44444444-4444-4444-8444-444444444444", "Genomförandetiden är 5 år .",
            bestammelsevarde=[{"datatyp": "decimaltal", "variabelvarde": "5", "beskrivning": "antal",
                               "vardetyp": "exakt", "enhet": "år"}], reglerarDetaljplan="en-annan-plan"))
        self.assertEqual((summary.folded, summary.administrative), (0, 1))

    def test_other_administrative_provisions_are_still_carried_next_to_a_folded_implementation_time(self):
        summary = self.import_old(self.implementation_time(),
                                  feature_of("administrativ bestämmelse", "33333333-3333-4333-8333-333333333333",
                                             "Markreservat"))
        self.assertEqual((summary.folded, summary.administrative, summary.provisions), (1, 1, 3))
        self.assertEqual(len(summary.report), 4)

    def test_an_administrative_provision_alone_gets_an_area_of_its_own(self):
        summary = self.controller.import_ngp(collection(
            feature_of("administrativ bestämmelse", "33333333-3333-4333-8333-333333333333", "Genomförandetiden är 5 år.")), self.catalog_with_old)
        self.assertEqual((summary.provisions, summary.administrative), (1, 1))
        self.assertEqual(self.layers["egenskap_yta"].featureCount(), 1)
        self.assertEqual(self.layers["anvandning_yta"].featureCount(), 0)

    def test_an_administrative_marker_on_a_current_property_entry_is_refused(self):
        entry = pick(self.catalog, layer="egenskap_yta", variables=False)
        summary = self.controller.import_ngp(collection(
            feature_of("administrativ bestämmelse", entry.id, entry.formulering)), self.catalog_with_old)
        self.assertEqual((summary.provisions, summary.skipped), (0, 1))

    def test_a_provision_that_regulates_the_plan_itself_points_at_the_new_plan(self):
        self.import_old(feature_of("administrativ bestämmelse", "33333333-3333-4333-8333-333333333333", "Genomförandetiden är 5 år.",
                                   reglerarDetaljplan="plan-1"))
        row = self.rows()["33333333-3333-4333-8333-333333333333"]
        (plan,) = self.layers["detaljplan"].getFeatures()
        self.assertEqual(row["reglerarDetaljplan"], plan["objektidentitet"])
        self.assertNotEqual(plan["objektidentitet"], "plan-1")

    def test_the_export_marks_the_administrative_provision_and_keeps_every_reference(self):
        self.import_old(feature_of("administrativ bestämmelse", "33333333-3333-4333-8333-333333333333", "Genomförandetiden är 5 år.",
                                   reglerarDetaljplan="plan-1"))
        out = self.controller.export_ngp(self.catalog_with_old)
        kinds = sorted(f["properties"]["feature:typ"] for f in out["features"])
        self.assertEqual(kinds, ["administrativ bestämmelse", "användningsbestämmelse", "detaljplan",
                                 "egenskapsbestämmelse"])
        refs = {f["properties"].get("planbestammelsekatalogreferens") for f in out["features"]}
        self.assertEqual(refs - {None}, {"11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222", "33333333-3333-4333-8333-333333333333"})
        admin = next(f["properties"] for f in out["features"] if f["properties"]["feature:typ"] == "administrativ bestämmelse")
        self.assertEqual(admin["bestammelseformulering"], "Genomförandetiden är 5 år.")
        (plan,) = self.layers["detaljplan"].getFeatures()
        self.assertEqual(admin["reglerarDetaljplan"], plan["objektidentitet"])
        self.assertNotIn("reglerarAnvandningsbestammelse", admin, "en bestämmelse om planen själv gäller ingen användning")
        self.assertNotIn("sekundarEgenskapsgrans", admin)

    def test_an_administrative_provision_over_a_use_regulates_that_use(self):
        self.import_old(feature_of("administrativ bestämmelse", "33333333-3333-4333-8333-333333333333", "Markreservat"))
        out = self.controller.export_ngp(self.catalog_with_old)
        admin = next(f["properties"] for f in out["features"] if f["properties"]["feature:typ"] == "administrativ bestämmelse")
        use = next(f["properties"] for f in out["features"] if f["properties"]["feature:typ"] == "användningsbestämmelse")
        self.assertEqual(admin["reglerarAnvandningsbestammelse"], [use["objektidentitet"]])

    def test_the_export_is_valid_against_the_specification(self):
        from schema_check import Checker
        self.import_old(feature_of("administrativ bestämmelse", "33333333-3333-4333-8333-333333333333", "Genomförandetiden är 5 år."))
        problems = Checker().problems(self.controller.export_ngp(self.catalog_with_old))
        # planobjektet i det här provet är en kort skiss (obligatoriska planuppgifter saknas): bara bestämmelserna kontrolleras
        import re
        self.assertEqual([p for p in problems if re.search(r"features\[(?!0\])", p)], [])

    def test_the_export_finds_the_administrative_type_even_without_a_catalog_argument(self):
        """Typen läses ur katalogen som följer med pluginet, som har alla poster: också en utan katalogargument."""
        from rita_detaljplan.core import export_ngp
        reference = "7ac64f60-e565-4d63-bff3-b8e3572c307b"  # Genomförandetid, administrativ, upphörd 2020-09-30
        self.assertTrue(export_ngp.is_administrative(reference))
        self.assertFalse(export_ngp.is_administrative("22222222-2222-4222-8222-222222222222", self.catalog_with_old))
        self.assertFalse(export_ngp.is_administrative(None))

    def test_validation_gives_warnings_not_errors_for_carried_provisions(self):
        self.import_old(feature_of("administrativ bestämmelse", "33333333-3333-4333-8333-333333333333", "Genomförandetiden är 5 år."))
        issues = self.controller.validate(self.catalog_with_old)
        carried = [i for i in issues if "behölls som den är" in i.text]
        self.assertEqual({i.severity for i in carried}, {"varning"})
        self.assertEqual(len(carried), 3, "en per text")
        rows_problems = [i for i in issues if i.severity == "fel" and ("katalog" in i.text or "yta" in i.text)]
        self.assertEqual(rows_problems, [])

    def test_a_carried_provision_cannot_be_edited_through_the_catalog(self):
        from rita_detaljplan.core import assignments
        self.import_old()
        row = self.rows()["11111111-1111-4111-8111-111111111111"]
        with self.assertRaises(assignments.AssignmentError):
            assignments.update(self.controller.project, row["_fid"], self.old_use, [], None, None)

    def test_carrying_the_same_provision_twice_on_one_area_is_refused(self):
        from rita_detaljplan.core import assignments
        self.import_old()
        (use,) = self.layers["anvandning_yta"].getFeatures()
        with self.assertRaises(assignments.AssignmentError):
            assignments.add_carried(self.controller.project, "anvandning_yta", use.id(), self.old_use, "Bostäder", None)


@unittest.skipUnless(HAVE_QGIS, "QGIS Python behövs")
class CoordinateSystemTests(PlanCase):
    """Koordinatsystemet i filen (koordinatsystemPlan) förväljs, och geometrin räknas om om man väljer ett annat."""

    def setUp(self):
        super().setUp()
        self.errors, self.warnings = [], []
        self.controller = PlanController(self.errors.append, self.warnings.append)
        self.addCleanup(self.controller.detach)

    @staticmethod
    def moved(coords, source, target):
        from qgis.core import QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsGeometry, QgsPointXY, QgsProject
        transform = QgsCoordinateTransform(QgsCoordinateReferenceSystem(f"EPSG:{source}"),
                                           QgsCoordinateReferenceSystem(f"EPSG:{target}"), QgsProject.instance())
        geometry = QgsGeometry.fromPolygonXY([[QgsPointXY(x, y) for x, y in coords]])
        geometry.transform(transform)
        return geometry

    def test_the_file_says_which_coordinate_system_the_plan_is_drawn_in(self):
        self.assertEqual(im.parse(with_plan_in("EPSG:3007", SQUARE_3007)).epsg, 3007)

    def test_a_file_without_a_coordinate_system_gives_none_and_is_left_as_it_is(self):
        plan = im.parse(collection(use_feature()), 3006)
        self.assertIsNone(plan.epsg)
        self.assertEqual(plan.reprojected, set())
        self.assertEqual(plan.geometry.boundingBox().xMaximum(), 10)

    def test_without_a_target_the_coordinates_are_left_as_they_are(self):
        plan = im.parse(with_plan_in("EPSG:3007", SQUARE_3007))
        self.assertEqual(plan.reprojected, set())
        self.assertEqual(plan.geometry.boundingBox().xMinimum(), 151100.0)

    def test_the_same_coordinate_system_as_the_target_changes_nothing(self):
        plan = im.parse(with_plan_in("EPSG:3007", SQUARE_3007), 3007)
        self.assertEqual(plan.reprojected, set())
        self.assertEqual(plan.geometry.boundingBox().xMinimum(), 151100.0)

    def test_another_target_recalculates_the_plan_and_its_areas(self):
        plan = im.parse(with_plan_in("EPSG:3007", SQUARE_3007), 3006)
        expected = self.moved(SQUARE_3007, 3007, 3006).boundingBox()
        self.assertEqual(plan.reprojected, {3007})
        for geometry in (plan.geometry, plan.areas[0].geometry):
            box = geometry.boundingBox()
            self.assertAlmostEqual(box.xMinimum(), expected.xMinimum(), 3)
            self.assertAlmostEqual(box.yMaximum(), expected.yMaximum(), 3)
        self.assertNotAlmostEqual(plan.geometry.boundingBox().xMinimum(), 151100.0, 0)

    def test_the_plan_is_imported_in_its_own_coordinate_system_with_a_note_when_it_differs(self):
        expected = self.moved(SQUARE_3007, 3007, 3006).boundingBox()
        summary = self.controller.import_ngp(with_plan_in("EPSG:3007", SQUARE_3007), self.catalog)
        (plan,) = self.layers["detaljplan"].getFeatures()
        box = plan.geometry().boundingBox()
        self.assertAlmostEqual(box.xMinimum(), expected.xMinimum(), 3)
        self.assertEqual(summary.areas, 1)
        self.assertTrue(any("EPSG:3007" in note and "EPSG:3006" in note for note in summary.notes), summary.notes)

    def test_a_file_in_the_plans_own_coordinate_system_gets_no_note(self):
        summary = self.controller.import_ngp(with_plan_in("EPSG:3006", SQUARE_3007), self.catalog)
        (plan,) = self.layers["detaljplan"].getFeatures()
        self.assertEqual(plan.geometry().boundingBox().xMinimum(), 151100.0)
        self.assertEqual(summary.notes, ())


@unittest.skipUnless(HAVE_QGIS, "QGIS Python behövs")
class CatalogVersionOfThePlanTests(PlanCase):
    """Planen ritas med en katalogversion: bara bestämmelser som gällde då kan väljas."""

    def setUp(self):
        super().setUp()
        from rita_detaljplan.core import catalog as cat
        early = cat.CatalogEntry(id="tidig", kod="TIDIG", formulering="Tidig användning", typ="Användningsbestämmelse",
                                 anvandningsform="Kvartersmark", geometrityp="Yta/Volym", borjar_galla="2020-10-01",
                                 slutar_galla="2022-10-31", beteckning="T")
        late = cat.CatalogEntry(id="sen", kod="SEN", formulering="Sen användning", typ="Användningsbestämmelse",
                                anvandningsform="Kvartersmark", geometrityp="Yta/Volym", borjar_galla="2022-11-01",
                                beteckning="S")
        self.catalog_with_versions = cat.Catalog(self.catalog.release_id, self.catalog.release_name,
                                                 self.catalog.published, [*self.catalog.entries, early, late])
        self.controller = PlanController(lambda text: None, lambda text: None)
        self.addCleanup(self.controller.detach)
        self.area = self.add("detaljplan", PLAN)
        self.use = self.add("anvandning_yta", INSIDE)
        pump()

    def ids(self):
        return {e.id for e in self.controller.entries_for(self.catalog_with_versions, "anvandning_yta", self.use.id())}

    def test_a_new_plan_uses_the_latest_version(self):
        self.assertEqual(self.controller.catalog_version, "")
        self.assertIn("sen", self.ids())
        self.assertNotIn("tidig", self.ids())

    def test_an_older_version_lists_what_was_valid_then(self):
        self.controller.set_catalog_version("2021-10-14")
        self.assertEqual(self.controller.catalog_version, "2021-10-14")
        self.assertIn("tidig", self.ids())
        self.assertNotIn("sen", self.ids())

    def test_switching_back_to_the_latest_works(self):
        self.controller.set_catalog_version("2021-10-14")
        self.controller.set_catalog_version("")
        self.assertIn("sen", self.ids())

    def test_the_version_is_saved_in_the_project(self):
        self.controller.set_catalog_version("2022-11-01")
        self.assertTrue(self.controller.project.isDirty())
        from rita_detaljplan.core.project import catalog_version
        self.assertEqual(catalog_version(self.controller.project), "2022-11-01")

    def test_whole_catalog_is_still_found_by_reference(self):
        self.controller.set_catalog_version("2021-10-14")
        self.assertIsNotNone(self.controller.versioned(self.catalog_with_versions).get("sen"))


if __name__ == "__main__":
    unittest.main()
