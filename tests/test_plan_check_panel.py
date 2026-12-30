"""Panelen Kontrollera planen med sina två rutor, NGP-kontroll och Topologikontroll (kräver QGIS)."""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from plan_case import HAVE_QGIS, LEFT, PLAN, pump  # noqa: E402
from test_toolbar import GuiCase  # noqa: E402

if HAVE_QGIS:
    from qgis.core import QgsProject
    from qgis.PyQt.QtCore import Qt
    from qgis.PyQt.QtWidgets import QComboBox, QMainWindow, QMessageBox, QPushButton, QToolButton, QWidget
    from rita_detaljplan.core.project import create_plan_project, find_plan_group, load_plan
    from rita_detaljplan.gui.check_panel import AGAIN_TEXT, STALE_TEXT
    from rita_detaljplan.gui.plan_toolbar import PlanToolBar


@unittest.skipUnless(HAVE_QGIS, "QGIS Python behövs")
class PlanCheckPanelTests(GuiCase):
    def setUp(self):
        super().setUp()
        self.toolbar = PlanToolBar(self.iface, self.controller, lambda: self.catalog)
        self.addCleanup(self.toolbar.deleteLater)
        self.draw("detaljplan", PLAN)
        pump(.1)
        self.toolbar.validate()
        self.addCleanup(self.toolbar.close_panel)
        self.panel = self.toolbar.check_panel
        self.panel.show()
        pump(.1)
        self.panel.reload()  # signaler från uppställningen kan redan ha markerat planen som ändrad

    def codes(self):
        return [i.code for i in self.panel.validation.issues]

    def test_both_checks_are_boxes_in_the_same_panel_with_one_button(self):
        self.assertEqual([self.panel.splitter.widget(i).header.layout().itemAt(0).widget().text() for i in range(2)], ["NGP-kontroll", "Topologikontroll"])
        self.assertTrue(self.panel.validation.btn_again.isHidden())
        self.assertEqual([a.text() for a in self.toolbar.groups.tools if "ontroll" in a.text()], ["Kontrollera planen"])

    def test_the_lists_are_equally_high_and_the_filters_end_where_the_list_ends(self):
        self.panel.resize(1500, 220)
        pump(.1)
        boxes = (self.panel.validation, self.panel.topology)
        tops, bottoms = ([box.list.mapTo(self.panel, point(box.list.rect())).y() for box in boxes]
                         for point in (lambda r: r.topLeft(), lambda r: r.bottomLeft()))
        self.assertEqual(tops[0], tops[1])
        self.assertEqual(bottoms[0], bottoms[1])
        for box in boxes:
            last = list(box.filters.values())[-1]
            self.assertLessEqual(last.geometry().right(), box.list.geometry().right())
        self.assertFalse(self.panel.btn_again.icon().isNull())

    def test_the_lists_are_equally_wide_until_the_user_drags_the_line_between_them(self):
        self.panel.setParent(None)  # i dockan bestämmer QGIS fönster bredden
        self.addCleanup(self.toolbar.check_dock.setWidget, self.panel)
        self.panel.show()
        boxes = (self.panel.validation, self.panel.topology)

        def widths():
            pump(.1)
            return [box.list.width() for box in boxes]
        for width in (1900, 1300, 1500):
            self.panel.resize(width, 220)
            left, right = widths()
            self.assertLessEqual(abs(left - right), 2, f"{width}: {left} och {right}")
        self.draw("anvandning_yta", LEFT)
        self.panel.reload()  # andra texter i rutorna
        left, right = widths()
        self.assertLessEqual(abs(left - right), 2)
        self.panel.splitter.moveSplitter(self.panel.splitter.sizes()[0] + 60, 1)
        self.panel.resize(1500, 260)
        left, right = widths()
        self.assertGreater(left - right, 90, "användarens egen bredd behålls")

    def test_all_buttons_stand_below_the_lists_and_the_lists_are_equally_high_when_they_need_two_rows(self):
        self.panel.setParent(None)
        self.addCleanup(self.toolbar.check_dock.setWidget, self.panel)
        self.panel.show()
        for width in (1700, 900):
            self.panel.resize(width, 260)
            pump(.1)
            bottoms = []
            for box in (self.panel.validation, self.panel.topology):
                low = box.list.mapTo(self.panel, box.list.rect().bottomLeft()).y()
                bottoms.append(low)
                buttons = [b for b in box.findChildren(QPushButton) if b.isVisible()]
                self.assertGreater(len(buttons), 1)
                for button in buttons:
                    self.assertGreater(button.mapTo(self.panel, button.rect().topLeft()).y(), low, button.text())
            self.assertEqual(*bottoms)

    def test_the_button_for_both_checks_is_in_the_title_of_the_panel(self):
        dock, bar = self.toolbar.check_dock, self.toolbar.check_dock.titleBarWidget()
        self.window = window = QMainWindow()  # hålls vid liv tills panelen är tagen ur det
        self.addCleanup(dock.setParent, None)
        window.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, dock)
        window.show()
        dock.show()
        self.assertTrue(bar.isAncestorOf(self.panel.btn_again))
        tools = {tool.accessibleName(): tool for tool in bar.findChildren(QToolButton)}
        tools["Lossa panelen"].click()
        self.assertTrue(dock.isFloating())
        tools["Lossa panelen"].click()
        self.assertFalse(dock.isFloating())
        tools["Stäng"].click()
        self.assertTrue(dock.isHidden())

    def test_the_name_the_counts_and_the_filters_share_a_row_and_so_do_the_buttons(self):
        self.panel.setParent(None)
        self.addCleanup(self.toolbar.check_dock.setWidget, self.panel)
        self.panel.show()
        self.panel.resize(1780, 220)
        pump(.1)
        for area in (self.panel.splitter.widget(0), self.panel.splitter.widget(1)):
            for row in (area.header, area.buttons):
                shown = [w for w in row.findChildren(QWidget, options=Qt.FindChildOption.FindDirectChildrenOnly) if w.isVisible()]
                self.assertEqual(len({w.geometry().top() for w in shown}), 1)
        self.assertGreater(self.panel.validation.list.height(), 220 * .6)

    def test_the_boxes_lie_under_each_other_when_the_panel_is_moved_to_the_side(self):
        self.toolbar.check_dock.dockLocationChanged.emit(Qt.DockWidgetArea.RightDockWidgetArea)
        self.assertEqual(self.panel.splitter.orientation(), Qt.Orientation.Vertical)
        self.toolbar.check_dock.dockLocationChanged.emit(Qt.DockWidgetArea.BottomDockWidgetArea)
        self.assertEqual(self.panel.splitter.orientation(), Qt.Orientation.Horizontal)

    def test_the_button_says_when_the_plan_has_changed_and_runs_both_checks(self):
        self.assertEqual(self.panel.btn_again.text(), AGAIN_TEXT)
        self.draw("anvandning_yta", LEFT)
        pump()
        self.assertEqual(self.panel.btn_again.text(), STALE_TEXT)
        self.assertEqual([i for i in self.panel.validation.issues if i.table == "anvandning_yta"], [])
        self.panel.btn_again.click()
        self.assertEqual(self.panel.btn_again.text(), AGAIN_TEXT)
        self.assertTrue([i for i in self.panel.validation.issues if i.table == "anvandning_yta"])

    def test_the_shield_shows_the_latest_check_and_never_checks_by_itself(self):
        shield = self.toolbar.shield
        self.assertGreater(shield.result[0], 0, "planen har fel: röd")
        self.assertIn(f"{shield.result[0]} fel", self.toolbar.act_validate.toolTip())
        with mock.patch.object(self.controller, "validate") as validate:
            self.draw("anvandning_yta", LEFT)
            pump(.3)
        validate.assert_not_called()
        self.assertIsNone(shield.result, "ändrad sedan kontrollen: grå")
        self.assertIn("har ändrats", self.toolbar.act_validate.toolTip())
        self.panel.btn_again.click()
        pump(.1)
        self.assertGreater(shield.result[0], 0)

    def test_the_shield_is_right_after_saving_and_the_plan_is_checked_once(self):
        self.draw("anvandning_yta", LEFT)
        pump(.1)
        with mock.patch.object(self.toolbar, "_ask_save", return_value=QMessageBox.StandardButton.Save), \
                mock.patch.object(self.controller, "validate", wraps=self.controller.validate) as validate:
            self.toolbar.stop()
            pump(.2)
        self.assertEqual(validate.call_count, 1)
        self.assertGreater(self.toolbar.shield.result[0], 0, "sparandet räknas inte som en ny ändring")
        self.assertEqual(self.panel.btn_again.text(), AGAIN_TEXT, "knappen säger samma sak som skölden")
        self.controller.start_editing()
        pump(.2)
        self.assertEqual(self.panel.btn_again.text(), AGAIN_TEXT, "att börja redigera ändrar inte planen")
        self.draw("anvandning_yta", LEFT)
        pump(.2)
        self.assertEqual(self.panel.btn_again.text(), STALE_TEXT, "nästa ändring syns")

    def test_a_hidden_panel_does_not_nag_about_changes(self):
        self.panel.hide()
        self.draw("anvandning_yta", LEFT)
        pump(.2)
        self.assertIsNone(self.toolbar.shield.result)
        self.assertEqual(self.panel.btn_again.text(), AGAIN_TEXT)

    def test_a_fix_in_the_topology_box_is_seen_in_the_other_box(self):
        self.assertIn("DP-0002", self.codes())
        self.panel.topology.btn_fill.click()
        pump()
        self.assertNotIn("DP-0002", self.codes())
        self.assertIsNotNone(self.toolbar.shield.result)
        self.assertEqual(self.panel.btn_again.text(), AGAIN_TEXT, "kontrollerades om efter egna ändringar")

    def test_the_plan_switcher_is_shown_with_several_plans_and_reads_both_boxes_again(self):
        self.assertIsNone(self.panel._switcher, "ingen växlarrad när det bara finns en")
        other, _ = create_plan_project(self.dir, "annan_plan", "Eskilstuna", "0482", 3006)
        load_plan(other, QgsProject.instance())  # blir aktiv: inget ritat
        self.toolbar.validate()
        self.toolbar.validate()  # raden kan byggas om flera gånger
        self.assertNotIn("DP-0002", [i.code for i in self.panel.topology.findings])
        combo = self.panel._switcher.findChild(QComboBox)
        combo.setCurrentIndex(combo.findText("plan"))
        self.assertEqual(find_plan_group(QgsProject.instance()).name(), "plan")
        self.assertIn("DP-0002", self.codes())
        self.assertIn("DP-0002", [i.code for i in self.panel.topology.findings])


if __name__ == "__main__":
    unittest.main()
