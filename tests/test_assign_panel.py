"""Fönstret Tilldela bestämmelser: det ligger kvar medan man klickar från yta till yta och följer planen."""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from plan_case import HAVE_QGIS, INSIDE, filled, pick, pump  # noqa: E402

try:
    from qgis.core import QgsPointXY
    from qgis.gui import QgsMapToolPan

    from rita_detaljplan.gui.assign_panel import MAX_USED_BUTTONS, AssignPanel
    from rita_detaljplan.gui.plan_toolbar import PlanToolBar
    from test_toolbar import GuiCase  # noqa: E402
except ImportError:
    GuiCase = unittest.TestCase


@unittest.skipUnless(HAVE_QGIS, "kräver QGIS")
class AssignWindowTests(GuiCase):
    def setUp(self):
        super().setUp()
        for layer in self.layers.values():
            layer.rollBack()
        self.toolbar = PlanToolBar(self.iface, self.controller, lambda: self.catalog)
        self.addCleanup(self.toolbar.deleteLater)
        self.addCleanup(self.toolbar.close_panel)
        self.toolbar.start()
        self.use_a, self.use_b = self.build_plan()
        self.toolbar.act_assign.trigger()

    def click(self, x, y):
        self.toolbar.assign_tool.click(QgsPointXY(x, y))
        self.panel, self.window = self.toolbar.assign_panel, self.toolbar.assign_window
        return self.panel.candidate()

    def marked(self):
        return self.toolbar.assign_tool._rubber.numberOfVertices() > 0

    def give(self, use, kod="DP_KM_J2"):
        entry = pick(self.catalog, kod)
        return self.controller.add_bestammelse("anvandning_yta", use.id(), entry, filled(entry))

    def test_the_button_only_turns_on_the_tool_and_a_click_on_an_area_opens_the_window(self):
        self.assertIsNone(self.toolbar.assign_window)
        self.assertIs(self.canvas.mapTool(), self.toolbar.assign_tool)
        self.click(20, 50)
        self.assertTrue(self.window.isVisible())
        self.assertFalse(self.window.isModal(), "kartan ska gå att klicka i")
        self.toolbar.act_assign.trigger()
        self.assertTrue(self.window.isHidden())
        self.assertIsNot(self.canvas.mapTool(), self.toolbar.assign_tool)

    def test_the_next_click_switches_the_panel_to_that_area_and_marks_it(self):
        self.assertEqual(self.click(20, 50).fid, self.use_a.id())
        self.assertTrue(self.marked())
        window = self.window
        self.assertEqual(self.click(80, 50).fid, self.use_b.id())
        self.assertIs(self.canvas.mapTool(), self.toolbar.assign_tool)
        self.assertIs(self.window, window)

    def test_the_tab_one_has_chosen_also_applies_to_the_next_area(self):
        self.draw("egenskap_yta", INSIDE)
        self.assertEqual(self.click(20, 20).table, "egenskap_yta", "det minsta området först")
        self.panel.tabs.tabBarClicked.emit(0)
        self.panel.tabs.setCurrentIndex(0)
        self.assertEqual(self.panel.candidate().table, "anvandning_yta")
        self.click(80, 50)
        self.assertEqual(self.click(20, 20).table, "anvandning_yta")

    def test_closing_the_window_removes_the_mark_and_the_next_click_opens_it_again(self):
        self.click(20, 50)
        self.window.btn_done.click()
        self.assertTrue(self.window.isHidden())
        self.assertFalse(self.marked())
        self.assertTrue(self.toolbar.act_assign.isChecked())
        self.click(80, 50)
        self.assertTrue(self.window.isVisible())

    def test_the_window_is_as_high_as_its_content_and_stays_where_it_was_put(self):
        self.click(20, 50)
        self.window.move(30, 40)
        before = self.window.height()
        for _ in range(4):
            self.panel.rows_list.addItem("En rad till")
        for _ in range(5):
            pump()
        self.assertGreater(self.window.height(), before)
        self.window.resize(self.window.width(), 500)
        pump()
        self.window.fit()
        self.assertEqual(self.window.height(), 500, "höjden som användaren har valt")
        self.click(80, 50)
        self.assertEqual(self.window.x(), 30)

    def test_moving_the_map_keeps_the_window_but_drawing_closes_it(self):
        self.click(20, 50)
        self.canvas.setMapTool(QgsMapToolPan(self.canvas))
        self.assertIsNotNone(self.panel.candidate())
        self.assertFalse(self.panel.btn_pick.isHidden())
        self.panel.btn_pick.click()
        self.assertIs(self.canvas.mapTool(), self.toolbar.assign_tool)
        self.assertTrue(self.toolbar.act_assign.isChecked())
        self.assertTrue(self.panel.btn_pick.isHidden())
        self.toolbar.act_select.trigger()
        self.assertTrue(self.window.isHidden())
        self.assertFalse(self.marked())

    def test_undo_is_seen_in_the_window_and_a_half_written_search_stays(self):
        self.draw("egenskap_yta", INSIDE)
        self.click(20, 20)
        self.give(self.use_b)
        pump()
        self.panel.entry_combo.setEditText("nock")
        entry = next(e for e in self.panel._entries if "byggnadsarea" in e.formulering)
        self.controller.add_bestammelse("egenskap_yta", self.panel.candidate().fid, entry, filled(entry))
        pump()
        self.assertEqual(self.panel.rows_list.count(), 1)
        self.assertEqual(self.panel.entry_combo.currentText(), "nock")
        self.toolbar.undo_actions.undo()
        pump()
        self.assertEqual(self.panel.rows_list.count(), 0)

    def test_the_window_closes_when_its_area_is_deleted(self):
        self.click(20, 50)
        self.layers["anvandning_yta"].deleteFeature(self.use_a.id())
        pump()
        self.assertTrue(self.window.isHidden())
        self.assertFalse(self.marked())

    def test_a_new_area_is_still_shown_after_the_plan_is_saved(self):
        self.give(self.use_a)
        self.click(20, 50)
        self.assertLess(self.panel.candidate().fid, 0, "inte sparad än")
        for layer in self.layers.values():
            layer.commitChanges(False)
        pump()
        self.assertGreater(self.panel.candidate().fid, 0)
        self.assertEqual(self.panel.rows_list.count(), 1)

    def test_the_window_closes_when_editing_ends(self):
        self.click(20, 50)
        with mock.patch.object(self.toolbar, "_ask_save", return_value=mock.sentinel.discard), \
                mock.patch.object(type(self.controller), "editing", new_callable=mock.PropertyMock, return_value=False):
            self.toolbar.refresh()
        self.assertTrue(self.window.isHidden())
        self.assertFalse(self.marked())

    def test_a_hidden_window_costs_nothing_while_drawing(self):
        self.click(20, 50)
        self.window.close()
        with mock.patch.object(AssignPanel, "sync") as sync:
            self.give(self.use_a)
            pump()
        sync.assert_not_called()

    def test_provisions_beyond_the_first_ones_are_behind_the_button_fler(self):
        self.give(self.use_a)
        row = self.controller.plan_provisions("anvandning_yta", self.use_b.id())[0]
        self.click(80, 50)
        with mock.patch.object(self.controller, "plan_provisions", return_value=[row] * (MAX_USED_BUTTONS + 3)):
            self.panel._reload_used()
        self.assertEqual(len(self.panel.used_buttons), MAX_USED_BUTTONS)
        more = self.panel._used_layout.itemAt(MAX_USED_BUTTONS).widget()
        self.assertEqual(len(more.menu().actions()), 3)
        more.menu().actions()[0].trigger()
        self.assertEqual(self.panel.rows_list.count(), 1)

    def test_unloading_the_plugin_removes_the_window(self):
        self.click(20, 50)
        self.toolbar.close_panel()
        self.assertIsNone(self.toolbar.assign_window)
        self.assertTrue(self.window.isHidden())
        self.assertFalse(self.marked())


if __name__ == "__main__":
    unittest.main()
