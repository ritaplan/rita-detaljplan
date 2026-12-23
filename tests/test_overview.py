"""Panelen Planens bestämmelser: en rad per bestämmelse, och var den finns i kartan."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from plan_case import HAVE_QGIS, filled, pick, pump  # noqa: E402
from test_toolbar import GuiCase  # noqa: E402

if HAVE_QGIS:
    from qgis.PyQt.QtCore import Qt
    from rita_detaljplan.core import overview
    from rita_detaljplan.gui.plan_toolbar import PlanToolBar


@unittest.skipUnless(HAVE_QGIS, "QGIS Python behövs")
class OverviewTests(GuiCase):
    def setUp(self):
        super().setUp()
        self.controller.start_editing()
        self.toolbar = PlanToolBar(self.iface, self.controller, lambda: self.catalog)
        self.addCleanup(self.toolbar.deleteLater)
        self.uses = self.build_plan()
        self.entry = pick(self.catalog, layer="anvandning_yta", variables=False)

    def give(self, *areas):
        for area in areas:
            self.controller.add_bestammelse("anvandning_yta", area.id(), self.entry, filled(self.entry))
        pump()

    def read(self):
        return overview.read(self.controller.project)

    def test_the_same_provision_on_two_areas_is_one_row(self):
        self.give(*self.uses)
        (row,) = self.read()
        self.assertEqual(row.count, 2)
        self.assertEqual(row.group, f"{self.entry.anvandningsform} – användning")
        self.assertTrue(row.name and row.detail)
        found = overview.locate(self.controller.project, row.key)
        self.assertEqual(found, {"anvandning_yta": sorted(u.id() for u in self.uses)})

    def test_areas_without_a_provision_come_first(self):
        self.give(self.uses[0])
        rows = self.read()
        self.assertEqual((rows[0].group, rows[0].count, len(rows)), (overview.MISSING, 1, 2))
        self.assertEqual(overview.locate(self.controller.project, rows[0].key), {"anvandning_yta": [self.uses[1].id()]})

    def test_a_deleted_area_no_longer_counts(self):
        self.give(*self.uses)
        self.layers["anvandning_yta"].deleteFeature(self.uses[0].id())
        pump()
        self.assertEqual([r.count for r in self.read()], [1])

    def panel(self):
        self.toolbar.act_overview.trigger()
        self.addCleanup(self.toolbar.close_panels)
        pump()
        return self.toolbar._overview_panel

    def test_a_click_selects_the_areas_and_zooms_also_after_saving(self):
        self.give(*self.uses)
        panel = self.panel()
        item = panel.tree.topLevelItem(0).child(0)
        self.controller.stop_editing(True)
        pump()
        panel.tree.itemClicked.emit(item, 0)
        layer = self.layers["anvandning_yta"]
        self.assertEqual(layer.selectedFeatureCount(), 2)
        self.assertTrue(self.canvas.extent().contains(layer.boundingBoxOfSelected()))

    def test_the_panel_follows_the_plan_and_the_search_filters_the_rows(self):
        self.give(self.uses[0])
        panel = self.panel()
        self.assertEqual(len(panel.entries), 2)
        self.give(self.uses[1])
        for _ in range(20):
            pump(.05)
        self.assertEqual([e.count for e in panel.entries], [2])
        panel.search.setText("finns inte")
        self.assertEqual(panel.tree.topLevelItemCount(), 0)
        panel.search.setText(panel.entries[0].detail[:6].upper())
        self.assertEqual(panel.tree.topLevelItemCount(), 1)
        self.assertFalse(panel.tree.topLevelItem(0).flags() & Qt.ItemFlag.ItemIsSelectable, "rubriken")


if __name__ == "__main__":
    unittest.main()
