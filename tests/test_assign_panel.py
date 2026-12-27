"""Panelen Tilldela bestämmelser till höger: den ligger kvar medan man klickar från yta till yta och följer planen."""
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
    from qgis.PyQt.QtCore import Qt

    from rita_detaljplan.gui.assign_panel import MAX_USED_BUTTONS, NEXT_HINT, PICK_HINT, AssignPanel
    from rita_detaljplan.gui.plan_toolbar import PlanToolBar
    from test_toolbar import GuiCase  # noqa: E402
except ImportError:
    GuiCase = unittest.TestCase


@unittest.skipUnless(HAVE_QGIS, "kräver QGIS")
class SidePanelTests(GuiCase):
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
        self.panel, self.dock = self.toolbar.assign_panel, self.toolbar.assign_dock

    def click(self, x, y):
        self.toolbar.assign_tool.click(QgsPointXY(x, y))
        return self.panel.candidate()

    def marked(self):
        return self.toolbar.assign_tool._rubber.numberOfVertices() > 0

    def give(self, use, kod="DP_KM_J2"):
        entry = pick(self.catalog, kod)
        return self.controller.add_bestammelse("anvandning_yta", use.id(), entry, filled(entry))

    def test_the_button_opens_an_empty_panel_to_the_right_and_closes_it_again(self):
        self.assertEqual(self.iface.addDockWidget.call_args.args, (Qt.DockWidgetArea.RightDockWidgetArea, self.dock))
        self.assertTrue(self.dock.isVisible())
        self.assertIsNone(self.panel.candidate())
        self.assertTrue(self.panel.content.isHidden())
        self.assertEqual(self.panel.hint.text(), PICK_HINT)
        self.toolbar.act_assign.trigger()
        self.assertTrue(self.dock.isHidden())
        self.assertIsNot(self.canvas.mapTool(), self.toolbar.assign_tool)

    def test_the_next_click_switches_the_panel_to_that_area_and_marks_it(self):
        self.assertEqual(self.click(20, 50).fid, self.use_a.id())
        self.assertTrue(self.marked())
        self.assertEqual(self.panel.hint.text(), NEXT_HINT)
        self.assertEqual(self.click(80, 50).fid, self.use_b.id())
        self.assertIs(self.canvas.mapTool(), self.toolbar.assign_tool)
        self.iface.addDockWidget.assert_called_once()

    def test_the_tab_one_has_chosen_also_applies_to_the_next_area(self):
        self.draw("egenskap_yta", INSIDE)
        self.assertEqual(self.click(20, 20).table, "egenskap_yta", "det minsta området först")
        self.panel.tabs.tabBarClicked.emit(0)
        self.panel.tabs.setCurrentIndex(0)
        self.assertEqual(self.panel.candidate().table, "anvandning_yta")
        self.click(80, 50)
        self.assertEqual(self.click(20, 20).table, "anvandning_yta")

    def test_closing_the_panel_turns_off_the_tool_and_the_mark(self):
        self.click(20, 50)
        self.dock.close()
        self.assertFalse(self.marked())
        self.assertFalse(self.toolbar.act_assign.isChecked())
        self.assertIsNot(self.canvas.mapTool(), self.toolbar.assign_tool)

    def test_moving_the_map_keeps_the_area_but_drawing_lets_go_of_it(self):
        self.click(20, 50)
        self.canvas.setMapTool(QgsMapToolPan(self.canvas))
        self.assertIsNotNone(self.panel.candidate())
        self.assertFalse(self.panel.btn_pick.isHidden())
        self.panel.btn_pick.click()
        self.assertIs(self.canvas.mapTool(), self.toolbar.assign_tool)
        self.assertTrue(self.toolbar.act_assign.isChecked())
        self.assertTrue(self.panel.btn_pick.isHidden())
        self.toolbar.act_select.trigger()
        self.assertIsNone(self.panel.candidate())
        self.assertFalse(self.marked())

    def test_undo_is_seen_in_the_panel_and_a_half_written_search_stays(self):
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

    def test_an_area_that_is_deleted_leaves_the_panel(self):
        self.click(20, 50)
        self.layers["anvandning_yta"].deleteFeature(self.use_a.id())
        pump()
        self.assertIsNone(self.panel.candidate())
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

    def test_the_panel_closes_when_editing_ends(self):
        self.click(20, 50)
        with mock.patch.object(self.toolbar, "_ask_save", return_value=mock.sentinel.discard), \
                mock.patch.object(type(self.controller), "editing", new_callable=mock.PropertyMock, return_value=False):
            self.toolbar.refresh()
        self.assertTrue(self.dock.isHidden())
        self.assertFalse(self.marked())

    def test_a_hidden_panel_costs_nothing_while_drawing(self):
        self.click(20, 50)
        self.dock.close()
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

    def test_unloading_the_plugin_removes_the_panel(self):
        self.click(20, 50)
        self.toolbar.close_panel()
        self.iface.removeDockWidget.assert_called_with(self.dock)
        self.assertFalse(self.marked())


if __name__ == "__main__":
    unittest.main()
