"""Fönstret Tilldela bestämmelser: det ligger kvar medan man klickar från yta till yta och följer planen."""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from plan_case import HAVE_QGIS, INSIDE, filled, pick, pump  # noqa: E402

try:
    from qgis.core import QgsPointXY, QgsSettings
    from qgis.gui import QgsMapToolPan
    from qgis.PyQt.QtCore import QEvent, QObject

    from rita_detaljplan.gui import dialog_window
    from rita_detaljplan.gui.assign_panel import MAX_USED_BUTTONS, AssignPanel, AssignWindow
    from rita_detaljplan.gui.plan_toolbar import PlanToolBar
    from test_toolbar import GuiCase  # noqa: E402
except ImportError:
    GuiCase = unittest.TestCase


@unittest.skipUnless(HAVE_QGIS, "kräver QGIS")
class AssignWindowTests(GuiCase):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.object(dialog_window, "SIZES", f"prov_{os.getpid()}")
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(QgsSettings().remove, dialog_window.SIZES)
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

    def test_a_property_divided_at_the_use_boundary_gets_its_provision_on_both_parts(self):
        self.give(self.use_a)
        self.give(self.use_b)
        self.draw("egenskap_yta", "MultiPolygon(((20 10, 90 10, 90 20, 20 20, 20 10)))")
        self.assertEqual(self.click(30, 15).table, "egenskap_yta")
        self.assertFalse(self.panel.chk_all.isHidden())
        self.assertTrue(self.panel.chk_all.isChecked())
        entry = pick(self.catalog, layer="egenskap_yta", contains="byggnadsarea")
        self.assertTrue(self.panel._add_to_targets(entry, filled(entry), None, None, None))
        found = [len(self.controller.rows_of("egenskap_yta", f.id())) for f in self.features("egenskap_yta")]
        self.assertEqual(found, [1, 1])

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

    def settle(self):
        for _ in range(5):
            pump()

    def hidden_part(self):
        """Så mycket av innehållet som bara nås genom att rulla."""
        return self.panel.scroll.verticalScrollBar().maximum()

    def test_the_window_is_as_high_as_its_content_for_every_provision(self):
        self.draw("egenskap_yta", INSIDE)
        self.click(20, 20)
        heights = set()
        for index in list(self.panel._row_of_entry):
            self.panel.entry_combo.setCurrentIndex(index)
            self.settle()
            heights.add(self.window.height())
            self.assertEqual(self.hidden_part(), 0, self.panel.entry_combo.currentText())
        self.assertGreater(len(heights), 1, "höjden ska följa innehållet")

    def test_the_window_still_follows_the_content_when_the_system_has_changed_its_height(self):
        self.click(20, 50)
        self.window.resize(self.window.width(), self.window.height() - 60)  # t.ex. skalning i Windows
        for number in range(8):
            self.panel.rows_list.addItem(f"Rad {number}")
        self.wait_for_fit()
        self.assertEqual(self.hidden_part(), 0)

    def test_a_height_that_the_system_has_rounded_is_left_alone(self):
        """Med skärmen skalad till 150 % bad fönstret om samma höjd om och om igen, och skakade en pixel upp och ned."""
        self.click(20, 50)
        self.wait_for_fit()
        for number in range(8):
            self.panel.rows_list.addItem(f"Rad {number}")
        self.wait_for_fit()
        rounded = self.window.height() - 1
        self.window.resize(self.window.width(), rounded)
        self.wait_for_fit()
        self.assertEqual(self.window.height(), rounded)

    def test_the_scroll_bar_never_shows_while_the_window_follows_the_content(self):
        """Den blinkade till varje gång innehållet blev högre, och raderna hoppade i sidled."""
        self.draw("egenskap_yta", INSIDE)
        self.click(20, 20)
        self.wait_for_fit()
        self.give(self.use_b)  # raden Finns redan i planen gör fönstret högre
        seen, bar, viewport = [], self.panel.scroll.verticalScrollBar(), self.panel.scroll.viewport()
        widths = {viewport.width()}

        class Watch(QObject):
            def eventFilter(self, _bar, event):  # noqa: N802
                if event.type() == QEvent.Type.Show:
                    seen.append(True)
                return False

        watch = Watch()
        bar.installEventFilter(watch)
        self.addCleanup(bar.removeEventFilter, watch)
        for index in list(self.panel._row_of_entry)[:40]:
            self.panel.entry_combo.setCurrentIndex(index)
            self.settle()
            widths.add(viewport.width())
            self.click(80, 50)
            self.settle()
            widths.add(viewport.width())
            self.click(20, 20)
            self.settle()
        self.assertEqual((len(seen), len(widths), self.hidden_part()), (0, 1, 0))

    def test_a_height_the_user_has_dragged_is_kept_as_long_as_the_content_fits(self):
        self.click(20, 50)
        self.window.user_resizes()
        self.window.resize(self.window.width(), 600)
        self.wait_for_fit()
        self.assertEqual(self.window.height(), 600)
        for number in range(25):
            self.panel.rows_list.addItem(f"Rad {number}")
        self.wait_for_fit()
        self.assertGreater(self.window.height(), 600)

    def test_the_size_the_user_has_dragged_is_used_in_the_next_session(self):
        self.click(20, 50)
        self.window.user_resizes()
        self.window.resize(self.window.width() - 40, 600)
        self.wait_for_fit()
        width = self.window.width()
        self.toolbar.close_panel()
        other = AssignWindow(AssignPanel(self.controller, lambda: self.catalog), self.canvas)
        self.addCleanup(other.deleteLater)
        other.show()
        self.assertEqual((other.width(), other.height()), (width, 600))

    def wait_for_fit(self):
        import time
        end = time.time() + 0.4
        while time.time() < end:
            pump()

    def test_the_window_lies_below_the_messages_of_qgis(self):
        self.click(20, 50)
        messages = self.canvas.mapToGlobal(self.canvas.rect().topLeft()).y() + 60
        self.assertGreaterEqual(self.window.y(), messages)
        for number in range(60):
            self.panel.rows_list.addItem(f"Rad {number}")
        self.wait_for_fit()
        self.assertGreaterEqual(self.window.y(), messages, "inte heller när fönstret blir högre än skärmen")
        self.assertTrue(self.panel.scroll.verticalScrollBar().isVisible(), "då går det att rulla")
        self.panel.rows_list.clear()
        self.wait_for_fit()
        self.assertFalse(self.panel.scroll.verticalScrollBar().isVisible())

    def test_a_low_screen_gives_two_columns_instead_of_scrolling(self):
        self.draw("egenskap_yta", INSIDE)
        self.click(20, 20)
        width = self.window.width()
        for tall, wide in ((0, False), (5000, True), (0, False)):
            with mock.patch.object(type(self.window), "TALL", tall):
                self.window.fit()
                self.settle()
                self.assertEqual(self.panel.wide, wide)
                self.assertEqual(self.window.width(), width)
                self.assertEqual(self.hidden_part(), 0)

    def test_the_list_has_room_for_some_rows_from_the_start(self):
        self.click(20, 50)
        rows = self.panel.rows_list
        self.assertLess(rows.count(), 3)
        self.assertGreater(rows.height(), 4 * rows.sizeHintForRow(0))

    def test_the_window_stays_where_it_was_put(self):
        self.click(20, 50)
        self.window.move(30, 40)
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
