"""Lagring i PostGIS: SQL, anslutning, dialogrutor och flödet i pluginet.

Ett schema delas numera av flera planer (en ``plan``-kolumn skiljer deras rader åt i samma tabeller); se
``storage.py``. Ingen riktig databas används (ingen finns i testmiljön): databasen ersätts av en låtsasanslutning
som registrerar SQL och håller en enkel modell av schemats och planernas nycklar, och PostGIS-lagren av lager ur en
GeoPackage med samma tabeller. Att SQL:en fungerar mot en riktig PostGIS-databas är alltså inte provat här, se ``test_postgis_real.py``."""
import os
import re
import sqlite3
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from plan_case import HAVE_QGIS, pump  # noqa: E402

if HAVE_QGIS:
    from osgeo import ogr
    from qgis.core import Qgis, QgsDataSourceUri, QgsFieldConstraints, QgsProject
    import rita_detaljplan
    from qgis.PyQt.QtCore import Qt
    from rita_detaljplan.core.recent_plans import RecentPlans
    from rita_detaljplan.core import checkout as co
    from rita_detaljplan.core import geopackage, model, storage
    from rita_detaljplan.core.project import create_postgis_plan_project, find_plan_group, load_plan
    from rita_detaljplan.gui.new_plan_dialog import NewPlanDialog, NewPlanValues
    from rita_detaljplan.plugin import OpenResult, Outcome
    from rita_detaljplan.gui.database_manager_dialog import (COLUMN_FIELDS, LOCK_FREE, LOCK_TAKEN, ROW_ROLE, DatabaseManagerDialog,
                                                         lock_text, natural_key)
    from test_toolbar import GuiCase
    from plan_case import PlanCase
    from qgis_app import get_app

    get_app()  # före alla tester: annars lägger QGIS symbology-style.db i repot, och test_release misslyckas om det körs efteråt


class FakeConnection:
    """Låtsasanslutning: registrerar SQL och håller en enkel modell av schemats (``dp_schema``) och planernas
    (``dp_meta``) nycklar, per schema."""

    def __init__(self, schemas=("public",), postgis=True, fail_on=None, plugin_schemas=()):
        self.sql = []
        self.schemas = list(schemas)
        self.postgis = postgis
        self.fail_on = fail_on
        self.plugin_schemas = list(plugin_schemas)  # scheman med dp_schema, för list_plugin_schemas
        self.schema_meta = {}  # schema -> {key: value}  (dp_schema)
        self.plan_meta = {}  # schema -> {plan_id: {key: value}}  (dp_meta)
        self.plan_rows = {}  # schema -> rader [plan, namn, beteckning, kommun, syfte, status, typ]
        self.status_counts = {}  # schema -> {status: antal planer}, för planmosaiken
        self.decision_rows = {}  # schema -> rader [plan, diarienummer, påbörjad, antagande, laga kraft, genomförandetid]
        self.plan_identities = {}  # schema -> rader [plan, objektidentitet] (planområdenas id, som NGP känner dem)
        self.may_create_schemas = True  # rätten CREATE på databasen
        self.may_create_tables = True  # rätten CREATE på scheman som finns
        self.may_write_rows = True  # rätten att läsa och lägga till rader i ett schema med planer
        self.relations = {}  # schema -> {tabell eller index: om användaren får ändra den}, som systemkatalogen svarar

    def uri(self):
        return "dbname='planer' host=localhost port=5432 user='eric' sslmode=disable"

    def executeSql(self, sql):
        self.sql.append(sql)
        if self.fail_on and self.fail_on in sql:
            raise RuntimeError("syntaxfel nära " + self.fail_on)
        if "postgis_version" in sql:
            if not self.postgis:
                raise RuntimeError("function postgis_version() does not exist")
            return [["3.4 USE_GEOS=1"]]
        if "information_schema.schemata" in sql:
            return [[s] for s in self.schemas]
        if "information_schema.tables" in sql:
            return [[s] for s in self.plugin_schemas]
        match = re.search(r"pg_namespace WHERE nspname = '([^']*)'", sql)
        if match:  # schema_exists
            return [[1]] if match.group(1) in self.schemas else []
        match = re.match(r"SELECT c\.relname, pg_has_role.* WHERE n\.nspname = '([^']*)'", sql)
        if match:  # existing_relations
            return [[name, owned] for name, owned in self.relations.get(match.group(1), {}).items()]
        if sql.startswith("SELECT has_schema_privilege(n.oid"):  # may_write
            return [[self.may_write_rows]]
        if sql.startswith("SELECT has_database_privilege"):
            return [[self.may_create_schemas]]
        if sql.startswith("SELECT has_schema_privilege"):
            return [[self.may_create_tables]]
        match = re.match(r'CREATE SCHEMA IF NOT EXISTS "(\w+)"', sql)
        if match:  # som PostgreSQL: kräver rätten på databasen även om schemat finns
            if not self.may_create_schemas:
                raise RuntimeError("permission denied for database planer")
            if match.group(1) not in self.schemas:
                self.schemas.append(match.group(1))
            return []
        match = re.match(r'SELECT "key", "value" FROM "(\w+)"\."dp_schema"', sql)
        if match:
            return [[k, v] for k, v in self.schema_meta.get(match.group(1), {}).items()]
        match = re.match(r'INSERT INTO "(\w+)"\."dp_schema" \("key", "value"\) VALUES (.+)', sql)
        if match:
            schema = match.group(1)
            for key, value in re.findall(r"\('([^']*)', '([^']*)'\)", match.group(2)):
                self.schema_meta.setdefault(schema, {})[key] = value
            return []
        match = re.match(r'SELECT "key", "value" FROM "(\w+)"\."dp_meta" WHERE "plan" = \'([^\']*)\'', sql)
        if match:
            schema, plan_id = match.groups()
            return [[k, v] for k, v in self.plan_meta.get(schema, {}).get(plan_id, {}).items()]
        match = re.match(r'INSERT INTO "(\w+)"\."dp_meta" \("plan", "key", "value"\) VALUES (.+)', sql)
        if match:
            schema = match.group(1)
            for plan_id, key, value in re.findall(r"\('([^']*)', '([^']*)', '([^']*)'\)", match.group(2)):
                self.plan_meta.setdefault(schema, {}).setdefault(plan_id, {})[key] = value
            return []
        match = re.match(r'SELECT 1 FROM "(\w+)"\."dp_meta" WHERE "plan" = \'([^\']*)\' LIMIT 1', sql)
        if match:
            schema, plan_id = match.groups()
            return [[1]] if plan_id in self.plan_meta.get(schema, {}) else []
        match = re.match(r'SELECT DISTINCT "plan" FROM "(\w+)"\."dp_meta"', sql)
        if match:
            return [[p] for p in sorted(self.plan_meta.get(match.group(1), {}))]
        match = re.match(r'SELECT "plan", "value" FROM "(\w+)"\."dp_meta" WHERE "key" = \'([^\']*)\'', sql)
        if match:
            schema, key = match.groups()
            return [[p, meta[key]] for p, meta in sorted(self.plan_meta.get(schema, {}).items()) if key in meta]
        match = re.match(r'SELECT "status", count\(DISTINCT "plan"\) FROM "(\w+)"\."detaljplan" GROUP BY "status"', sql)
        if match:
            return [[status, number] for status, number in self.status_counts.get(match.group(1), {}).items()]
        match = re.match(r'SELECT "plan", "objektidentitet" FROM "(\w+)"\."detaljplan"', sql)
        if match:
            return self.plan_identities.get(match.group(1), [])
        match = re.match(r'SELECT "plan", "namn".* FROM "(\w+)"\."detaljplan"', sql)
        if match:
            return self.plan_rows.get(match.group(1), [])
        match = re.match(r'SELECT "plan", "diarienummerKommun".* FROM "(\w+)"\."beslutsinformation"', sql)
        if match:
            return self.decision_rows.get(match.group(1), [])
        return []


@unittest.skipUnless(HAVE_QGIS, "QGIS Python behövs")
class NameTests(unittest.TestCase):
    def test_a_plan_name_becomes_a_safe_schema_name(self):
        self.assertEqual(storage.schema_name("DP 2026:1"), "dp_2026_1")
        self.assertEqual(storage.schema_name("Åkerö Kv. Väktaren"), "akero_kv_vaktaren")
        self.assertEqual(storage.schema_name("2026 Norra"), "dp_2026_norra")
        self.assertEqual(storage.schema_name("  "), "")
        self.assertEqual(len(storage.schema_name("x" * 200)), 63)

    def test_only_simple_lowercase_names_are_valid_schemas(self):
        for good in ("dp_2026_1", "a", "kv_vaktaren"):
            self.assertTrue(storage.is_valid_schema(good), good)
        for bad in ("", "1abc", "Abc", "a-b", "a b", 'a"b', "public", "pg_catalog", "information_schema", "å", "x" * 64):
            self.assertFalse(storage.is_valid_schema(bad), bad)

    def test_plan_ids_follow_the_same_rules_but_public_and_pg_are_fine(self):
        for good in ("dp_2026_1", "a", "public"):
            self.assertTrue(storage.is_valid_plan_id(good), good)
        for bad in ("", "1abc", "Abc", "a-b", "a b", 'a"b'):
            self.assertFalse(storage.is_valid_plan_id(bad), bad)

    def test_quoting_protects_identifiers_and_text(self):
        self.assertEqual(storage.quote('a"b'), '"a""b"')
        self.assertEqual(storage.literal("it's"), "'it''s'")

# det som schema 13 och 14 lägger till (sist i uppgraderingen, före versionen)
DECISION_LINKS = storage.postgis_upgrade("dp_test", 12, 3006)[:-1] if HAVE_QGIS else []


@unittest.skipUnless(HAVE_QGIS, "QGIS Python behövs")
class SqlTests(unittest.TestCase):
    def setUp(self):
        self.sql = storage.ensure_schema("dp_test", 3010)

    def creates(self, table):
        return [s for s in self.sql if s.startswith(f'CREATE TABLE IF NOT EXISTS "dp_test"."{table}"')]

    def test_the_schema_is_created_first(self):
        self.assertEqual(self.sql[0], 'CREATE SCHEMA IF NOT EXISTS "dp_test"')

    def test_every_layer_of_the_model_becomes_a_table(self):
        for layer_def in model.LAYERS:
            self.assertEqual(len(self.creates(layer_def.name)), 1, layer_def.name)
        self.assertEqual(len(self.creates(model.META_TABLE)), 1)
        self.assertEqual(len(self.creates("dp_schema")), 1)

    def test_every_table_has_a_plan_column_except_the_schema_wide_one(self):
        for layer_def in model.LAYERS:
            self.assertIn('"plan" text NOT NULL', self.creates(layer_def.name)[0])
        self.assertIn('"plan" text NOT NULL', self.creates(model.META_TABLE)[0])
        self.assertNotIn('"plan"', self.creates("dp_schema")[0])

    def test_every_field_is_a_quoted_column_with_a_fitting_type(self):
        for layer_def in model.LAYERS:
            ddl = self.creates(layer_def.name)[0]
            self.assertIn('"fid" serial PRIMARY KEY', ddl)
            for field in layer_def.fields:
                self.assertIn(f'"{field.name}" ', ddl, f"{layer_def.name}.{field.name}")
        area = self.creates("anvandning_yta")[0]
        self.assertIn('"versionGiltigFran" timestamp', area)
        self.assertIn('"label_x" double precision', area)
        self.assertIn('"bestammelser" integer', area)
        self.assertIn('"avviker" boolean', self.creates("bestammelse")[0])
        self.assertIn('"datumPaborjat" date', self.creates("beslutsinformation")[0])

    def test_geometry_columns_carry_type_and_coordinate_system(self):
        self.assertIn('"geom" geometry(MultiPolygon, 3010)', self.creates("detaljplan")[0])
        self.assertIn('"geom" geometry(MultiLineString, 3010)', self.creates("hjalplinje")[0])
        self.assertNotIn("geometry(", self.creates("bestammelse")[0])

    def test_spatial_tables_get_a_spatial_index_and_every_table_a_plan_index(self):
        geom_indexes = [s for s in self.sql if "gist" in s]
        self.assertEqual(len(geom_indexes), sum(1 for d in model.LAYERS if d.geometry))
        plan_indexes = [s for s in self.sql if "_plan_idx" in s]
        self.assertEqual(len(plan_indexes), len(model.LAYERS))

    def test_nothing_in_the_ddl_is_left_unquoted_or_leaks_into_other_schemas(self):
        for statement in self.sql[1:]:
            if statement.startswith(("CREATE TABLE", "COMMENT", "CREATE INDEX", "CREATE UNIQUE INDEX")):
                self.assertIn('"dp_test".', statement)

    def test_the_ddl_is_idempotent_if_not_exists_everywhere(self):
        for statement in self.sql:
            if statement.startswith("CREATE TABLE"):
                self.assertIn("IF NOT EXISTS", statement)
            if statement.startswith("CREATE INDEX") or statement.startswith("CREATE UNIQUE INDEX"):
                self.assertIn("IF NOT EXISTS", statement)

    def test_upgrade_from_schema_3_adds_everything_and_sets_the_version(self):
        sql = storage.postgis_upgrade("dp_test", 3, 3006)
        text = "\n".join(sql)
        self.assertIn('CREATE TABLE IF NOT EXISTS "dp_test"."hjalplinje"', text)
        self.assertEqual(text.count('ADD COLUMN IF NOT EXISTS "label_x"'), 3)
        self.assertEqual(text.count('ADD COLUMN IF NOT EXISTS "label_w"'), 3)
        self.assertIn('"egenskap_yta" ADD COLUMN IF NOT EXISTS "sekundar"', text)
        self.assertIn('"bestammelse" ADD COLUMN IF NOT EXISTS "ordning"', text)
        self.assertIn(f'"dp_schema" SET "value" = \'{model.SCHEMA_VERSION}\'', sql[-1])

    def test_upgrade_from_schema_5_adds_the_order_column_and_the_schema_7_columns_only(self):
        sql = storage.postgis_upgrade("dp_test", 5, 3006)
        text = " ".join(s for s in sql if "egenskap_punkt" not in s)  # den nya tabellen har redan alla kolumner
        self.assertIn('"ordning"', sql[0])
        self.assertEqual(text.count('"label_w"'), 3)
        self.assertEqual(text.count('"sekundar"'), 1)
        self.assertNotIn('"label_x"', text)
        self.assertEqual(len([s for s in sql if "hjalp" not in s and "egenskap_punkt" not in s and "hojd" not in s
                              and "label_rot" not in s and s not in DECISION_LINKS]), 6,
                         "utom hjälplagren (schema 9), egenskapspunkterna (schema 10), höjdkolumnerna (schema 11) "
                         "textvinkeln (schema 12) och besluten (schema 13 och 14)")
        self.assertEqual(text.count('"label_rot"'), 3, "textvinkeln på de tre äldre ytlagren (punkterna har den redan)")

    def test_upgrade_from_schema_6_only_adds_the_schema_7_columns(self):
        sql = storage.postgis_upgrade("dp_test", 6, 3006)
        self.assertEqual(len([s for s in sql if "hjalp" not in s and "egenskap_punkt" not in s and "hojd" not in s
                              and "label_rot" not in s and s not in DECISION_LINKS]), 5,
                         "utom hjälplagren (schema 9), egenskapspunkterna (schema 10), höjdkolumnerna (schema 11) "
                         "textvinkeln (schema 12) och besluten (schema 13 och 14)")
        self.assertNotIn('"ordning"', " ".join(sql))
        self.assertIn(f'"dp_schema" SET "value" = \'{model.SCHEMA_VERSION}\'', sql[-1])

    def test_upgrade_from_schema_9_only_creates_the_property_points_and_adds_the_height_columns(self):
        sql = storage.postgis_upgrade("dp_test", 9, 3006)
        self.assertIn('CREATE TABLE IF NOT EXISTS "dp_test"."egenskap_punkt"', sql[0])
        self.assertEqual(len([s for s in sql if "ALTER TABLE" in s]), 2 + 4 + 4,
                         "höjdkolumnerna (schema 11), textvinkeln (12) och besluten (13 och 14)")
        self.assertTrue(all("egenskap_punkt" in s or "hojd" in s or "label_rot" in s or s in DECISION_LINKS
                            for s in sql[:-1]))
        self.assertIn(f'"dp_schema" SET "value" = \'{model.SCHEMA_VERSION}\'', sql[-1])


@unittest.skipUnless(HAVE_QGIS, "QGIS Python behövs")
class CreateTests(unittest.TestCase):
    def create(self, connection, schema="dp_test", plan_id="dp_1", epsg=3006):
        return storage.create_postgis_plan("db", schema, plan_id, epsg, {"kommun": "Eskilstuna", "kommunkod": "0484"},
                                           connection)

    def test_creating_a_plan_in_a_new_schema_runs_the_checks_and_then_the_ddl(self):
        conn = FakeConnection()
        plan = self.create(conn)
        self.assertEqual((plan.connection_name, plan.schema, plan.plan_id), ("db", "dp_test", "dp_1"))
        self.assertIn("postgis_version", conn.sql[0])
        self.assertIn('"dp_schema"', conn.sql[1], "kollar om schemat redan finns innan det skapas")
        create = conn.sql.index('CREATE SCHEMA IF NOT EXISTS "dp_test"')
        self.assertLess(create, next(i for i, s in enumerate(conn.sql) if s.startswith("CREATE TABLE")))
        self.assertEqual(conn.schema_meta["dp_test"], {"schema_version": str(model.SCHEMA_VERSION), "epsg": "3006"})
        self.assertEqual(conn.plan_meta["dp_test"]["dp_1"]["kommun"], "Eskilstuna")
        self.assertEqual(conn.plan_meta["dp_test"]["dp_1"]["spec_version"], model.SPEC_VERSION)

    def test_a_second_plan_in_the_same_schema_only_adds_its_own_rows(self):
        conn = FakeConnection()
        self.create(conn, plan_id="dp_1")
        before = list(conn.sql)
        self.create(conn, plan_id="dp_2")
        after = conn.sql[len(before):]
        self.assertFalse(any(s.startswith("CREATE SCHEMA") and "IF NOT EXISTS" not in s for s in after))
        self.assertEqual(set(conn.plan_meta["dp_test"]), {"dp_1", "dp_2"})

    def test_a_mismatched_coordinate_system_in_an_existing_schema_is_refused(self):
        conn = FakeConnection()
        self.create(conn, plan_id="dp_1", epsg=3006)
        with self.assertRaisesRegex(storage.PostgisError, "EPSG:3006"):
            self.create(conn, plan_id="dp_2", epsg=3010)
        self.assertNotIn("dp_2", conn.plan_meta.get("dp_test", {}))

    def test_a_duplicate_plan_id_in_the_same_schema_is_refused(self):
        conn = FakeConnection()
        self.create(conn, plan_id="dp_1")
        with self.assertRaisesRegex(storage.PostgisError, "dp_1"):
            self.create(conn, plan_id="dp_1")

    def test_a_database_without_postgis_is_explained(self):
        conn = FakeConnection(postgis=False)
        with self.assertRaisesRegex(storage.PostgisError, "PostGIS"):
            self.create(conn)
        self.assertFalse(any(s.startswith("CREATE") for s in conn.sql))

    def test_a_bad_schema_plan_name_or_projection_is_rejected_before_any_sql(self):
        conn = FakeConnection()
        with self.assertRaises(storage.PostgisError):
            self.create(conn, schema="Bad Name")
        with self.assertRaises(storage.PostgisError):
            self.create(conn, plan_id="Bad Name")
        with self.assertRaises(ValueError):
            self.create(conn, epsg=3857)
        self.assertEqual(conn.sql, [])

    def test_a_failure_in_a_brand_new_schema_removes_it_and_reports(self):
        conn = FakeConnection(fail_on='CREATE TABLE IF NOT EXISTS "dp_test"."bestammelse"')
        with self.assertRaisesRegex(storage.PostgisError, "syntaxfel"):
            self.create(conn)
        self.assertEqual(conn.sql[-1], 'DROP SCHEMA IF EXISTS "dp_test" CASCADE')

    def test_a_plan_in_an_own_schema_works_without_the_right_to_create_schemas(self):
        conn = FakeConnection(schemas=("public", "lukas"))  # ett tomt schema som användaren fått av kommunen
        conn.may_create_schemas = False
        self.create(conn, schema="lukas")
        self.assertFalse(any(s.startswith("CREATE SCHEMA") for s in conn.sql))
        self.assertIn('CREATE TABLE IF NOT EXISTS "lukas"."detaljplan"', " ".join(conn.sql))
        self.assertIn("dp_1", conn.plan_meta["lukas"])

    def test_without_the_right_to_create_schemas_a_missing_schema_is_explained(self):
        conn = FakeConnection()
        conn.may_create_schemas = False
        with self.assertRaisesRegex(storage.PostgisError, "får inte skapa nya scheman"):
            self.create(conn)
        self.assertFalse(any(s.startswith("CREATE") for s in conn.sql))

    def test_without_the_right_to_create_tables_an_existing_schema_is_explained(self):
        conn = FakeConnection(schemas=("public", "lukas"))
        conn.may_create_tables = False
        with self.assertRaisesRegex(storage.PostgisError, "rätt att skapa tabeller i schemat lukas"):
            self.create(conn, schema="lukas")
        self.assertFalse(any(s.startswith(("CREATE", "DROP")) for s in conn.sql))

    def test_a_failure_in_an_own_empty_schema_never_drops_it(self):
        conn = FakeConnection(schemas=("public", "lukas"), fail_on='CREATE TABLE IF NOT EXISTS "lukas"."bestammelse"')
        with self.assertRaisesRegex(storage.PostgisError, "syntaxfel"):
            self.create(conn, schema="lukas")
        self.assertFalse(any(s.startswith("DROP SCHEMA") for s in conn.sql))

    def test_a_failure_in_an_existing_schema_does_not_drop_it(self):
        conn = FakeConnection()
        self.create(conn, plan_id="dp_1")
        conn.fail_on = 'CREATE TABLE IF NOT EXISTS "dp_test"."bestammelse"'
        with self.assertRaisesRegex(storage.PostgisError, "syntaxfel"):
            self.create(conn, plan_id="dp_2")
        self.assertFalse(any(s.startswith("DROP SCHEMA") for s in conn.sql))

    def full_schema(self, owned: bool, may_create_tables: bool = False):
        """Ett schema som en annan användare redan lagt en plan i, med alla tabeller och index."""
        conn = FakeConnection()
        self.create(conn, plan_id="dp_1")
        names = [re.search(r'(?:TABLE|INDEX) IF NOT EXISTS (?:"dp_test"\.)?"(\w+)"', s).group(1)
                 for s in storage.ensure_schema("dp_test", 3006, create_schema=False)
                 if s.startswith("CREATE")]
        conn.relations["dp_test"] = {name: owned for name in [*names, f"{model.META_TABLE}_fid_seq"]}
        conn.may_create_tables = may_create_tables
        conn.sql.clear()
        return conn

    def test_a_plan_in_a_complete_schema_needs_only_the_right_to_write(self):
        conn = self.full_schema(owned=False)
        self.create(conn, plan_id="dp_2")
        self.assertFalse([s for s in conn.sql if s.startswith(("CREATE", "COMMENT", "ALTER"))],
                         "bara ägaren får köra dem, även med IF NOT EXISTS")
        self.assertIn("dp_2", conn.plan_meta["dp_test"])

    def test_only_what_is_missing_is_created_and_never_an_index_on_someone_elses_table(self):
        conn = self.full_schema(owned=False, may_create_tables=True)
        del conn.relations["dp_test"]["egenskap_punkt"], conn.relations["dp_test"]["egenskap_punkt_plan_idx"]
        del conn.relations["dp_test"]["egenskap_punkt_geom_idx"], conn.relations["dp_test"]["detaljplan_plan_idx"]
        self.create(conn, plan_id="dp_2")
        made = [s for s in conn.sql if s.startswith(("CREATE", "COMMENT"))]
        self.assertEqual(len(made), 4, made)  # den saknade tabellen med två index och kommentar
        self.assertTrue(all('"egenskap_punkt"' in s for s in made), made)

    def test_the_owner_gets_a_missing_index_back(self):
        conn = self.full_schema(owned=True, may_create_tables=True)
        del conn.relations["dp_test"]["detaljplan_plan_idx"]
        self.create(conn, plan_id="dp_2")
        made = [s for s in conn.sql if s.startswith(("CREATE", "COMMENT"))]
        self.assertEqual(len(made), 1, made)
        self.assertIn('"detaljplan_plan_idx"', made[0])

    def test_something_missing_that_the_user_may_not_add_is_explained(self):
        conn = self.full_schema(owned=False)
        del conn.relations["dp_test"]["egenskap_punkt"]
        with self.assertRaisesRegex(storage.PostgisError, "äger tabellerna"):
            self.create(conn, plan_id="dp_2")
        self.assertFalse([s for s in conn.sql if s.startswith(("CREATE", "INSERT"))])

    def test_without_the_right_to_write_in_a_schema_with_plans_it_is_explained(self):
        conn = self.full_schema(owned=False)
        conn.may_write_rows = False
        with self.assertRaisesRegex(storage.PostgisError, "rätt att lägga till planer"):
            self.create(conn, plan_id="dp_2")
        self.assertFalse([s for s in conn.sql if s.startswith(("CREATE", "INSERT"))])

    def test_an_upgrade_is_one_block_and_a_refusal_says_who_can_do_it(self):
        conn = FakeConnection(fail_on='ALTER TABLE "dp_test"."bestammelse"')
        conn.schema_meta["dp_test"] = {"schema_version": "9", "epsg": "3006"}
        with self.assertRaisesRegex(storage.PostgisError, "äger tabellerna"):
            storage.PostgisStorage("db", "dp_test", "dp_1", conn).upgrade()
        changes = [s for s in conn.sql if "ALTER TABLE" in s or "CREATE TABLE" in s]
        self.assertEqual(len(changes), 1, "allt eller inget: en annan användare får inte lämna en egen tabell efter sig")
        self.assertTrue(changes[0].startswith("DO $dp$ BEGIN SET LOCAL lock_timeout") and changes[0].endswith("END $dp$"))

    def test_an_upgrade_that_waited_too_long_says_that_someone_else_uses_the_tables(self):
        conn = FakeConnection()
        conn.schema_meta["dp_test"] = {"schema_version": "12", "epsg": "3006"}
        answer = conn.executeSql

        def busy(sql):
            if sql.startswith("DO "):
                raise RuntimeError(f"SQL error: {sql} returned 7 [ERROR:  {storage.BUSY_MESSAGE}\nCONTEXT:  PL/pgSQL function\n]")
            return answer(sql)

        conn.executeSql = busy
        with self.assertRaises(storage.PostgisError) as caught:
            storage.PostgisStorage("db", "dp_test", "dp_1", conn).upgrade()
        self.assertIn(storage.BUSY_MESSAGE, str(caught.exception))
        self.assertNotIn("äger tabellerna", str(caught.exception))
        self.assertNotIn("ALTER TABLE", str(caught.exception))

    def test_only_the_servers_own_message_is_shown_not_the_whole_statement(self):
        sql = "DO $dp$ BEGIN INSERT INTO x VALUES ('returned 0 [ERROR: nej'); END $dp$"
        error = f"SQL error: {sql} returned 7 [ERROR:  column \"beslut\" does not exist\nLINE 1: INSERT\nQUERY:  INSERT INTO x\n]"
        self.assertEqual(storage._server_message(error, sql), 'column "beslut" does not exist')
        self.assertEqual(storage._server_message("SQL error: SELECT 1 returned 7 [FEL:  nekad]", "SELECT 1"), "nekad")
        self.assertEqual(storage._server_message("could not connect: timeout", sql), "could not connect: timeout")

    def test_a_schema_from_a_newer_version_asks_for_an_update_of_the_plugin(self):
        conn = self.full_schema(owned=True)
        conn.schema_meta["dp_test"]["schema_version"] = str(model.SCHEMA_VERSION + 1)
        with self.assertRaisesRegex(storage.PostgisError, "Uppdatera pluginet"):
            self.create(conn, plan_id="dp_2")
        conn.plan_meta["dp_test"] = {"dp_1": {"kommun": "E"}}
        plan = storage.PostgisStorage("db", "dp_test", "dp_1", conn)
        with self.assertRaisesRegex(storage.PostgisError, "Uppdatera pluginet"):
            plan.require_current()
        with self.assertRaisesRegex(ValueError, "Uppdatera pluginet"):
            load_plan(plan, QgsProject())

    def test_the_connection_error_is_wrapped_for_the_user(self):
        conn = FakeConnection()
        conn.executeSql = mock.Mock(side_effect=RuntimeError("could not connect"))
        with self.assertRaises(storage.PostgisError) as caught:
            self.create(conn)
        self.assertIn("could not connect", str(caught.exception))

    def test_schemas_with_the_plugins_tables_are_found(self):
        conn = FakeConnection(plugin_schemas=["dp_a", "dp_b"])
        self.assertEqual(storage.list_plugin_schemas(conn), ["dp_a", "dp_b"])
        broken = mock.Mock()
        broken.executeSql.side_effect = RuntimeError("nej")
        with self.assertRaises(storage.PostgisError):
            storage.list_plugin_schemas(broken)

    def test_the_plans_of_a_schema_are_listed(self):
        conn = FakeConnection()
        self.create(conn, plan_id="dp_b")
        self.create(conn, plan_id="dp_a")
        self.assertEqual(storage.list_plans_in_schema(conn, "dp_test"), ["dp_a", "dp_b"])

    def test_plan_exists_reflects_what_was_created(self):
        conn = FakeConnection()
        self.create(conn, plan_id="dp_1")
        self.assertTrue(storage.plan_exists(conn, "dp_test", "dp_1"))
        self.assertFalse(storage.plan_exists(conn, "dp_test", "dp_2"))


@unittest.skipUnless(HAVE_QGIS, "QGIS Python behövs")
class PasswordConnection:
    """En anslutning vars adress har ett sparat lösenord (som QGIS anslutningar kan ha) eller en inloggningskonfiguration."""

    def __init__(self, text):
        self.text = text

    def uri(self):
        return self.text


class StorageTests(unittest.TestCase):
    def test_a_layer_address_never_contains_the_password_and_the_login_goes_to_the_qgis_cache_instead(self):
        text = "dbname='planer' host=localhost port=5432 user='eric' password='hemligt' sslmode=disable"
        plan = storage.PostgisStorage("db", "dp_test", "kv_1", PasswordConnection(text))
        with mock.patch.object(storage.QgsCredentials, "instance") as instance:
            addresses = [plan.layer_uri(layer_def, 3006) for layer_def in model.LAYERS]
        for address in addresses:
            self.assertNotIn("hemligt", address, "lösenordet hamnar annars i klartext i projektfilen")
            self.assertNotIn("password", address)
            self.assertIn("user='eric'", address, "användarnamnet behövs för att ansluta")
            self.assertIn('table="dp_test"."', address)
        realm = "dbname='planer' host=localhost port=5432 user='eric' sslmode=disable"
        instance.return_value.put.assert_called_with(realm, "eric", "hemligt")

    def test_a_connection_with_a_login_configuration_keeps_only_the_reference(self):
        text = "dbname='planer' host=localhost port=5432 authcfg='abc1234' sslmode=disable"
        plan = storage.PostgisStorage("db", "dp_test", "kv_1", PasswordConnection(text))
        with mock.patch.object(storage.QgsCredentials, "instance") as instance:
            address = plan.layer_uri(model.LAYERS[0], 3006)
        self.assertIn("authcfg=abc1234", address, "hänvisningen till QGIS krypterade inloggning står kvar")
        self.assertNotIn("password", address)
        self.assertNotIn("user=", address)
        instance.return_value.put.assert_not_called()

    def test_a_layer_uri_points_at_the_schema_table_key_geometry_and_the_plan_filter(self):
        plan = storage.PostgisStorage("db", "dp_test", "dp_1", FakeConnection())
        uri = QgsDataSourceUri(plan.layer_uri(model.ANVANDNING_YTA, 3010))
        self.assertEqual((uri.database(), uri.host(), uri.schema(), uri.table(), uri.keyColumn(), uri.geometryColumn()),
                         ("planer", "localhost", "dp_test", "anvandning_yta", "fid", "geom"))
        self.assertEqual(uri.srid(), "3010")
        self.assertEqual(uri.sql(), '"plan" = \'dp_1\'')
        plain = QgsDataSourceUri(plan.layer_uri(model.BESTAMMELSE))
        self.assertEqual((plain.table(), plain.geometryColumn()), ("bestammelse", ""))

    def test_the_meta_is_read_from_the_database_and_merged_with_the_schemas_own_keys(self):
        conn = FakeConnection()
        conn.plan_meta["dp_test"] = {"dp_1": {"kommun": "Eskilstuna"}}
        conn.schema_meta["dp_test"] = {"schema_version": "6", "epsg": "3006"}
        self.assertEqual(storage.PostgisStorage("db", "dp_test", "dp_1", conn).read_meta(),
                         {"kommun": "Eskilstuna", "schema_version": "6", "epsg": "3006"})
        broken = mock.Mock()
        broken.executeSql.side_effect = RuntimeError('relation "x.dp_meta" does not exist')
        self.assertEqual(storage.PostgisStorage("db", "x", "dp_1", broken).read_meta(), {})

    def test_an_unknown_plan_id_in_a_real_schema_gives_an_empty_meta(self):
        conn = FakeConnection()
        conn.schema_meta["dp_test"] = {"schema_version": str(model.SCHEMA_VERSION), "epsg": "3006"}
        self.assertEqual(storage.PostgisStorage("db", "dp_test", "saknas", conn).read_meta(), {})

    def test_an_old_schema_is_upgraded_through_sql(self):
        conn = FakeConnection()
        conn.schema_meta["dp_test"] = {"schema_version": "5", "epsg": "3006"}
        self.assertTrue(storage.PostgisStorage("db", "dp_test", "dp_1", conn).upgrade())
        self.assertTrue(any('"ordning"' in s for s in conn.sql))

    def test_a_current_schema_is_left_alone(self):
        conn = FakeConnection()
        conn.schema_meta["dp_test"] = {"schema_version": str(model.SCHEMA_VERSION), "epsg": "3006"}
        self.assertFalse(storage.PostgisStorage("db", "dp_test", "dp_1", conn).upgrade())
        self.assertFalse(any(s.startswith(("ALTER", "UPDATE", "CREATE")) for s in conn.sql))

    def test_a_missing_connection_is_reported(self):
        with mock.patch.object(storage, "postgis_connections", return_value={}):
            with self.assertRaisesRegex(storage.PostgisError, "finns inte i QGIS"):
                storage.PostgisStorage("saknas", "dp", "dp_1").connection

    def test_storages_compare_by_connection_schema_and_plan(self):
        self.assertEqual(storage.PostgisStorage("db", "a", "p"), storage.PostgisStorage("db", "a", "p"))
        self.assertNotEqual(storage.PostgisStorage("db", "a", "p"), storage.PostgisStorage("db", "a", "q"))
        self.assertNotEqual(storage.PostgisStorage("db", "a", "p"), storage.PostgisStorage("db", "b", "p"))
        self.assertEqual(storage.as_storage("x/plan.gpkg"), storage.GeoPackageStorage("x/plan.gpkg"))
        plan = storage.PostgisStorage("db", "a", "p")
        self.assertIs(storage.as_storage(plan), plan)

    def test_the_name_is_the_plan_id_not_the_schema(self):
        self.assertEqual(storage.PostgisStorage("db", "delat_schema", "min_plan").name, "min_plan")


def gpkg_backed(gpkg):
    """Ersätter PostGIS-lagren med lager ur en GeoPackage med samma tabeller (se modulens beskrivning)."""
    from qgis.core import QgsVectorLayer

    def open_layer(storage_self, uri, alias):
        table = QgsDataSourceUri(uri).table()
        return QgsVectorLayer(f"{Path(gpkg).as_posix()}|layername={table}", alias, "ogr")

    return open_layer


@unittest.skipUnless(HAVE_QGIS, "QGIS Python behövs")
class LoadTests(PlanCase):
    def setUp(self):
        super().setUp()
        self.backing = self.dir / "backing.gpkg"
        geopackage.create_geopackage(self.backing, 3006, {"kommun": "Eskilstuna", "kommunkod": "0484"})
        self.conn = FakeConnection()
        meta = geopackage.read_meta(self.backing)
        self.conn.schema_meta["dp_test"] = {"schema_version": meta["schema_version"], "epsg": meta["epsg"]}
        self.conn.plan_meta["dp_test"] = {"dp_1": {k: v for k, v in meta.items()
                                                    if k not in ("schema_version", "epsg")}}
        patcher = mock.patch.object(storage.PostgisStorage, "_open", gpkg_backed(self.backing))
        patcher.start()
        self.addCleanup(patcher.stop)

    def plan(self):
        return storage.PostgisStorage("db", "dp_test", "dp_1", self.conn)

    def test_a_postgis_plan_loads_like_a_file_plan(self):
        project = QgsProject()
        layers = load_plan(self.plan(), project)
        self.assertEqual(set(layers), {d.name for d in model.LAYERS})
        group = find_plan_group(project)
        self.assertEqual(group.name(), "dp_1", "gruppen heter som plan-id:t tills planen fått ett namn")
        self.assertFalse(group.isExpanded())
        self.assertEqual(len(project.relationManager().relations()), len(model.RELATIONS))
        self.assertTrue(project.snappingConfig().enabled())

    def test_the_layers_get_the_same_configuration_as_for_a_file(self):
        project = QgsProject()
        layers = load_plan(self.plan(), project)
        self.assertEqual(layers["anvandning_yta"].fields().field("objektidentitet").constraints().constraintStrength(
            QgsFieldConstraints.Constraint.ConstraintUnique), QgsFieldConstraints.ConstraintStrength.ConstraintStrengthHard)
        self.assertEqual(layers["anvandning_yta"].defaultValueDefinition(
            layers["anvandning_yta"].fields().indexOf("objektidentitet")).expression(), model.UUID_EXPR)
        self.assertEqual(layers["anvandning_yta"].renderer().referenceScale(), 1000)
        self.assertEqual(layers["hjalplinje"].customProperty("detaljplan_ngp/table"), "hjalplinje")

    def test_the_coordinate_system_is_read_once_for_all_layers_of_the_plan(self):
        plan = self.plan()
        self.conn.sql.clear()
        for layer_def in model.LAYERS:
            plan.make_layer(layer_def)
        reads = [s for s in self.conn.sql if '"dp_meta"' in s or '"dp_schema"' in s]
        self.assertEqual(len(reads), 1, f"en läsning av schemats uppgifter, inte en per lager: {reads}")

    def test_the_layer_uri_skips_the_provider_checks_that_cost_a_query_each(self):
        uri = QgsDataSourceUri(self.plan().layer_uri(model.LAYERS[0], 3006))
        self.assertEqual(uri.param("checkPrimaryKeyUnicity"), "0")
        self.assertEqual(uri.keyColumn(), "fid")
        self.assertEqual(uri.table(), model.LAYERS[0].name)
        self.assertIn("\"plan\" = 'dp_1'", uri.sql(), "bara den här planens rader")

    def test_a_plan_id_without_metadata_rows_is_not_a_plan(self):
        with self.assertRaisesRegex(ValueError, "inte en detaljplan"):
            load_plan(storage.PostgisStorage("db", "dp_test", "saknas", self.conn), QgsProject())

    def test_an_unreadable_table_is_reported_with_its_name(self):
        with mock.patch.object(storage.PostgisStorage, "_open",
                               lambda self_, uri, alias: __import__("qgis.core", fromlist=["QgsVectorLayer"]).QgsVectorLayer(
                                   "nonsense", alias, "ogr")):
            with self.assertRaisesRegex(ValueError, "Kunde inte läsa tabellen"):
                load_plan(self.plan(), QgsProject())

    def test_creating_a_project_for_a_postgis_plan_writes_a_project_that_points_at_the_database(self):
        conn = FakeConnection()
        plan, qgz = create_postgis_plan_project(self.dir / "proj", "dp_test", "db", "dp_test", "dp_1", "Eskilstuna",
                                                "0484", 3006, conn)
        self.assertEqual(plan, storage.PostgisStorage("db", "dp_test", "dp_1"))
        self.assertTrue(qgz.exists())
        self.assertFalse((self.dir / "proj" / "dp_test.gpkg").exists(), "ingen lokal GeoPackage skapas")
        self.assertEqual(conn.plan_meta["dp_test"]["dp_1"]["kommun"], "Eskilstuna")

    def test_a_second_plan_reuses_the_schema_the_first_one_created(self):
        conn = FakeConnection()
        create_postgis_plan_project(self.dir / "proj", "dp_a", "db", "dp_test", "dp_a", "Eskilstuna", "0484", 3006,
                                    conn)
        create_postgis_plan_project(self.dir / "proj2", "dp_b", "db", "dp_test", "dp_b", "Eskilstuna", "0484", 3006,
                                    conn)
        self.assertEqual(set(conn.plan_meta["dp_test"]), {"dp_a", "dp_b"})

    def test_an_existing_project_file_stops_the_creation_before_the_database_is_touched(self):
        (self.dir / "proj").mkdir()
        (self.dir / "proj" / "dp_test.qgz").write_bytes(b"")
        conn = FakeConnection()
        with self.assertRaises(FileExistsError):
            create_postgis_plan_project(self.dir / "proj", "dp_test", "db", "dp_test", "dp_1", "E", "0001", 3006, conn)
        self.assertEqual(conn.sql, [])


@unittest.skipUnless(HAVE_QGIS, "QGIS Python behövs")
class UpgradeFileTests(unittest.TestCase):
    def test_a_schema_5_file_plan_gets_the_order_column(self):
        import tempfile
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            gpkg = geopackage.create_geopackage(Path(tmp) / "gammal.gpkg", 3006, {"kommun": "E"})
            ds = ogr.Open(str(gpkg), 1)
            layer = ds.GetLayerByName("bestammelse")
            layer.DeleteField(layer.GetLayerDefn().GetFieldIndex("ordning"))
            ds = None
            con = sqlite3.connect(str(gpkg))
            con.execute("UPDATE dp_meta SET value='5' WHERE key='schema_version'")
            con.commit()
            con.close()
            project = QgsProject()
            layers = load_plan(gpkg, project)
            self.assertGreaterEqual(layers["bestammelse"].fields().indexOf("ordning"), 0)
            self.assertEqual(geopackage.read_meta(gpkg)["schema_version"], str(model.SCHEMA_VERSION))


@unittest.skipUnless(HAVE_QGIS, "QGIS Python behövs")
class NewPlanDialogPostgisTests(PlanCase):
    def dialog(self, connections):
        with mock.patch.object(storage, "postgis_connections", return_value=connections):
            dialog = NewPlanDialog()
        self.addCleanup(dialog.deleteLater)
        return dialog

    def fill(self, dialog):
        dialog.kommun.set_kommun("Eskilstuna")
        dialog.planbeteckning.setText("Kv Väktaren 1:2")
        dialog.folder.setFilePath("C:/planer")

    def test_without_connections_the_database_choice_is_disabled_and_explained(self):
        dialog = self.dialog({})
        self.assertFalse(dialog.use_postgis.isEnabled())
        self.assertIn("PostgreSQL-anslutningar", dialog.use_postgis.toolTip())
        self.assertTrue(dialog.use_file.isChecked())
        self.fill(dialog)
        self.assertTrue(dialog.is_valid())
        self.assertEqual(dialog.values().kind, "geopackage")

    def test_a_local_file_is_the_default_and_hides_the_database_fields(self):
        dialog = self.dialog({"planer": FakeConnection()})
        self.fill(dialog)
        self.assertTrue(dialog.use_file.isChecked())
        self.assertFalse(dialog.postgis_box.isVisibleTo(dialog))
        values = dialog.values()
        self.assertEqual((values.kind, values.connection, values.schema, values.plan), ("geopackage", "", "", ""))

    def test_choosing_postgis_shows_connections_and_a_shared_schema_suggestion(self):
        dialog = self.dialog({"planer": FakeConnection(), "test": FakeConnection()})
        self.fill(dialog)
        dialog.use_postgis.setChecked(True)
        self.assertTrue(dialog.postgis_box.isVisibleTo(dialog))
        self.assertEqual([dialog.connection.itemText(i) for i in range(dialog.connection.count())], ["planer", "test"])
        self.assertEqual(dialog.schema.text(), "detaljplaner", "schemat föreslås en gång, oberoende av plannamnet")
        dialog.planbeteckning.setText("DP 5")
        self.assertEqual(dialog.schema.text(), "detaljplaner", "schemaförslaget följer inte namnet")

    def test_the_plan_id_is_suggested_from_the_plan_name(self):
        dialog = self.dialog({"planer": FakeConnection()})
        self.fill(dialog)
        dialog.use_postgis.setChecked(True)
        self.assertEqual(dialog.plan.text(), "kv_vaktaren_1_2")
        dialog.planbeteckning.setText("DP 5")
        self.assertEqual(dialog.plan.text(), "dp_5", "plan-id-förslaget följer namnet")

    def test_a_schema_or_plan_id_typed_by_the_user_is_not_overwritten(self):
        dialog = self.dialog({"planer": FakeConnection()})
        dialog.use_postgis.setChecked(True)
        dialog.schema.textEdited.emit("mitt_schema")
        dialog.schema.setText("mitt_schema")
        dialog.plan.textEdited.emit("min_plan")
        dialog.plan.setText("min_plan")
        dialog.planbeteckning.setText("Något helt annat")
        self.assertEqual(dialog.schema.text(), "mitt_schema")
        self.assertEqual(dialog.plan.text(), "min_plan")

    def test_the_values_carry_the_database_choice(self):
        dialog = self.dialog({"planer": FakeConnection()})
        self.fill(dialog)
        dialog.use_postgis.setChecked(True)
        values = dialog.values()
        self.assertEqual((values.kind, values.connection, values.schema, values.plan),
                         ("postgis", "planer", "detaljplaner", "kv_vaktaren_1_2"))
        self.assertEqual(values.directory, Path("C:/planer"), "projektfilen ligger i mappen")

    def test_an_invalid_schema_or_plan_id_blocks_creation(self):
        dialog = self.dialog({"planer": FakeConnection()})
        self.fill(dialog)
        dialog.use_postgis.setChecked(True)
        self.assertTrue(dialog.is_valid())
        dialog.schema.setText("Ogiltigt Namn")
        self.assertFalse(dialog.is_valid())
        dialog.schema.setText("public")
        self.assertFalse(dialog.is_valid())
        dialog.schema.setText("detaljplaner")
        dialog.plan.setText("Ogiltigt Namn")
        self.assertFalse(dialog.is_valid())
        dialog.use_file.setChecked(True)
        self.assertTrue(dialog.is_valid(), "schema och plan-id spelar ingen roll för en lokal fil")


@unittest.skipUnless(HAVE_QGIS, "QGIS Python behövs")
class OpenDialogTests(PlanCase):
    def dialog(self, connections):
        dialog = DatabaseManagerDialog(None, connections)
        self.addCleanup(dialog.deleteLater)
        return dialog

    def with_plans(self, schema, plan_ids, conn=None):
        conn = conn or FakeConnection(plugin_schemas=[schema])
        conn.plugin_schemas = list(dict.fromkeys([*conn.plugin_schemas, schema]))
        conn.plan_meta.setdefault(schema, {})
        for plan_id in plan_ids:
            conn.plan_meta[schema][plan_id] = {"kommun": "Eskilstuna"}
        return conn

    def detailed(self):
        """Två scheman med tre planer: en ledig, en utcheckad av någon annan och en av den här användaren."""
        conn = self.with_plans("dp_a", ["kv_norr", "kv_soder"])
        self.with_plans("dp_b", ["gamla"], conn)
        others = co.Lock("t1", "annan", "annan-dator", "2026-10-01T09:30:00")
        mine = co.new_lock()
        conn.plan_meta["dp_a"]["kv_soder"]["checkout"] = others.to_json()
        conn.plan_meta["dp_b"]["gamla"]["checkout"] = mine.to_json()
        conn.plan_rows["dp_a"] = [
            ["kv_norr", "Kv Norr", "1-23", "Eskilstuna", "Bostäder och park", "samråd", "detaljplan", "2026-05-02"],
            ["kv_soder", "Kv Söder", "1-24", "Eskilstuna", "Skola", "antagen", "detaljplan", None],
        ]
        conn.plan_rows["dp_b"] = [["gamla", "Gamla stan", "B-1", "Torshälla", "Handel", "laga kraft", "stadsplan", None]]
        conn.decision_rows["dp_a"] = [
            ["kv_norr", "KS 2026/12", "2026-01-15", None, None, None],
            ["kv_soder", "KS 2025/7", "2025-03-01", "2026-02-10", "2026-03-10;2026-04-01", 10],
            ["kv_soder", None, "2025-02-01", "2026-01-10", None, None],
        ]
        return conn

    def visible_ids(self, dialog):
        return [dialog.model.item(dialog.proxy.mapToSource(dialog.proxy.index(i, 0)).row(), 0).data(ROW_ROLE).plan_id
                for i in range(dialog.proxy.rowCount())]

    NORR, SODER = "0f0e0d0c-0b0a-4090-8080-070605040302", "1a1b1c1d-2a2b-4c3d-9e4f-505152535455"

    def with_ngp(self, hits, environment="ver", search_authcfg="", others=(), show=True, background=True):
        """Databashanteraren med de tre planerna, där NGP-frågan besvaras av ``hits`` (objektidentitet -> ``PlanHit``) och
        ``others`` (kommunens övriga planer i NGP). Frågan körs direkt i stället för i en bakgrundsuppgift (utom med
        ``background=False``, då läggs den i ``dialog.queued``). Returnerar (dialog, frågor), där frågorna är de id som
        skickades till NGP. Kontrollen börjar när dialogen visas (``show``)."""
        from rita_detaljplan.core import ngp_client as ngp
        conn = self.detailed()
        conn.plan_identities["dp_a"] = [["kv_norr", self.NORR], ["kv_soder", self.SODER]]
        asked = []

        class Client:
            def find(self, ids):
                asked.append(list(ids))
                return {i: hits[i] for i in ids if i in hits}

            def collections(self):
                return {"0486": "Eskilstuna kommun"}

            def plans_in(self, code):
                return list(others) if code == "0486" else []

        dialog = self.dialog({"planer": conn})
        dialog._ngp_client = lambda config: Client()
        dialog.queued = []
        if background:
            dialog._run_in_background = lambda work, done: done(None, work())
        else:
            dialog._run_in_background = lambda work, done: dialog.queued.append((work, done))
        config = ngp.environment_config(environment, "auth1", search_authcfg)
        patcher = mock.patch("rita_detaljplan.gui.database_manager_dialog.settings.ngp_search_config", return_value=config)
        patcher.start()
        self.addCleanup(patcher.stop)
        if show:
            dialog.show()
            self.addCleanup(dialog.close)
        return dialog, asked

    def ngp_state_of(self, dialog, plan_id):
        """(art, förklaring) för planen, som den visas i kolumnen NGP: molnet och verktygstipset. Kontrollerar också att
        tabellen visar det dialogen vet."""
        from rita_detaljplan.gui.database_manager_dialog import NGP_COLUMN
        for index in range(dialog.model.rowCount()):
            row = dialog.model.item(index, 0).data(ROW_ROLE)
            if row.plan_id == plan_id:
                item = dialog.model.item(index, NGP_COLUMN)
                state = dialog._ngp.get(dialog._key(row))
                if state is None:
                    self.assertTrue(item.icon().isNull() and not item.toolTip(), "inget moln innan det finns ett svar")
                    return None
                self.assertFalse(item.icon().isNull(), "molnet visas")
                self.assertEqual(item.text(), "", "kolumnen har bara ikonen")
                self.assertEqual(item.toolTip(), state[1])
                return state
        self.fail(f"{plan_id} finns inte i listan")

    def test_nothing_is_asked_until_the_list_is_shown_and_the_plans_know_their_ids(self):
        dialog, asked = self.with_ngp({}, show=False)
        self.assertEqual(asked, [])
        self.assertFalse(hasattr(dialog, "check_ngp"), "ingen knapp: kontrollen görs automatiskt")
        rows = {r.plan_id: r for r in dialog._rows}
        self.assertEqual(rows["kv_norr"].objektidentiteter, (self.NORR,))
        self.assertEqual(rows["gamla"].objektidentiteter, (), "ett schema utan identiteter ger ett tomt svar")
        dialog.show()
        self.addCleanup(dialog.close)
        self.assertEqual(asked, [[self.NORR, self.SODER]])

    def test_opening_the_list_asks_ngp_about_every_plan_and_shows_a_cloud_for_each(self):
        from rita_detaljplan.core import ngp_client as ngp
        from rita_detaljplan.gui.database_manager_dialog import NGP_NONE, NGP_SAME, NGP_UNKNOWN
        hit = ngp.PlanHit(self.NORR, "Kv Norr", "1-23", "laga kraft", "2026-06-01", "2026-06-01", "2026-06-02T08:00:00Z")
        dialog, asked = self.with_ngp({self.NORR: hit})
        self.assertEqual(asked, [[self.NORR, self.SODER]], "en enda fråga för alla planer med id")
        kind, tip = self.ngp_state_of(dialog, "kv_norr")
        self.assertEqual(kind, NGP_SAME)
        self.assertIn("(Verifiering)", tip, "Verifieringsmiljön nämns så att den inte tas för produktion")
        for part in ("Kv Norr", "2026-06-01", "2026-06-02 08:00:00", "Planstatusen i databasen är samråd"):
            self.assertIn(part, tip)
        kind, tip = self.ngp_state_of(dialog, "kv_soder")
        self.assertEqual(kind, NGP_NONE)
        self.assertIn("hittades inte i NGP", tip)
        kind, tip = self.ngp_state_of(dialog, "gamla")
        self.assertEqual(kind, NGP_UNKNOWN)
        self.assertIn("Saknar id", tip)
        self.assertEqual(dialog.notice.text(), "", "ingen informationsruta när kontrollen är klar")

    def test_a_production_answer_does_not_mention_an_environment(self):
        from rita_detaljplan.core import ngp_client as ngp
        dialog, _asked = self.with_ngp({self.NORR: ngp.PlanHit(self.NORR, status="samråd")}, environment="prod")
        self.assertNotIn("(Produktion)", self.ngp_state_of(dialog, "kv_norr")[1])
        self.assertNotIn("(Verifiering)", self.ngp_state_of(dialog, "kv_norr")[1])

    def test_a_plan_under_another_id_gets_a_light_green_cloud_with_the_reasons(self):
        from rita_detaljplan.core import ngp_client as ngp
        from rita_detaljplan.gui.database_manager_dialog import NGP_LIKELY, NGP_NONE
        other = ngp.PlanHit("ffffffff-0000-4000-8000-000000000000", "Kv Norr", "1-23", "laga kraft", "2026-05-02")
        dialog, _asked = self.with_ngp({}, environment="prod", others=[other])
        kind, tip = self.ngp_state_of(dialog, "kv_norr")
        self.assertEqual(kind, NGP_LIKELY)
        for part in (other.objektidentitet, self.NORR, "samma beteckning"):
            self.assertIn(part, tip)
        self.assertEqual(self.ngp_state_of(dialog, "kv_soder")[0], NGP_NONE)
        self.assertEqual(dialog.notice.text(), "")

    def test_the_clouds_have_the_agreed_colours(self):
        from rita_detaljplan.gui import database_manager_dialog as d
        self.assertEqual((d.NGP_COLOURS[d.NGP_SAME], d.NGP_COLOURS[d.NGP_LIKELY], d.NGP_COLOURS[d.NGP_NONE]),
                         ("#146c2e", "#7fd18b", "#c62828"), "mörkgrön, ljusgrön, röd")
        self.assertEqual(len({d.NGP_COLOURS[k] for k in d.NGP_COLOURS}), 4, "också grått för det som inte kunde kontrolleras")

    def test_the_answers_are_kept_over_a_reload_and_only_the_refresh_button_asks_again(self):
        dialog, asked = self.with_ngp({})
        dialog.reload()
        self.assertEqual(len(asked), 1, "samma planer frågas inte om vid en omläsning")
        dialog.refresh.click()
        self.assertEqual(len(asked), 2)
        self.assertEqual(self.ngp_state_of(dialog, "kv_norr")[0], "none")

    def test_missing_search_settings_give_grey_clouds_that_explain_and_nothing_is_asked(self):
        from rita_detaljplan.core import ngp_client as ngp
        from rita_detaljplan.gui.database_manager_dialog import NGP_UNKNOWN
        dialog, asked = self.with_ngp({}, show=False)
        with mock.patch("rita_detaljplan.gui.database_manager_dialog.settings.ngp_search_config",
                        return_value=ngp.environment_config("ver")):  # ingen nyckel vald
            dialog.show()
            self.addCleanup(dialog.close)
            self.assertEqual(asked, [])
            kind, tip = self.ngp_state_of(dialog, "kv_norr")
            self.assertEqual(kind, NGP_UNKNOWN)
            self.assertIn("autentiseringskonfiguration", tip)
            self.assertIn("Sökning", tip)
            self.assertEqual(dialog.error.text(), "", "ingen felruta: kontrollen är inte inställd")

    def test_an_error_from_ngp_gives_grey_clouds_and_a_message(self):
        from rita_detaljplan.core import ngp_client as ngp
        from rita_detaljplan.gui.database_manager_dialog import NGP_UNKNOWN
        dialog, _asked = self.with_ngp({}, show=False)

        class Broken:
            def find(self, ids):
                raise ngp.NgpError("Ingen kontakt med api.lantmateriet.se")

        dialog._ngp_client = lambda config: Broken()
        dialog._run_in_background = lambda work, done: done(*self.run_catching(work))
        dialog.show()
        self.addCleanup(dialog.close)
        kind, tip = self.ngp_state_of(dialog, "kv_norr")
        self.assertEqual(kind, NGP_UNKNOWN)
        self.assertIn("Ingen kontakt", tip)
        self.assertIn("Ingen kontakt", dialog.error.text())

    @staticmethod
    def run_catching(work):
        """Som en bakgrundsuppgift: ett undantag blir svaret (undantag, None) i stället för att stoppa."""
        try:
            return None, work()
        except Exception as exc:  # noqa: BLE001
            return exc, None

    def test_a_failing_search_for_other_ids_still_gives_the_exact_answer_and_says_so(self):
        from rita_detaljplan.core import ngp_client as ngp
        from rita_detaljplan.gui.database_manager_dialog import NGP_NONE
        dialog, _asked = self.with_ngp({}, show=False)

        class Client:
            def find(self, ids):
                return {}

            def collections(self):
                raise ngp.NgpError("Anropet avvisades som felaktigt.")

        dialog._ngp_client = lambda config: Client()
        dialog.show()
        self.addCleanup(dialog.close)
        kind, tip = self.ngp_state_of(dialog, "kv_norr")
        self.assertEqual(kind, NGP_NONE)
        self.assertIn("gäller bara id", tip)

    def test_the_column_sorts_by_the_answer(self):
        from rita_detaljplan.core import ngp_client as ngp
        from rita_detaljplan.gui.database_manager_dialog import NGP_COLUMN
        dialog, _asked = self.with_ngp({self.SODER: ngp.PlanHit(self.SODER, status="antagen")})
        dialog.table.sortByColumn(NGP_COLUMN, Qt.SortOrder.AscendingOrder)
        self.assertEqual(self.visible_ids(dialog), ["kv_soder", "kv_norr", "gamla"], "finns, finns inte, vet inte")
        dialog.table.sortByColumn(NGP_COLUMN, Qt.SortOrder.DescendingOrder)
        self.assertEqual(self.visible_ids(dialog), ["gamla", "kv_norr", "kv_soder"])

    def test_the_real_background_task_delivers_the_answer_to_the_dialog(self):
        import time
        from rita_detaljplan.gui.database_manager_dialog import NGP_NONE
        dialog, asked = self.with_ngp({}, show=False)
        del dialog._run_in_background  # den riktiga bakgrundsuppgiften (QgsTask) i stället för den direkta
        dialog.show()
        self.addCleanup(dialog.close)
        deadline = time.time() + 30
        while dialog._ngp_running and time.time() < deadline:
            pump(0.05)
        self.assertFalse(dialog._ngp_running, "svaret kom")
        self.assertEqual(asked, [[self.NORR, self.SODER]])
        self.assertEqual(self.ngp_state_of(dialog, "kv_norr")[0], NGP_NONE)

    def test_an_answer_that_arrives_after_the_dialog_was_closed_is_ignored(self):
        dialog, _asked = self.with_ngp({}, background=False)
        self.assertEqual(len(dialog.queued), 1, "frågan väntar i bakgrunden")
        self.assertIn("Kontrollerar", self.ngp_state_of(dialog, "kv_norr")[1])
        dialog.close()
        work, done = dialog.queued.pop()
        done(None, work())  # svaret kommer när dialogen redan är stängd
        self.assertIn("Kontrollerar", self.ngp_state_of(dialog, "kv_norr")[1])

    def select(self, dialog, *plan_ids):
        """Väljer planerna (flera med Ctrl, som användaren)."""
        from qgis.PyQt.QtCore import QItemSelectionModel
        dialog.table.clearSelection()
        visible = self.visible_ids(dialog)
        for plan_id in plan_ids:
            if plan_id not in visible:
                self.fail(f"{plan_id} syns inte")
            dialog.table.selectionModel().select(
                dialog.proxy.index(visible.index(plan_id), 0),
                QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows)

    def test_all_plans_of_all_plugin_schemas_in_the_database_are_listed(self):
        dialog = self.dialog({"a": self.detailed()})
        self.assertEqual(sorted(self.visible_ids(dialog)), ["gamla", "kv_norr", "kv_soder"])
        self.assertIn("Synliga: 3 av 3", dialog.count.text())
        self.assertEqual(dialog.selections(), [])
        self.assertFalse(dialog.open_checkout.isEnabled())
        self.assertFalse(dialog.open_readonly.isEnabled())

    def test_the_columns_show_what_is_known_about_each_plan(self):
        dialog = self.dialog({"a": self.detailed()})
        rows = {r.plan_id: r for r in dialog._rows}
        norr, soder = rows["kv_norr"], rows["kv_soder"]
        self.assertEqual((norr.namn, norr.beteckning, norr.status, norr.typ, norr.kommun, norr.syfte),
                         ("Kv Norr", "1-23", "samråd", "detaljplan", "Eskilstuna", "Bostäder och park"))
        self.assertEqual((norr.diarienummer, norr.paborjad, norr.antagande, norr.laga_kraft),
                         ("KS 2026/12", "2026-01-15", "", ""))
        # flera beslut: tidigaste påbörjandet, senaste antagandet och senaste laga kraft-datumet
        self.assertEqual((soder.paborjad, soder.antagande, soder.laga_kraft, soder.genomforandetid),
                         ("2025-02-01", "2026-02-10", "2026-04-01", "10"))

    def test_locks_are_shown_and_told_apart_from_the_users_own(self):
        dialog = self.dialog({"a": self.detailed()})
        rows = {r.plan_id: r for r in dialog._rows}
        self.assertFalse(rows["kv_norr"].locked)
        self.assertTrue(rows["kv_soder"].locked and not rows["kv_soder"].locked_by_me)
        self.assertTrue(rows["gamla"].locked_by_me)
        self.assertIn("annan", lock_text(rows["kv_soder"]))
        self.assertTrue(lock_text(rows["gamla"]).startswith("Du"))
        self.assertEqual(lock_text(rows["kv_norr"]), "")

    def test_selecting_a_plan_gives_connection_schema_and_plan(self):
        dialog = self.dialog({"a": self.detailed()})
        self.select(dialog, "kv_norr")
        self.assertEqual(dialog.selections(), [("a", "dp_a", "kv_norr")])
        self.assertTrue(dialog.open_checkout.isEnabled())
        self.assertTrue(dialog.open_readonly.isEnabled())

    def test_a_plan_checked_out_by_someone_else_can_only_be_opened_read_only(self):
        dialog = self.dialog({"a": self.detailed()})
        self.select(dialog, "kv_soder")
        self.assertFalse(dialog.open_checkout.isEnabled())
        self.assertTrue(dialog.open_readonly.isEnabled())
        self.assertIn("annan", dialog.hint.text())
        dialog._accept_with(True)  # ska inte gå att tvinga fram
        self.assertEqual(dialog.result(), 0)
        self.assertFalse(dialog.checkout_requested)

    def test_the_users_own_checkout_can_be_taken_up_again(self):
        dialog = self.dialog({"a": self.detailed()})
        self.select(dialog, "gamla")
        self.assertTrue(dialog.open_checkout.isEnabled())

    def test_the_two_buttons_tell_whether_the_plan_should_be_checked_out(self):
        for check_out in (True, False):
            dialog = self.dialog({"a": self.detailed()})
            self.select(dialog, "kv_norr")
            dialog._accept_with(check_out)
            self.assertEqual(dialog.result(), 1)
            self.assertEqual(dialog.checkout_requested, check_out)

    def test_filtering_by_text_status_type_schema_and_lock(self):
        dialog = self.dialog({"a": self.detailed()})
        dialog.filter_text.setText("skola")  # ur syftet
        self.assertEqual(self.visible_ids(dialog), ["kv_soder"])
        self.assertIn("Synliga: 1 av 3", dialog.count.text())
        dialog.filter_text.setText("ks 2026 kv norr")  # flera ord, i valfri ordning och kolumn
        self.assertEqual(self.visible_ids(dialog), ["kv_norr"])
        dialog.filter_text.setText("")
        for combo, text, expected in ((dialog.filter_status, "laga kraft", ["gamla"]),
                                      (dialog.filter_typ, "stadsplan", ["gamla"]),
                                      (dialog.filter_schema, "dp_b", ["gamla"])):
            combo.setCurrentIndex(combo.findText(text))
            self.assertEqual(sorted(self.visible_ids(dialog)), expected, text)
            combo.setCurrentIndex(0)
        dialog.filter_lock.setCurrentIndex(dialog.filter_lock.findData(LOCK_FREE))
        self.assertEqual(self.visible_ids(dialog), ["kv_norr"])
        dialog.filter_lock.setCurrentIndex(dialog.filter_lock.findData(LOCK_TAKEN))
        self.assertEqual(sorted(self.visible_ids(dialog)), ["gamla", "kv_soder"])
        self.assertIn("Synliga: 2 av 3", dialog.count.text())

    def test_the_filter_lists_hold_the_values_that_exist_in_the_database(self):
        dialog = self.dialog({"a": self.detailed()})

        def items(combo):
            return [combo.itemText(i) for i in range(1, combo.count())]
        self.assertEqual(items(dialog.filter_status), ["antagen", "laga kraft", "samråd"])
        self.assertFalse(hasattr(dialog, "filter_kommun"), "en databas hör till en kommun: inget val av kommun")
        self.assertNotIn("kommun", COLUMN_FIELDS)
        self.assertEqual(items(dialog.filter_schema), ["dp_a", "dp_b"])

    def numbered(self, designations):
        conn = self.with_plans("dp_n", [f"p{i}" for i in range(len(designations))])
        conn.plan_rows["dp_n"] = [[f"p{i}", f"Plan {d}", d, "Eskilstuna", "", "antagen", "detaljplan", None]
                                  for i, d in enumerate(designations)]
        return conn

    def test_the_list_starts_sorted_on_the_plan_designation(self):
        dialog = self.dialog({"a": self.detailed()})
        self.assertEqual(COLUMN_FIELDS[0], "beteckning")
        self.assertEqual(dialog.table.horizontalHeader().sortIndicatorSection(), COLUMN_FIELDS.index("beteckning"))
        self.assertEqual(self.visible_ids(dialog), ["kv_norr", "kv_soder", "gamla"], "1-23, 1-24, B-1")

    def test_numbers_in_designations_sort_as_numbers(self):
        designations = ["1002", "10", "3", "1", "2", "", "1-10", "1-2", "A-2", "A-10"]
        dialog = self.dialog({"a": self.numbered(designations)})
        shown = [dialog.model.item(dialog.proxy.mapToSource(dialog.proxy.index(i, 0)).row(), 0).text()
                 for i in range(dialog.proxy.rowCount())]
        self.assertEqual(shown, ["1", "1-2", "1-10", "2", "3", "10", "1002", "A-2", "A-10", ""],
                         "1, 2, 3, 10 och 1002 i talordning (inte 1, 10, 1002, 2, 3); tomt sist")
        dialog.table.sortByColumn(0, Qt.SortOrder.DescendingOrder)
        self.assertEqual(self.visible_ids(dialog)[0], "p5", "fallande: tomt först, sedan 1002 före 10")

    def test_the_natural_key_compares_numbers_by_value_and_ignores_case(self):
        ordered = ["1", "2", "9", "10", "11", "100", "1002", "a1", "A2", "a10"]
        self.assertEqual(sorted(ordered, key=natural_key), ordered)
        self.assertLess(natural_key("2"), natural_key("10"))
        self.assertLess(natural_key("10"), natural_key("1002"))
        self.assertLess(natural_key("1002"), natural_key(""))

    def test_the_schema_filter_sits_next_to_the_database_choice(self):
        dialog = self.dialog({"a": self.detailed()})
        top = dialog.layout().itemAt(0).layout()
        widgets = [top.itemAt(i).widget() for i in range(top.count()) if top.itemAt(i).widget() is not None]
        self.assertIn(dialog.connection, widgets)
        self.assertEqual(widgets.index(dialog.filter_schema), widgets.index(dialog.connection) + 1)

    def test_the_mosaic_button_closes_the_dialog_and_hands_over_the_database_and_schema_chosen(self):
        dialog = self.dialog({"a": self.detailed()})
        self.assertTrue(dialog.open_mosaic.isEnabled(), "kräver ingen vald plan")
        dialog.filter_schema.setCurrentIndex(dialog.filter_schema.findData("dp_a"))
        self.assertFalse(dialog.mosaic_requested)
        self.assertFalse(dialog.open_mosaic.icon().isNull(), "knappen har en ikon")
        dialog.open_mosaic.click()
        self.assertTrue(dialog.mosaic_requested)
        self.assertEqual(dialog.result(), 1, "dialogen stängs som godkänd")
        self.assertEqual(dialog.mosaic_target(), ("a", "dp_a"))

    def test_the_mosaic_has_no_schema_to_start_from_when_all_schemas_are_shown(self):
        dialog = self.dialog({"a": self.detailed()})
        self.assertEqual(dialog.mosaic_target(), ("a", None))

    def test_several_plans_can_be_chosen_at_once(self):
        dialog = self.dialog({"a": self.detailed()})
        self.select(dialog, "kv_norr", "gamla")
        self.assertEqual(dialog.selections(), [("a", "dp_a", "kv_norr"), ("a", "dp_b", "gamla")])
        self.assertIn("Valda: 2", dialog.count.text())
        self.assertIn("2 planer valda", dialog.hint.text())
        self.assertTrue(dialog.open_checkout.isEnabled())

    def test_checking_out_several_needs_all_to_be_free_or_the_users_own(self):
        dialog = self.dialog({"a": self.detailed()})
        self.select(dialog, "kv_norr", "kv_soder")  # den andra är utcheckad av någon annan
        self.assertFalse(dialog.open_checkout.isEnabled())
        self.assertTrue(dialog.open_readonly.isEnabled())
        self.assertIn("1-24", dialog.hint.text(), "namnger den som någon annan har")
        dialog._accept_with(True)
        self.assertEqual(dialog.result(), 0, "går inte att tvinga fram")
        dialog._accept_with(False)
        self.assertEqual(dialog.result(), 1, "men de kan öppnas skrivskyddade")
        self.assertEqual(len(dialog.selections()), 2)

    def test_the_table_can_be_sorted_on_a_column(self):
        dialog = self.dialog({"a": self.detailed()})
        column = COLUMN_FIELDS.index("namn")
        dialog.table.sortByColumn(column, Qt.SortOrder.AscendingOrder)
        self.assertEqual(self.visible_ids(dialog), ["gamla", "kv_norr", "kv_soder"])
        dialog.table.sortByColumn(column, Qt.SortOrder.DescendingOrder)
        self.assertEqual(self.visible_ids(dialog), ["kv_soder", "kv_norr", "gamla"])

    def test_the_connection_chooses_which_database_is_shown(self):
        a = self.with_plans("dp_a", ["p1"])
        b = self.with_plans("dp_b", ["p9"])
        dialog = self.dialog({"a": a, "b": b})
        self.assertEqual(self.visible_ids(dialog), ["p1"])
        dialog.connection.setCurrentIndex(1)
        self.assertEqual(self.visible_ids(dialog), ["p9"])

    def test_plans_without_details_are_still_listed_when_a_table_cannot_be_read(self):
        conn = self.with_plans("dp_a", ["p1"])
        conn.fail_on = '"beslutsinformation"'
        dialog = self.dialog({"a": conn})
        self.assertEqual(self.visible_ids(dialog), ["p1"])
        self.assertEqual(dialog.error.text(), "")

    def test_an_empty_database_and_a_failing_one_are_explained(self):
        self.assertIn("inga scheman", self.dialog({"a": FakeConnection()}).error.text())
        self.assertIn("inga planer", self.dialog({"a": self.with_plans("dp_a", [])}).error.text())
        broken = mock.Mock()
        broken.executeSql.side_effect = RuntimeError("timeout")
        dialog = self.dialog({"a": broken})
        self.assertIn("timeout", dialog.error.text())
        self.assertEqual(dialog.proxy.rowCount(), 0)
        self.assertIn("Synliga: 0 av 0", dialog.count.text())


@unittest.skipUnless(HAVE_QGIS, "QGIS Python behövs")
class PluginTests(GuiCase):
    def setUp(self):
        super().setUp()
        self.plugin = rita_detaljplan.classFactory(self.iface)
        self.plugin.initGui()
        self.addCleanup(self.plugin.unload)

    def test_the_tools_are_in_the_shortcut_dialog_and_removed_when_the_plugin_unloads(self):
        from qgis.gui import QgsGui
        manager = QgsGui.shortcutsManager()

        def ours():
            return [a for a in manager.listActions() if a.text().startswith("Rita Detaljplan: ")]

        self.assertGreaterEqual(len(ours()), 25)
        self.plugin.unload()
        self.assertEqual(ours(), [])
        self.plugin.initGui()  # cleanup anropar unload igen: ska tåla att initGui körts om

    def critical(self):
        return [c.args[1] for c in self.iface.messageBar().pushMessage.call_args_list
                if c.kwargs.get("level") == Qgis.MessageLevel.Critical]

    def test_a_new_postgis_plan_is_created_through_the_database_route(self):
        values = NewPlanValues(self.dir / "ny", "ny_plan", "Eskilstuna", "0484", 3006, "postgis", "planer",
                               "detaljplaner", "ny_plan")
        with mock.patch("rita_detaljplan.plugin.NewPlanDialog") as dialog_cls, \
                mock.patch("rita_detaljplan.plugin.create_postgis_plan_project",
                           return_value=(mock.Mock(), self.dir / "ny" / "ny_plan.qgz")) as create, \
                mock.patch("rita_detaljplan.plugin.load_plan") as load:
            dialog_cls.return_value.exec.return_value = True
            dialog_cls.return_value.values.return_value = values
            self.plugin.new_plan()
        create.assert_called_once_with(self.dir / "ny", "ny_plan", "planer", "detaljplaner", "ny_plan", "Eskilstuna",
                                       "0484", 3006)
        load.assert_called_once()  # planen läggs till i den öppna kartan i stället för att ersätta projektet
        self.iface.addProject.assert_not_called()
        self.assertFalse((self.dir / "ny" / "ny_plan.gpkg").exists())

    def test_a_database_error_is_shown_and_nothing_is_opened(self):
        values = NewPlanValues(self.dir / "ny", "ny_plan", "Eskilstuna", "0484", 3006, "postgis", "planer",
                               "detaljplaner", "ny_plan")
        with mock.patch("rita_detaljplan.plugin.NewPlanDialog") as dialog_cls, \
                mock.patch("rita_detaljplan.plugin.create_postgis_plan_project",
                           side_effect=storage.PostgisError("Det finns redan en plan med den identifieraren")):
            dialog_cls.return_value.exec.return_value = True
            dialog_cls.return_value.values.return_value = values
            self.plugin.new_plan()
        self.assertTrue(any("i databasen" in t and "finns redan en plan" in t for t in self.critical()), self.critical())
        self.iface.addProject.assert_not_called()

    def test_open_goes_straight_to_the_file_dialog_when_there_are_no_connections(self):
        with mock.patch.object(storage, "postgis_connections", return_value={}), \
                mock.patch.object(self.plugin, "open_plan_file") as open_file:
            self.plugin.open_plan()
        open_file.assert_called_once()

    def test_open_offers_a_choice_when_there_are_connections(self):
        for index, target in ((0, "open_plan_file"), (1, "open_database_manager")):
            with mock.patch.object(storage, "postgis_connections", return_value={"db": FakeConnection()}), \
                    mock.patch("rita_detaljplan.plugin.QMenu") as menu_cls, \
                    mock.patch.object(self.plugin, "open_plan_file") as open_file, \
                    mock.patch.object(self.plugin, "open_database_manager") as open_db:
                actions = [object(), object()]
                menu_cls.return_value.addAction.side_effect = actions
                menu_cls.return_value.exec.return_value = actions[index]
                self.plugin.open_plan()
            called = {"open_plan_file": open_file, "open_database_manager": open_db}
            called[target].assert_called_once()
            other = open_db if target == "open_plan_file" else open_file
            other.assert_not_called()

    def test_the_open_menu_choices_have_icons_like_the_toolbar_buttons(self):
        with mock.patch.object(storage, "postgis_connections", return_value={"db": FakeConnection()}),                 mock.patch("rita_detaljplan.plugin.QMenu") as menu_cls:
            menu_cls.return_value.exec.return_value = None
            self.plugin.open_plan()
        calls = menu_cls.return_value.addAction.call_args_list
        self.assertEqual([c.args[1] for c in calls], ["Lokal fil (GeoPackage)…", "PostGIS-databas…"])
        for call in calls:
            self.assertFalse(call.args[0].isNull(), call.args[1])

    def test_opening_a_postgis_plan_loads_it_into_the_project(self):
        with mock.patch("rita_detaljplan.plugin.DatabaseManagerDialog") as dialog_cls, \
                mock.patch("rita_detaljplan.plugin.load_plan") as load:
            dialog_cls.return_value.exec.return_value = True
            dialog_cls.return_value.selections.return_value = [("planer", "dp_shared", "dp_1")]
            dialog_cls.return_value.checkout_requested = False
            self.plugin.open_database_manager()
        self.assertEqual(load.call_args.args[0], storage.PostgisStorage("planer", "dp_shared", "dp_1"))

    def test_a_recent_database_plan_is_opened_read_only_from_the_database(self):
        from rita_detaljplan.core.recent_plans import RecentPlan
        with mock.patch.object(self.plugin, "_open_one_postgis") as open_one, \
                mock.patch.object(self.plugin, "_report_postgis"):
            self.plugin.open_recent(RecentPlan("Hamnen", connection="planer", schema="dp_shared", plan_id="dp_1"))
        open_one.assert_called_once_with("planer", "dp_shared", "dp_1", False)

    def test_a_checked_out_plan_is_remembered_as_the_plan_in_the_database(self):
        plan = storage.PostgisStorage("planer", "dp_shared", "dp_1")
        self.plugin.recent = RecentPlans(f"rita_test/{os.getpid()}")
        self.plugin.recent.clear()
        with mock.patch("rita_detaljplan.core.checkout.state", return_value="local"), \
                mock.patch("rita_detaljplan.core.checkout.db_source", return_value=plan):
            self.plugin.remember_plan()
        found, = self.plugin.recent.plans()
        self.assertEqual((found.connection, found.schema, found.plan_id, found.path), ("planer", "dp_shared", "dp_1", ""))

    def test_opening_a_postgis_plan_keeps_a_previously_loaded_plan_loaded(self):
        # flera planer kan vara laddade samtidigt (se core.project.plan_groups/activate_plan_group): den gamla
        # planens lager ska inte tas bort bara för att en ny öppnas (se test_toolbar.
        # test_opening_a_plan_keeps_other_layers_and_plans_but_makes_the_new_one_active för det riktiga flödet,
        # med en verklig GeoPackage-plan – här räcker det att bevisa att ``remove_plan`` inte längre anropas).
        old_plan_layer_id = self.layers["detaljplan"].id()
        with mock.patch("rita_detaljplan.plugin.DatabaseManagerDialog") as dialog_cls, \
                mock.patch("rita_detaljplan.plugin.load_plan") as load:
            dialog_cls.return_value.exec.return_value = True
            dialog_cls.return_value.selections.return_value = [("planer", "dp_shared", "dp_1")]
            dialog_cls.return_value.checkout_requested = False
            self.plugin.open_database_manager()
        load.assert_called_once()
        self.assertIn(old_plan_layer_id, QgsProject.instance().mapLayers(), "den gamla planens lager ligger kvar")

    def open_from_dialog(self, checkout_requested, lock=None, checked_out=True, plan_ids=("dp_1",), protection=None):
        toolbar = self.plugin.toolbar
        with mock.patch("rita_detaljplan.plugin.DatabaseManagerDialog") as dialog_cls,                 mock.patch("rita_detaljplan.plugin.load_plan") as load,                 mock.patch("rita_detaljplan.plugin.checkout.read_lock", return_value=lock),                 mock.patch("rita_detaljplan.plugin.checkout.read_protection", return_value=protection),                 mock.patch.object(toolbar.checkout, "check_out", return_value=checked_out) as check_out:
            dialog_cls.return_value.exec.return_value = True
            dialog_cls.return_value.selections.return_value = [("planer", "dp_shared", p) for p in plan_ids]
            dialog_cls.return_value.checkout_requested = checkout_requested
            self.plugin.open_database_manager()
        self.load = load
        return check_out

    def test_checking_out_from_the_dialog_checks_the_plan_out_without_asking_again(self):
        check_out = self.open_from_dialog(True)
        check_out.assert_called_once_with(confirm=False)
        self.assertFalse(any("skrivskyddad" in c.args[1] for c in self.iface.messageBar().pushMessage.call_args_list))

    def test_opening_read_only_from_the_dialog_does_not_check_out(self):
        check_out = self.open_from_dialog(False)
        check_out.assert_not_called()
        self.assertTrue(any("skrivskyddad" in c.args[1] for c in self.iface.messageBar().pushMessage.call_args_list))

    def test_a_plan_taken_by_someone_else_in_the_meantime_is_opened_read_only(self):
        taken = co.Lock("t1", "annan", "annan-dator", "2026-10-01T09:30:00")
        check_out = self.open_from_dialog(True, lock=taken)
        check_out.assert_not_called()
        self.assertTrue(any("annan" in c.args[1] for c in self.iface.messageBar().pushMessage.call_args_list))

    def test_a_protected_plan_is_opened_read_only_even_if_checkout_was_asked_for(self):
        protection = co.Protection("anna", "ANNAS-DATOR", "2026-11-01T09:00:00", "Laga kraft")
        check_out = self.open_from_dialog(True, protection=protection)
        check_out.assert_not_called()
        messages = [c.args[1] for c in self.iface.messageBar().pushMessage.call_args_list]
        self.assertTrue(any("skrivskyddad" in m and "anna på ANNAS-DATOR" in m and "Laga kraft" in m
                            and "Databashanteraren" in m for m in messages), messages)

    def test_several_plans_where_one_is_protected_check_out_the_others(self):
        protection = co.Protection("anna", "ANNAS-DATOR", "2026-11-01T09:00:00", "Laga kraft")
        values = {"dp_1": None, "dp_2": protection}
        toolbar = self.plugin.toolbar
        with mock.patch("rita_detaljplan.plugin.DatabaseManagerDialog") as dialog_cls, \
                mock.patch("rita_detaljplan.plugin.load_plan"), \
                mock.patch("rita_detaljplan.plugin.checkout.read_lock", return_value=None), \
                mock.patch("rita_detaljplan.plugin.checkout.read_protection",
                           side_effect=lambda plan: values[plan.plan_id]), \
                mock.patch.object(toolbar.checkout, "check_out", return_value=True) as check_out:
            dialog_cls.return_value.exec.return_value = True
            dialog_cls.return_value.selections.return_value = [("planer", "dp_shared", p) for p in ("dp_1", "dp_2")]
            dialog_cls.return_value.checkout_requested = True
            self.plugin.open_database_manager()
        self.assertEqual(check_out.call_count, 1, "bara den oskyddade planen checkas ut")
        messages = [c.args[1] for c in self.iface.messageBar().pushMessage.call_args_list]
        self.assertTrue(any("dp_2 är skrivskyddad" in m for m in messages), messages)

    def test_a_declined_or_failed_checkout_leaves_the_plan_open_read_only(self):
        self.open_from_dialog(True, checked_out=False)
        self.assertTrue(any("skrivskyddad" in c.args[1] for c in self.iface.messageBar().pushMessage.call_args_list))

    def test_several_plans_are_loaded_in_turn_and_the_last_one_is_active(self):
        check_out = self.open_from_dialog(False, plan_ids=("dp_1", "dp_2", "dp_3"))
        self.assertEqual([c.args[0].plan_id for c in self.load.call_args_list], ["dp_1", "dp_2", "dp_3"])
        check_out.assert_not_called()
        self.assertTrue(any("Laddade 3 planer" in c.args[1] and "3 skrivskyddade" in c.args[1]
                            for c in self.iface.messageBar().pushMessage.call_args_list))

    def test_several_plans_can_be_checked_out_one_after_the_other(self):
        check_out = self.open_from_dialog(True, plan_ids=("dp_1", "dp_2"))
        self.assertEqual(check_out.call_count, 2)
        check_out.assert_called_with(confirm=False)
        self.assertTrue(any("2 utcheckade" in c.args[1] for c in self.iface.messageBar().pushMessage.call_args_list))

    def test_the_message_does_not_count_the_same_plans_twice(self):
        def message(*outcomes):
            with mock.patch.object(self.plugin, "_info") as info, mock.patch.object(self.plugin, "_warn"):
                self.plugin._report_postgis([OpenResult(f"dp_{i}", o) for i, o in enumerate(outcomes)])
            return info.call_args.args[0]
        out, read, error = Outcome.CHECKED_OUT, Outcome.READ_ONLY, Outcome.ERROR
        for outcomes, start in (((read, read), "Laddade 2 planer från databasen: 2 skrivskyddade. "),
                                ((out, out), "Laddade 2 planer från databasen: 2 utcheckade. "),
                                ((out, read, read), "Laddade 3 planer från databasen: 1 utcheckad och 2 skrivskyddade. "),
                                ((read, error), "Laddade 1 plan från databasen: 1 skrivskyddad. ")):
            self.assertTrue(message(*outcomes).startswith(start), message(*outcomes))

    def test_the_map_is_not_redrawn_while_several_plans_load(self):
        canvas = self.iface.mapCanvas()
        with mock.patch.object(canvas, "freeze", wraps=canvas.freeze) as freeze:
            self.open_from_dialog(False, plan_ids=("dp_1", "dp_2"))
            self.assertEqual([c.args[0] for c in freeze.call_args_list], [True, False])
        self.assertFalse(canvas.isFrozen(), "kartan är upptinad igen")

    def test_a_plan_that_fails_does_not_stop_the_others(self):
        with mock.patch("rita_detaljplan.plugin.DatabaseManagerDialog") as dialog_cls,                 mock.patch("rita_detaljplan.plugin.load_plan",
                           side_effect=[None, storage.PostgisError("ingen kontakt"), None]) as load,                 mock.patch("rita_detaljplan.plugin.checkout.read_lock", return_value=None), mock.patch("rita_detaljplan.plugin.checkout.read_protection", return_value=None):
            dialog_cls.return_value.exec.return_value = True
            dialog_cls.return_value.selections.return_value = [("planer", "dp_shared", p) for p in ("a", "b", "c")]
            dialog_cls.return_value.checkout_requested = False
            self.plugin.open_database_manager()
        self.assertEqual(load.call_count, 3)
        self.assertTrue(any("b" in t and "ingen kontakt" in t for t in self.critical()), self.critical())
        self.assertTrue(any("Laddade 2 planer" in c.args[1] for c in self.iface.messageBar().pushMessage.call_args_list))

    def test_a_plan_that_cannot_be_read_is_reported(self):
        with mock.patch("rita_detaljplan.plugin.DatabaseManagerDialog") as dialog_cls, \
                mock.patch("rita_detaljplan.plugin.load_plan", side_effect=storage.PostgisError("ingen kontakt")):
            dialog_cls.return_value.exec.return_value = True
            dialog_cls.return_value.selections.return_value = [("planer", "dp_shared", "dp_1")]
            dialog_cls.return_value.checkout_requested = False
            self.plugin.open_database_manager()
        self.assertTrue(any("ingen kontakt" in t for t in self.critical()))


if __name__ == "__main__":
    unittest.main()
