"""Uppgraderingen av ett delat schema mot en riktig PostGIS-databas.

Körs bara när ``RITA_TEST_PG`` pekar på en testdatabas med PostGIS och ett konto som får skapa roller, till exempel
``RITA_TEST_PG="host=127.0.0.1 port=5432 dbname=rita_test user=postgres password=..."``. Testerna skapar egna scheman och roller
(``rita_prov_...``) och tar bort dem efteråt. Använd ändå aldrig en databas med riktiga planer."""
import os
import sys
import unittest
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from plan_case import HAVE_QGIS  # noqa: E402

DSN = os.environ.get("RITA_TEST_PG", "")

if HAVE_QGIS:
    from qgis.core import QgsDataSourceUri, QgsProviderRegistry, QgsVectorLayer
    from qgis_app import get_app
    from rita_detaljplan.core import model, storage

ADDED_TABLES = {9: ("hjalpyta", "hjalppunkt"), 10: ("egenskap_punkt",)}


def columns_added(version: int):
    """(tabell, kolumn) som kom med schemaversionen."""
    if version == 11:
        return [("bestammelse", field.name) for field in model.HEIGHT_FIELDS]
    if version == 12:
        return [(layer_def.name, "label_rot") for layer_def in model.AREA_LAYERS]
    if version == 13:
        return [(layer_def.name, field.name) for layer_def, field in model.DECISION_LINKS]
    if version == 14:
        return [("beslutsinformation", "andringar")]
    return []


@unittest.skipUnless(HAVE_QGIS and DSN, "RITA_TEST_PG saknas (en testdatabas med PostGIS)")
class RealUpgradeTests(unittest.TestCase):
    def setUp(self):
        get_app()
        self.name = "rita_prov_" + uuid.uuid4().hex[:8]
        self.schema, self.owner, self.editor = self.name, self.name + "_agare", self.name + "_red"
        self.addCleanup(self.clean)
        self.admin = self.connect()
        for role in (self.owner, self.editor):
            self.admin.executeSql(f"CREATE ROLE {role} LOGIN PASSWORD '{self.name}'")
        self.admin.executeSql(f"CREATE SCHEMA {self.schema} AUTHORIZATION {self.owner}")
        self.as_owner, self.as_editor = self.connect(self.owner), self.connect(self.editor)
        # som handboken: ägaren skapar tabellerna och ger gruppen rätt att läsa och skriva
        self.as_owner.executeSql(f"GRANT USAGE ON SCHEMA {self.schema} TO {self.editor}")
        self.as_owner.executeSql(f"ALTER DEFAULT PRIVILEGES IN SCHEMA {self.schema} GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES "
                                 f"TO {self.editor}")
        self.as_owner.executeSql(f"ALTER DEFAULT PRIVILEGES IN SCHEMA {self.schema} GRANT USAGE ON SEQUENCES TO {self.editor}")
        storage.create_postgis_plan("prov", self.schema, "dp_1", 3006, {"kommun": "Lidköping"}, self.as_owner)
        self.as_owner.executeSql(f"INSERT INTO {self.schema}.bestammelse (plan, beteckning, bestammelseformulering) "
                                 "VALUES ('dp_1', 'B', 'Bostäder, ''citat'''), ('dp_1', 'S', NULL)")
        self.new_columns = self.columns()

    def connect(self, role=""):
        uri = QgsDataSourceUri(DSN)
        if role:
            uri.setUsername(role)
            uri.setPassword(self.name)
        return QgsProviderRegistry.instance().providerMetadata("postgres").createConnection(uri.uri(False), {})

    def clean(self):
        admin = self.connect()
        admin.executeSql(f"DROP SCHEMA IF EXISTS {self.schema} CASCADE")
        for role in (self.owner, self.editor):
            if admin.executeSql(f"SELECT 1 FROM pg_roles WHERE rolname = '{role}'"):
                admin.executeSql(f"DROP OWNED BY {role}")
                admin.executeSql(f"DROP ROLE {role}")

    def columns(self):
        return sorted(map(tuple, self.admin.executeSql(
            "SELECT table_name, column_name, data_type FROM information_schema.columns "
            f"WHERE table_schema = '{self.schema}'")))

    def version(self):
        return self.admin.executeSql(f"SELECT value FROM {self.schema}.dp_schema WHERE key = 'schema_version'")[0][0]

    def make_old(self, version: int):
        """Gör om schemat till hur det såg ut i en äldre version."""
        dropped = [table for added, tables in ADDED_TABLES.items() if added > version for table in tables]
        for table in dropped:
            self.as_owner.executeSql(f"DROP TABLE {self.schema}.{table}")
        for added in range(version + 1, model.SCHEMA_VERSION + 1):
            for table, column in columns_added(added):
                if table not in dropped:
                    self.as_owner.executeSql(f'ALTER TABLE {self.schema}.{table} DROP COLUMN "{column}"')
        self.as_owner.executeSql(f"UPDATE {self.schema}.dp_schema SET value = '{version}' WHERE key = 'schema_version'")

    def plan(self, connection):
        return storage.PostgisStorage("prov", self.schema, "dp_1", connection)

    def test_every_shared_schema_version_gets_the_same_tables_as_a_new_one_and_keeps_the_rows(self):
        self.assertEqual(model.SCHEMA_VERSION, 14, "lägg till den nya versionen i columns_added eller ADDED_TABLES")
        rows = f"SELECT fid, plan, beteckning, bestammelseformulering FROM {self.schema}.bestammelse ORDER BY fid"
        before = self.admin.executeSql(rows)
        for version in range(8, model.SCHEMA_VERSION):  # schema 8: databasen delas av flera planer
            with self.subTest(version=version):
                self.make_old(version)
                self.assertNotEqual(self.columns(), self.new_columns)
                self.assertTrue(self.plan(self.as_owner).upgrade())
                self.assertEqual(self.columns(), self.new_columns)
                self.assertEqual(self.version(), str(model.SCHEMA_VERSION))
                self.assertEqual(self.admin.executeSql(rows), before)
                for layer_def in model.LAYERS:  # också tabellerna som tillkom går att skriva i för gruppen
                    self.as_editor.executeSql(f"INSERT INTO {self.schema}.{layer_def.name} (plan) VALUES ('dp_2')")
                    self.as_editor.executeSql(f"DELETE FROM {self.schema}.{layer_def.name} WHERE plan = 'dp_2'")

    def test_someone_who_does_not_own_the_tables_is_refused_and_nothing_changes(self):
        self.make_old(9)
        old = self.columns()
        with self.assertRaises(storage.PostgisError) as caught:
            self.plan(self.as_editor).upgrade()
        self.assertIn("Den som äger tabellerna", str(caught.exception))
        self.assertNotIn("ALTER TABLE", str(caught.exception), "bara databasens meddelande, inte hela SQL-satsen")
        self.assertEqual((self.columns(), self.version()), (old, "9"))

    def test_an_upgrade_that_fails_halfway_changes_nothing(self):
        self.make_old(12)
        old = self.columns()
        self.admin.executeSql(f"ALTER TABLE {self.schema}.dokument OWNER TO {self.editor}")
        with self.assertRaises(storage.PostgisError):
            self.plan(self.as_owner).upgrade()
        self.assertEqual((self.columns(), self.version()), (old, "12"))

    def test_an_upgrade_gives_up_when_someone_else_keeps_the_tables_busy(self):
        self.make_old(12)
        uri = QgsDataSourceUri(DSN)
        uri.setDataSource(self.schema, "bestammelse", "", "", "fid")
        reader = QgsVectorLayer(uri.uri(False), "läsare", "postgres")
        self.assertTrue(reader.isValid())
        timeout, storage.LOCK_TIMEOUT = storage.LOCK_TIMEOUT, "1s"
        self.addCleanup(setattr, storage, "LOCK_TIMEOUT", timeout)
        rows = reader.getFeatures()
        next(rows)  # en läsning som inte är klar håller tabellen
        with self.assertRaises(storage.PostgisError) as caught:
            self.plan(self.as_owner).upgrade()
        self.assertIn(storage.BUSY_MESSAGE, str(caught.exception))
        self.assertEqual(self.version(), "12")
        rows.close()
        self.assertTrue(self.plan(self.as_owner).upgrade())


if __name__ == "__main__":
    unittest.main()
