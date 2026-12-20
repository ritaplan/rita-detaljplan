"""Kontrollen mot Lantmäteriets JSON-schema (core/schemakontroll.py) för detaljplan 4.1 (draft-04). Ren Python, utan
QGIS. Exempelfilen är en riktig export (planen och en egenskapsbestämmelse) med fasta identiteter."""
import copy
import importlib.util
import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
CORE = HERE.parent / "rita_detaljplan" / "core"
_spec = importlib.util.spec_from_file_location("dp_schemakontroll", CORE / "schemakontroll.py")
sk = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = sk
_spec.loader.exec_module(sk)

SCHEMA = "detaljplan-4.1.json"
SAMPLE = json.loads((HERE / "data" / "leverans_schemaprov.json").read_text(encoding="utf-8"))


def collection() -> dict:
    return copy.deepcopy(SAMPLE)


def errors(data) -> list[tuple[str, str]]:
    return [(e.where, e.text) for e in sk.validate(data, SCHEMA)]


def plan(data) -> dict:
    return data["features"][0]["properties"]


def provision(data) -> dict:
    return data["features"][1]["properties"]


class SchemaTests(unittest.TestCase):
    def test_a_real_export_follows_the_schema(self):
        self.assertEqual(errors(collection()), [])

    def test_a_missing_required_field(self):
        data = collection()
        del plan(data)["beslutsinformation"]
        self.assertEqual(errors(data), [("features[0].properties", "Uppgiften 'beslutsinformation' saknas.")])

    def test_a_value_outside_the_code_list(self):
        data = collection()
        plan(data)["status"] = "nästan klar"
        found = errors(data)
        self.assertEqual([where for where, _ in found], ["features[0].properties.status"])
        self.assertIn("inte tillåtet", found[0][1])

    def test_the_error_comes_from_the_object_type_the_feature_has(self):
        data = collection()
        provision(data)["planbestammelsekatalogreferens"] = "DP_KM_J2"
        found = errors(data)
        self.assertEqual([where for where, _ in found], ["features[1].properties.planbestammelsekatalogreferens"])
        self.assertIn("mönstret", found[0][1])

    def test_geometries_in_files_that_point_at_each_other(self):
        # geometri-2.0.json och geometrimetadata-2.0.1.json, och GeoJSON i pluginets egen motsvarighet
        data = collection()
        provision(data)["bestammelsegeometri"][0]["geometri"]["position"]["coordinates"] = [[20.0, 20.0]]
        self.assertEqual(errors(data), [("features[1].properties.bestammelsegeometri[0].geometri.position.coordinates",
                                         "Listan ska ha minst 2 värden, har 1.")])
        data = collection()
        provision(data)["bestammelsegeometri"][0]["geometri"]["dimension"] = 4
        self.assertEqual([w for w, _ in errors(data)], ["features[1].properties.bestammelsegeometri[0].geometri.dimension"])

    def test_the_media_type(self):
        data = collection()
        data["feature:mediatyp"] = "application/vnd.lm.detaljplan.v3+json"
        self.assertEqual([w for w, _ in errors(data)], ["feature:mediatyp"])

    def test_dates(self):
        data = collection()
        plan(data)["beslutsinformation"][0]["datumAntagande"] = "2024-02-30"
        self.assertEqual(errors(data), [("features[0].properties.beslutsinformation[0].datumAntagande",
                                         'Ska vara ett datum (ÅÅÅÅ-MM-DD), är "2024-02-30".')])


if __name__ == "__main__":
    unittest.main()
