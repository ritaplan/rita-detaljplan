"""Verktygsfältet (ikoner), klickverktyget, tilldelningsdialogen och pluginets livscykel (QGIS, offscreen)."""
import os
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from plan_case import HAVE_QGIS, INSIDE, LEFT, LINE_INSIDE, PLAN, RIGHT, PlanCase, filled, pick, pump  # noqa: E402

if HAVE_QGIS:
    import rita_detaljplan
    from qgis.core import QgsPointXY, QgsSettings
    from qgis.gui import (QgsAdvancedDigitizingDockWidget, QgsMapCanvas, QgsMapToolCapture, QgsMapToolDigitizeFeature,
                          QgsMapToolPan)
    from qgis.PyQt import sip
    from qgis.PyQt.QtCore import QCoreApplication, QEvent, QPoint, QPointF, QSize, Qt
    from qgis.PyQt.QtGui import QKeyEvent, QKeySequence, QMouseEvent
    from qgis.PyQt.QtWidgets import QAction, QApplication, QMainWindow, QMenu, QMessageBox, QToolBar, QToolButton
    from rita_detaljplan.core.recent_plans import RecentPlans
    from rita_detaljplan.controller import PlanController
    from rita_detaljplan.core import assignments
    from rita_detaljplan.core.catalog_store import CatalogError, CatalogService
    from rita_detaljplan.gui import edit_bar
    from rita_detaljplan.gui.assign_panel import AssignPanel, entry_text
    from rita_detaljplan.gui.assign_tool import AssignTool
    from rita_detaljplan.gui.plan_toolbar import DRAW_BUTTONS, EDIT_SHORTCUTS, PlanToolBar
    from rita_detaljplan.gui.cad_panel import CadPanel
    from rita_detaljplan.gui.icons import ICONS, icon
    from rita_detaljplan.gui.tool_groups import ToolButton
    from rita_detaljplan.gui.tool_shortcuts import GIVEN
    from test_catalog_store import FakeApi


class GuiCase(PlanCase):
    """En plan, en styrenhet och ett låtsas-QGIS-gränssnitt med riktig kartduk."""

    def setUp(self):
        super().setUp()
        self.errors, self.warnings = [], []
        self.controller = PlanController(self.errors.append, self.warnings.append)
        self.addCleanup(self.controller.detach)
        self.canvas = QgsMapCanvas()
        self.canvas.resize(400, 400)
        self.iface = mock.MagicMock()
        self.iface.mainWindow.return_value = None
        self.iface.mapCanvas.return_value = self.canvas
        # setIconSize (PlanToolBar och EditBar) kräver en riktig QSize, av samma skäl som QAction nedan.
        self.iface.iconSize.return_value = QSize(28, 28)
        # Parallell/Vinkelrätt (se PlanToolBar._cad_action) hämtas via dock.findChild(QAction, namn): två skilda,
        # riktiga knappnamn ska ge två skilda låtsasobjekt (annars blir de av misstag samma objekt i testerna,
        # eftersom en MagicMock annars ger samma find_child.return_value oavsett vilket namn man frågar efter).
        # Riktiga ``QAction``-objekt (inte MagicMock): PyQt kräver en riktig QAction i t.ex. setDefaultAction och
        # accepterar inte en MagicMock(spec=QAction) trots att den ser ut som en för Pythons egen isinstance().
        self._cad_actions = {"mParallelAction": QAction(icon("line.svg"), "Parallell", self.canvas),
                             "mPerpendicularAction": QAction(icon("line.svg"), "Vinkelrätt", self.canvas),
                             "mFloaterAction": QAction("Floater settings", self.canvas),
                             "mEnableAction": QAction("Enable advanced digitizing tools", self.canvas)}
        for action in self._cad_actions.values():
            action.setCheckable(True)  # som i QGIS: alla är växlingsknappar
        dock = self.iface.cadDockWidget.return_value

        def find_child(cls, name=None):
            return self._cad_actions.get(name, mock.DEFAULT)

        dock.findChild.side_effect = find_child

        # actionSplitFeatures/actionAddRing läggs (till skillnad från t.ex. actionMoveFeature, som bara triggas
        # programmatiskt) till direkt som knappar i vår panel: måste vara riktiga QAction, av samma skäl som ovan.
        self.iface.actionSplitFeatures.return_value = QAction("Dela objekt", self.canvas)
        self.iface.actionAddRing.return_value = QAction("Lägg till hål", self.canvas)
        self.iface.actionVertexToolActiveLayer.return_value = QAction("Brytpunkter", self.canvas)

        dock.findChildren.return_value = []

    def draw(self, table, wkt):
        feature = self.add(table, wkt)
        pump()
        result = self.layers[table].getFeature(feature.id())
        return result if result.isValid() else None

    def messages(self):
        bar = self.iface.messageBar()
        return [c.args[1] for c in bar.pushMessage.call_args_list]

    def criticals(self):
        from qgis.core import Qgis
        return [c for c in self.iface.messageBar().pushMessage.call_args_list
                if c.kwargs.get("level") == Qgis.MessageLevel.Critical]

    def build_plan(self, uses=(LEFT, RIGHT)):
        self.draw("detaljplan", PLAN)
        return [self.draw("anvandning_yta", wkt) for wkt in uses]


class ToolBarTests(GuiCase):
    def setUp(self):
        super().setUp()
        for layer in self.layers.values():
            layer.rollBack()
        self.toolbar = PlanToolBar(self.iface, self.controller, lambda: self.catalog)
        self.addCleanup(self.toolbar.deleteLater)

    def tip(self, table):
        return self.toolbar.draw_actions[table].toolTip()

    def actions(self):
        return [self.toolbar.act_new, self.toolbar.act_open, self.toolbar.act_start, self.toolbar.act_stop,
                self.toolbar.act_info, self.toolbar.act_select, *self.toolbar.draw_actions.values(),
                self.toolbar.act_fill_use,
                self.toolbar.act_fill_property, self.toolbar.act_assign, self.toolbar.act_copy]

    def test_every_button_is_an_icon_and_the_text_lives_in_the_tooltip(self):
        self.assertEqual(self.toolbar.toolButtonStyle(), Qt.ToolButtonStyle.ToolButtonIconOnly)
        for action in self.actions():
            self.assertFalse(action.icon().isNull(), action.text())
            self.assertTrue(action.toolTip(), action.text())

    def test_refresh_resyncs_the_icon_size_from_qgis(self):
        # iface.iconSize() kunde ge fel värde när verktygsfältet byggs i initGui() (t.ex. direkt efter en
        # omstart av QGIS, innan huvudfönstret hunnit tillämpa den sparade inställningen på riktigt) – refresh()
        # läser om den varje gång i stället för att bara lita på värdet vid start (se PlanToolBar.refresh).
        self.iface.iconSize.return_value = QSize(40, 40)
        self.toolbar.refresh()
        self.assertEqual(self.toolbar.iconSize(), QSize(40, 40))
        self.assertEqual(self.toolbar.edit_bar.button_for(self.toolbar.act_vertex).iconSize(), QSize(40, 40))

    def test_the_icon_files_exist_and_are_valid_svg(self):
        import xml.etree.ElementTree as ET
        names = {"start.svg", "stop.svg", "assign.svg", "new.svg", "open.svg", "info.svg", "select.svg",
                "deselect.svg", "helper.svg", "fill_use.svg", "fill_property.svg", "copy.svg", "../icon.svg",
                *(name for _, name, _ in DRAW_BUTTONS)}
        for name in names:
            root = ET.parse(ICONS / name).getroot()
            self.assertTrue(root.tag.endswith("svg"), name)

    def test_there_is_one_draw_button_per_geometry(self):
        self.assertEqual(list(self.toolbar.draw_actions), ["detaljplan", "anvandning_yta", "egenskap_yta",
                                                            "egenskap_yta_sekundar", "egenskap_linje", "egenskap_punkt",
                                                            "hjalplinje", "hjalpyta", "hjalppunkt"])

    def test_the_toolbar_has_no_palette_dropdown_or_texts(self):
        # kommandoradens etikett hör inte hit: den är barn till kartduken (en flytande ruta ovanpå kartan), inte
        # till verktygsfältet.
        from qgis.PyQt.QtWidgets import QComboBox, QLabel
        self.assertEqual(self.toolbar.findChildren(QComboBox), [])
        self.assertEqual(self.toolbar.findChildren(QLabel), [])

    def test_new_and_open_stay_available_without_a_plan(self):
        from qgis.core import QgsProject
        QgsProject.instance().clear()
        self.toolbar.refresh()
        self.assertTrue(self.toolbar.act_new.isEnabled())
        self.assertTrue(self.toolbar.act_open.isEnabled())
        for action in (self.toolbar.act_start, self.toolbar.act_info, self.toolbar.act_assign,
                       *self.toolbar.draw_actions.values()):
            self.assertFalse(action.isEnabled())

    def test_new_open_and_info_call_their_callbacks(self):
        calls = []
        toolbar = PlanToolBar(self.iface, self.controller, lambda: self.catalog,
                              lambda: calls.append("ny"), lambda: calls.append("öppna"), lambda: calls.append("info"))
        self.addCleanup(toolbar.deleteLater)
        self.draw("detaljplan", PLAN)
        toolbar.act_new.trigger()
        toolbar.act_open.trigger()
        toolbar.act_info.trigger()
        self.assertEqual(calls, ["ny", "öppna", "info"])

    def test_there_is_no_plan_import_button_in_the_toolbar(self):
        # importen av en leverans (JSON) ligger i menyn; knappen act_import importerar bara geometrier till hjälplagren
        self.assertFalse(any("leverans" in a.text().lower() and "import" in a.text().lower()
                             for a in self.toolbar.groups.tools))
        self.assertEqual(self.toolbar.act_import.text(), "Importera geometrier")

    def test_deselect_all_is_available_with_a_plan_and_clears_the_selection(self):
        self.build_plan(uses=(LEFT,))
        self.layers["anvandning_yta"].selectAll()
        self.assertGreater(self.layers["anvandning_yta"].selectedFeatureCount(), 0)
        self.assertTrue(self.toolbar.act_deselect.isEnabled())
        self.toolbar.act_deselect.trigger()
        self.assertEqual(self.layers["anvandning_yta"].selectedFeatureCount(), 0)

    def test_deselect_all_needs_a_plan(self):
        from qgis.core import QgsProject
        QgsProject.instance().clear()
        self.toolbar.refresh()
        self.assertFalse(self.toolbar.act_deselect.isEnabled())

    def test_deselect_all_is_grey_without_a_running_edit_session(self):
        self.build_plan(uses=(LEFT,))
        self.controller.stop_editing(save=False)
        self.toolbar.refresh()
        self.assertFalse(self.toolbar.act_deselect.isEnabled())
        self.assertIn("redigeringssession", self.toolbar.act_deselect.toolTip())
        self.controller.start_editing()
        self.toolbar.refresh()
        self.assertTrue(self.toolbar.act_deselect.isEnabled())

    def test_the_settings_are_in_the_ngp_dialog_and_the_check_has_its_own_button(self):
        self.assertFalse(hasattr(self.toolbar, "act_settings"))
        texts = [a.text() for a in self.toolbar.groups.tools]
        self.assertFalse(any("Inställningar" in t for t in texts), texts)
        self.assertIn("Kontrollera planen", texts)
        self.assertIn("Leverans och export", texts)

    def test_the_delivery_button_is_named_after_the_dialog_and_has_an_outbox_icon(self):
        import xml.etree.ElementTree as ET
        self.assertEqual(self.toolbar.act_deliver.text(), "Leverans och export")
        from rita_detaljplan.gui.plan_toolbar import DELIVER_TIP
        for word in ("NGP", "JSON", "arkivpaket"):
            self.assertIn(word, DELIVER_TIP)
        root = ET.parse(ICONS / "deliver.svg").getroot()
        self.assertTrue(root.tag.endswith("svg"))
        self.assertIsNone(root.find(".//{http://www.w3.org/2000/svg}circle"), "inte längre molnet")
        self.assertFalse(self.toolbar.act_deliver.icon().isNull())

    def test_the_toolbar_is_named_after_the_plugin(self):
        self.assertEqual(self.toolbar.windowTitle(), "Rita Detaljplan")
        self.assertEqual(self.toolbar.toggleViewAction().text(), "Rita Detaljplan")

    def test_new_and_open_come_first(self):
        actions = [a for a in self.toolbar.groups.tools if not a.isSeparator()]
        self.assertEqual(actions[:2], [self.toolbar.act_new, self.toolbar.act_open])

    def test_dragging_selects_everything_the_rectangle_touches(self):
        from qgis.core import QgsRectangle
        self.toolbar.start()
        self.build_plan(uses=(LEFT, RIGHT))
        found = self.toolbar.select_tool.select_rect(QgsRectangle(-1, -1, 101, 101))
        self.assertEqual({c.table for c in found}, {"detaljplan", "anvandning_yta"})
        self.assertEqual(self.layers["anvandning_yta"].selectedFeatureCount(), 2)
        self.assertEqual(self.layers["detaljplan"].selectedFeatureCount(), 1)

    def test_a_rectangle_around_nothing_reports_it_and_a_second_one_replaces_the_selection(self):
        from qgis.core import QgsRectangle
        self.toolbar.start()
        self.build_plan(uses=(LEFT,))
        found = self.toolbar.select_tool.select_rect(QgsRectangle(200, 200, 210, 210))
        self.assertEqual(found, [])
        self.assertTrue(any("Inget att markera" in m for m in self.messages()))
        self.toolbar.select_tool.select_rect(QgsRectangle(-1, -1, 60, 101))
        self.assertGreater(self.layers["anvandning_yta"].selectedFeatureCount(), 0)
        self.toolbar.select_tool.select_rect(QgsRectangle(1000, 1000, 1001, 1001))
        self.assertEqual(self.layers["anvandning_yta"].selectedFeatureCount(), 0, "en ny (icke-add) rektangel ersätter")

    def test_an_add_rectangle_keeps_the_previous_selection(self):
        from qgis.core import QgsPointXY, QgsRectangle
        self.toolbar.start()
        self.build_plan(uses=(LEFT, RIGHT))
        self.toolbar.select_tool.choose = lambda candidates: next(c for c in candidates if c.table == "anvandning_yta")
        self.toolbar.select_tool.click(QgsPointXY(20, 50))
        self.toolbar.select_tool.select_rect(QgsRectangle(60, 0, 100, 100), add=True)
        self.assertEqual(self.layers["anvandning_yta"].selectedFeatureCount(), 2)

    def test_ctrl_or_shift_click_adds_to_the_selection_and_a_plain_click_replaces_it(self):
        from qgis.core import QgsPointXY
        from qgis.PyQt.QtCore import Qt
        self.toolbar.start()
        self.build_plan(uses=(LEFT, RIGHT))
        tool = self.toolbar.select_tool
        tool.choose = lambda candidates: next(c for c in candidates if c.table == "anvandning_yta")

        def click(point, modifiers=Qt.KeyboardModifier.NoModifier):
            press = mock.Mock(button=lambda: Qt.MouseButton.LeftButton, mapPoint=lambda: QgsPointXY(*point))
            tool.canvasPressEvent(press)
            release = mock.Mock(button=lambda: Qt.MouseButton.LeftButton, mapPoint=lambda: QgsPointXY(*point),
                                modifiers=lambda: modifiers)
            tool.canvasReleaseEvent(release)

        click((20, 50))
        self.assertEqual(self.layers["anvandning_yta"].selectedFeatureCount(), 1)
        click((80, 50), Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(self.layers["anvandning_yta"].selectedFeatureCount(), 2, "Ctrl lägger till")
        click((80, 50), Qt.KeyboardModifier.ShiftModifier)
        self.assertEqual(self.layers["anvandning_yta"].selectedFeatureCount(), 2, "Skift fungerar likadant")
        click((20, 50))
        self.assertEqual(self.layers["anvandning_yta"].selectedFeatureCount(), 1, "ett vanligt klick ersätter")

    def test_a_drag_past_the_threshold_selects_with_a_rectangle_not_a_click(self):
        from qgis.core import QgsPointXY
        from qgis.PyQt.QtCore import Qt
        self.toolbar.start()
        self.build_plan(uses=(LEFT, RIGHT))
        tool = self.toolbar.select_tool
        press = mock.Mock(button=lambda: Qt.MouseButton.LeftButton, mapPoint=lambda: QgsPointXY(-1, -1))
        tool.canvasPressEvent(press)
        release = mock.Mock(button=lambda: Qt.MouseButton.LeftButton, mapPoint=lambda: QgsPointXY(101, 101),
                            modifiers=lambda: Qt.KeyboardModifier.NoModifier)
        tool.canvasReleaseEvent(release)
        self.assertGreaterEqual(self.layers["anvandning_yta"].selectedFeatureCount(), 1)

    def test_right_click_also_clears_the_selection(self):
        from qgis.core import QgsPointXY
        from qgis.PyQt.QtCore import Qt
        self.toolbar.start()
        self.build_plan(uses=(LEFT,))
        self.toolbar.select_tool.choose = lambda candidates: candidates[0]  # plan och användning ligger på varandra
        self.toolbar.select_tool.click(QgsPointXY(20, 50))
        self.assertEqual(self.layers["anvandning_yta"].selectedFeatureCount(), 1)
        event = mock.Mock(button=lambda: Qt.MouseButton.RightButton)
        self.toolbar.select_tool.canvasReleaseEvent(event)
        self.assertEqual(self.layers["anvandning_yta"].selectedFeatureCount(), 0)

    def test_the_info_button_needs_a_plan_area(self):
        self.toolbar.refresh()
        self.assertFalse(self.toolbar.act_info.isEnabled())
        self.assertIn("Rita planområdet", self.toolbar.act_info.toolTip())
        self.toolbar.start()
        self.draw("detaljplan", PLAN)
        self.assertTrue(self.toolbar.act_info.isEnabled())

    def test_the_save_question_does_not_list_what_is_missing_before_delivery(self):
        self.toolbar.start()
        self.draw("detaljplan", PLAN)
        with mock.patch.object(self.toolbar, "_ask_save", return_value=QMessageBox.StandardButton.Save) as ask:
            self.toolbar.stop()
        ask.assert_called_once_with()
        with mock.patch("rita_detaljplan.gui.plan_toolbar.QMessageBox") as box_cls:
            box_cls.StandardButton = QMessageBox.StandardButton
            box_cls.return_value.exec.return_value = int(QMessageBox.StandardButton.Save)
            self.toolbar._ask_save()
        box = box_cls.return_value
        box.setText.assert_called_once_with("Vill du spara ändringarna i planen?")
        box.setInformativeText.assert_not_called()

    def test_a_new_plan_shows_the_toolbar_with_start_enabled_and_everything_else_off(self):
        self.assertTrue(self.toolbar.act_start.isEnabled())
        self.assertFalse(self.toolbar.act_stop.isEnabled())
        for table, action in self.toolbar.draw_actions.items():
            self.assertFalse(action.isEnabled(), table)
            self.assertIn("Börja rita planbestämmelser", self.tip(table))
        self.assertFalse(self.toolbar.act_fill_use.isEnabled())
        self.assertFalse(self.toolbar.act_fill_property.isEnabled())
        self.assertFalse(self.toolbar.act_assign.isEnabled())

    def test_starting_enables_the_plan_area_button_only(self):
        self.toolbar.start()
        pump()
        self.assertFalse(self.toolbar.act_start.isEnabled())
        self.assertTrue(self.toolbar.act_stop.isEnabled())
        self.assertTrue(self.toolbar.draw_actions["detaljplan"].isEnabled())
        self.assertFalse(self.toolbar.draw_actions["anvandning_yta"].isEnabled())
        self.assertIn("Rita planområdet först", self.tip("anvandning_yta"))
        self.assertIn("Rita en användningsyta först", self.tip("egenskap_yta"))

    def test_starting_turns_on_snapping_without_a_button_for_it(self):
        # Parallell/Vinkelrätt/Spårning kräver snappning för att fungera alls (se deras egna verktygstips) – ska
        # slås på automatiskt, ingen egen knapp för det i vår panel. Korsningssnappning slås på av samma skäl:
        # annars missar man lätt att två ritade linjer ska mötas exakt där de korsar utan att dela en nod.
        from qgis.core import QgsProject
        config = QgsProject.instance().snappingConfig()
        config.setEnabled(False)
        config.setIntersectionSnapping(False)
        QgsProject.instance().setSnappingConfig(config)
        self.toolbar.start()
        self.assertTrue(QgsProject.instance().snappingConfig().enabled())
        self.assertTrue(QgsProject.instance().snappingConfig().intersectionSnapping())

    def test_starting_enables_advanced_digitizing(self):
        # hur panelen hålls osynlig provas mot en riktig panel, se CadPanelTests
        enable_action = self.iface.cadDockWidget().findChild(QAction, "mEnableAction")
        self.assertFalse(enable_action.isChecked())
        self.toolbar.start()
        pump()  # knappen trycks in först i nästa varv av händelseloopen
        self.assertTrue(enable_action.isChecked())
        self.assertTrue(self.toolbar.cad._active)

    def test_a_drawing_tool_enables_advanced_digitizing_only_while_the_plan_is_edited(self):
        enable_action = self.iface.cadDockWidget().findChild(QAction, "mEnableAction")
        capture_tool = mock.Mock(spec=QgsMapToolCapture)
        self.toolbar._on_tool_set(capture_tool)
        pump()
        self.assertFalse(enable_action.isChecked(), "användarens andra lager lämnas i fred")
        self.toolbar.start()
        pump()
        enable_action.setChecked(False)
        self.toolbar._on_tool_set(capture_tool)
        pump()
        self.assertTrue(enable_action.isChecked())

    def test_refresh_also_reenables_advanced_digitizing_if_it_slipped_off(self):
        # samma sorts omstartsrace som ikonstorleken (se motsvarande test ovan): enstaka triggerpunkter
        # (start/_on_tool_set) räckte inte alltid efter en full omstart av QGIS och datorn. refresh() körs om
        # och om igen medan en redigeringssession pågår, så aktiveringen får fler chanser att fästa.
        dock = self.iface.cadDockWidget()
        enable_action = dock.findChild(QAction, "mEnableAction")
        self.toolbar.start()
        pump()  # triggningen är uppskjuten, se test_starting_enables_advanced_digitizing_without_showing_its_panel
        self.assertTrue(enable_action.isChecked())
        enable_action.setChecked(False)  # simulerar att den inte fäste/återställdes efter omstarten
        self.toolbar.refresh()
        pump()
        self.assertTrue(enable_action.isChecked())

    def test_the_hierarchy_unlocks_the_buttons_step_by_step(self):
        self.toolbar.start()
        self.draw("detaljplan", PLAN)
        self.assertTrue(self.toolbar.draw_actions["anvandning_yta"].isEnabled())
        self.assertFalse(self.toolbar.draw_actions["egenskap_yta"].isEnabled())
        self.assertFalse(self.toolbar.act_assign.isEnabled(), "inget att tilldela förrän en användningsyta finns")
        self.draw("anvandning_yta", LEFT)
        for table in ("egenskap_yta", "egenskap_linje"):
            self.assertTrue(self.toolbar.draw_actions[table].isEnabled(), table)
        self.assertTrue(self.toolbar.act_assign.isEnabled())

    def test_the_secondary_property_button_draws_in_the_property_layer_and_marks_the_areas_as_secondary(self):
        self.toolbar.start()
        self.draw("detaljplan", PLAN)
        self.assertFalse(self.toolbar.draw_actions["egenskap_yta_sekundar"].isEnabled(), "kräver en användningsyta")
        self.draw("anvandning_yta", LEFT)
        action = self.toolbar.draw_actions["egenskap_yta_sekundar"]
        self.assertTrue(action.isEnabled())
        self.assertIn("sekundär egenskapsgräns", action.toolTip())
        action.trigger()
        self.iface.setActiveLayer.assert_called_with(self.layers["egenskap_yta"])
        self.assertTrue(self.controller.secondary_mode)
        self.assertFalse(self.toolbar.draw_actions["egenskap_yta"].isChecked())
        secondary = self.draw("egenskap_yta", "MultiPolygon(((10 10, 20 10, 20 20, 10 20, 10 10)))")
        self.assertEqual(secondary["sekundar"], 1)
        self.toolbar.draw_actions["egenskap_yta"].trigger()
        self.assertFalse(self.controller.secondary_mode, "den vanliga knappen ritar vanliga egenskapsytor")
        normal = self.draw("egenskap_yta", "MultiPolygon(((30 10, 40 10, 40 20, 30 20, 30 10)))")
        self.assertEqual(normal["sekundar"], 0)
        self.toolbar.draw_actions["egenskap_yta_sekundar"].trigger()
        self.assertTrue(self.controller.secondary_mode)
        self.toolbar._uncheck_tools()
        self.assertFalse(self.controller.secondary_mode, "läget följer med när verktygen släpps")

    def test_helper_lines_only_need_an_edit_session_not_a_plan_area(self):
        self.toolbar.start()
        pump()
        self.assertTrue(self.toolbar.draw_actions["hjalplinje"].isEnabled())
        self.assertIn("inte följer med till NGP", self.tip("hjalplinje"))

    def test_the_fill_buttons_follow_the_hierarchy(self):
        self.toolbar.start()
        pump()
        self.assertFalse(self.toolbar.act_fill_use.isEnabled())
        self.assertIn("Rita planområdet först", self.toolbar.act_fill_use.toolTip())
        self.draw("detaljplan", PLAN)
        pump()
        self.assertTrue(self.toolbar.act_fill_use.isEnabled())
        self.assertFalse(self.toolbar.act_fill_property.isEnabled())
        self.draw("anvandning_yta", LEFT)
        pump()
        self.assertTrue(self.toolbar.act_fill_property.isEnabled())

    def test_the_fill_use_button_is_a_click_tool_that_deactivates_itself_once_used(self):
        from qgis.core import QgsPointXY
        self.toolbar.start()
        self.build_plan(uses=(LEFT,))
        self.toolbar.act_fill_use.trigger()
        self.assertTrue(self.toolbar.act_fill_use.isChecked())
        self.assertIs(self.canvas.mapTool(), self.toolbar.fill_use_tool)
        result = self.toolbar.fill_use_tool.click(QgsPointXY(80, 50))
        pump()
        self.assertTrue(result.ok)
        self.assertAlmostEqual(self.area("anvandning_yta"), 10000.0)
        self.assertTrue(any("Fyllde" in m for m in self.messages()), self.messages())
        self.assertFalse(self.toolbar.act_fill_use.isChecked(), "stänger av sig själv efter en lyckad fyllning")
        self.assertIsNot(self.canvas.mapTool(), self.toolbar.fill_use_tool)

    def test_only_the_bit_clicked_in_is_filled_not_necessarily_the_whole_plan(self):
        from qgis.core import QgsPointXY
        self.toolbar.start()
        self.draw("detaljplan", PLAN)
        # en användning delar det som saknar användning i två skilda bitar
        self.draw("anvandning_yta", "MultiPolygon(((40 0, 60 0, 60 100, 40 100, 40 0)))")
        result = self.toolbar.fill_use_tool.click(QgsPointXY(20, 50))
        pump()
        self.assertTrue(result.ok)
        self.assertAlmostEqual(self.area("anvandning_yta"), 20 * 100 + 40 * 100, delta=0.5)
        self.assertLess(self.controller.missing_use_area(), 40 * 100 + 0.5)
        self.assertGreater(self.controller.missing_use_area(), 40 * 100 - 0.5, "den högra biten är fortfarande tom")

    def test_a_miss_leaves_the_fill_use_tool_active(self):
        from qgis.core import QgsPointXY
        self.toolbar.start()
        self.build_plan(uses=(LEFT,))
        self.toolbar.act_fill_use.trigger()
        outside = self.toolbar.fill_use_tool.click(QgsPointXY(20, 50))  # LEFT har redan användning där
        self.assertFalse(outside.ok)
        self.assertTrue(self.toolbar.act_fill_use.isChecked(), "man får försöka igen utan att knappen stängs av")

    def test_the_fill_property_tool_deactivates_itself_but_the_assign_tool_stays_on(self):
        from qgis.core import QgsPointXY
        self.toolbar.start()
        self.build_plan(uses=(LEFT,))
        self.toolbar.act_fill_property.trigger()
        self.assertTrue(self.toolbar.fill_tool.click(QgsPointXY(20, 50)).ok)
        self.assertFalse(self.toolbar.act_fill_property.isChecked())
        self.toolbar.act_assign.trigger()
        self.toolbar.assign_tool.click(QgsPointXY(20, 50))
        self.assertTrue(self.toolbar.act_assign.isChecked(), "man ska kunna klicka på nästa yta")
        self.assertIs(self.canvas.mapTool(), self.toolbar.assign_tool)

    def test_the_fill_property_button_is_a_click_tool_that_excludes_the_others(self):
        self.toolbar.start()
        self.build_plan(uses=(LEFT,))
        self.toolbar.act_fill_property.trigger()
        self.assertTrue(self.toolbar.act_fill_property.isChecked())
        self.assertIs(self.canvas.mapTool(), self.toolbar.fill_tool)
        self.toolbar.act_assign.trigger()
        self.assertFalse(self.toolbar.act_fill_property.isChecked())
        self.toolbar.act_fill_property.trigger()
        self.assertFalse(self.toolbar.act_assign.isChecked())
        self.toolbar.draw_actions["anvandning_yta"].trigger()
        self.assertFalse(self.toolbar.act_fill_property.isChecked())

    def test_clicking_with_the_fill_tool_fills_the_use_under_the_click(self):
        from qgis.core import QgsPointXY
        self.toolbar.start()
        self.build_plan(uses=(LEFT,))
        result = self.toolbar.fill_tool.click(QgsPointXY(20, 50))
        pump()
        self.assertTrue(result.ok)
        self.assertAlmostEqual(self.area("egenskap_yta"), 5000.0)
        outside = self.toolbar.fill_tool.click(QgsPointXY(80, 50))
        self.assertFalse(outside.ok)
        self.assertIn("Klicka inne i ett användningsområde", outside.message)

    def test_the_select_button_is_a_click_tool_that_excludes_the_others(self):
        self.toolbar.start()
        self.build_plan(uses=(LEFT,))
        pump()
        self.assertTrue(self.toolbar.act_select.isEnabled())
        self.toolbar.act_select.trigger()
        self.assertTrue(self.toolbar.act_select.isChecked())
        self.assertIs(self.canvas.mapTool(), self.toolbar.select_tool)
        self.toolbar.act_assign.trigger()
        self.assertFalse(self.toolbar.act_select.isChecked())
        self.toolbar.act_select.trigger()
        self.assertFalse(self.toolbar.act_assign.isChecked())
        self.toolbar.act_fill_property.trigger()
        self.assertFalse(self.toolbar.act_select.isChecked())
        self.toolbar.act_select.trigger()
        self.toolbar.draw_actions["anvandning_yta"].trigger()
        self.assertFalse(self.toolbar.act_select.isChecked())

    def test_selecting_needs_a_plan_and_a_running_edit_session(self):
        from qgis.core import QgsProject
        self.assertFalse(self.toolbar.act_select.isEnabled(), "ingen redigeringssession än")
        self.assertIn("redigeringssession", self.toolbar.act_select.toolTip())
        self.toolbar.start()
        pump()
        self.assertTrue(self.toolbar.act_select.isEnabled(), "planen är öppen och redigeringen pågår")
        self.toolbar.act_select.trigger()
        self.assertTrue(self.toolbar.act_select.isChecked())
        self.controller.stop_editing(save=False)
        self.toolbar.refresh()
        self.assertFalse(self.toolbar.act_select.isEnabled(), "grå igen när redigeringen avslutats")
        self.assertFalse(self.toolbar.act_select.isChecked(), "och verktyget släpps")
        QgsProject.instance().clear()
        self.toolbar.refresh()
        self.assertFalse(self.toolbar.act_select.isEnabled())
        self.assertIn("detaljplan", self.toolbar.act_select.toolTip())

    def test_a_click_selects_the_one_area_there_and_makes_its_layer_active(self):
        from qgis.core import QgsPointXY
        self.toolbar.start()
        self.draw("detaljplan", PLAN)
        chosen = self.toolbar.select_tool.click(QgsPointXY(20, 50))
        self.assertEqual(chosen.table, "detaljplan", "bara planområdet ligger här: inget val behövs")
        self.assertEqual(self.layers["detaljplan"].selectedFeatureCount(), 1)
        self.iface.setActiveLayer.assert_called_with(self.layers["detaljplan"])

    def test_several_areas_ask_which_one_is_meant(self):
        from qgis.core import QgsPointXY
        self.toolbar.start()
        self.build_plan(uses=(LEFT,))
        asked = []
        self.toolbar.select_tool.choose = lambda candidates: asked.append([c.table for c in candidates]) or candidates[1]
        chosen = self.toolbar.select_tool.click(QgsPointXY(20, 50))
        self.assertEqual(asked, [["anvandning_yta", "detaljplan"]])
        self.assertEqual(chosen.table, "detaljplan")
        self.assertEqual(self.layers["detaljplan"].selectedFeatureCount(), 1)
        self.assertEqual(self.layers["anvandning_yta"].selectedFeatureCount(), 0)

    def test_dismissing_the_choice_changes_nothing_and_a_miss_clears_the_selection(self):
        from qgis.core import QgsPointXY
        self.toolbar.start()
        self.build_plan(uses=(LEFT,))
        self.toolbar.select_tool.choose = lambda candidates: None
        self.assertIsNone(self.toolbar.select_tool.click(QgsPointXY(20, 50)))
        self.assertEqual(self.layers["anvandning_yta"].selectedFeatureCount(), 0)
        self.toolbar.select_tool.choose = lambda candidates: candidates[0]
        self.toolbar.select_tool.click(QgsPointXY(20, 50))
        self.assertEqual(self.layers["anvandning_yta"].selectedFeatureCount(), 1)
        self.assertIsNone(self.toolbar.select_tool.click(QgsPointXY(900, 900)))
        self.assertEqual(self.layers["anvandning_yta"].selectedFeatureCount(), 0)

    def test_shift_click_adds_to_the_selection(self):
        from qgis.core import QgsPointXY
        self.toolbar.start()
        self.build_plan(uses=(LEFT,))
        self.toolbar.select_tool.choose = lambda candidates: candidates[0]
        self.toolbar.select_tool.click(QgsPointXY(20, 50))
        self.toolbar.select_tool.choose = lambda candidates: candidates[-1]
        self.toolbar.select_tool.click(QgsPointXY(20, 50), add=True)
        self.assertEqual(self.layers["anvandning_yta"].selectedFeatureCount(), 1)
        self.assertEqual(self.layers["detaljplan"].selectedFeatureCount(), 1)

    def test_the_status_goes_to_the_status_bar(self):
        self.toolbar.start()
        self.draw("detaljplan", PLAN)
        self.assertIn("Användning: saknas", self.toolbar.status_text)
        self.draw("anvandning_yta", LEFT)
        text = self.toolbar.status_text
        self.assertIn("50% av planområdet", text)
        self.assertIn("1 saknar bestämmelse", text)
        self.assertIn("10 000 m²", text)
        self.iface.statusBarIface().showMessage.assert_called_with(text, 0)

    def test_the_active_plan_s_name_only_shows_in_the_status_when_several_plans_are_loaded(self):
        # annars underförstått vilken plan det gäller: bara brus att visa namnet när det ändå bara finns en.
        from qgis.core import QgsProject
        from rita_detaljplan.core.project import create_plan_project, load_plan
        self.toolbar.start()
        self.draw("detaljplan", PLAN)
        self.assertNotIn("Plan:", self.toolbar.status_text)
        other_gpkg, _ = create_plan_project(self.dir, "annan_plan", "Eskilstuna", "0482", 3006)
        load_plan(other_gpkg, QgsProject.instance())  # blir aktiv
        self.toolbar.refresh()
        self.assertIn("Plan: annan_plan", self.toolbar.status_text)

    def test_dialog_titles_only_get_the_plan_name_when_several_plans_are_loaded(self):
        # samma princip som statusraden: dialoger som Planens uppgifter/Topologikontroll/NGP-leverans (se
        # PlanToolBar._titled) ska bara visa vilken plan det gäller när det finns fler än en att blanda ihop.
        from qgis.core import QgsProject
        from qgis.PyQt.QtWidgets import QDialog
        from rita_detaljplan.core.project import create_plan_project, load_plan
        dialog = QDialog()
        self.addCleanup(dialog.deleteLater)
        dialog.setWindowTitle("Test")
        self.assertIs(self.toolbar._titled(dialog), dialog)
        self.assertEqual(dialog.windowTitle(), "Test", "bara en plan laddad: inget tillägg")
        other_gpkg, _ = create_plan_project(self.dir, "annan_plan", "Eskilstuna", "0482", 3006)
        load_plan(other_gpkg, QgsProject.instance())  # blir aktiv
        self.toolbar._titled(dialog)
        self.assertEqual(dialog.windowTitle(), "Test – annan_plan")

    def test_switch_plan_reports_when_there_is_nothing_to_switch_to(self):
        # till skillnad från pennans tysta väljare (bara en plan: inget att välja) säger det fristående Byt aktiv
        # plan-kommandot till, så man vet att det inte bara råkade göra ingenting.
        self.toolbar.switch_plan()
        self.assertTrue(any("Bara en plan" in m for m in self.messages()))

    def test_every_message_closes_itself_after_a_few_seconds(self):
        from qgis.core import Qgis
        from rita_detaljplan.gui.messages import push
        bar = self.iface.messageBar()
        push(bar, "T", "info", Qgis.MessageLevel.Info)
        push(bar, "T", "klart", Qgis.MessageLevel.Success)
        push(bar, "T", "varning", Qgis.MessageLevel.Warning)
        push(bar, "T", "fel", Qgis.MessageLevel.Critical)
        durations = {c.args[1]: c.kwargs["duration"] for c in bar.pushMessage.call_args_list}
        self.assertEqual(durations, {"info": 5, "klart": 5, "varning": 10, "fel": 10})

    def test_switch_plan_asks_and_activates_the_chosen_plan_without_starting_editing(self):
        from qgis.core import QgsProject
        from rita_detaljplan.core.project import create_plan_project, find_plan_group, load_plan
        other_gpkg, _ = create_plan_project(self.dir, "annan_plan", "Eskilstuna", "0482", 3006)
        load_plan(other_gpkg, QgsProject.instance())  # blir aktiv
        with mock.patch("rita_detaljplan.gui.plan_toolbar.QMenu") as menu_cls:
            actions = [object(), object()]
            menu_cls.return_value.addAction.side_effect = actions
            menu_cls.return_value.exec.return_value = actions[1]  # den ursprungliga planen ("plan")
            self.toolbar.switch_plan()
        self.assertEqual(find_plan_group(QgsProject.instance()).name(), "plan")
        self.assertFalse(self.controller.editing, "ingen redigeringssession ska ha startat")
        self.assertTrue(any("Bytte aktiv plan till plan" in m for m in self.messages()))

    def test_a_draw_button_activates_the_layer_and_starts_the_add_feature_tool(self):
        self.toolbar.start()
        pump()  # knapparnas läge uppdateras i nästa varv av händelseslingan
        self.toolbar.draw_actions["detaljplan"].trigger()
        self.iface.setActiveLayer.assert_called_with(self.layers["detaljplan"])
        self.iface.actionAddFeature().trigger.assert_called_once()
        self.assertTrue(self.toolbar.draw_actions["detaljplan"].isChecked())

    def test_only_one_draw_button_is_checked_at_a_time(self):
        self.toolbar.start()
        self.draw("detaljplan", PLAN)
        self.toolbar.draw_actions["detaljplan"].trigger()
        self.toolbar.draw_actions["anvandning_yta"].trigger()
        self.assertEqual([t for t, a in self.toolbar.draw_actions.items() if a.isChecked()], ["anvandning_yta"])

    def test_the_texts_on_the_map_can_be_hidden_and_shown_again(self):
        """Önskemål från en användare: stänga av texterna tillfälligt när de ligger i vägen för det man ritar."""
        from rita_detaljplan.gui.plan_toolbar import LABEL_TABLES
        action = self.toolbar.act_hide_labels
        self.assertTrue(action.isEnabled())
        self.assertFalse(action.isChecked())
        self.assertTrue(all(self.layers[t].labelsEnabled() for t in LABEL_TABLES))
        action.setChecked(True)
        self.assertFalse(any(self.layers[t].labelsEnabled() for t in LABEL_TABLES))
        self.assertIn("dolda", action.toolTip())
        action.setChecked(False)
        self.assertTrue(all(self.layers[t].labelsEnabled() for t in LABEL_TABLES))

    def test_hidden_texts_stay_hidden_when_the_symbology_is_redrawn(self):
        from rita_detaljplan.core.project import restyle
        from rita_detaljplan.gui.plan_toolbar import LABEL_TABLES
        self.toolbar.act_hide_labels.setChecked(True)
        restyle(self.controller.project, 1000)  # sätter på texterna igen
        self.assertTrue(any(self.layers[t].labelsEnabled() for t in LABEL_TABLES))
        self.toolbar.refresh()
        self.assertFalse(any(self.layers[t].labelsEnabled() for t in LABEL_TABLES))

    def test_unchecking_the_active_draw_button_actually_stops_the_capture_tool(self):
        # innan denna fix: knappen slutade se aktiv ut, men QGIS eget ritverktyg (actionAddFeature) fortsatte
        # fånga klick i kartan ändå – man kunde fortsätta rita trots att knappen visade "av".
        self.toolbar.start()
        self.toolbar.draw_actions["detaljplan"].trigger()
        self.toolbar.draw("detaljplan", False)  # simulerar triggered(False), som ett andra klick på knappen ger
        self.iface.actionPan().trigger.assert_called_once()

    def test_a_draw_button_disabled_mid_draw_also_stops_the_capture_tool(self):
        # t.ex. om hierarkin ändras medan man ritar (planområdet tas bort under en pågående ritning av en
        # användningsyta): knappen ska inte bara bli grå, det riktiga ritverktyget ska också avslutas.
        self.toolbar.start()
        self.draw("detaljplan", PLAN)
        self.toolbar.draw_actions["anvandning_yta"].trigger()
        self.assertTrue(self.toolbar.draw_actions["anvandning_yta"].isChecked())
        with mock.patch.object(self.toolbar.controller, "can_draw", return_value=(False, "Går inte just nu")):
            self.toolbar.refresh()
        self.assertFalse(self.toolbar.draw_actions["anvandning_yta"].isChecked())
        self.iface.actionPan().trigger.assert_called_once()

    def test_a_blocked_button_explains_why_instead_of_drawing(self):
        self.toolbar.start()
        self.toolbar.draw("anvandning_yta", True)
        self.iface.actionAddFeature().trigger.assert_not_called()
        self.assertTrue(any("Rita planområdet först" in m for m in self.messages()))
        self.assertFalse(self.toolbar.draw_actions["anvandning_yta"].isChecked())

    def test_stopping_with_changes_asks_and_saves(self):
        self.toolbar.start()
        self.draw("detaljplan", PLAN)
        with mock.patch.object(self.toolbar, "_ask_save", return_value=QMessageBox.StandardButton.Save) as ask:
            self.toolbar.stop()
        ask.assert_called_once()
        self.assertFalse(self.controller.editing)
        self.assertTrue(any("Sparade planen" in m for m in self.messages()))
        self.assertEqual(self.controller.layer("detaljplan").featureCount(), 1)

    def test_stopping_can_discard_the_changes(self):
        self.toolbar.start()
        self.draw("detaljplan", PLAN)
        with mock.patch.object(self.toolbar, "_ask_save", return_value=QMessageBox.StandardButton.Discard):
            self.toolbar.stop()
        self.assertFalse(self.controller.editing)
        self.assertEqual(self.controller.layer("detaljplan").featureCount(), 0)
        self.assertTrue(any("Kastade" in m for m in self.messages()))

    def test_cancelling_keeps_the_edit_session_open(self):
        self.toolbar.start()
        self.draw("detaljplan", PLAN)
        with mock.patch.object(self.toolbar, "_ask_save", return_value=QMessageBox.StandardButton.Cancel):
            self.toolbar.stop()
        self.assertTrue(self.controller.editing)
        self.assertEqual(self.controller.layer("detaljplan").featureCount(), 1)

    def test_stopping_without_changes_does_not_ask(self):
        self.toolbar.start()
        with mock.patch.object(self.toolbar, "_ask_save") as ask:
            self.toolbar.stop()
        ask.assert_not_called()
        self.assertFalse(self.controller.editing)

    def test_the_assign_button_switches_the_map_tool_on_and_off(self):
        self.toolbar.start()
        self.build_plan()
        self.toolbar.act_assign.trigger()
        self.assertIs(self.canvas.mapTool(), self.toolbar.assign_tool)
        self.assertTrue(self.toolbar.act_assign.isChecked())
        self.toolbar.act_assign.trigger()
        self.assertIsNot(self.canvas.mapTool(), self.toolbar.assign_tool)

    def test_picking_another_tool_releases_the_buttons(self):
        self.toolbar.start()
        self.draw("detaljplan", PLAN)
        self.toolbar.draw_actions["detaljplan"].trigger()
        other = mock.Mock()
        other.action.return_value = mock.sentinel.something_else
        self.toolbar._on_tool_set(other)
        self.assertFalse(self.toolbar.draw_actions["detaljplan"].isChecked())

    def test_stopping_the_session_releases_all_tools(self):
        self.toolbar.start()
        self.draw("detaljplan", PLAN)
        self.toolbar.draw_actions["detaljplan"].trigger()
        with mock.patch.object(self.toolbar, "_ask_save", return_value=QMessageBox.StandardButton.Save):
            self.toolbar.stop()
        self.assertFalse(any(a.isChecked() for a in self.toolbar.draw_actions.values()))



class ShortcutTests(GuiCase):
    """Verktygen finns i QGIS kortkommandodialog och kan få valfria genvägar (ärende 10)."""

    def setUp(self):
        super().setUp()
        from qgis.gui import QgsShortcutsManager
        for layer in self.layers.values():
            layer.rollBack()  # ingen redigering pågår: ritverktygen har inte fått sina kortkommandon än
        # en egen hanterare med egen inställningsplats: testet ska varken bero på eller skriva i användarens sparade genvägar
        self.manager = QgsShortcutsManager(None, "/rita_detaljplan_test_shortcuts/")
        self.toolbar = PlanToolBar(self.iface, self.controller, lambda: self.catalog)
        self.addCleanup(self.toolbar.deleteLater)
        self.addCleanup(self.toolbar.unregister_shortcuts)
        self.shortcuts = self.toolbar.register_shortcuts(self.manager)

    def proxy(self, name):
        return next(a for a in self.shortcuts if a.text() == "Rita Detaljplan: " + name)

    def dialog_texts(self, with_icons=False):
        """Allt som QGIS riktiga kortkommandodialog listar för hanteraren (eller, med ``with_icons``, text och om raden
        har en ikon)."""
        from qgis.gui import QgsConfigureShortcutsDialog
        from qgis.PyQt.QtCore import QEventLoop, QModelIndex, QTimer
        from qgis.PyQt.QtWidgets import QAbstractItemView
        dialog = QgsConfigureShortcutsDialog(None, self.manager)
        self.addCleanup(dialog.deleteLater)
        loop = QEventLoop()
        QTimer.singleShot(200, loop.quit)
        loop.exec()
        found = []
        for view in dialog.findChildren(QAbstractItemView):
            model = view.model()
            if model is None:
                continue

            def walk(parent):
                for row in range(model.rowCount(parent)):
                    index = model.index(row, 0, parent)
                    icon = model.data(index, Qt.ItemDataRole.DecorationRole)
                    found.append((str(model.data(index)), icon is not None and not icon.isNull())
                                 if with_icons else str(model.data(index)))
                    walk(index)
            walk(QModelIndex())
        return found

    def test_every_tool_is_listed_in_the_qgis_shortcut_dialog(self):
        # dialogen visar bara vanliga åtgärder: att hanteraren har en QShortcut räcker inte (det var ett tidigare fel)
        shown = self.dialog_texts()
        for name, _action in self.toolbar.shortcut_actions():
            self.assertIn("Rita Detaljplan: " + name, shown, name)
        self.assertGreaterEqual(len([t for t in shown if t.startswith("Rita Detaljplan: ")]), 25)

    def test_the_icons_of_the_buttons_are_shown_in_the_dialog_too(self):
        rows = [(text, has_icon) for text, has_icon in self.dialog_texts(with_icons=True)
                if text.startswith("Rita Detaljplan: ")]
        self.assertGreaterEqual(len(rows), 25)
        self.assertEqual([text for text, has_icon in rows if not has_icon], [], "alla verktyg visas med ikon")
        for proxy in self.shortcuts:  # och de är samma ikoner som på knapparna
            self.assertFalse(proxy.icon().isNull(), proxy.text())

    def test_every_tool_has_a_named_action_in_the_qgis_shortcut_manager(self):
        expected = {"Rita Detaljplan: " + name for name, _ in self.toolbar.shortcut_actions()}
        self.assertEqual({a.text() for a in self.shortcuts}, expected)
        registered = {a.text() for a in self.manager.listActions()}
        self.assertLessEqual(expected, registered)
        for name in ("Rita användningsområden", "Rita planområdet", "Planbestämmelser", "Markera",
                     "Börja rita planbestämmelser", "Fyll användning", "Checka ut / checka in"):
            self.assertIn("Rita Detaljplan: " + name, expected)

    def test_the_names_are_unique_and_every_draw_button_is_covered(self):
        names = [name for name, _ in self.toolbar.shortcut_actions()]
        self.assertEqual(len(names), len(set(names)))
        from rita_detaljplan.gui.plan_toolbar import SHORTCUT_DRAW_NAMES
        self.assertEqual(set(SHORTCUT_DRAW_NAMES), set(self.toolbar.draw_actions), "alla ritverktyg har en genväg")

    def test_no_shortcut_keys_are_chosen_for_the_user(self):
        # inga förvalda genvägar när pluginet laddas: de skulle kunna krocka med QGIS egna eller andra tilläggs. Ritverktygen
        # får sina första gången man redigerar (se EditBarTests).
        for proxy in self.shortcuts:
            self.assertTrue(proxy.shortcut().isEmpty(), proxy.text())

    def test_a_shortcut_does_the_same_as_clicking_the_button(self):
        hide = self.toolbar.act_hide_labels  # ett växlingsverktyg: tryck slår på, nytt tryck slår av
        hide.setEnabled(True)
        self.proxy("Dölj texter").trigger()
        self.assertTrue(hide.isChecked())
        self.proxy("Dölj texter").trigger()
        self.assertFalse(hide.isChecked())
        clicked = []
        self.toolbar.act_info.setEnabled(True)
        self.toolbar.act_info.triggered.connect(lambda *_: clicked.append(1))
        self.proxy("Planens uppgifter").trigger()
        self.assertEqual(clicked, [1])

    def test_a_disabled_button_ignores_its_shortcut(self):
        hide = self.toolbar.act_hide_labels
        hide.setEnabled(False)
        self.proxy("Dölj texter").trigger()
        self.assertFalse(hide.isChecked())

    def test_a_key_chosen_in_qgis_is_set_and_the_buttons_keep_their_tips(self):
        tip = self.toolbar.act_start.toolTip()
        self.manager.setKeySequence("Rita Detaljplan: Börja rita planbestämmelser", "Ctrl+Alt+F9")
        self.assertEqual(self.proxy("Börja rita planbestämmelser").shortcut().toString(), "Ctrl+Alt+F9")
        self.assertEqual(self.toolbar.act_start.toolTip(), tip, "knappens tips skrivs inte över")
        self.manager.setKeySequence("Rita Detaljplan: Börja rita planbestämmelser", "")  # städa i testhanterarens plats

    def test_registering_again_does_not_double_the_shortcuts_and_unregistering_removes_them(self):
        again = self.toolbar.register_shortcuts(self.manager)
        names = [a.text() for a in self.manager.listActions() if a.text().startswith("Rita Detaljplan: ")]
        self.assertEqual(len(names), len(again))
        self.assertEqual(len(names), len(set(names)))
        self.toolbar.unregister_shortcuts()
        self.assertEqual([a for a in self.manager.listActions() if a.text().startswith("Rita Detaljplan: ")], [])


class EditBarTests(GuiCase):
    """Ritverktygen längst ned i kartan: knapparna, menyn och kortkommandona, med ett huvudfönster att hämta QGIS verktyg ur."""

    FOUND = ("mActionDeleteSelected", "mActionDigitizeWithSegment", "mActionStreamDigitize", "mActionMoveFeature",
             "mActionRotateFeature", "mActionMergeFeatures", "mActionTrimExtendFeature", "EnableTracingAction",
             "mActionMeasure")

    def setUp(self):
        super().setUp()
        from qgis.gui import QgsShortcutsManager
        for layer in self.layers.values():
            layer.rollBack()
        self.forget()
        self.addCleanup(self.forget)
        self.window = QMainWindow()
        self.addCleanup(self.window.deleteLater)
        self.manager = QgsShortcutsManager(None, "/detaljplan_test_edit_bar/")
        self.qgis = {}
        for name in self.FOUND:
            self.qgis[name] = action = QAction(name, self.window)
            action.setObjectName(name)
            action.setCheckable(name not in ("mActionDeleteSelected", "mActionMergeFeatures"))
            self.manager.registerAction(action, "R" if name == "mActionStreamDigitize" else "")
        shapes = QToolBar(self.window)
        shapes.setObjectName("mShapeDigitizeToolBar")
        self.shape_button = QToolButton(shapes)
        self.shape_button.setMenu(QMenu(self.shape_button))
        self.circle = self.shape_button.menu().addAction("Cirkel")
        self.circle.setData("circle-by-a-center-point-and-another-point")
        self.iface.mainWindow.return_value = self.window
        self.toolbar = PlanToolBar(self.iface, self.controller, lambda: self.catalog)
        self.addCleanup(self.toolbar.deleteLater)
        self.toolbar.register_shortcuts(self.manager)
        self.addCleanup(self.toolbar.unregister_shortcuts)
        self.bar = self.toolbar.edit_bar

    @staticmethod
    def forget():
        for key in (GIVEN.rstrip("/"), edit_bar.VISIBLE, "detaljplan_test_edit_bar"):
            QgsSettings().remove(key)

    def menu(self, action):
        menu = self.bar.open_menu(self.bar.button_for(action))
        self.addCleanup(lambda: sip.isdeleted(menu) or menu.close())
        return menu

    def row(self, menu, action):
        return next(row for row in menu.rows if row.tool.action is action)

    def press(self, menu, key, modifier=Qt.KeyboardModifier.NoModifier if HAVE_QGIS else None):
        menu.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, key, modifier))

    def keys(self, action):
        return self.bar.shortcuts.sequence(action).toString()

    def test_the_bar_has_an_ordinary_pointer_while_drawing(self):
        self.canvas.setCursor(Qt.CursorShape.CrossCursor)
        bar = self.toolbar.edit_bar
        for widget in (bar, *bar.buttons):
            self.assertEqual(widget.cursor().shape(), Qt.CursorShape.ArrowCursor)
        self.assertEqual(self.canvas.viewport().cursor().shape(), Qt.CursorShape.CrossCursor)

    def test_one_row_at_a_time_is_marked_without_a_gap_between_them(self):
        menu = self.menu(self.qgis["mActionMoveFeature"])
        marked = lambda: [row for row in menu.rows if row.property("marked") == "true"]  # noqa: E731
        first, second = menu.rows[:2]
        QCoreApplication.sendEvent(first, QEvent(QEvent.Type.Enter))
        self.assertEqual(marked(), [first])
        QCoreApplication.sendEvent(first, QEvent(QEvent.Type.Leave))
        self.assertEqual(marked(), [first])
        QCoreApplication.sendEvent(second, QEvent(QEvent.Type.Enter))
        self.assertEqual(marked(), [second])
        QCoreApplication.sendEvent(menu, QEvent(QEvent.Type.Leave))
        self.assertEqual(marked(), [])

    def test_pointing_does_not_rebuild_the_keys(self):
        menu = self.menu(self.qgis["mActionStreamDigitize"])
        area = self.row(menu, self.qgis["mActionStreamDigitize"]).keys
        before = area._line.itemAt(0).widget()
        menu._show_keys()
        self.assertEqual(area.texts(), ["R"])
        self.assertIs(area._line.itemAt(0).widget(), before)

    # -- knapparna ---------------------------------------------------------------------------
    def test_related_tools_share_a_button_and_missing_ones_are_left_out(self):
        t, q = self.toolbar, self.qgis
        self.assertEqual([button.tools for button in self.bar.buttons], [
            [t.act_select, t.act_deselect, q["mActionDeleteSelected"]],
            [q["mActionDigitizeWithSegment"], q["mActionStreamDigitize"], self.circle],
            [t.act_vertex],
            [q["mActionMoveFeature"], q["mActionRotateFeature"]],
            [t.act_split, q["mActionMergeFeatures"], q["mActionTrimExtendFeature"]],
            [t.act_add_ring],
            [q["EnableTracingAction"]],
            [t.act_parallel, t.act_perpendicular],
            [q["mActionMeasure"]]])

    def test_the_button_shows_the_tool_chosen_last_but_not_one_that_acts_at_once(self):
        button = self.bar.button_for(self.qgis["mActionMoveFeature"])
        self.assertIs(button.defaultAction(), self.qgis["mActionMoveFeature"])
        self.qgis["mActionRotateFeature"].trigger()
        self.qgis["mActionRotateFeature"].setChecked(False)
        self.assertIs(button.defaultAction(), self.qgis["mActionRotateFeature"])
        self.toolbar.act_select.setEnabled(True)
        self.toolbar.act_deselect.setEnabled(True)
        self.toolbar.act_deselect.trigger()
        self.assertIs(self.bar.button_for(self.toolbar.act_select).defaultAction(), self.toolbar.act_select)

    def test_choosing_a_shape_tells_the_qgis_button_that_sets_the_shape(self):
        chosen = []
        self.shape_button.triggered.connect(chosen.append)
        self.circle.trigger()
        self.assertEqual(chosen, [self.circle])

    def test_text_and_fill_are_only_in_the_upper_toolbar(self):
        t, here = self.toolbar, [tool.action for tool in self.bar.tools]
        for action in (t.act_label, t.act_hide_labels, t.act_fill_use, t.act_fill_property):
            self.assertIn(action, t.groups.tools)
            self.assertNotIn(action, here)
        for action in (t.act_select, t.act_deselect):  # Markera väljer lagret som verktygen här arbetar i
            self.assertIn(action, t.groups.tools)
            self.assertIn(action, here)

    # -- raden -----------------------------------------------------------------------------------
    def test_the_bar_shows_while_editing_unless_the_user_has_turned_it_off(self):
        self.assertTrue(self.bar.isHidden())
        self.toolbar.start()
        pump()
        self.assertFalse(self.bar.isHidden())
        self.bar.act_visible.setChecked(False)
        self.toolbar.refresh()
        self.assertTrue(self.bar.isHidden())
        self.bar.act_visible.setChecked(True)
        self.assertFalse(self.bar.isHidden())
        with mock.patch.object(self.toolbar, "_ask_save", return_value=QMessageBox.StandardButton.Discard):
            self.toolbar.stop()
        pump()
        self.assertTrue(self.bar.isHidden())

    def test_the_bar_stays_centred_at_the_bottom_of_the_map(self):
        from qgis.PyQt.QtGui import QResizeEvent
        old = self.canvas.size()
        self.canvas.resize(1600, 500)
        self.bar.eventFilter(self.canvas, QResizeEvent(self.canvas.size(), old))
        self.assertIs(self.bar.parent(), self.canvas)
        self.assertEqual(self.bar.x(), (1600 - self.bar.width()) // 2)
        self.assertEqual(self.bar.geometry().bottom() + 1 - edit_bar.SHADOW, 500 - edit_bar.MARGIN)

    # -- kortkommandon -------------------------------------------------------------------------------
    def test_the_tools_get_free_keys_when_a_plan_is_first_edited(self):
        rotate, stream = self.qgis["mActionRotateFeature"], self.qgis["mActionStreamDigitize"]
        self.assertEqual(self.keys(rotate), "", "inte förrän man redigerar")
        self.toolbar.start()
        pump()
        self.assertEqual(self.keys(rotate), "W")
        self.assertEqual(self.keys(stream), "R", "QGIS egna är kvar")
        self.assertEqual(self.keys(self.circle), "Shift+B", "genom sitt ombud")
        self.assertEqual(self.keys(self.toolbar.act_select), "V")

    def test_a_key_that_is_taken_or_already_chosen_is_left_alone(self):
        other = QAction("Ett annat tillägg", self.window)
        self.manager.registerAction(other, "W")
        self.manager.setObjectKeySequence(self.qgis["mActionMoveFeature"], "Ctrl+Alt+F8")
        self.toolbar.start()
        pump()
        self.assertEqual(other.shortcut().toString(), "W")
        self.assertEqual(self.keys(self.qgis["mActionRotateFeature"]), "")
        self.assertEqual(self.keys(self.qgis["mActionMoveFeature"]), "Ctrl+Alt+F8")

    def test_a_removed_key_does_not_come_back(self):
        rotate = self.qgis["mActionRotateFeature"]
        self.toolbar.start()
        pump()
        self.bar.shortcuts.set(rotate, QKeySequence())
        self.toolbar._shortcuts_given = False  # som efter en omstart
        self.toolbar.refresh()
        self.assertEqual(self.keys(rotate), "")

    def test_the_default_keys_are_unique_and_not_used_by_qgis_while_drawing(self):
        keys = list(EDIT_SHORTCUTS.values())
        self.assertEqual(len(keys), len(set(keys)))
        for key in keys:
            self.assertEqual(QKeySequence(key).toString(), key)
            if not key.startswith("Ctrl+"):
                self.assertNotIn(key[-1], "ACDPXYORST", key)

    # -- menyn -----------------------------------------------------------------------------------------
    def test_the_menu_shows_name_and_key_and_runs_the_tool(self):
        self.toolbar.start()
        pump()
        rotate = self.qgis["mActionRotateFeature"]
        menu = self.menu(rotate)
        self.assertEqual([row.label.text() for row in menu.rows], ["Flytta", "Rotera"])
        self.assertEqual(self.row(menu, rotate).keys.texts(), ["W"])
        self.row(menu, rotate).chosen.emit()
        self.assertTrue(rotate.isChecked())

    def test_a_key_is_set_in_the_menu(self):
        rotate = self.qgis["mActionRotateFeature"]
        menu = self.menu(rotate)
        menu.listen(self.row(menu, rotate))
        self.assertEqual(self.row(menu, rotate).keys.texts(), ["Tryck tangenter…"])
        self.press(menu, Qt.Key.Key_Shift, Qt.KeyboardModifier.ShiftModifier)  # bara en hjälptangent: väntar vidare
        self.press(menu, Qt.Key.Key_Q, Qt.KeyboardModifier.ShiftModifier)
        self.assertEqual(self.keys(rotate), "Shift+Q")
        menu.listen(self.row(menu, rotate))
        self.press(menu, Qt.Key.Key_Escape)
        self.assertEqual(self.keys(rotate), "Shift+Q", "Esc ändrar inget")
        menu.listen(self.row(menu, rotate))
        self.press(menu, Qt.Key.Key_Backspace)
        self.assertEqual(self.keys(rotate), "")

    def test_a_taken_key_is_only_moved_when_the_user_says_so(self):
        rotate, stream = self.qgis["mActionRotateFeature"], self.qgis["mActionStreamDigitize"]
        menu = self.menu(rotate)
        menu.listen(self.row(menu, rotate))
        self.press(menu, Qt.Key.Key_R)
        self.assertEqual(menu.note.text(), "R används av Frihand.")
        self.assertEqual((self.keys(rotate), self.keys(stream)), ("", "R"))
        menu.cancel_button.click()
        self.assertEqual((self.keys(rotate), self.keys(stream)), ("", "R"))
        menu.listen(self.row(menu, rotate))
        self.press(menu, Qt.Key.Key_R)
        menu.move_button.click()
        self.assertEqual((self.keys(rotate), self.keys(stream)), ("R", ""))

    def test_enter_and_delete_cannot_be_chosen(self):
        rotate = self.qgis["mActionRotateFeature"]
        menu = self.menu(rotate)
        menu.listen(self.row(menu, rotate))
        for key in (Qt.Key.Key_Return, Qt.Key.Key_Delete, Qt.Key.Key_Space):
            self.press(menu, key)
        self.assertEqual(self.keys(rotate), "")

    def test_delete_is_shown_but_cannot_be_changed(self):
        delete = self.qgis["mActionDeleteSelected"]
        menu = self.menu(delete)
        row = self.row(menu, delete)
        self.assertEqual(row.keys.texts(), ["Delete"])
        menu.listen(row)
        self.assertEqual(row.keys.texts(), ["Delete"])


class CadAndMainWindowActionTests(GuiCase):
    """P/E och Spåra/Trimma/Slå ihop: QAction-objekten som pekar in i QGIS egna CAD-panel och huvudfönster,
    testade direkt (``.trigger()``/``_main_window_action``). Parallell/Vinkelrätt har egna knappar
    längst ned i kartan – se :class:`EditBarTests` – men testas här via samma ``QAction`` för att
    slippa upprepa uppspelningen av CAD-panelens mock."""

    def setUp(self):
        super().setUp()
        for layer in self.layers.values():
            layer.rollBack()
        self.toolbar = PlanToolBar(self.iface, self.controller, lambda: self.catalog)
        self.addCleanup(self.toolbar.deleteLater)

    def test_parallel_and_perpendicular_are_qgis_own_cad_dock_actions(self):
        # inte egna knappar med egen logik: exakt samma QAction som knapparna i QGIS egen CAD-panel (Avancerad
        # digitalisering) redan använder – se PlanToolBar._cad_action. Så länge de pekar på rätt objekt sköter
        # QGIS själv resten (aktivering, ikryssat läge, den faktiska vinkellåsningen mot en snappad kant).
        dock = self.iface.cadDockWidget()
        self.assertIs(self.toolbar.act_parallel, dock.findChild(QAction, "mParallelAction"))
        self.assertIs(self.toolbar.act_perpendicular, dock.findChild(QAction, "mPerpendicularAction"))
        self.assertIsNot(self.toolbar.act_parallel, self.toolbar.act_perpendicular)

    def test_trace_is_the_qgis_own_main_window_action(self):
        # samma mönster som _cad_action, men för en knapp i huvudfönstrets snappningsverktygsfält i stället för
        # CAD-panelen: EnableTracingAction hittades genom att fråga i QGIS egen Python-konsol (går inte att bygga
        # upp fristående, till skillnad från QgsAdvancedDigitizingDockWidget).
        window = QMainWindow()
        self.addCleanup(window.deleteLater)
        trace_action = QAction("Aktivera spårning", window)
        trace_action.setObjectName("EnableTracingAction")
        with mock.patch.object(self.iface, "mainWindow", return_value=window):
            found = self.toolbar._main_window_action("EnableTracingAction")
        self.assertIs(found, trace_action)

    def test_trim_extend_is_the_qgis_own_main_window_action(self):
        window = QMainWindow()
        self.addCleanup(window.deleteLater)
        trim_action = QAction("Trimma/Förläng objekt", window)
        trim_action.setObjectName("mActionTrimExtendFeature")
        with mock.patch.object(self.iface, "mainWindow", return_value=window):
            found = self.toolbar._main_window_action("mActionTrimExtendFeature")
        self.assertIs(found, trim_action)

    def test_merge_is_the_qgis_own_main_window_action(self):
        window = QMainWindow()
        self.addCleanup(window.deleteLater)
        merge_action = QAction("Slå ihop valda objekt", window)
        merge_action.setObjectName("mActionMergeFeatures")
        with mock.patch.object(self.iface, "mainWindow", return_value=window):
            found = self.toolbar._main_window_action("mActionMergeFeatures")
        self.assertIs(found, merge_action)


class CadDockActionNamesTests(GuiCase):
    """Skyddar antagandet bakom ``PlanToolBar._cad_action``: att QGIS egen CAD-panel har knappar med objektnamnen
    ``mParallelAction``/``mPerpendicularAction``/``mEnableAction``. Bygger en riktig
    ``QgsAdvancedDigitizingDockWidget`` (inte mockad iface, till skillnad från övriga tester i den här filen) för
    att verkligen pröva mot QGIS – om QGIS byter namn i en framtida version ska det här testet fela tydligt i
    stället för att våra knappar bara tyst slutar dyka upp (se ``_cad_action``, som returnerar ``None`` om den
    inte hittar knappen)."""

    def setUp(self):
        super().setUp()
        self.dock = QgsAdvancedDigitizingDockWidget(self.canvas, None)
        # direkt, före kartan: panelen lyssnar på projektets snappning och använder då kartan, så en kvarglömd panel
        # kraschar nästa test som ändrar snappningen
        self.addCleanup(sip.delete, self.dock)

    def test_the_parallel_and_perpendicular_actions_exist_with_icons(self):
        for name in ("mParallelAction", "mPerpendicularAction", "mEnableAction"):
            action = self.dock.findChild(QAction, name)
            self.assertIsNotNone(action, f"{name} hittades inte i QgsAdvancedDigitizingDockWidget")
            self.assertTrue(action.isCheckable())
            self.assertFalse(action.icon().isNull())


class CadPanelCase(GuiCase):
    """QGIS riktiga panel, karta och ritverktyg."""

    def setUp(self):
        super().setUp()
        self.window = QMainWindow()
        self.window.setCentralWidget(self.canvas)
        self.dock = QgsAdvancedDigitizingDockWidget(self.canvas, self.window)
        self.window.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.dock)
        self.dock.hide()
        self.window.show()
        self.iface.cadDockWidget.return_value = self.dock
        self.enable = self.dock.findChild(QAction, "mEnableAction")
        self.layer = self.layers["anvandning_yta"]
        self.canvas.setCurrentLayer(self.layer)
        self.draw_tool = QgsMapToolDigitizeFeature(self.canvas, self.dock, QgsMapToolCapture.CaptureMode.CapturePolygon)
        self.draw_tool.setLayer(self.layer)
        self.pan = QgsMapToolPan(self.canvas)
        self.canvas.setMapTool(self.pan)
        self.cad = CadPanel(self.iface)
        # panelen före kartan, se CadDockActionNamesTests
        for thing in (self.window, self.canvas, self.dock, self.pan, self.draw_tool, self.cad):
            self.addCleanup(lambda t=thing: sip.isdeleted(t) or sip.delete(t))
        self.addCleanup(self.cad.stop)

    def use(self, tool):
        self.canvas.setMapTool(tool)
        self.cad.start()  # som PlanToolBar._on_tool_set
        pump()


class CadPanelTests(CadPanelCase):
    """Avancerad digitalisering medan planen redigeras."""

    def unseen(self):
        return self.dock.testAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)

    def test_it_is_on_with_every_drawing_tool_but_the_panel_is_never_seen(self):
        self.cad.start()
        pump()
        for _ in range(3):
            self.use(self.draw_tool)
            self.assertTrue(self.dock.cadEnabled())
            self.assertTrue(self.unseen())
            self.assertTrue(self.dock.isFloating(), "tar ingen plats i fönstret")
            self.use(self.pan)
            self.assertFalse(self.dock.cadEnabled())

    def test_the_qgis_box_is_off_while_ours_is_used_and_then_as_the_user_had_it(self):
        for was_on in (True, False):
            with self.subTest(was_on=was_on):
                self.dock.floater().setActive(was_on)
                self.cad.start()
                self.assertFalse(self.dock.floater().active())
                self.cad.stop()
                self.assertEqual(self.dock.floater().active(), was_on)

    def test_the_menu_in_the_panel_agrees_in_any_language(self):
        action = next(a for a in self.dock.findChildren(QAction) if a.text() == "Show Floater")
        action.setText("Visa info vid markör")
        self.dock.floater().setActive(True)
        action.setChecked(True)
        with mock.patch("rita_detaljplan.gui.cad_panel.QCoreApplication.translate", return_value="Visa info vid markör"):
            self.cad.start()
            self.assertFalse(action.isChecked())
            self.cad.stop()
            self.assertTrue(action.isChecked())

    def test_stopping_puts_the_panel_back_and_leaves_other_layers_alone(self):
        for last in (self.draw_tool, self.pan):
            with self.subTest(last=type(last).__name__):
                self.use(self.draw_tool)
                self.use(last)
                self.cad.stop()
                self.assertFalse(self.unseen())
                self.assertFalse(self.dock.isFloating(), "annars sparar QGIS den som ett löst fönster")
                self.assertTrue(self.dock.isHidden())
                self.canvas.setMapTool(self.pan)
                self.canvas.setMapTool(self.draw_tool)
                pump()
                self.assertFalse(self.dock.cadEnabled())
                self.assertTrue(self.dock.isHidden(), "dyker inte upp när man ritar i något annat")

    def test_the_panel_can_be_brought_up_from_the_qgis_menu(self):
        self.use(self.draw_tool)
        self.dock.toggleViewAction().trigger()
        pump()
        self.assertFalse(self.unseen())
        self.assertFalse(self.dock.isFloating())
        self.assertTrue(self.dock.isVisible())
        self.assertTrue(self.dock.cadEnabled())
        self.use(self.draw_tool)
        self.assertFalse(self.unseen(), "stannar framme under redigeringen")
        self.cad.stop()
        self.assertTrue(self.dock.isVisible())

    def test_switched_off_by_the_user_it_stays_off_until_the_next_edit(self):
        self.use(self.draw_tool)
        self.enable.trigger()
        self.use(self.draw_tool)
        self.assertFalse(self.dock.cadEnabled())
        self.cad.stop()
        self.use(self.draw_tool)
        self.assertTrue(self.dock.cadEnabled())


class RemovedButtonTests(GuiCase):
    def test_a_removed_button_no_longer_listens_to_the_tools_of_qgis(self):
        # när pluginet uppdateras utan omstart finns QGIS egna verktyg kvar, men inte knapparna
        ours, theirs = QAction("Ett", self.canvas), QAction("Två", self.canvas)
        button = ToolButton([ours, theirs], sticky=[ours, theirs])
        theirs.trigger()
        self.assertIs(button.defaultAction(), theirs)
        sip.delete(button)
        with mock.patch("sys.excepthook") as hook:
            theirs.trigger()
            theirs.setText("Tre")
        hook.assert_not_called()


class MeasureBoxTests(CadPanelCase):
    """Rutan för längd och vinkel vid muspekaren, med riktiga tangenter och klick i kartan."""

    def setUp(self):
        super().setUp()
        self.canvas.resize(400, 300)
        self.shape = None
        self.cad.box._shape = lambda: self.shape
        self.box = self.cad.box
        self.use(self.draw_tool)

    def mouse(self, kind, x, y, button=Qt.MouseButton.NoButton):
        viewport, where = self.canvas.viewport(), QPointF(x, y)
        held = button if kind == QEvent.Type.MouseButtonPress else Qt.MouseButton.NoButton
        QApplication.sendEvent(viewport, QMouseEvent(kind, where, viewport.mapToGlobal(where), button, held,
                                                     Qt.KeyboardModifier.NoModifier))
        pump()

    def click(self, x, y):
        self.mouse(QEvent.Type.MouseMove, x, y)
        for kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease):
            self.mouse(kind, x, y, Qt.MouseButton.LeftButton)

    def draw(self):
        """Första punkten är satt och muspekaren är på väg mot nästa."""
        self.click(100, 150)
        self.mouse(QEvent.Type.MouseMove, 200, 120)

    def key(self, key, text="", modifiers=Qt.KeyboardModifier.NoModifier, repeat=False):
        event = QKeyEvent(QEvent.Type.KeyPress, key, modifiers, text, repeat)
        taken = self.box.eventFilter(self.canvas, event)
        pump()
        return taken

    def write(self, text):
        for char in text:
            self.assertTrue(self.key(Qt.Key.Key_unknown, char), char)

    def names(self):
        return [field.name for field in self.box.fields] if self.box.isVisible() else []

    def lock(self):
        distance, angle = self.dock.constraintDistance(), self.dock.constraintAngle()
        return distance.value() if distance.isLocked() else None, angle.value() if angle.isLocked() else None

    def test_it_appears_after_the_first_point_and_only_while_the_plan_is_edited(self):
        self.mouse(QEvent.Type.MouseMove, 100, 150)
        self.assertEqual(self.names(), [])
        self.draw()
        self.assertEqual(self.names(), ["Längd", "Vinkel"])
        self.cad.stop()
        pump()
        self.assertEqual(self.names(), [])
        self.assertFalse(self.key(Qt.Key.Key_5, "5"), "tangenterna är QGIS")

    def test_numbers_lock_the_length_and_tab_goes_on_to_the_angle(self):
        self.draw()
        self.write("12,5")
        self.assertEqual(self.lock(), (12.5, None))
        self.key(Qt.Key.Key_Tab)
        self.write("-30")
        self.assertEqual(self.lock(), (12.5, -30))
        self.assertEqual([self.box.text(f) for f in self.box.fields], ["12,50", "-30,0"])

    def test_enter_places_the_point_at_the_measures(self):
        self.draw()
        start , _exists = self.dock.previousPointV2()
        self.write("7")
        self.key(Qt.Key.Key_Tab)
        self.write("90")
        self.assertTrue(self.key(Qt.Key.Key_Return))
        placed , _exists = self.dock.previousPointV2()
        self.assertAlmostEqual(placed.x(), start.x(), 6)
        self.assertAlmostEqual(placed.y(), start.y() + 7, 6)
        self.assertEqual(self.lock(), (None, None), "nästa linje är fri")
        self.assertEqual((self.box.current, self.box.typed), (0, ""))

    def place(self, length, angle):
        self.write(str(length))
        self.key(Qt.Key.Key_Tab)
        self.write(str(angle))
        self.assertTrue(self.key(Qt.Key.Key_Return))

    def step(self):
        (start, _), (end, _) = self.dock.penultimatePointV2(), self.dock.previousPointV2()
        return round(end.x() - start.x(), 5), round(end.y() - start.y(), 5)

    def test_the_angle_is_always_from_the_east_also_when_qgis_counts_from_the_last_line(self):
        relative = self.dock.findChild(QToolButton, "mRelativeAngleButton")
        for on in (True, False):
            with self.subTest(relative=on):
                self.dock.clearPoints()
                self.draw()
                for length, angle, step in ((10, 90, (0, 10)), (20, 0, (20, 0)), (10, -90, (0, -10))):
                    if relative.isEnabled() and relative.isChecked() != on:  # QGIS slår på den själv från andra linjen
                        relative.click()
                    self.place(length, angle)
                    self.assertEqual(self.step(), step)

    def test_a_typed_angle_decides_the_direction_wherever_the_mouse_is(self):
        for x, y in ((200, 150), (100, 50), (20, 150), (100, 250), (100, 150)):
            with self.subTest(mouse=(x, y)):
                self.dock.clearPoints()
                self.click(100, 150)
                self.mouse(QEvent.Type.MouseMove, x, y)
                self.write("12")
                self.key(Qt.Key.Key_A, "a")
                self.write("90")
                self.mouse(QEvent.Type.MouseMove, x, y + 1)
                current, _exists = self.dock.currentPointV2()
                start, _exists = self.dock.previousPointV2()
                self.assertAlmostEqual(current.y() - start.y(), 12, 5)
                pump(.05)
                self.assertEqual(self.box._mouse, QPoint(x, y + 1), "rutan ligger kvar vid muspekaren")
                self.key(Qt.Key.Key_Return)
                self.assertEqual(self.step(), (0, 12))

    def test_d_and_a_choose_the_field(self):
        self.draw()
        self.key(Qt.Key.Key_A, "a")
        self.assertEqual(self.box.current, 1)
        self.key(Qt.Key.Key_D, "d")
        self.assertEqual(self.box.current, 0)

    def test_backspace_and_escape_undo_what_was_typed_and_are_otherwise_left_to_qgis(self):
        self.draw()
        self.assertFalse(self.key(Qt.Key.Key_Backspace))
        self.assertFalse(self.key(Qt.Key.Key_Escape))
        self.assertFalse(self.key(Qt.Key.Key_Return))
        self.write("25")
        self.key(Qt.Key.Key_Backspace)
        self.assertEqual(self.lock(), (2, None))
        self.key(Qt.Key.Key_Backspace)
        self.assertEqual(self.lock(), (None, None))
        self.assertTrue(self.key(Qt.Key.Key_Backspace, repeat=True), "nedhållen tangent tar inte bort punkter")
        self.write("25")
        self.assertTrue(self.key(Qt.Key.Key_Escape))
        self.assertEqual(self.lock(), (None, None))

    def test_other_keys_are_left_to_qgis(self):
        self.draw()
        control = Qt.KeyboardModifier.ControlModifier
        for key, text, held in ((Qt.Key.Key_P, "p", Qt.KeyboardModifier.NoModifier), (Qt.Key.Key_Z, "", control),
                                (Qt.Key.Key_D, "", control), (Qt.Key.Key_Delete, "", Qt.KeyboardModifier.NoModifier)):
            self.assertFalse(self.key(key, text, held))

    def test_the_qgis_box_and_panel_come_first_when_the_user_has_them(self):
        self.draw()
        self.dock.floater().setActive(True)
        self.mouse(QEvent.Type.MouseMove, 210, 120)
        self.assertEqual(self.names(), [])
        self.assertFalse(self.key(Qt.Key.Key_D, "d"))
        self.dock.floater().setActive(False)
        self.dock.toggleViewAction().trigger()
        self.mouse(QEvent.Type.MouseMove, 200, 120)
        self.assertEqual(self.names(), ["Längd", "Vinkel"])
        for key, text in ((Qt.Key.Key_D, "d"), (Qt.Key.Key_A, "a"), (Qt.Key.Key_X, "x")):
            self.assertFalse(self.key(key, text), "går till fälten i panelen")

    def test_a_measure_changed_in_the_panel_replaces_what_was_typed(self):
        self.draw()
        self.write("25")
        self.dock.setDistance("18", QgsAdvancedDigitizingDockWidget.WidgetSetMode.ReturnPressed)
        pump()
        self.assertEqual(self.box.typed, "")
        self.assertEqual(self.box.text(self.box.fields[0]), "18,00")

    def test_the_fields_follow_the_shape(self):
        for shape, names in (("circle-by-a-center-point-and-another-point", ["Radie"]), ("move", ["Avstånd", "Vinkel"]),
                             ("rectangle-from-extent", []), ("", []), (None, ["Längd", "Vinkel"])):
            with self.subTest(shape=shape):
                self.shape = shape
                self.dock.clearPoints()
                self.draw()
                self.assertEqual(self.names(), names)

    def test_a_rectangle_asks_for_the_width_and_its_last_point_is_a_right_click(self):
        self.shape = "rectangle-from-3-points-distance"
        sent = []
        with mock.patch.object(self.box, "_send", side_effect=lambda kind, button, *_: sent.append(button)):
            self.draw()
            self.write("30")
            self.key(Qt.Key.Key_Return)
            self.assertEqual(sent[0], Qt.MouseButton.LeftButton)
            self.click(200, 120)
            self.assertEqual(self.names(), ["Bredd"])
            sent.clear()
            self.write("12")
            self.key(Qt.Key.Key_Return)
            clicks = [button for button in sent if button != Qt.MouseButton.NoButton]
            self.assertEqual(clicks[0], Qt.MouseButton.RightButton)

    def test_a_typed_width_goes_straight_out_on_the_side_of_the_mouse_without_snapping(self):
        """Regression: var muspekaren nära en gräns hamnade rektangeln på andra sidan om linjen."""
        from qgis.core import QgsSnappingConfig
        from qgis.gui import QgsMapCanvasSnappingUtils
        utils = QgsMapCanvasSnappingUtils(self.canvas, self.canvas)
        config = QgsSnappingConfig()
        config.setEnabled(True)
        utils.setConfig(config)
        self.canvas.setSnappingUtils(utils)
        self.addCleanup(self.canvas.setSnappingUtils, None)
        self.shape = "rectangle-from-3-points-distance"
        self.draw()
        self.click(300, 150)
        self.mouse(QEvent.Type.MouseMove, 120, 170)
        self.write("12")
        for y, side in ((170, 1), (130, -1)):
            self.assertAlmostEqual(self.box._ahead(QPoint(120, y)).x(), 300, delta=1)
            self.assertGreaterEqual((self.box._ahead(QPoint(120, y)).y() - 150) * side, 39)
        seen = []
        with mock.patch.object(QApplication, "sendEvent", side_effect=lambda *_: seen.append(utils.config().enabled())):
            self.box._click()
        self.assertEqual(seen[:2], [False, False])
        self.assertTrue(utils.config().enabled(), "användarens snappning är orörd")

    def test_neither_the_box_nor_its_cleanup_keeps_the_map_alive(self):
        # annars rivs kartan mitt i verktygsfältets uppstädning, och QGIS kraschar
        self.draw()
        self.assertNotIn(self.canvas, vars(self.box).values())
        self.assertNotIn(self.canvas, vars(self.cad).values())
        self.cad.stop()
        sip.delete(self.cad)
        self.assertTrue(sip.isdeleted(self.box))
        self.mouse(QEvent.Type.MouseMove, 210, 130)  # händelsefiltret är borta

    def test_it_stays_inside_the_map(self):
        self.draw()
        for x, y in ((5, 5), (395, 5), (5, 295), (395, 295)):
            self.mouse(QEvent.Type.MouseMove, x, y)
            body = self.box.geometry()
            self.assertTrue(self.canvas.rect().contains(body), (x, y))
            self.assertFalse(body.contains(QPoint(x, y)))


class AssignToolTests(GuiCase):
    def setUp(self):
        super().setUp()
        self.opened, self.reports = [], []
        self.tool = AssignTool(self.canvas, self.controller, lambda c, t: self.opened.append(c),
                               lambda text, warning: self.reports.append((text, warning)))
        self.use_a, self.use_b = self.build_plan()

    def test_a_click_on_an_area_opens_the_dialog_with_the_areas_there(self):
        found = self.tool.click(QgsPointXY(20, 50))
        self.assertEqual([(c.table, c.fid) for c in found], [("anvandning_yta", self.use_a.id())])
        self.assertEqual(self.opened, [found])

    def test_overlapping_areas_are_all_offered(self):
        self.draw("egenskap_yta", INSIDE)
        found = self.tool.click(QgsPointXY(20, 20))
        self.assertEqual([c.table for c in found], ["egenskap_yta", "anvandning_yta"])

    def test_a_click_on_nothing_says_so(self):
        self.assertEqual(self.tool.click(QgsPointXY(500, 500)), [])
        self.assertEqual(self.opened, [])
        self.assertIn("Ingen yta här", self.reports[-1][0])
        self.assertTrue(self.reports[-1][1])

    def test_clicking_before_editing_has_started_says_so(self):
        for layer in self.layers.values():
            layer.rollBack()
        self.assertEqual(self.tool.click(QgsPointXY(20, 50)), [])
        self.assertIn("Börja rita planbestämmelser", self.reports[-1][0])

    def test_the_chosen_area_is_highlighted_until_the_highlight_is_cleared(self):
        tool = AssignTool(self.canvas, self.controller, lambda found, t: t.highlight(found[0]), lambda *_: None)
        tool.click(QgsPointXY(20, 50))
        self.assertGreater(tool._rubber.numberOfVertices(), 0)
        tool.clear_highlight()
        self.assertEqual(tool._rubber.numberOfVertices(), 0)

    def test_highlighting_nothing_or_a_missing_area_does_not_fail(self):
        self.tool.highlight(None)
        from rita_detaljplan.controller import Candidate
        self.tool.highlight(Candidate("anvandning_yta", 999999, "finns inte"))
        self.assertEqual(self.tool._rubber.numberOfVertices(), 0)


class DialogCase(GuiCase):
    def setUp(self):
        super().setUp()
        self.use_a, self.use_b = self.build_plan()
        self.selected = []

    def open(self, point=(20, 50)):
        candidates = self.controller.candidates_at(QgsPointXY(*point), 0.5)
        dialog = AssignPanel(self.controller, lambda: self.catalog, candidates, self.selected.append)
        self.addCleanup(dialog.deleteLater)
        return dialog

    @staticmethod
    def choose(dialog, entry):
        dialog.entry_combo.setCurrentIndex(dialog.combo_index(entry))

    def add_via(self, dialog, entry, number=None):
        self.choose(dialog, entry)
        if number is not None and dialog.variables._editors:
            dialog.variables._editors[0]["value"].setText(number)
        self.assertTrue(dialog.btn_add.isEnabled(), dialog.variables.problems())
        dialog.btn_add.click()


class AssignPanelTests(DialogCase):
    def test_one_area_hides_the_tabs_and_names_the_area_in_the_heading(self):
        dialog = self.open((20, 50))
        self.assertTrue(dialog.tabs.isHidden())
        self.assertIn("Användningsområde", dialog.heading.text())
        self.assertEqual(self.selected[-1].table, "anvandning_yta")

    def test_several_areas_show_tabs_and_switching_changes_everything_below(self):
        self.draw("egenskap_yta", INSIDE)
        dialog = self.open((20, 20))
        self.assertFalse(dialog.tabs.isHidden())
        self.assertEqual([dialog.tabs.tabText(i) for i in range(dialog.tabs.count())], ["Användning", "Egenskaper"])
        self.assertTrue(dialog.heading.text().startswith("Egenskapsområde"))
        self.assertEqual(dialog.candidate().table, "egenskap_yta")
        self.assertTrue(all(e.layer_name == "egenskap_yta" for e in dialog._entries))
        dialog.tabs.setCurrentIndex(0)
        self.assertEqual(dialog.candidate().table, "anvandning_yta")
        self.assertTrue(all(e.layer_name == "anvandning_yta" for e in dialog._entries))
        self.assertEqual([c.table for c in self.selected], ["egenskap_yta", "anvandning_yta"],
                         "kartan ska följa den valda ytan")

    def test_the_dropdown_lists_the_provisions_for_the_area_and_is_searchable(self):
        dialog = self.open()
        self.assertGreaterEqual(dialog.entry_combo.count(), len(dialog._entries), "posterna plus rubrikerna")
        self.assertTrue(dialog.entry_combo.isEditable())
        self.assertEqual(dialog.entry_combo.lineEdit().text(), "")
        entry = pick(self.catalog, "DP_KM_J2")
        self.assertIn(entry_text(entry), [dialog.entry_combo.itemText(i) for i in range(dialog.entry_combo.count())])

    def test_searching_on_a_word_that_is_not_the_first_word_still_finds_the_provision(self):
        dialog = self.open()
        entry = pick(self.catalog, "DP_KM_J2")  # "J – Industri (Kvartersmark)": sökordet är inte första ordet
        dialog._search_filter.set_search_text("industri")
        texts = [dialog._search_filter.index(i, 0).data() for i in range(dialog._search_filter.rowCount())]
        self.assertIn(entry_text(entry), texts)

    def test_searching_several_words_in_any_order_finds_rows_containing_them_all(self):
        dialog = self.open()
        full = dialog.entry_combo.count()
        dialog._search_filter.set_search_text("kvartersmark industri")  # omvänd ordning mot texten
        self.assertGreater(dialog._search_filter.rowCount(), 0)
        self.assertLess(dialog._search_filter.rowCount(), full, "sökningen begränsar listan")
        texts = [dialog._search_filter.index(i, 0).data() for i in range(dialog._search_filter.rowCount())]
        self.assertTrue(all("industri" in t.lower() and "kvartersmark" in t.lower() for t in texts))

    def test_a_word_matching_nothing_gives_an_empty_result(self):
        dialog = self.open()
        dialog._search_filter.set_search_text("something that matches nothing at all xyz")
        self.assertEqual(dialog._search_filter.rowCount(), 0)

    def test_clearing_the_search_shows_everything_again(self):
        dialog = self.open()
        full = dialog._search_filter.rowCount()
        dialog._search_filter.set_search_text("industri")
        self.assertLess(dialog._search_filter.rowCount(), full)
        dialog._search_filter.set_search_text("")
        self.assertEqual(dialog._search_filter.rowCount(), full)

    def test_headings_never_show_up_as_search_results(self):
        dialog = self.open()
        dialog._search_filter.set_search_text("kvartersmark")  # ordet finns även i rubrikerna
        for row in range(dialog._search_filter.rowCount()):
            index = dialog._search_filter.index(row, 0)
            self.assertTrue(index.flags() & Qt.ItemFlag.ItemIsSelectable, index.data())

    def test_typing_drives_the_search_filter(self):
        dialog = self.open()
        dialog.entry_combo.lineEdit().setText("industri")
        dialog.entry_combo.lineEdit().textEdited.emit("industri")
        self.assertGreater(dialog._search_filter.rowCount(), 0)
        self.assertLess(dialog._search_filter.rowCount(), dialog.entry_combo.count())

    def test_the_search_popup_is_wide_enough_for_long_texts(self):
        from rita_detaljplan.gui.assign_panel import POPUP_WIDTH
        dialog = self.open()
        self.assertGreaterEqual(dialog.entry_combo.view().minimumWidth(), POPUP_WIDTH)
        self.assertGreaterEqual(dialog.entry_combo.completer().popup().minimumWidth(), POPUP_WIDTH)
        self.assertGreaterEqual(dialog.entry_combo.maxVisibleItems(), 20)

    def test_the_list_is_as_high_as_its_rows_so_that_nothing_has_to_be_scrolled(self):
        dialog = self.open((20, 50))
        dialog.resize(dialog.minimumWidth(), 900)
        dialog.show()
        pump()
        empty = dialog.rows_list.height()
        for text in ("Marken får inte förses med byggnad. ", "Högsta nockhöjd är 8,0 meter. ", "Endast radhus. "):
            dialog.rows_list.addItem(text * 6)  # långa texter bryts på flera rader
        for _ in range(5):  # höjden går genom flera layouter
            pump()
        self.assertGreater(dialog.rows_list.height(), empty)
        self.assertEqual(dialog.rows_list.verticalScrollBar().maximum(), 0)

    def mark(self, *features):
        from rita_detaljplan.controller import Candidate
        for number, feature in enumerate(features):
            self.controller.select(Candidate("anvandning_yta", feature.id(), ""), add=number > 0)

    def test_a_provision_can_be_given_to_all_the_marked_areas_at_once(self):
        """Önskemål från en användare: många ytor har exakt samma bestämmelser, vilket gav mycket dubbelarbete."""
        self.mark(self.use_a, self.use_b)
        dialog = self.open((20, 50))
        self.assertFalse(dialog.chk_all.isHidden())
        self.assertTrue(dialog.chk_all.isChecked())
        self.assertIn("den andra markerade ytan", dialog.chk_all.text())
        self.add_via(dialog, pick(self.catalog, "DP_KM_J2"))
        rows_a = self.controller.rows_of("anvandning_yta", self.use_a.id())
        rows_b = self.controller.rows_of("anvandning_yta", self.use_b.id())
        self.assertEqual((len(rows_a), len(rows_b)), (1, 1))
        self.assertEqual(rows_a[0]["beteckning"], rows_b[0]["beteckning"], "samma bestämmelse, samma beteckning")
        self.assertIn("2 ytor", dialog.notice.text())
        self.assertEqual(dialog.problems.text(), "")

    def test_the_choice_is_only_offered_when_the_chosen_area_is_one_of_several_marked(self):
        self.mark(self.use_a)
        self.assertTrue(self.open((20, 50)).chk_all.isHidden(), "bara en yta är markerad")
        self.mark(self.use_b)
        self.assertTrue(self.open((20, 50)).chk_all.isHidden(), "den klickade ytan är inte den markerade")
        self.controller.clear_selection()
        self.assertTrue(self.open((20, 50)).chk_all.isHidden(), "inget är markerat")

    def test_unchecking_the_choice_gives_the_provision_to_the_chosen_area_only(self):
        self.mark(self.use_a, self.use_b)
        dialog = self.open((20, 50))
        dialog.chk_all.setChecked(False)
        self.add_via(dialog, pick(self.catalog, "DP_KM_J2"))
        self.assertEqual(len(self.controller.rows_of("anvandning_yta", self.use_a.id())), 1)
        self.assertEqual(self.controller.rows_of("anvandning_yta", self.use_b.id()), [])

    def test_an_area_where_it_does_not_fit_is_reported_and_the_others_still_get_it(self):
        entry = pick(self.catalog, "DP_KM_J2")
        self.controller.add_bestammelse("anvandning_yta", self.use_b.id(), entry, filled(entry))  # har den redan
        self.mark(self.use_a, self.use_b)
        dialog = self.open((20, 50))
        self.add_via(dialog, entry)
        self.assertEqual(len(self.controller.rows_of("anvandning_yta", self.use_a.id())), 1)
        self.assertEqual(len(self.controller.rows_of("anvandning_yta", self.use_b.id())), 1, "ingen dubblett")
        self.assertIn("1 av 2", dialog.problems.text())
        self.assertIn("redan den bestämmelsen", dialog.problems.text())
        self.assertEqual(dialog.rows_list.count(), 1, "listan för den valda ytan har uppdaterats")

    def test_properties_for_the_whole_use_are_offered_on_a_use_and_become_a_property_area(self):
        """Egenskap som uttryckligen gäller hela användningsområdet väljs direkt på användningsytan."""
        from pathlib import Path
        from rita_detaljplan.core import catalog as cat
        self.catalog = cat.Catalog.load(Path(__file__).resolve().parent.parent / "rita_detaljplan" / "data"
                                        / "planbestammelsekatalog.json")
        dialog = self.open((20, 50))
        whole = [e for e in dialog._entries if e.whole_use]
        self.assertEqual(len(whole), 8)
        texts = [dialog.entry_combo.itemText(i) for i in range(dialog.entry_combo.count())]
        self.assertIn("Egenskap för hela användningsområdet", texts)
        self.choose(dialog, whole[0])
        for editor in dialog.variables._editors:
            editor["value"].setText("30")
            if "enhet" in editor and editor["enhet"].currentData() is None:
                editor["enhet"].setCurrentIndex(1)
        self.assertTrue(dialog.btn_add.isEnabled(), dialog.variables.problems())
        dialog.btn_add.click()
        self.assertEqual(dialog.problems.text(), "")
        self.assertIn("egenskapsytor i hela användningsområdet", dialog.notice.text())
        areas = list(self.layers["egenskap_yta"].getFeatures())
        self.assertEqual(len(areas), 1)
        self.assertLessEqual(areas[0].geometry().symDifference(self.use_a.geometry()).area(), 0.01)

    def test_a_property_area_has_no_such_choice(self):
        self.draw("egenskap_yta", INSIDE)
        dialog = self.open((20, 20))
        self.assertEqual(dialog.candidate().table, "egenskap_yta")
        texts = [dialog.entry_combo.itemText(i) for i in range(dialog.entry_combo.count())]
        self.assertNotIn("Egenskap för hela användningsområdet", texts)

    def test_the_digitising_mode_shows_the_interpretation_provisions_straight_away(self):
        from rita_detaljplan.core import settings
        settings.set_show_interpretation(False)
        self.addCleanup(settings.set_show_interpretation, False)
        self.assertFalse(self.open((20, 50)).chk_interpretation.isChecked())
        self.controller.set_digitising(True)
        dialog = self.open((20, 50))
        self.assertTrue(dialog.chk_interpretation.isChecked(), "rutan är ibockad direkt i digitaliseringsläget")

    def with_interpretation(self):
        """En egenskapsyta i dialogen, med hela katalogen (tolkningsbestämmelserna finns i den medföljande)."""
        from pathlib import Path
        from rita_detaljplan.core import catalog as cat, settings
        self.catalog = cat.Catalog.load(Path(__file__).resolve().parent.parent / "rita_detaljplan" / "data"
                                        / "planbestammelsekatalog.json")
        settings.set_show_interpretation(False)
        self.addCleanup(settings.set_show_interpretation, False)
        self.draw("egenskap_yta", INSIDE)

    def test_interpretation_provisions_for_older_plans_are_reached_with_one_checkbox_and_remembered(self):
        """Regression: tolkningsbestämmelserna gick bara att nå via Anpassa formulering… efter att ha valt en bestämmelse."""
        self.with_interpretation()
        dialog = self.open((20, 20))
        self.assertFalse(dialog.chk_interpretation.isChecked())
        self.assertFalse(any(e.tolkning for e in dialog._entries))
        dialog.chk_interpretation.setChecked(True)
        shown = [e for e in dialog._entries if e.tolkning]
        self.assertGreater(len(shown), 20, "tolkningsbestämmelserna för egenskapsytor visas direkt i rullistan")
        self.assertTrue(all(e.layer_name == "egenskap_yta" for e in dialog._entries))
        self.assertIn("tolkning", [dialog.entry_combo.itemText(i) for i in range(dialog.entry_combo.count())
                                   if dialog.entry_combo.itemData(i) == shown[0].id][0])
        again = self.open((20, 20))
        self.assertTrue(again.chk_interpretation.isChecked(), "valet kommer ihåg till nästa gång")
        self.assertTrue(any(e.tolkning for e in again._entries))
        dialog.chk_interpretation.setChecked(False)
        self.assertFalse(any(e.tolkning for e in dialog._entries))

    def test_an_interpretation_provision_can_be_assigned_straight_from_the_dropdown(self):
        self.with_interpretation()
        dialog = self.open((20, 20))
        dialog.chk_interpretation.setChecked(True)
        entry = next(e for e in dialog._entries if e.tolkning and e.variables and e.label_variables)
        self.choose(dialog, entry)
        self.assertFalse(dialog.btn_add.isEnabled(), "värden och beteckning saknas än")
        dialog.variables._label_edit.setText("tolk")
        for editor in dialog.variables._editors:
            editor["value"].setText("5" if editor["variable"].datatype == "decimaltal" else "text")
            if "enhet" in editor and editor["enhet"].currentData() is None:
                editor["enhet"].setCurrentIndex(1)
        self.assertTrue(dialog.btn_add.isEnabled(), dialog.variables.problems())
        dialog.btn_add.click()
        self.assertEqual(dialog.problems.text(), "")
        self.assertEqual(dialog.rows_list.count(), 1)

    def test_provisions_already_used_in_the_plan_can_be_added_again_with_the_same_label(self):
        first = self.open((20, 50))
        entry = pick(self.catalog, layer="anvandning_yta", contains="Motorsport")
        self.add_via(first, entry)
        label = self.controller.rows_of("anvandning_yta", self.use_a.id())[0]["beteckning"]
        other = self.open((80, 50))
        self.assertEqual([b.text() for b in other.used_buttons], [f"+ {label}"])
        self.assertIn("Motorsport", other.used_buttons[0].toolTip())
        other.used_buttons[0].click()
        self.assertEqual(other.problems.text(), "")
        rows_b = self.controller.rows_of("anvandning_yta", self.use_b.id())
        self.assertEqual([r["beteckning"] for r in rows_b], [label])
        self.assertEqual(other.rows_list.count(), 1)
        self.assertEqual(other.used_buttons, [], "redan tillagd: finns inte kvar att välja")
        self.assertTrue(other.used_box.isHidden())

    def test_the_used_list_only_offers_provisions_for_the_same_kind_of_area(self):
        first = self.open((20, 50))
        self.add_via(first, pick(self.catalog, "DP_KM_J2"))
        self.draw("egenskap_yta", INSIDE)
        prop_dialog = self.open((20, 20))
        self.assertEqual(prop_dialog.candidate().table, "egenskap_yta")
        self.assertEqual(prop_dialog.used_buttons, [], "användningar erbjuds inte till en egenskapsyta")

    def test_add_is_disabled_until_a_provision_is_chosen_and_its_values_are_valid(self):
        dialog = self.open((20, 50))
        self.assertFalse(dialog.btn_add.isEnabled())
        entry = pick(self.catalog, "DP_KM_J2")
        self.choose(dialog, entry)
        self.assertTrue(dialog.btn_add.isEnabled())

        self.draw("egenskap_yta", INSIDE)
        prop_dialog = self.open((20, 20))
        self.choose(prop_dialog, pick(self.catalog, layer="egenskap_yta", contains="byggnadsarea"))
        self.assertFalse(prop_dialog.btn_add.isEnabled(), "värdet saknas")
        prop_dialog.variables._editors[0]["value"].setText("30")
        self.assertTrue(prop_dialog.btn_add.isEnabled())

    def test_adding_a_provision_lists_it_and_updates_the_area_title(self):
        dialog = self.open((20, 50))
        self.add_via(dialog, pick(self.catalog, "DP_KM_J2"))
        self.assertEqual(dialog.rows_list.count(), 1)
        self.assertIn("Industri", dialog.rows_list.item(0).text())
        self.assertIn("· J ·", dialog.heading.text())
        self.assertEqual(dialog.entry_combo.lineEdit().text(), "", "rullistan är redo för nästa bestämmelse")
        self.assertEqual(dialog.problems.text(), "")

    def test_an_area_can_get_several_provisions(self):
        dialog = self.open((20, 50))
        self.add_via(dialog, pick(self.catalog, "DP_KM_J2"))
        other = next(e for e in dialog._entries if e.label_base == "B")
        self.add_via(dialog, other)
        self.assertEqual(dialog.rows_list.count(), 2)
        self.assertEqual(self.layers["anvandning_yta"].getFeature(self.use_a.id())["beteckning"], "JB")

    def test_a_used_up_form_narrows_the_dropdown(self):
        dialog = self.open((20, 50))
        self.assertGreater(len({e.anvandningsform for e in dialog._entries}), 1)
        self.add_via(dialog, pick(self.catalog, "DP_KM_J2"))
        self.assertEqual({e.anvandningsform for e in dialog._entries}, {"Kvartersmark"},
                         "en användningsyta kan inte vara både kvartersmark och allmän plats")

    def test_adding_the_same_provision_twice_shows_the_reason(self):
        dialog = self.open((20, 50))
        entry = pick(self.catalog, "DP_KM_J2")
        self.add_via(dialog, entry)
        self.choose(dialog, entry)
        dialog.btn_add.click()
        self.assertIn("redan den bestämmelsen", dialog.problems.text())
        self.assertEqual(dialog.rows_list.count(), 1)

    def test_removing_a_provision(self):
        dialog = self.open((20, 50))
        self.add_via(dialog, pick(self.catalog, "DP_KM_J2"))
        self.assertFalse(dialog.btn_remove.isEnabled())
        dialog.rows_list.setCurrentRow(0)
        self.assertTrue(dialog.btn_remove.isEnabled())
        dialog.btn_remove.click()
        self.assertEqual(dialog.rows_list.count(), 0)
        self.assertIn("saknar bestämmelse", dialog.heading.text())

    def test_the_quality_button_is_only_enabled_with_a_selected_provision(self):
        dialog = self.open((20, 50))
        self.add_via(dialog, pick(self.catalog, "DP_KM_J2"))
        self.assertFalse(dialog.act_quality.isEnabled())
        dialog.rows_list.setCurrentRow(0)
        self.assertTrue(dialog.act_quality.isEnabled())

    def test_the_quality_button_opens_the_quality_dialog_for_the_selected_provision(self):
        from rita_detaljplan.gui.quality_panel import QualityDialog
        dialog = self.open((20, 50))
        self.add_via(dialog, pick(self.catalog, "DP_KM_J2"))
        dialog.rows_list.setCurrentRow(0)
        row_fid = dialog.rows_list.item(0).data(Qt.ItemDataRole.UserRole)
        fake = mock.Mock(spec=QualityDialog)
        fake.exec.return_value = True
        with mock.patch("rita_detaljplan.gui.assign_panel.QualityDialog", return_value=fake) as cls:
            dialog.act_quality.trigger()
        cls.assert_called_once_with(row_fid, self.controller, dialog)
        fake.exec.assert_called_once()

    def test_saving_a_provisions_quality_description_through_the_real_dialog(self):
        dialog = self.open((20, 50))
        self.add_via(dialog, pick(self.catalog, "DP_KM_J2"))
        row_fid = dialog.rows_list.item(0).data(Qt.ItemDataRole.UserRole)
        from rita_detaljplan.gui.quality_panel import QualityDialog
        quality_dialog = QualityDialog(row_fid, self.controller, dialog)
        self.addCleanup(quality_dialog.deleteLater)
        # komplett/god är förvalt (se model._kvalitet): byt till något annat för att verkligen pröva sparandet.
        self.assertEqual(quality_dialog.panel.digitaliseringsniva.currentData(), "komplett")
        quality_dialog.panel.digitaliseringsniva.setCurrentIndex(
            quality_dialog.panel.digitaliseringsniva.findData("ej komplett"))
        quality_dialog.panel.anvandbarhet.setCurrentIndex(quality_dialog.panel.anvandbarhet.findData("låg"))
        quality_dialog.accept()
        quality = self.controller.bestammelse_quality(row_fid)
        self.assertEqual((quality["digitaliseringsniva"], quality["anvandbarhet"]), ("ej komplett", "låg"))

    def test_the_regulates_button_is_only_enabled_for_property_provisions(self):
        # reglerarDetaljplan (se RegulatesPlanDialog) gäller bara egenskapsbestämmelser, inte
        # användningsbestämmelser (se _update_state).
        dialog = self.open((20, 50))
        self.add_via(dialog, pick(self.catalog, "DP_KM_J2"))
        dialog.rows_list.setCurrentRow(0)
        self.assertFalse(dialog.act_regulates.isEnabled(), "det här är en användningsbestämmelse")

    def test_the_regulates_button_opens_the_regulates_dialog_for_a_property_provision(self):
        from rita_detaljplan.gui.regulates_dialog import RegulatesPlanDialog
        self.draw("egenskap_yta", INSIDE)
        dialog = self.open((20, 20))
        self.add_via(dialog, pick(self.catalog, layer="egenskap_yta", contains="byggnadsarea"), "30")
        dialog.rows_list.setCurrentRow(0)
        self.assertTrue(dialog.act_regulates.isEnabled())
        row_fid = dialog.rows_list.item(0).data(Qt.ItemDataRole.UserRole)
        fake = mock.Mock(spec=RegulatesPlanDialog)
        fake.exec.return_value = True
        with mock.patch("rita_detaljplan.gui.assign_panel.RegulatesPlanDialog", return_value=fake) as cls:
            dialog.act_regulates.trigger()
        cls.assert_called_once_with(row_fid, self.controller, dialog)
        fake.exec.assert_called_once()

    def test_saving_which_plan_a_property_regulates_through_the_real_dialog(self):
        from qgis.core import QgsGeometry, QgsProject, QgsVectorLayerUtils
        from rita_detaljplan.core.project import create_plan_project, load_plan, plan_groups
        from rita_detaljplan.gui.regulates_dialog import RegulatesPlanDialog
        self.draw("egenskap_yta", INSIDE)
        dialog = self.open((20, 20))
        self.add_via(dialog, pick(self.catalog, layer="egenskap_yta", contains="byggnadsarea"), "30")
        row_fid = dialog.rows_list.item(0).data(Qt.ItemDataRole.UserRole)
        other_gpkg, _ = create_plan_project(self.dir, "annan_plan", "Eskilstuna", "0482", 3006)
        other_layers = load_plan(other_gpkg, QgsProject.instance())  # blir aktiv
        other_plan = other_layers["detaljplan"]
        self.assertTrue(other_plan.startEditing())
        feature = QgsVectorLayerUtils.createFeature(other_plan)
        feature.setGeometry(QgsGeometry.fromWkt(PLAN))
        self.assertTrue(other_plan.addFeature(feature))  # annars har annan_plan ingen identitet att visa/välja
        original = next(g for g in plan_groups(self.controller.project) if g.name() == "plan")
        self.controller.activate_plan(original)  # byt tillbaka: dialogen gäller den ursprungliga planen
        regulates_dialog = RegulatesPlanDialog(row_fid, self.controller, dialog)
        self.addCleanup(regulates_dialog.deleteLater)
        index = regulates_dialog.combo.findText("annan_plan")
        self.assertGreaterEqual(index, 0, "den andra laddade planen listas")
        regulates_dialog.combo.setCurrentIndex(index)
        regulates_dialog.accept()
        identity = regulates_dialog.combo.itemData(index)
        self.assertEqual(self.controller.bestammelse_regulates_plan(row_fid), identity)

    def test_the_regulates_dialog_rejects_text_that_is_not_a_uuid(self):
        from rita_detaljplan.gui.regulates_dialog import RegulatesPlanDialog
        self.draw("egenskap_yta", INSIDE)
        dialog = self.open((20, 20))
        self.add_via(dialog, pick(self.catalog, layer="egenskap_yta", contains="byggnadsarea"), "30")
        row_fid = dialog.rows_list.item(0).data(Qt.ItemDataRole.UserRole)
        regulates_dialog = RegulatesPlanDialog(row_fid, self.controller, dialog)
        self.addCleanup(regulates_dialog.deleteLater)
        save = regulates_dialog.buttons.button(regulates_dialog.buttons.StandardButton.Save)
        self.assertTrue(save.isEnabled(), "tomt är giltigt (ingen koppling)")
        regulates_dialog.combo.setEditText("inte-ett-uuid")
        self.assertFalse(save.isEnabled())
        self.assertNotEqual(regulates_dialog.error.text(), "")
        regulates_dialog.combo.setEditText("0f0e0d0c-0b0a-4090-8080-070605040302")
        self.assertTrue(save.isEnabled())

    def test_editing_a_provision_through_the_full_dialog(self):
        dialog = self.open((20, 50))
        self.add_via(dialog, pick(self.catalog, "DP_KM_J2"))
        new = pick(self.catalog, "DP_KM_R2_Motorsport")
        fake = mock.Mock()
        fake.exec.return_value = True
        fake.selected_entry.return_value = new
        fake.values.return_value = filled(new)
        fake.custom_formulation.return_value = None
        dialog.rows_list.setCurrentRow(0)
        with mock.patch("rita_detaljplan.gui.assign_panel.BestammelseDialog", return_value=fake) as cls:
            dialog.btn_edit.click()
        self.assertEqual(cls.call_args.args[1], "anvandning_yta", "dialogen begränsas till ytans lager")
        self.assertEqual(cls.call_args.args[2].kod, "DP_KM_J2", "förifylld med nuvarande bestämmelse")
        self.assertEqual(dialog.rows_list.count(), 1)
        self.assertIn("Motorsportbana", dialog.rows_list.item(0).text())
        row = assignments.rows_of_area(self.controller.project, "anvandning_yta", self.use_a.id())[0]
        self.assertIsNone(row["motiv"], "motivet skrivs under Planens uppgifter, inte i dialogen")

    def test_the_details_button_adds_with_a_custom_formulation(self):
        self.draw("egenskap_yta", INSIDE)
        dialog = self.open((20, 20))
        entry = pick(self.catalog, layer="egenskap_yta", contains="byggnadsarea")
        self.choose(dialog, entry)
        dialog.variables._editors[0]["value"].setText("30")
        fake = mock.Mock()
        fake.exec.return_value = True
        fake.selected_entry.return_value = entry
        fake.values.return_value = filled(entry, "30")
        fake.custom_formulation.return_value = "Byggnadsarean är högst [utnyttjandegrad:decimaltal] % av tomten."
        with mock.patch("rita_detaljplan.gui.assign_panel.BestammelseDialog", return_value=fake) as cls:
            dialog.btn_details.click()
        self.assertEqual(cls.call_args.args[3][0].value, "30", "värdena förs över till den fullständiga dialogen")
        row = assignments.rows_of_area(self.controller.project, "egenskap_yta", self.controller.candidates_at(
            QgsPointXY(20, 20), 0.5)[0].fid)[0]
        self.assertEqual((row["motiv"], row["avviker"]), (None, 1))

    def test_the_details_button_is_always_active_and_opens_the_full_dialog_without_a_chosen_provision(self):
        """Önskemål: slippa välja en bestämmelse först bara för att kunna öppna den fullständiga dialogen."""
        self.draw("egenskap_yta", INSIDE)
        dialog = self.open((20, 20))
        self.assertTrue(dialog.btn_details.isEnabled())
        entry = pick(self.catalog, layer="egenskap_yta", contains="byggnadsarea")
        fake = mock.Mock()
        fake.exec.return_value = True
        fake.selected_entry.return_value = entry
        fake.values.return_value = filled(entry, "30")
        fake.custom_formulation.return_value = None
        fake.label.return_value = None
        dialog.chk_interpretation.setChecked(True)
        with mock.patch("rita_detaljplan.gui.assign_panel.BestammelseDialog", return_value=fake) as cls:
            dialog.btn_details.click()
        self.assertIsNone(cls.call_args.args[2], "ingen bestämmelse förvald")
        self.assertIsNone(cls.call_args.args[3])
        fake.chk_interp.setChecked.assert_called_with(True)
        self.assertEqual(dialog.problems.text(), "")
        self.assertEqual(dialog.rows_list.count(), 1, "bestämmelsen som valdes i den fullständiga dialogen lades till")

    def test_technical_installations_have_no_custom_formulation_button(self):
        dialog = self.open((20, 50))
        self.choose(dialog, pick(self.catalog, "DP_KM_E2"))
        self.assertFalse(dialog.btn_details.isEnabled())
        self.assertTrue(dialog.btn_add.isEnabled())

    def test_editing_a_provision_missing_from_the_catalog_explains_it(self):
        dialog = self.open((20, 50))
        self.add_via(dialog, pick(self.catalog, "DP_KM_J2"))
        dialog.catalog_provider = lambda: __import__("rita_detaljplan.core.catalog", fromlist=["x"]).Catalog(
            1, "x", "2020-01-01", [])
        dialog.rows_list.setCurrentRow(0)
        dialog.btn_edit.click()
        self.assertIn("Uppdatera katalogen", dialog.problems.text())

    def test_a_property_only_offers_provisions_matching_the_use_beneath(self):
        self.controller.add_bestammelse("anvandning_yta", self.use_a.id(), pick(self.catalog, "DP_KM_J2"),
                                        filled(pick(self.catalog, "DP_KM_J2")))
        self.draw("egenskap_yta", INSIDE)
        dialog = self.open((20, 20))
        self.assertLessEqual({e.anvandningsform for e in dialog._entries}, {"Kvartersmark", "Planområdet"})

    def test_a_line_only_offers_line_provisions(self):
        self.draw("egenskap_linje", LINE_INSIDE)
        dialog = self.open((20.1, 40))
        self.assertEqual(dialog.candidate().table, "egenskap_linje")
        self.assertTrue(all(e.layer_name == "egenskap_linje" for e in dialog._entries))


class PluginTests(GuiCase):
    def setUp(self):
        super().setUp()
        # importrapporten är en modal dialog: i testerna visas den inte, men vad den fick kan kontrolleras
        report = mock.patch("rita_detaljplan.plugin.ImportReportDialog")
        self.report_dialog = report.start()
        self.addCleanup(report.stop)
        self.plugin = rita_detaljplan.classFactory(self.iface)
        self.plugin.initGui()
        self.addCleanup(self.plugin.unload)

    def test_menu_and_toolbar_are_created_and_there_is_no_palette_dock(self):
        texts = [a.text() for a in self.plugin.actions]
        for expected in ("Ny detaljplan…", "Öppna detaljplan (GeoPackage)…", "Byt aktiv plan…", "Stäng aktiv plan",
                         "Rita Detaljplan", "Ritverktyg", "Uppdatera planbestämmelsekatalogen…"):
            self.assertIn(expected, texts)
        self.assertFalse(any("palett" in t.lower() for t in texts))
        self.iface.addToolBar.assert_called_once()
        self.assertIs(self.iface.addToolBar.call_args.args[0], self.plugin.toolbar)
        self.assertFalse(hasattr(self.plugin, "dock"))
        self.assertFalse(hasattr(self.plugin, "command_dock"))
        self.assertIs(self.plugin.toolbar.controller, self.plugin.controller)

    def test_the_menu_shows_and_hides_the_drawing_tools(self):
        toggle = next(a for a in self.plugin.actions if a.text() == "Ritverktyg")
        self.assertIs(toggle, self.plugin.toolbar.edit_bar.act_visible)

    def test_the_menu_opens_the_ngp_settings_dialog(self):
        self.assertIn("Inställning anslutning NGP…", [a.text() for a in self.plugin.actions])
        with mock.patch("rita_detaljplan.plugin.SettingsDialog") as dialog_cls:  # inte den riktiga: den är modal
            self.plugin.open_settings()
        dialog_cls.assert_called_once()
        dialog_cls.return_value.exec.assert_called_once()

    def test_the_menu_opens_the_about_dialog_and_the_toolbar_has_no_about_button(self):
        self.assertIn("Om Rita Detaljplan…", [a.text() for a in self.plugin.actions])
        with mock.patch("rita_detaljplan.plugin.AboutDialog") as dialog_cls:  # inte den riktiga: den är modal
            self.plugin.open_about()
        dialog_cls.return_value.exec.assert_called_once()
        self.assertFalse(hasattr(self.plugin.toolbar, "act_about"))

    def test_unload_removes_everything_and_stops_the_controller(self):
        self.plugin.unload()
        self.assertEqual(self.plugin.actions, [])
        self.assertIsNone(self.plugin.controller)
        self.assertIsNone(self.plugin.toolbar)
        self.assertEqual(self.iface.removePluginMenu.call_count, self.iface.addPluginToMenu.call_count)

    def test_the_first_plan_area_opens_the_form_for_the_plans_details(self):
        self.plugin.controller.start_editing()
        with mock.patch("rita_detaljplan.plugin.PlanInfoDialog") as dialog_cls:
            self.draw("detaljplan", PLAN)
        dialog_cls.assert_called_once()
        dialog_cls.return_value.exec.assert_called_once()

    def test_the_plan_details_need_a_plan_area(self):
        with mock.patch("rita_detaljplan.plugin.PlanInfoDialog") as dialog_cls:
            self.plugin.open_plan_info()
        dialog_cls.assert_not_called()
        self.assertTrue(any('Rita planområdet' in c.args[1] for c in self.iface.messageBar().pushMessage.call_args_list))

    def test_the_plugin_adds_no_separate_toolbar_icon_since_the_icon_lives_in_the_toolbar(self):
        self.iface.addToolBarIcon.assert_not_called()

    def test_new_plan_creates_the_project_and_points_the_user_to_the_pencil(self):
        from rita_detaljplan.gui.new_plan_dialog import NewPlanValues
        values = NewPlanValues(self.dir / "ny", "ny_plan", "Eskilstuna", "0482", 3006)
        with mock.patch("rita_detaljplan.plugin.NewPlanDialog") as dialog_cls:
            dialog_cls.return_value.exec.return_value = True
            dialog_cls.return_value.values.return_value = values
            self.plugin.new_plan()
        self.assertTrue((self.dir / "ny" / "ny_plan.gpkg").exists())
        self.assertTrue(any("pennan" in c.args[1] for c in self.iface.messageBar().pushMessage.call_args_list))

    def test_new_plan_adopts_a_never_saved_project_as_its_own_file(self):
        # ett tomt (osparat) QGIS-projekt, möjligen med en grundkarta – annars skulle bara planens tomma
        # "fröprojekt" (create_plan_project) hamna på disk medan den riktiga, öppna kartan förblir osparad.
        from qgis.core import QgsProject, QgsVectorLayer
        from rita_detaljplan.gui.new_plan_dialog import NewPlanValues
        self.assertEqual(QgsProject.instance().fileName(), "", "motsvarar ett nystartat, osparat QGIS-projekt")
        basemap = QgsVectorLayer("Point?crs=EPSG:3006", "grundkarta", "memory")
        QgsProject.instance().addMapLayer(basemap)
        values = NewPlanValues(self.dir / "ny", "ny_plan", "Eskilstuna", "0482", 3006)
        with mock.patch("rita_detaljplan.plugin.NewPlanDialog") as dialog_cls:
            dialog_cls.return_value.exec.return_value = True
            dialog_cls.return_value.values.return_value = values
            self.plugin.new_plan()
        qgz = self.dir / "ny" / "ny_plan.qgz"
        self.assertEqual(Path(QgsProject.instance().fileName()), qgz, "det öppna projektet är nu den nya filen")
        reloaded = QgsProject()
        self.assertTrue(reloaded.read(str(qgz)))
        self.assertIn(basemap.name(), [layer.name() for layer in reloaded.mapLayers().values()],
                     "grundkartan sparades med")
        self.assertTrue(any("sparade" in c.args[1] for c in self.iface.messageBar().pushMessage.call_args_list))

    def test_new_plan_does_not_silently_overwrite_an_already_saved_project(self):
        from qgis.core import QgsProject
        from rita_detaljplan.gui.new_plan_dialog import NewPlanValues
        existing = self.dir / "existing.qgz"
        QgsProject.instance().setFileName(str(existing))
        values = NewPlanValues(self.dir / "ny", "ny_plan", "Eskilstuna", "0482", 3006)
        with mock.patch("rita_detaljplan.plugin.NewPlanDialog") as dialog_cls:
            dialog_cls.return_value.exec.return_value = True
            dialog_cls.return_value.values.return_value = values
            self.plugin.new_plan()
        self.assertEqual(Path(QgsProject.instance().fileName()), existing)
        self.assertFalse(existing.exists(), "inget skrevs förutom planens egen, separata fil")

    def test_new_plan_keeps_other_layers_and_plans_but_makes_the_new_one_active(self):
        # en grundkarta (eller vad som helst annat), och en tidigare laddad plan, ska inte försvinna när en ny plan
        # skapas – flera planer kan vara laddade samtidigt (se core.project.plan_groups) – men den nya planen blir
        # den aktiva (pluginets verktyg jobbar bara mot den, se core.project.find_layer/activate_plan_group).
        from qgis.core import QgsProject, QgsVectorLayer
        from rita_detaljplan.core.project import find_plan_group
        from rita_detaljplan.gui.new_plan_dialog import NewPlanValues
        basemap = QgsVectorLayer("Point?crs=EPSG:3006", "grundkarta", "memory")
        QgsProject.instance().addMapLayer(basemap)
        old_plan_layer_id = self.layers["detaljplan"].id()
        values = NewPlanValues(self.dir / "ny", "ny_plan", "Eskilstuna", "0482", 3006)
        with mock.patch("rita_detaljplan.plugin.NewPlanDialog") as dialog_cls:
            dialog_cls.return_value.exec.return_value = True
            dialog_cls.return_value.values.return_value = values
            self.plugin.new_plan()
        self.iface.addProject.assert_not_called()
        layers = QgsProject.instance().mapLayers()
        self.assertIn(basemap.id(), layers, "grundkartan ligger kvar")
        self.assertIn(old_plan_layer_id, layers, "den gamla planen ligger kvar laddad")
        self.assertTrue(any("ny_plan.gpkg" in layer.source() for layer in layers.values()),
                        "den nya planens lager har lagts till")
        self.assertEqual(find_plan_group(QgsProject.instance()).name(), "ny_plan",
                         "den nya planen är den aktiva")
        self.assertIn("ny_plan.gpkg", self.plugin.controller.layer("detaljplan").source(),
                      "den aktiva planens detaljplan-lager kommer från den nya planen")

    def test_new_plan_reports_an_existing_plan(self):
        from rita_detaljplan.gui.new_plan_dialog import NewPlanValues
        (self.dir / "ny").mkdir()
        (self.dir / "ny" / "dp.gpkg").write_bytes(b"")
        values = NewPlanValues(self.dir / "ny", "dp", "X", "0001", 3006)
        with mock.patch("rita_detaljplan.plugin.NewPlanDialog") as dialog_cls:
            dialog_cls.return_value.exec.return_value = True
            dialog_cls.return_value.values.return_value = values
            self.plugin.new_plan()
        self.assertEqual(len(self.criticals()), 1)
        self.iface.addProject.assert_not_called()

    def test_opening_a_plan_keeps_other_layers_and_plans_but_makes_the_new_one_active(self):
        # samma som Ny detaljplan (se test_new_plan_keeps_other_layers_and_plans_but_makes_the_new_one_active
        # ovan): flera planer kan vara laddade samtidigt, den senast öppnade blir aktiv.
        from qgis.core import QgsProject, QgsVectorLayer
        from rita_detaljplan.core.project import create_plan_project, find_plan_group
        basemap = QgsVectorLayer("Point?crs=EPSG:3006", "grundkarta", "memory")
        QgsProject.instance().addMapLayer(basemap)
        old_plan_layer_id = self.layers["detaljplan"].id()
        other_gpkg, _ = create_plan_project(self.dir, "annan_plan", "Eskilstuna", "0482", 3006)
        with mock.patch("rita_detaljplan.plugin.QFileDialog") as dialog_cls:
            dialog_cls.getOpenFileName.return_value = (str(other_gpkg), "")
            self.plugin.open_plan_file()
        self.iface.addProject.assert_not_called()
        layers = QgsProject.instance().mapLayers()
        self.assertIn(basemap.id(), layers, "grundkartan ligger kvar")
        self.assertIn(old_plan_layer_id, layers, "den gamla planen ligger kvar laddad")
        self.assertTrue(any("annan_plan.gpkg" in layer.source() for layer in layers.values()),
                        "den nya planens lager har lagts till")
        self.assertEqual(find_plan_group(QgsProject.instance()).name(), "annan_plan", "den nya planen är den aktiva")

    def test_one_click_on_open_shows_the_menu_with_the_recent_plans(self):
        from qgis.PyQt.QtCore import QTimer
        from qgis.PyQt.QtTest import QTest
        toolbar = self.plugin.toolbar
        button = toolbar.groups.button_for(toolbar.act_open)
        seen = []

        def look():
            seen.append((button.menu().isVisible(), [action.text() for action in button.menu().actions()]))
            button.menu().close()

        QTimer.singleShot(200, look)
        QTest.mouseClick(button, Qt.MouseButton.LeftButton)
        self.assertTrue(seen[0][0])
        self.assertIn("Öppna fil…", seen[0][1])

    def test_the_open_plan_is_first_among_the_recent_plans(self):
        from qgis.core import QgsProject
        self.plugin.recent = RecentPlans(f"rita_test/{os.getpid()}")
        self.plugin.recent.clear()
        self.plugin.toolbar.refresh()
        self.plugin.toolbar.plan_changed.emit()
        plan, = self.plugin.recent.plans()
        self.assertEqual(Path(plan.path).resolve(), Path(self.plugin.controller.plan_file()).resolve())
        self.assertEqual(plan.project, QgsProject.instance().fileName())

    def test_choosing_a_recent_plan_opens_it_and_choosing_an_open_one_only_activates_it(self):
        from qgis.core import QgsProject
        from rita_detaljplan.core.project import create_plan_project, find_plan_group, plan_groups
        from rita_detaljplan.core.recent_plans import RecentPlan
        self.plugin.recent = RecentPlans(f"rita_test/{os.getpid()}")
        self.plugin.recent.clear()
        self.plugin.remember_plan()
        first, = self.plugin.recent.plans()
        other_gpkg, _ = create_plan_project(self.dir, "annan_plan", "Eskilstuna", "0482", 3006)
        self.plugin.open_recent(RecentPlan("annan_plan", path=str(other_gpkg)))
        project = QgsProject.instance()
        self.assertEqual(find_plan_group(project).name(), "annan_plan")
        self.assertEqual(len(plan_groups(project)), 2)
        self.plugin.open_recent(first)
        self.assertEqual(len(plan_groups(project)), 2, "planen laddas inte en gång till")
        self.assertNotEqual(find_plan_group(project).name(), "annan_plan")
        self.assertEqual(self.plugin.recent.plans()[0].path, first.path)
        self.iface.addProject.assert_not_called()

    def test_a_recent_plan_brings_its_project_when_the_map_is_empty(self):
        from qgis.core import QgsProject
        from rita_detaljplan.core.project import create_plan_project, find_plan_group
        from rita_detaljplan.core.recent_plans import RecentPlan
        gpkg, qgz = create_plan_project(self.dir, "annan_plan", "Eskilstuna", "0482", 3006)
        project = QgsProject.instance()
        project.clear()
        project.setDirty(False)
        self.iface.addProject.side_effect = project.read
        self.plugin.open_recent(RecentPlan("annan_plan", path=str(gpkg), project=str(qgz)))
        self.iface.addProject.assert_called_once_with(str(qgz))
        self.assertIsNotNone(find_plan_group(project))

    def test_starting_to_edit_with_several_plans_loaded_asks_which_one_and_activates_it(self):
        # pennan frågar bara om fler än en plan är laddad (se PlanToolBar._choose_plan_to_edit); annars (vanliga
        # fallet) startar redigeringen direkt som förut.
        from qgis.core import QgsProject
        from rita_detaljplan.core.project import create_plan_project, find_plan_group, load_plan
        old_plan_layer_id = self.layers["detaljplan"].id()
        other_gpkg, _ = create_plan_project(self.dir, "annan_plan", "Eskilstuna", "0482", 3006)
        load_plan(other_gpkg, QgsProject.instance())  # blir aktiv: den förstnämnda planen är nu inaktiv
        self.assertEqual(find_plan_group(QgsProject.instance()).name(), "annan_plan")
        self.assertFalse(self.plugin.controller.editing, "den valda planens redigering har inte startat än")
        with mock.patch("rita_detaljplan.gui.plan_toolbar.QMenu") as menu_cls:
            actions = [object(), object()]
            menu_cls.return_value.addAction.side_effect = actions
            # ny plan läggs till överst i lagerpanelen (insertGroup(0, ...)): "annan_plan" blir alltså groups[0]
            # och den ursprungliga "plan" groups[1] – se PlanToolBar._choose_plan_to_edit.
            menu_cls.return_value.exec.return_value = actions[1]  # den ursprungliga planen
            self.plugin.toolbar.start()
        self.assertEqual(find_plan_group(QgsProject.instance()).name(), "plan", "bytte tillbaka till den valda")
        self.assertEqual(self.plugin.controller.layer("detaljplan").id(), old_plan_layer_id)
        self.assertTrue(self.plugin.controller.editing, "redigeringen startade på den valda planen")

    def test_cancelling_the_plan_chooser_does_not_start_editing(self):
        from qgis.core import QgsProject
        from rita_detaljplan.core.project import create_plan_project, load_plan
        other_gpkg, _ = create_plan_project(self.dir, "annan_plan", "Eskilstuna", "0482", 3006)
        load_plan(other_gpkg, QgsProject.instance())
        with mock.patch("rita_detaljplan.gui.plan_toolbar.QMenu") as menu_cls:
            menu_cls.return_value.addAction.side_effect = [object(), object()]
            menu_cls.return_value.exec.return_value = None  # avbröt menyn
            self.plugin.toolbar.start()
        self.assertFalse(self.plugin.controller.editing)

    def test_switch_plan_delegates_to_the_toolbar(self):
        with mock.patch.object(self.plugin.toolbar, "switch_plan") as switch_plan:
            self.plugin.switch_plan()
        switch_plan.assert_called_once()

    def test_closing_the_active_plan_removes_it_and_activates_a_remaining_one(self):
        from qgis.core import QgsProject
        from rita_detaljplan.core.project import create_plan_project, find_plan_group, load_plan
        original_plan_layer_id = self.layers["detaljplan"].id()
        other_gpkg, _ = create_plan_project(self.dir, "annan_plan", "Eskilstuna", "0482", 3006)
        other_layers = load_plan(other_gpkg, QgsProject.instance())  # blir aktiv
        other_plan_layer_id = other_layers["detaljplan"].id()  # läs innan close_plan: lagret kan då redan vara borta
        self.plugin.close_plan()
        layers = QgsProject.instance().mapLayers()
        self.assertNotIn(other_plan_layer_id, layers, "den stängda (aktiva) planen är borta")
        self.assertIn(original_plan_layer_id, layers, "den ursprungliga planen ligger kvar")
        self.assertEqual(find_plan_group(QgsProject.instance()).name(), "plan", "den kvarvarande planen är aktiv")

    def test_closing_the_only_plan_leaves_the_project_empty(self):
        from qgis.core import QgsProject
        self.plugin.close_plan()
        self.assertEqual(QgsProject.instance().mapLayers(), {})

    def test_closing_with_no_plan_loaded_warns_instead_of_crashing(self):
        self.plugin.close_plan()  # tar bort den (enda) planen
        self.plugin.close_plan()  # ingen plan kvar: ska bara varna, inte krascha
        self.assertTrue(any("Ingen plan" in c.args[1] for c in self.iface.messageBar().pushMessage.call_args_list))

    def test_closing_a_plan_with_unsaved_edits_asks_to_save_first_and_can_be_cancelled(self):
        from qgis.core import QgsProject
        from qgis.PyQt.QtWidgets import QMessageBox
        self.plugin.controller.start_editing()
        self.add("detaljplan", PLAN)
        with mock.patch.object(self.plugin.toolbar, "_ask_save", return_value=QMessageBox.StandardButton.Cancel):
            self.plugin.close_plan()
        self.assertIn(self.layers["detaljplan"].id(), QgsProject.instance().mapLayers(), "avbröts: planen kvar")
        self.assertTrue(self.plugin.controller.editing)

    IMPORT_COLLECTION = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "geometry": None, "properties": {
            "feature:typ": "detaljplan", "kommun": "Eskilstuna", "namn": "Importerad plan", "beteckning": "DP 2026:9",
            "plangeometri": [{"geometri": {"typ": "yta", "position": {
                "type": "Polygon", "coordinates": [[[0, 0], [10, 0], [10, 10], [0, 10], [0, 0]]]}}}]}}]}

    def import_file(self, collection=None, name="leverans.json"):
        import json
        path = self.dir / name
        path.write_text(json.dumps(collection or self.IMPORT_COLLECTION), encoding="utf-8")
        return path

    def test_import_plan_asks_for_a_json_file_and_stops_if_none_is_chosen(self):
        with mock.patch("rita_detaljplan.plugin.QFileDialog") as dialog_cls, \
                mock.patch("rita_detaljplan.plugin.NewPlanDialog") as new_dialog_cls:
            dialog_cls.getOpenFileName.return_value = ("", "")
            self.plugin.import_plan()
        self.assertIn("*.json", dialog_cls.getOpenFileName.call_args.args[-1])
        new_dialog_cls.assert_not_called()

    def test_an_unreadable_file_is_reported_without_opening_the_new_plan_dialog(self):
        path = self.dir / "trasig.json"
        path.write_text("{inte json", encoding="utf-8")
        with mock.patch("rita_detaljplan.plugin.QFileDialog") as dialog_cls, \
                mock.patch("rita_detaljplan.plugin.NewPlanDialog") as new_dialog_cls:
            dialog_cls.getOpenFileName.return_value = (str(path), "")
            self.plugin.import_plan()
        self.assertEqual(len(self.criticals()), 1)
        new_dialog_cls.assert_not_called()

    def test_the_new_plan_dialog_is_prefilled_from_the_imported_plan(self):
        path = self.import_file()
        with mock.patch("rita_detaljplan.plugin.QFileDialog") as file_dialog_cls, \
                mock.patch("rita_detaljplan.plugin.NewPlanDialog") as new_dialog_cls:
            file_dialog_cls.getOpenFileName.return_value = (str(path), "")
            new_dialog_cls.return_value.exec.return_value = False  # avbryt: inget skapas
            self.plugin.import_plan()
        new_dialog_cls.return_value.kommun.set_kommun.assert_called_once_with("Eskilstuna")
        new_dialog_cls.return_value.planbeteckning.setText.assert_called_once_with("DP 2026:9")
        self.iface.addProject.assert_not_called()

    def test_a_successful_import_creates_the_project_and_reports_what_was_imported(self):
        from rita_detaljplan.gui.new_plan_dialog import NewPlanValues
        path = self.import_file()
        values = NewPlanValues(self.dir / "ny", "importerad", "Eskilstuna", "0482", 3006)
        with mock.patch("rita_detaljplan.plugin.QFileDialog") as file_dialog_cls, \
                mock.patch("rita_detaljplan.plugin.NewPlanDialog") as new_dialog_cls, \
                mock.patch.object(self.plugin, "_catalog", return_value=self.catalog):
            file_dialog_cls.getOpenFileName.return_value = (str(path), "")
            new_dialog_cls.return_value.exec.return_value = True
            new_dialog_cls.return_value.values.return_value = values
            self.plugin.import_plan()
        self.iface.addProject.assert_not_called()
        self.assertTrue((self.dir / "ny" / "importerad.gpkg").exists())
        self.assertTrue(any("Importerade" in c.args[1] for c in self.iface.messageBar().pushMessage.call_args_list))
        self.assertEqual(self.plugin.controller.plan_values()["namn"], "Importerad plan")

    def test_the_import_report_is_shown_after_a_successful_import(self):
        from rita_detaljplan.gui.new_plan_dialog import NewPlanValues
        path = self.import_file()
        values = NewPlanValues(self.dir / "ny", "importerad", "Eskilstuna", "0482", 3006)
        with mock.patch("rita_detaljplan.plugin.QFileDialog") as file_dialog_cls,                 mock.patch("rita_detaljplan.plugin.NewPlanDialog") as new_dialog_cls,                 mock.patch.object(self.plugin, "_catalog", return_value=self.catalog):
            file_dialog_cls.getOpenFileName.return_value = (str(path), "")
            new_dialog_cls.return_value.exec.return_value = True
            new_dialog_cls.return_value.values.return_value = values
            self.plugin.import_plan()
        summary, name = self.report_dialog.call_args.args[:2]
        self.assertEqual(name, "leverans.json")
        self.assertEqual((summary.areas, summary.provisions), (0, 0))
        self.report_dialog.return_value.exec.assert_called_once()

    def test_importing_into_a_never_saved_project_adopts_it_as_the_new_file(self):
        from qgis.core import QgsProject
        from rita_detaljplan.gui.new_plan_dialog import NewPlanValues
        self.assertEqual(QgsProject.instance().fileName(), "")
        path = self.import_file()
        values = NewPlanValues(self.dir / "ny", "importerad", "Eskilstuna", "0482", 3006)
        with mock.patch("rita_detaljplan.plugin.QFileDialog") as file_dialog_cls, \
                mock.patch("rita_detaljplan.plugin.NewPlanDialog") as new_dialog_cls, \
                mock.patch.object(self.plugin, "_catalog", return_value=self.catalog):
            file_dialog_cls.getOpenFileName.return_value = (str(path), "")
            new_dialog_cls.return_value.exec.return_value = True
            new_dialog_cls.return_value.values.return_value = values
            self.plugin.import_plan()
        qgz = self.dir / "ny" / "importerad.qgz"
        self.assertEqual(Path(QgsProject.instance().fileName()), qgz)
        self.assertTrue(any("Sparade" in c.args[1] for c in self.iface.messageBar().pushMessage.call_args_list))

    def test_an_import_that_fails_after_the_project_is_created_is_reported(self):
        from rita_detaljplan.gui.new_plan_dialog import NewPlanValues
        self.plugin.controller.start_editing()
        with mock.patch("rita_detaljplan.plugin.PlanInfoDialog"):
            self.draw("detaljplan", PLAN)
        self.plugin.controller.stop_editing(save=True)  # sparas till self.gpkg, som återanvänds som "ny" plan nedan
        path = self.import_file()
        values = NewPlanValues(self.dir / "ny2", "importerad2", "Eskilstuna", "0482", 3006)
        with mock.patch("rita_detaljplan.plugin.QFileDialog") as file_dialog_cls, \
                mock.patch("rita_detaljplan.plugin.NewPlanDialog") as new_dialog_cls, \
                mock.patch("rita_detaljplan.plugin.create_plan_project",
                           return_value=(self.gpkg, self.dir / "ny2" / "importerad2.qgz")), \
                mock.patch.object(self.plugin, "_catalog", return_value=self.catalog):
            file_dialog_cls.getOpenFileName.return_value = (str(path), "")
            new_dialog_cls.return_value.exec.return_value = True
            new_dialog_cls.return_value.values.return_value = values
            self.plugin.import_plan()  # "nya" planen har (låtsat) redan ett planområde: import_ngp vägrar
        self.assertEqual(len(self.criticals()), 1)

    def test_catalog_update_runs_in_the_background_and_reports(self):
        bundled = self.dir / "bundled.json"
        self.catalog.only_current().save(bundled)
        self.plugin.catalogs = CatalogService(self.dir / "profil", bundled, FakeApi())
        with mock.patch.object(self.plugin, "_catalog", return_value=self.catalog):
            self.plugin.update_catalog()
        deadline = time.time() + 15
        while self.plugin._tasks and time.time() < deadline:
            pump(0.05)
        self.assertEqual(self.plugin._tasks, [])
        texts = [c.args[1] for c in self.iface.messageBar().pushMessage.call_args_list]
        self.assertTrue(any("planbestämmelsekatalogen: release" in t for t in texts), texts)
        self.assertTrue((self.dir / "profil" / "planbestammelsekatalog.json").exists())

    def test_catalog_update_failure_is_reported_to_the_user(self):
        def offline(path):
            raise CatalogError("Ingen förbindelse")

        self.catalog.only_current().save(self.dir / "b.json")
        self.plugin.catalogs = CatalogService(self.dir / "p", self.dir / "b.json", offline)
        with mock.patch.object(self.plugin, "_catalog", return_value=self.catalog):
            self.plugin.update_catalog()
        deadline = time.time() + 15
        while self.plugin._tasks and time.time() < deadline:
            pump(0.05)
        self.assertEqual(len(self.criticals()), 1)
        self.assertIn("Ingen förbindelse", self.criticals()[0].args[1])


if __name__ == "__main__":
    unittest.main()
