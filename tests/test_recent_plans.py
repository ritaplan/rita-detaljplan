"""Senaste planer: listan, och menyn under Öppna."""
import json
import os
import sys
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from qgis.testing import start_app

start_app()

from qgis.core import QgsSettings
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtTest import QTest
from qgis.PyQt.QtWidgets import QWidgetAction
from rita_detaljplan.core.recent_plans import LIMIT, RecentPlan, RecentPlans, missing_files, when
from rita_detaljplan.gui.recent_menu import PlanRow, RecentMenu

KEY = f"rita_test/senaste_{os.getpid()}"


class ListTests(unittest.TestCase):
    def setUp(self):
        QgsSettings().remove(KEY)
        self.addCleanup(lambda: QgsSettings().remove(KEY))
        self.plans = RecentPlans(KEY)

    def test_the_latest_plan_is_first_and_a_plan_is_listed_once(self):
        for name in ("a", "b", "a"):
            self.plans.add(RecentPlan(name, path=f"/planer/{name}.gpkg"))
        self.assertEqual([p.name for p in self.plans.plans()], ["a", "b"])

    def test_the_list_is_short(self):
        for number in range(LIMIT + 3):
            self.plans.add(RecentPlan(str(number), path=f"/planer/{number}.gpkg"))
        self.assertEqual(len(self.plans.plans()), LIMIT)

    def test_the_same_plan_id_in_two_schemas_is_two_plans(self):
        for schema in ("norr", "söder"):
            self.plans.add(RecentPlan("Hamnen", connection="db", schema=schema, plan_id="p1"))
        self.assertEqual(len(self.plans.plans()), 2)

    def test_a_broken_setting_gives_an_empty_list(self):
        for text in ("{", "3", json.dumps([1, {"name": "utan plats"}])):
            QgsSettings().setValue(KEY, text)
            self.assertEqual(self.plans.plans(), [], text)

    def test_when_is_written_as_one_says_it(self):
        today = date(2026, 12, 27)
        for opened, text in (("2026-12-27T14:20:00", "i dag 14:20"), ("2026-12-26T09:00:00", "i går"),
                             ("2026-12-21T09:00:00", "21 dec"), ("2025-05-03T09:00:00", "3 maj 2025"), ("skräp", "")):
            self.assertEqual(when(opened, today), text)

    def test_a_slow_disk_does_not_hold_up_the_menu(self):
        def slow(_path):
            import time
            time.sleep(1)
            return False
        started = datetime.now()
        with mock.patch.object(Path, "is_file", slow):
            self.assertEqual(missing_files([RecentPlan("a", path="//borta/a.gpkg")], wait=0.05), set())
        self.assertLess((datetime.now() - started).total_seconds(), 0.8)


class MenuTests(unittest.TestCase):
    def setUp(self):
        QgsSettings().remove(KEY)
        self.addCleanup(lambda: QgsSettings().remove(KEY))
        self.plans = RecentPlans(KEY)
        self.opened = []
        self.file = Path(tempfile.mkdtemp()) / "larkan.gpkg"
        self.file.touch()

    def menu(self, connections=()):
        menu = RecentMenu(self.plans, lambda: connections, lambda: self.opened.append("fil"),
                          lambda: self.opened.append("databas"), self.opened.append)
        self.addCleanup(menu.deleteLater)
        return menu

    @staticmethod
    def rows(menu):
        return [a for a in menu.actions() if isinstance(a, QWidgetAction) and isinstance(a.defaultWidget(), PlanRow)]

    def test_without_connections_there_is_no_row_for_the_database(self):
        self.assertEqual([a.text() for a in self.menu().actions() if a.isEnabled() and a.text()], ["Öppna fil…"])

    def test_the_commands_open_a_file_and_the_database(self):
        for action in self.menu(["db"]).actions():
            action.trigger()
        self.assertEqual(self.opened, ["fil", "databas"])

    def test_an_empty_list_says_what_will_be_shown_there(self):
        last = self.menu().actions()[-1]
        self.assertIn("visas här", last.text())
        self.assertFalse(last.isEnabled())

    def test_a_click_on_a_row_opens_the_plan(self):
        self.plans.add(RecentPlan("Kv. Lärkan", path=str(self.file), kommun="Eskilstuna", status="samråd"))
        menu = self.menu()
        row, = self.rows(menu)
        self.assertIn("Kv. Lärkan, Eskilstuna, samråd, i dag", row.text())
        menu.show()
        row, = self.rows(menu)  # raderna görs om när menyn öppnas
        QTest.mouseClick(row.defaultWidget(), Qt.MouseButton.LeftButton)
        self.assertEqual([p.name for p in self.opened], ["Kv. Lärkan"])
        self.assertFalse(menu.isVisible())

    def test_a_row_can_be_chosen_with_the_keyboard(self):
        self.plans.add(RecentPlan("Kv. Lärkan", path=str(self.file)))
        menu = self.menu()
        menu.show()
        row, = self.rows(menu)
        QTest.keyClick(row.defaultWidget(), Qt.Key.Key_Return)
        self.assertEqual(len(self.opened), 1)

    def test_a_missing_file_and_a_missing_connection_are_grey(self):
        self.plans.add(RecentPlan("Kv. Tallen", path=str(self.file.with_name("borta.gpkg"))))
        self.plans.add(RecentPlan("Hamnen", connection="borta", schema="s", plan_id="p"))
        self.plans.add(RecentPlan("Skolan", connection="db", schema="s", plan_id="p"))
        found = {a.defaultWidget().plan.name: (a.isEnabled(), a.defaultWidget().note) for a in self.rows(self.menu(["db"]))}
        self.assertEqual(found["Kv. Tallen"], (False, "hittas inte"))
        self.assertEqual(found["Hamnen"], (False, "anslutningen saknas"))
        self.assertTrue(found["Skolan"][0])

    def test_the_list_can_be_cleared(self):
        self.plans.add(RecentPlan("Kv. Lärkan", path=str(self.file)))
        menu = self.menu()
        menu.actions()[-1].trigger()
        self.assertEqual(self.plans.plans(), [])


if __name__ == "__main__":
    unittest.main()
