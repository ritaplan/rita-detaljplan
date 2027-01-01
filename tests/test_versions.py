"""Planens version i leveransen: vad som räknas som en ändring, och var avtrycket av den förra leveransen sparas."""
from __future__ import annotations

import copy
import json
import unittest

try:
    from qgis.core import QgsProject
    HAVE_QGIS = True
except ImportError:
    HAVE_QGIS = False

if HAVE_QGIS:
    from rita_detaljplan.core import geopackage, model, storage, versions
    from plan_case import PlanCase

PLAN, A, B, C = ("00000000-0000-4000-8000-00000000000" + n for n in "0abc")
OLD, NOW = "2026-01-01T00:00:00Z", "2027-01-01T00:00:00Z"


def delivery(*ids, **plan):
    def feature(identity, **extra):
        return {"properties": {"objektidentitet": identity, "objektversion": 1, "versionGiltigFran": OLD, **extra}}
    return {"features": [feature(PLAN, beslut=list(ids), **plan), *(feature(i, text="x") for i in ids)]}


@unittest.skipUnless(HAVE_QGIS, "QGIS Python behövs")
class VersionTests(unittest.TestCase):
    def setUp(self):
        self.before = versions.snapshot(delivery(A, B))

    def apply(self, collection, before=None):
        changes = versions.apply(collection, before or self.before, NOW)
        return changes, {f["properties"]["objektidentitet"]: (f["properties"]["objektversion"],
                                                              f["properties"]["versionGiltigFran"])
                         for f in collection["features"]}

    def test_an_unchanged_plan_keeps_version_and_date(self):
        changes, found = self.apply(delivery(B, A))  # ordningen betyder inget
        self.assertEqual(set(found.values()), {(1, OLD)})
        self.assertFalse(changes.is_new_version)
        self.assertIn("oförändrad", changes.describe())

    def test_only_the_changed_provision_and_the_plan_get_a_new_version(self):
        collection = delivery(A, B)
        collection["features"][1]["properties"]["text"] = "y"
        changes, found = self.apply(collection)
        self.assertEqual(found, {PLAN: (2, NOW), A: (2, NOW), B: (1, OLD)})
        self.assertIn("1 ändrad.", changes.describe())

    def test_added_and_removed_provisions_change_the_plan(self):
        changes, found = self.apply(delivery(A, C))
        self.assertEqual(found, {PLAN: (2, NOW), A: (1, OLD), C: (1, OLD)})
        self.assertEqual((changes.added, changes.changed, changes.removed), (1, 0, 1))
        self.assertIn("1 ny, 1 borttagen", changes.describe())

    def test_only_the_plans_own_data(self):
        changes, found = self.apply(delivery(A, B, syfte="nytt"))
        self.assertEqual(found[PLAN], (2, NOW))
        self.assertIn("bara planens uppgifter", changes.describe())

    def test_the_version_grows_by_one_per_delivery(self):
        first = delivery(A, B, syfte="2")
        self.apply(first)
        before = versions.snapshot(first)
        self.assertEqual(self.apply(delivery(A, B, syfte="2"), before)[1][PLAN], (2, NOW))
        self.assertEqual(self.apply(delivery(A, B, syfte="3"), before)[1][PLAN][0], 3)

    def test_what_differs_from_the_delivered_file_counts_as_changed(self):
        _, found = self.apply(delivery(A, B), versions.snapshot(delivery(A, B), differs=[B]))
        self.assertEqual(found, {PLAN: (2, NOW), A: (1, OLD), B: (2, NOW)})

    def test_another_plan_or_none_changes_nothing(self):
        for before in (None, {**self.before, "plan": A}):
            collection = delivery(A, B, syfte="nytt")
            expected = copy.deepcopy(collection)
            changes = versions.apply(collection, before, NOW)
            self.assertEqual(collection, expected)
            self.assertEqual(changes.describe(), "")


@unittest.skipUnless(HAVE_QGIS, "QGIS Python behövs")
class PlaceTests(PlanCase):
    def test_the_print_is_kept_in_the_file_while_the_layers_are_open_and_edited(self):
        place = versions.place_of(QgsProject.instance())
        self.assertIsInstance(place, storage.GeoPackageStorage)
        self.assertIsNone(versions.read(place))
        for version in (1, 2):
            data = versions.snapshot(delivery(A))
            data["objekt"][PLAN][0] = version
            versions.write(place, data)
            self.assertEqual(versions.read(place), data)
        self.assertEqual(geopackage.read_meta(place.path)["schema_version"],
                         str(model.SCHEMA_VERSION))

    def test_a_damaged_print_is_ignored(self):
        place = versions.place_of(QgsProject.instance())
        for text in ("{", "[]", '{"plan": "x"}', json.dumps({"plan": "x", "objekt": {"x": ["1", "", ""]}})):
            place.write_meta(versions.META_KEY, text)
            self.assertIsNone(versions.read(place), text)

    def test_in_the_database_it_is_a_row_of_the_plan(self):
        sent = []

        class Connection:
            def executeSql(self, sql):
                sent.append(sql)
                return []

        storage.PostgisStorage("db", "planer", "plan_a", Connection()).write_meta(versions.META_KEY, "it's")
        self.assertEqual(len(sent), 1, "i ett enda steg")
        self.assertIn('DELETE FROM "planer"."dp_meta" WHERE "plan" = \'plan_a\' AND "key" = \'levererad\'', sent[0])
        self.assertIn("VALUES ('plan_a', 'levererad', 'it''s')", sent[0])


if __name__ == "__main__":
    unittest.main()
