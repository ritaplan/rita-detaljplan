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
    from qgis.PyQt.QtWidgets import QComboBox, QMessageBox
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
        boxes = [self.panel.splitter.widget(i) for i in range(2)]
        self.assertEqual([box.top_row.itemAt(0).widget().text() for box in boxes], ["NGP-kontroll", "Topologikontroll"])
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

    def test_a_hidden_panel_does_not_nag_about_changes(self):
        self.panel.hide()
        self.controller.changed.emit()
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
