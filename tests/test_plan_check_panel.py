"""Panelen Kontrollera planen med sina två rutor, NGP-kontroll och Topologikontroll (kräver QGIS)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from plan_case import HAVE_QGIS, LEFT, PLAN, pump  # noqa: E402
from test_toolbar import GuiCase  # noqa: E402

if HAVE_QGIS:
    from qgis.core import QgsProject
    from qgis.PyQt.QtCore import Qt
    from qgis.PyQt.QtWidgets import QComboBox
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
        self.assertEqual([self.panel.splitter.widget(i).title() for i in range(2)], ["NGP-kontroll", "Topologikontroll"])
        self.assertTrue(self.panel.validation.btn_again.isHidden())
        self.assertEqual([a.text() for a in self.toolbar.actions() if "ontroll" in a.text()], ["Kontrollera planen"])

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

    def test_a_hidden_panel_does_not_nag_about_changes(self):
        self.panel.hide()
        self.controller.changed.emit()
        self.assertEqual(self.panel.btn_again.text(), AGAIN_TEXT)

    def test_a_fix_in_the_topology_box_is_seen_in_the_other_box(self):
        self.assertIn("DP-0002", self.codes())
        self.panel.topology.btn_fill.click()
        pump()
        self.assertNotIn("DP-0002", self.codes())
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
