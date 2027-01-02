"""AI-assistenten: verktygen mot en riktig plan, kanalen och panelen, och bryggan till Claude-appen. Ingen AI anropas."""
import base64
import gc
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import tomllib
import unittest
import uuid
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from plan_case import INSIDE, LEFT, PLAN, RIGHT, pick, pump  # noqa: E402
from test_toolbar import GuiCase  # noqa: E402

from qgis.core import QgsCoordinateTransform, QgsFeature, QgsGeometry, QgsPointXY, QgsVectorLayer  # noqa: E402
from qgis.gui import QgsMessageBar  # noqa: E402
from qgis.PyQt.QtCore import Qt  # noqa: E402
from qgis.PyQt.QtGui import QImage, QPainter, QPdfWriter  # noqa: E402
from qgis.PyQt.QtNetwork import QLocalSocket  # noqa: E402
from qgis.PyQt.QtTest import QTest  # noqa: E402
from qgis.PyQt.QtWidgets import QAbstractSlider, QToolButton  # noqa: E402
from rita_detaljplan.core import catalog as cat  # noqa: E402
from rita_detaljplan.core import chatgpt_app, claude_app  # noqa: E402
from rita_detaljplan.core.ai_tools import INSTRUCTIONS, TOOLS, PlanTools, ToolError  # noqa: E402
from rita_detaljplan.core.mcp_bundle import build, fingerprint, plugin_version  # noqa: E402
from rita_detaljplan.core.mcp_server import ToolServer, _client  # noqa: E402
from rita_detaljplan.gui import theme  # noqa: E402
from rita_detaljplan.gui.assistant_host import AssistantHost  # noqa: E402
from rita_detaljplan.gui.assistant_panel import OTHER_VERSION, START_APP, AssistantPanel  # noqa: E402
from rita_detaljplan.gui.plan_toolbar import PlanToolBar  # noqa: E402


class AiCase(GuiCase):
    def setUp(self):
        super().setUp()
        self.toolbar = PlanToolBar(self.iface, self.controller, lambda: self.catalog)
        self.addCleanup(pump)
        self.addCleanup(self.toolbar.deleteLater)
        self.addCleanup(self.toolbar.undo_actions.close)
        self.controller.start_editing()
        self.tools = PlanTools(self.controller, lambda: self.catalog, AssistantHost(self.toolbar))
        self.settle()

    def settle(self):
        for _ in range(5):
            pump()

    def run_tool(self, name, **data):
        with self.tools.listening():
            finish = self.tools.start(name, data)
            self.settle()
            return finish()

    def reference(self, answer):
        return answer.split(": ", 1)[1].split(" ", 1)[0]

    def entry(self, answer):
        return answer.splitlines()[0].split(" | ")[0]


class ToolTests(AiCase):
    def test_every_tool_has_a_method_and_only_known_input_is_accepted(self):
        for tool in TOOLS:
            self.assertTrue(callable(getattr(self.tools, "_" + tool["name"])))
        for name, data in (("finns_inte", {}), ("rita", {"sort": "anvandning"}), ("las_planen", {"fil": "x"}),
                           ("rita", {"sort": "anvandning", "koordinater": "0 0"}),
                           ("fyll_resten", {"sort": "anvandning", "x": True, "y": 1}), ("las_planen", None)):
            with self.assertRaises(ToolError, msg=name):
                self.tools.start(name, data)

    def test_a_use_is_clipped_to_the_plan_area_and_the_answer_says_so(self):
        self.draw("detaljplan", PLAN)
        answer = self.run_tool("rita", sort="anvandning", koordinater=[[50, 0], [150, 0], [150, 100], [50, 100]])
        self.assertIn("5000.0 m2", answer)
        self.assertIn("Att tänka på", answer)
        self.assertEqual(self.warnings, [], "reglernas meddelanden går till AI:n, inte till meddelandefältet")

    def test_nothing_is_drawn_without_an_edit_session_or_outside_the_hierarchy(self):
        with self.assertRaisesRegex(ToolError, "planområdet först"):
            self.run_tool("rita", sort="anvandning", koordinater=[[0, 0], [10, 0], [10, 10]])
        for layer in self.layers.values():
            layer.rollBack()
        with self.assertRaisesRegex(ToolError, "pennan"):
            self.run_tool("rita", sort="planomrade", koordinater=[[0, 0], [10, 0], [10, 10]])

    def test_an_area_the_rules_reject_is_an_error(self):
        self.draw("detaljplan", PLAN)
        with self.assertRaises(ToolError):
            self.run_tool("rita", sort="anvandning", koordinater=[[500, 0], [510, 0], [510, 10]])
        self.assertEqual(self.features("anvandning_yta"), [])

    def test_the_strip_and_the_inner_area_share_the_use_between_them(self):
        self.draw("detaljplan", PLAN)
        area = self.draw("anvandning_yta", LEFT)
        reference = f"anvandning_yta:{area.id()}"
        inner = self.run_tool("rita_indragen", yta=reference, avstand=4.5, **{"del": "inre"})
        self.assertIn(f"{41 * 91:.1f} m2", inner)
        strip = self.run_tool("rita_indragen", yta=reference, avstand=4.5, **{"del": "kant"})
        self.assertIn(f"{5000 - 41 * 91:.1f} m2", strip)

    def test_areas_can_be_removed_and_that_can_be_undone(self):
        self.draw("detaljplan", PLAN)
        users = self.draw("anvandning_yta", LEFT)
        self.toolbar.history.flush()
        self.run_tool("ta_bort", yta=f"anvandning_yta:{users.id()}")
        self.assertEqual(self.features("anvandning_yta"), [])
        self.toolbar.history.flush()
        self.run_tool("angra")
        self.assertEqual(len(self.features("anvandning_yta")), 1)
        self.run_tool("gor_om")
        self.assertEqual(self.features("anvandning_yta"), [])
        with self.assertRaisesRegex(ToolError, "inget att göra"):
            self.run_tool("gor_om")

    def test_an_assignment_needs_a_real_provision_with_its_values(self):
        self.draw("detaljplan", PLAN)
        area = self.draw("anvandning_yta", LEFT)
        reference = f"anvandning_yta:{area.id()}"
        with self.assertRaisesRegex(ToolError, "finns inte i katalogen"):
            self.run_tool("tilldela", yta=reference, bestammelse="påhittad")
        found = self.entry(self.run_tool("sok_bestammelse", text="bostäder", yta=reference))
        self.assertIn("Bostäder", self.run_tool("tilldela", yta=reference, bestammelse=found))
        prop = self.draw("egenskap_yta", INSIDE)
        height = next(e for e in self.controller.entries_for(self.catalog, "egenskap_yta", prop.id())
                      if [v.datatype for v in e.variables] == ["decimaltal"])
        with self.assertRaises(ToolError):
            self.run_tool("tilldela", yta=f"egenskap_yta:{prop.id()}", bestammelse=height.id, varden=["hög"])
        self.assertEqual(self.controller.rows_of("egenskap_yta", prop.id()), [])

    def test_a_provision_for_the_whole_use_goes_on_every_buildable_part(self):
        self.assertIn("Rita aldrig en egenskapsyta över hela kvarteret", INSTRUCTIONS)
        self.catalog = cat.Catalog.load(ROOT / "rita_detaljplan" / "data" / "planbestammelsekatalog.json")
        self.draw("detaljplan", PLAN)
        area = self.draw("anvandning_yta", LEFT)
        use = f"anvandning_yta:{area.id()}"
        self.run_tool("tilldela", yta=use, bestammelse=pick(self.catalog, layer="anvandning_yta", contains="Bostäder",
                                                            form="Kvartersmark").id)
        strip = self.run_tool("rita", sort="egenskap", koordinater=[[0, 45], [50, 45], [50, 55], [0, 55]])
        self.run_tool("tilldela", yta=self.reference(strip),
                      bestammelse=pick(self.catalog, layer="egenskap_yta", symbol="Marken får inte förses", variables=False).id)
        whole = pick(self.catalog, layer="egenskap_yta", contains="Största byggnadsarea är [utnyttjandegrad:decimaltal] % av "
                                                                  "fastighetsarean inom användningsområdet")
        self.assertIn("2 delar", self.run_tool("tilldela", yta=use, bestammelse=whole.id, varden=["25"]))
        self.assertEqual(sorted((f["beteckning"] or "", round(f.geometry().area())) for f in self.features("egenskap_yta")),
                         [("", 500), ("e1", 2250), ("e1", 2250)])

    def test_the_overview_tells_what_is_marked_and_what_is_missing(self):
        self.draw("detaljplan", PLAN)
        area = self.draw("anvandning_yta", LEFT)
        self.layers["anvandning_yta"].selectByIds([area.id()])
        answer = self.run_tool("las_planen")
        self.assertIn("täcker 50.0%", answer)
        self.assertRegex(answer, r"anvandning_yta:-?\d+ .*MARKERAD \| saknar bestämmelse")
        self.assertIn("kontroll", TOOLS[-1]["name"])
        self.assertIn("Användning", self.run_tool("kontrollera"))


class ReshapeTests(AiCase):
    """Verktygen som ändrar det som redan finns."""

    def setUp(self):
        super().setUp()
        self.plan = self.draw("detaljplan", PLAN)
        self.left = self.draw("anvandning_yta", LEFT)
        self.right = self.draw("anvandning_yta", RIGHT)

    def ref(self, table, feature):
        return f"{table}:{feature.id()}"

    def area(self, table, feature):
        return self.layers[table].getFeature(feature.id()).geometry().area()

    def housing(self, feature, word="bostäder"):
        reference = self.ref("anvandning_yta", feature)
        self.run_tool("tilldela", yta=reference, bestammelse=self.entry(self.run_tool("sok_bestammelse", text=word, yta=reference)))

    def test_the_plan_area_grows_and_the_use_follows(self):
        self.housing(self.right)
        bit = [[100, 0], [130, 0], [130, 100], [100, 100]]
        answer = self.run_tool("andra_form", yta=self.ref("detaljplan", self.plan), satt="lagg_till", koordinater=bit)
        self.assertIn("13000.0 m2", answer)
        self.assertEqual(len(self.features("detaljplan")), 1)
        self.assertIn("8000.0 m2", self.run_tool("andra_form", yta=self.ref("anvandning_yta", self.right), satt="lagg_till",
                                                koordinater=bit))
        self.assertEqual(len(self.controller.rows_of("anvandning_yta", self.right.id())), 1, "bestämmelsen ligger kvar")
        self.assertIn("täcker 100.0%", self.run_tool("las_planen"))

    def test_rounded_coordinates_do_not_leave_a_gap(self):
        layer = self.layers["detaljplan"]
        layer.changeGeometry(self.plan.id(), QgsGeometry.fromWkt(
            "MultiPolygon(((0 0, 100.00432 0.00377, 100.00381 99.99613, 0 100, 0 0)))"))
        self.settle()
        self.run_tool("andra_form", yta=self.ref("detaljplan", self.plan), satt="lagg_till",
                      koordinater=[[100.01, 0], [130, 0], [130, 100], [100.01, 100]])
        geometry = layer.getFeature(self.plan.id()).geometry()
        self.assertEqual((len(geometry.asMultiPolygon()), len(geometry.asMultiPolygon()[0])), (1, 1))

    def test_a_border_between_two_uses_is_moved(self):
        bit = [[40, 0], [50, 0], [50, 100], [40, 100]]
        self.run_tool("andra_form", yta=self.ref("anvandning_yta", self.left), satt="dra_bort", koordinater=bit)
        self.run_tool("andra_form", yta=self.ref("anvandning_yta", self.right), satt="lagg_till", koordinater=bit)
        self.assertAlmostEqual(self.area("anvandning_yta", self.left), 4000, delta=0.1)
        self.assertAlmostEqual(self.area("anvandning_yta", self.right), 6000, delta=0.1)

    def test_a_hole_is_shown_and_not_lost(self):
        reference = self.ref("anvandning_yta", self.left)
        self.assertIn("hål:", self.run_tool("andra_form", yta=reference, satt="dra_bort",
                                            koordinater=[[10, 10], [20, 10], [20, 20], [10, 20]]))
        with self.assertRaisesRegex(ToolError, "hål"):
            self.run_tool("andra_form", yta=reference, satt="ersatt", koordinater=[[0, 0], [40, 0], [40, 100], [0, 100]])

    def test_what_does_not_change_or_falls_apart_is_an_error(self):
        reference = self.ref("anvandning_yta", self.left)
        for way, bit in (("lagg_till", [[70, 10], [80, 10], [80, 20]]), ("lagg_till", [[10, 10], [20, 10], [20, 20]]),
                         ("dra_bort", [[70, 10], [80, 10], [80, 20]]), ("dra_bort", [[-1, -1], [60, -1], [60, 101], [-1, 101]]),
                         ("dra_bort", [[-1, 40], [60, 40], [60, 50], [-1, 50]]), ("lagg_till", [[0, 0], [1, 1]])):
            with self.assertRaises(ToolError, msg=(way, bit)):
                self.run_tool("andra_form", yta=reference, satt=way, koordinater=bit)
        self.assertAlmostEqual(self.area("anvandning_yta", self.left), 5000, delta=0.01)

    def test_merging_keeps_the_first_areas_provisions_and_tells_what_was_lost(self):
        self.housing(self.left)
        self.housing(self.right, "industri")
        answer = self.run_tool("sla_ihop", ytor=[self.ref("anvandning_yta", self.left), self.ref("anvandning_yta", self.right)])
        self.assertIn("10000.0 m2", answer)
        self.assertRegex(answer, "inte följde med: .*Industri")
        merged, = self.features("anvandning_yta")
        self.assertEqual(merged.id(), self.left.id())
        self.assertRegex(answer, "1. .*Bostäder")

    def test_only_areas_of_one_kind_that_touch_are_merged(self):
        apart = self.draw("egenskap_yta", INSIDE)
        for refs in ([self.ref("anvandning_yta", self.left)], [self.ref("anvandning_yta", self.left)] * 2,
                     [self.ref("anvandning_yta", self.left), self.ref("egenskap_yta", apart)]):
            with self.assertRaises(ToolError):
                self.run_tool("sla_ihop", ytor=refs)
        self.assertEqual(len(self.features("anvandning_yta")), 2)

    def test_a_split_touches_only_the_chosen_area_and_keeps_provisions_and_marks(self):
        self.housing(self.left)
        layer = self.layers["anvandning_yta"]
        layer.selectByIds([self.right.id()])
        answer = self.run_tool("dela", yta=self.ref("anvandning_yta", self.left), koordinater=[[0, 50], [50, 50]])
        self.assertEqual(answer.count("Bostäder"), 2)
        self.assertEqual(len(self.features("anvandning_yta")), 3)
        self.assertEqual(layer.selectedFeatureIds(), [self.right.id()])
        with self.assertRaisesRegex(ToolError, "tvärs över"):
            self.run_tool("dela", yta=self.ref("anvandning_yta", self.right), koordinater=[[60, 50], [70, 50]])

    def test_the_text_is_moved_turned_along_a_street_and_reset(self):
        reference = self.ref("anvandning_yta", self.left)
        value = lambda name: self.layers["anvandning_yta"].getFeature(self.left.id())[name]  # noqa: E731
        self.assertIn("text vid 25.00 50.00, vriden 0 grader", self.run_tool("las_planen"))
        self.run_tool("placera_text", yta=reference, x=20, y=30, grader=90)
        self.assertEqual((value("label_x"), value("label_y"), value("label_rot")), (20, 30, 90))
        for ends in ([[0, 0], [10, 10]], [[10, 10], [0, 0]]):  # uppåt åt höger är moturs, och aldrig upp och ned
            self.run_tool("placera_text", yta=reference, langs=ends)
            self.assertAlmostEqual(value("label_rot"), 315)
        self.assertEqual(value("label_x"), 20, "vrids på sin plats")
        self.run_tool("placera_text", yta=reference, automatiskt="ja")
        self.assertFalse(value("label_rot"))
        for wrong in ({}, {"x": 1}, {"grader": 1, "langs": [[0, 0], [1, 1]]}, {"langs": [[0, 0]]}, {"x": float("nan"), "y": 1}):
            with self.assertRaises(ToolError, msg=wrong):
                self.run_tool("placera_text", yta=reference, **wrong)

    def test_a_provision_is_removed_by_its_number_and_copied(self):
        self.housing(self.left)
        first, second = self.draw("egenskap_yta", INSIDE), self.draw("egenskap_yta", "MultiPolygon(((5 50, 15 50, 15 60, 5 60, 5 50)))")
        refs = [self.ref("egenskap_yta", f) for f in (first, second)]
        found = self.entry(self.run_tool("sok_bestammelse", text="byggnadsarea", yta=refs[0]))
        self.run_tool("tilldela", yta=refs[0], bestammelse=found, varden=["20"])
        self.run_tool("kopiera_bestammelser", fran=refs[0], till=refs[1])
        self.assertEqual(len(self.controller.rows_of("egenskap_yta", second.id())), 1)
        self.run_tool("satt_hojd", yta=refs[1], nummer=1, underkant=5, overkant=12.5)
        row = self.controller.rows_of("egenskap_yta", second.id())[0]
        self.assertEqual(sorted(v for v in self.controller.bestammelse_height(row["_fid"]).values() if v is not None), [5, 12.5])
        with self.assertRaises(ToolError):
            self.run_tool("ta_bort_bestammelse", yta=refs[1], nummer=2)
        self.run_tool("ta_bort_bestammelse", yta=refs[1], nummer=1)
        self.assertEqual(self.controller.rows_of("egenskap_yta", second.id()), [])

    def test_move_widen_and_secondary_border(self):
        prop = self.draw("egenskap_yta", "MultiPolygon(((10 10, 30 10, 30 20, 10 20, 10 10)))")
        reference = self.ref("egenskap_yta", prop)
        self.assertIn("264.0 m2", self.run_tool("utvidga", yta=reference, avstand=1))
        self.run_tool("utvidga", yta=reference, avstand=-1)
        self.run_tool("flytta", yta=reference, dx=5, dy=20, grader=90)
        box = self.layers["egenskap_yta"].getFeature(prop.id()).geometry().boundingBox()
        self.assertEqual([round(v, 2) for v in (box.xMinimum(), box.yMinimum(), box.xMaximum(), box.yMaximum())], [20, 25, 30, 45])
        self.assertIn("sekundär", self.run_tool("satt_sekundar", yta=reference, sekundar="ja"))
        self.assertNotIn("sekundär", self.run_tool("satt_sekundar", yta=reference, sekundar="nej"))
        with self.assertRaises(ToolError):
            self.run_tool("utvidga", yta=reference, avstand=-50)

    def test_a_helper_area_becomes_part_of_the_plan(self):
        self.housing(self.left)
        reference = self.reference(self.run_tool("rita", sort="hjalpyta", koordinater=[[10, 10], [20, 10], [20, 20], [10, 20]]))
        self.assertTrue(reference.startswith("hjalp"), reference)
        found = self.entry(self.run_tool("sok_bestammelse", text="byggnadsarea", yta=reference))
        self.assertIn("egenskap_yta:", self.run_tool("tilldela", yta=reference, bestammelse=found,
                                                       varden=["20"]))
        self.assertEqual(len(self.features("egenskap_yta")), 1)


class WindowToolTests(AiCase):
    def setUp(self):
        super().setUp()
        self.plan = self.draw("detaljplan", PLAN)

    def test_marking_and_layers(self):
        area = self.draw("anvandning_yta", LEFT)
        self.run_tool("markera", ytor=[f"anvandning_yta:{area.id()}"], zooma="ja")
        self.assertIn("MARKERAD", self.run_tool("las_planen"))
        self.assertTrue(self.iface.mapCanvas().extent().contains(area.geometry().boundingBox()))
        self.run_tool("markera", ytor=[])
        self.assertNotIn("MARKERAD", self.run_tool("las_planen"))
        self.run_tool("visa_lager", lager="texter", synligt="nej")
        self.assertTrue(self.toolbar.act_hide_labels.isChecked())
        self.run_tool("visa_lager", lager="texter", synligt="ja")

    def test_another_layer_is_read_near_the_plan_in_its_coordinates(self):
        layer = QgsVectorLayer("Point?crs=EPSG:4326&field=namn:string", "Fastigheter", "memory")
        back = QgsCoordinateTransform(self.layers["detaljplan"].crs(), layer.crs(), self.controller.project)
        rows_ = []
        for name, x in (("Kvarn 1", 120), ("Långt bort", 5000)):
            feature = QgsFeature(layer.fields())
            feature.setGeometry(QgsGeometry.fromPointXY(back.transform(QgsPointXY(x, 50))))
            feature["namn"] = name
            rows_.append(feature)
        layer.dataProvider().addFeatures(rows_)
        self.controller.project.addMapLayer(layer)
        self.addCleanup(self.controller.project.removeMapLayer, layer.id())
        self.assertIn(layer.id(), self.run_tool("las_lager"))
        answer = self.run_tool("las_lager", lager=layer.id())
        self.assertRegex(answer, r"namn: Kvarn 1 \| (120.00|119.99|120.01) (50.00|49.99|50.01)")
        self.assertNotIn("Långt bort", answer)
        self.run_tool("visa_lager", lager=layer.id(), synligt="nej")
        self.assertFalse(self.controller.project.layerTreeRoot().findLayer(layer.id()).isVisible())
        with self.assertRaises(ToolError):
            self.run_tool("las_lager", lager="finns_inte")

    def test_the_plans_facts_are_read_and_changed(self):
        self.assertIn("Återstår före leverans", self.run_tool("planens_uppgifter"))
        self.run_tool("planens_uppgifter", namn="Kvarnen", typ="detaljplan")
        self.assertEqual(self.controller.plan_values()["namn"], "Kvarnen")
        with self.assertRaises(ToolError):
            self.run_tool("planens_uppgifter", status="påhittad")

    def test_saving_goes_on_editing_and_borders_are_tidied(self):
        self.run_tool("ratta_granser")
        self.run_tool("spara")
        self.assertTrue(self.controller.editing)
        self.assertFalse(self.controller.has_edits())
        self.controller.stop_editing(False)
        self.run_tool("borja_rita")
        self.assertTrue(self.controller.editing)

    def test_a_window_only_opens_when_its_button_can_be_used(self):
        self.layers["detaljplan"].deleteFeature(self.plan.id())
        self.settle()
        with self.assertRaises(ToolError):
            self.run_tool("oppna_fonster", fonster="planens_uppgifter")


def rows(panel):
    return "\n".join(panel.log.item(i).text() for i in range(panel.log.count()))


NODE = shutil.which("node")


class InstallTests(AiCase):
    """Knappen Installera: filen hamnar i Hämtade filer och stegen för hand står alltid i panelen."""

    def test_install_leaves_the_file_and_the_steps(self):
        panel = AssistantPanel(self.canvas, self.tools, self.toolbar.history, self.toolbar._plan_key, lambda: False,
                               lambda: False, "x")
        self.addCleanup(panel.deleteLater)
        self.addCleanup(panel.close_down)
        for found in (True, False):
            with tempfile.TemporaryDirectory() as tmp, mock.patch.object(sys, "platform", "win32"), \
                    mock.patch("rita_detaljplan.gui.assistant_panel.QStandardPaths.writableLocation", return_value=tmp), \
                    mock.patch.object(claude_app, "open_bundle", return_value=found) as opened:
                panel.log.clear()
                panel.install("Claude")
                bundle = Path(tmp) / "rita-detaljplan.mcpb"
                self.assertTrue(bundle.is_file())
                opened.assert_called_once_with(bundle)
                text = rows(panel)
                self.assertEqual("hittades inte" in text, not found)
                self.assertIn("Hämtade filer", text)


class ServerTests(AiCase):
    """Kanalen och panelen, utan bryggan: testet skriver själv i kanalen."""

    def setUp(self):
        super().setUp()
        self.channel = f"rita-test-{uuid.uuid4().hex[:12]}"
        self.panel = AssistantPanel(self.canvas, self.tools, self.toolbar.history, self.toolbar._plan_key,
                                    self.toolbar.undo_actions.undo, self.toolbar.undo_actions.redo, self.channel)
        self.addCleanup(self.panel.deleteLater)
        self.addCleanup(self.panel.close_down)
        self.panel.start()

    def send(self, raw):
        socket = QLocalSocket()
        socket.connectToServer(self.channel)
        if not socket.waitForConnected(500):
            return None
        socket.write(raw)
        answer, end = b"", time.time() + 5
        while b"\n" not in answer and time.time() < end and \
                socket.state() == QLocalSocket.LocalSocketState.ConnectedState:
            pump(0.01)
            answer += bytes(socket.readAll())
        socket.abort()
        self.settle()
        return json.loads(answer) if answer else None

    def call(self, tool, **data):
        return self.send(json.dumps({"build": fingerprint(), "client": "Claude", "tool": tool,
                                     "arguments": data}).encode() + b"\n")

    def half(self):
        return self.call("rita", sort="anvandning", koordinater=[[0, 0], [40, 0], [40, 100], [0, 100]])

    def changes(self):
        return [change.item for change in self.panel._changes]

    def areas(self):
        return sorted(round(f.geometry().area()) for f in self.features("anvandning_yta"))

    def two_changes(self):
        self.draw("detaljplan", PLAN)
        self.settle()
        self.assertFalse(self.half()["error"])
        self.assertFalse(self.call("fyll_resten", sort="anvandning", x=70, y=50)["error"])
        self.assertEqual(self.areas(), [4000, 6000])

    def test_the_three_boxes_are_visible_when_the_panel_opens(self):
        self.canvas.resize(1000, 700)
        self.canvas.show()
        for _ in range(2):  # också när panelen stängs och öppnas igen, och det har kommit rader under rutorna
            self.panel.start()
            self.settle()
            log = self.panel.log
            self.assertEqual([log.item(row).text().split("\n")[0] for row in range(3)],
                             ["Hur du använder assistenten", "Tips", "AI kan göra fel"])
            for row in range(3):
                self.assertTrue(log.viewport().rect().contains(log.visualItemRect(log.item(row)).adjusted(1, 0, -1, 0)), row)
                cross = log.itemWidget(log.item(row)).findChild(QToolButton)
                corner = cross.mapTo(log.viewport(), cross.rect().topRight())
                box = log.visualItemRect(log.item(row))
                self.assertLess(box.right() - corner.x(), 12)
                self.assertLess(abs(corner.y() - box.top()), 12)
            for _ in range(20):
                self.panel._note("Något hände.")
            self.panel.stop()

    def test_the_list_follows_what_happens_and_the_crosses_follow_the_rows(self):
        self.canvas.resize(1000, 520)
        self.canvas.show()
        self.panel.start()
        self.settle()
        log, bar = self.panel.log, self.panel.log.verticalScrollBar()
        self.assertEqual(bar.value(), 0, "rutorna syns när panelen öppnas")
        for minimized in (False, True):
            self.panel.minimize(minimized)
            for _ in range(8):
                self.panel._note("Något hände.")
            self.settle()
            self.panel.minimize(False)
            self.settle()
            self.assertGreater(bar.maximum(), 0)
            self.assertEqual(bar.value(), bar.maximum())
        self.canvas.resize(1000, 440)
        self.settle()
        self.assertEqual(bar.value(), bar.maximum(), "också när kartan blir lägre")
        for other in (True, False, True):
            self.panel._show_presence("Claude", other)
            self.settle()
        self.panel._note("Något hände.")
        self.panel._show_presence("Claude", False)
        self.panel._show_presence("Claude", True)
        self.settle()
        self.assertEqual(bar.value(), bar.maximum(), "en gammal koppling som kommer och går rullar inte upp listan")
        bar.triggerAction(QAbstractSlider.SliderAction.SliderToMinimum)
        self.settle()
        self.canvas.resize(1000, 520)
        self.settle()
        self.assertEqual(bar.value(), 0, "den som rullat upp får läsa i fred")
        self.panel._close_box("uppdatera")
        self.panel._note("Något hände.")
        self.settle()
        self.assertEqual(bar.value(), bar.maximum())
        for row in range(3):
            cross = log.itemWidget(log.item(row)).findChild(QToolButton)
            edge = log.visualItemRect(log.item(row)).right() - cross.mapTo(log.viewport(), cross.rect().topRight()).x()
            self.assertTrue(5 <= edge <= 12, edge)

    def test_claude_has_one_name(self):
        for name in ("claude-ai", "local-agent-mode-rita-detaljplan"):
            self.assertEqual(_client({"client": name}), "Claude")

    def test_a_box_is_closed_with_its_cross_until_the_panel_opens_again(self):
        self.panel.start()
        self.settle()
        for left in (2, 1, 0):
            self.panel.log.itemWidget(self.panel.log.item(0)).findChild(QToolButton).click()
            self.settle()
            self.assertEqual(self.panel.log.count(), left)
        self.panel.stop()
        self.panel.start()
        self.assertEqual(self.panel.log.count(), 3)
        self.assertIn("egen risk", self.panel.log.item(2).text())

    def test_an_old_connection_is_a_box_of_its_own_until_it_is_updated(self):
        def first():
            return self.panel.log.item(0).text().split("\n")[0]
        self.panel.start()
        self.panel._after_call("Claude", "las_planen", False, True)
        self.settle()
        self.assertEqual(first(), "Kopplingen behöver uppdateras")
        self.assertEqual(self.panel.log.verticalScrollBar().value(), 0)
        self.panel.log.itemWidget(self.panel.log.item(0)).findChild(QToolButton).click()
        self.settle()
        self.panel._after_call("Claude", "las_planen", False, True)
        self.assertEqual(first(), "Hur du använder assistenten", "stängd, och tjatar inte")
        self.panel.stop()
        self.panel.start()
        self.panel._show_presence("Claude", True)
        self.assertEqual(first(), "Kopplingen behöver uppdateras")
        self.panel._show_presence("Claude", False)
        self.assertEqual(first(), "Hur du använder assistenten")

    def test_the_panel_always_says_that_ai_can_be_wrong(self):
        self.canvas.resize(800, 600)
        self.canvas.show()
        self.panel.show()
        # rutan ligger bland de översta, och syns när panelen öppnas igen
        self.assertIn("egen risk", self.panel.log.item(2).text())
        for _ in range(20):
            self.panel._note("Något hände.")
        self.settle()
        self.panel.log.scrollToBottom()
        self.assertGreater(self.panel.log.verticalScrollBar().value(), 0)
        self.panel.stop()
        self.panel.start()
        self.settle()
        self.assertEqual(self.panel.log.verticalScrollBar().value(), 0)

    def test_a_marked_change_is_undone_with_the_later_ones_and_redone(self):
        self.two_changes()
        self.assertEqual(self.panel.status.text(), "Claude")
        own, first, second = self.changes()
        self.assertEqual(own.text(), "Du ändrade planområde")
        self.assertIn("Ritade", first.text())
        self.assertEqual(second.text(), "Fyllde resten med användningsområde, 6\u00a0000\u00a0m²")
        self.assertTrue(second.font().bold())
        first.setSelected(True)
        self.assertIn("2 ändringar", self.panel.undo_button.toolTip())
        self.assertFalse(self.panel.redo_button.isEnabled())
        self.assertNotEqual(second.background().style(), Qt.BrushStyle.NoBrush, "den senare följer med")
        self.assertEqual(own.background().style(), Qt.BrushStyle.NoBrush)
        self.panel.undo_button.click()
        self.settle()
        self.assertEqual(self.areas(), [])
        self.assertEqual(len(self.features("detaljplan")), 1, "det som fanns före finns kvar")
        self.assertEqual([i.font().strikeOut() for i in self.changes()], [False, True, True])

        second.setSelected(True)
        self.assertFalse(self.panel.undo_button.isEnabled())
        self.panel.redo_button.click()
        self.settle()
        self.assertEqual(self.areas(), [4000, 6000])
        self.assertEqual([i.font().strikeOut() for i in self.changes()], [False, False, False])
        self.assertEqual(self.changes(), [own, first, second], "inga nya rader för det som görs om")

    def test_one_change_at_a_time_when_nothing_is_marked(self):
        self.two_changes()
        self.panel.undo_button.click()
        self.settle()
        self.assertEqual(self.areas(), [4000])
        self.toolbar.act_undo.trigger()  # knappen i verktygsfältet och listan följs åt
        self.settle()
        self.assertEqual([i.font().strikeOut() for i in self.changes()], [False, True, True])
        self.panel.redo_button.click()
        self.settle()
        self.assertEqual(self.areas(), [4000])

    def test_a_new_change_replaces_the_undone_and_saved_ones_stay_as_text(self):
        self.two_changes()
        self.panel.undo_button.click()
        self.settle()
        self.draw("anvandning_yta", RIGHT)
        self.settle()
        self.assertNotIn("Fyllde resten", rows(self.panel))
        self.assertFalse(self.panel.redo_button.isEnabled())
        self.assertIn("Du ändrade", self.changes()[-1].text())
        item = self.changes()[1]
        for layer in self.layers.values():
            layer.rollBack()
        self.settle()
        self.panel._refresh()
        self.assertEqual(self.changes(), [])
        self.assertIn("Ritade", rows(self.panel))
        self.assertFalse(item.flags() & Qt.ItemFlag.ItemIsSelectable)
        self.assertFalse(self.panel.undo_button.isEnabled())

    def test_a_marked_change_can_be_saved_away(self):
        """Raden avmarkeras när steget inte längre går att ångra. Det får inte uppdatera listan mitt i uppdateringen."""
        self.two_changes()
        self.changes()[0].setSelected(True)
        errors = []
        with mock.patch.object(sys, "excepthook", lambda *error: errors.append(error[1])):
            for layer in self.layers.values():
                layer.rollBack()
            self.settle()
        self.assertEqual(errors, [])
        self.assertEqual(self.changes(), [])
        self.assertEqual(self.panel.log.selectedItems(), [])
        self.assertFalse(self.panel.undo_button.isEnabled())

    def test_the_list_says_which_provision_and_reading_is_less_prominent(self):
        self.two_changes()
        fid = next(f.id() for f in self.features("anvandning_yta") if round(f.geometry().area()) == 4000)
        reference = f"anvandning_yta:{fid}"
        found = self.call("sok_bestammelse", text="bostäder", yta=reference)["text"].split(" | ")[0]
        self.assertFalse(self.panel.log.item(self.panel.log.count() - 1).font().bold())
        self.assertIn("Sökte i katalogen: bostäder", rows(self.panel))
        self.assertFalse(self.call("tilldela", yta=reference, bestammelse=found)["error"])
        self.assertRegex(self.changes()[-1].text(), r"^Tilldelade B\S* \(Bostäder\) på användningsområde, 4\s000\sm²$")
        self.call("tilldela", yta=reference, bestammelse="påhittad")
        self.assertTrue(rows(self.panel).endswith("Tilldelade en bestämmelse: gick inte"))

    def test_a_failure_is_an_answer(self):
        answer = self.half()
        self.assertTrue(answer["error"])
        self.assertIn("planområdet först", answer["text"])
        self.assertTrue(self.call("finns_inte")["error"])

    def test_garbage_is_dropped_and_the_channel_still_works(self):
        for raw in (b"hej\n", b"[]\n", b"{}\n", b"\xff\xfe\n", b"x" * 1_100_000):
            self.assertIsNone(self.send(raw))
        self.assertFalse(self.call("las_planen")["error"])

    def test_the_channel_is_only_open_while_the_panel_is(self):
        self.panel.stop()
        self.assertTrue(self.panel.isHidden())
        self.assertIsNone(self.call("las_planen"))
        self.panel.start()
        self.assertFalse(self.call("las_planen")["error"])

    def test_a_slow_app_gets_its_answer_even_if_python_cleans_up_meanwhile(self):
        app = QLocalSocket()
        app.connectToServer(self.channel)
        app.waitForConnected(500)
        self.settle()
        gc.collect()
        app.write(json.dumps({"build": fingerprint(), "client": "Claude", "hello": True}).encode() + b"\n")
        self.settle()
        self.assertEqual(self.panel.status.text(), "Claude")
        app.abort()
        self.settle()
        self.assertEqual(self.panel.server._sockets, set())

    def test_the_lamp_is_green_while_claude_is_there(self):
        green = theme.colour("good")
        self.assertNotIn(green, self.panel.lamp.styleSheet())
        sockets = []
        for name in ("claude-ai", "Claude"):
            sockets.append(QLocalSocket())
            sockets[-1].connectToServer(self.channel)
            sockets[-1].waitForConnected(500)
            sockets[-1].write(json.dumps({"build": fingerprint(), "client": name, "hello": True}).encode() + b"\n")
        self.settle()
        self.assertIn(green, self.panel.lamp.styleSheet())
        self.assertEqual((self.panel.status.text(), self.panel.status.toolTip()), ("Claude", "Claude är ansluten."))
        self.assertFalse(self.call("las_planen")["error"], "hälsningen är inte i vägen för anropen")
        sockets[0].abort()
        self.settle()
        self.assertIn(green, self.panel.lamp.styleSheet(), "ett annat fönster är kvar")
        sockets[1].abort()
        self.settle()
        self.assertNotIn(green, self.panel.lamp.styleSheet())
        self.assertNotIn(OTHER_VERSION, rows(self.panel))

    def test_the_panel_says_which_apps_are_connected_and_what_to_do_otherwise(self):
        self.assertEqual((self.panel.status.text(), self.panel.hint.text()), ("Inte ansluten", START_APP))
        self.assertEqual([a.text() for a in self.panel.install_button.menu().actions()], ["Claude", "ChatGPT"])
        self.panel.server.present.emit("Claude, ChatGPT", False)
        self.assertEqual((self.panel.status.text(), self.panel.hint.text()), ("Claude och ChatGPT", ""))
        self.panel.server.present.emit("ChatGPT", True)
        self.assertEqual(self.panel.status.text(), "ChatGPT")
        self.assertIn(OTHER_VERSION, rows(self.panel))
        self.assertTrue(self.panel.install_button.isVisibleTo(self.panel), "behövs när kopplingen ska uppdateras")
        self.panel.server.present.emit("", False)
        self.assertEqual(self.panel.hint.text(), START_APP)

    def test_the_connection_stays_open_when_the_panel_is_minimized(self):
        self.canvas.resize(900, 600)
        self.panel.reposition()  # kartduken visas inte i testet och säger därför inte till själv
        full = self.panel.height()
        self.panel.minimize_button.click()
        self.assertLess(self.panel.height(), full / 3)
        self.assertFalse(self.panel.log.isVisibleTo(self.panel))
        self.assertFalse(self.call("las_planen")["error"])
        self.assertEqual(self.panel.status.text(), "Claude")
        self.assertLess(self.panel.width(), 50)
        self.assertFalse(self.panel.status.isVisibleTo(self.panel) or self.panel.close_button.isVisibleTo(self.panel))
        self.assertIn("Claude är ansluten", self.panel.stars.toolTip())
        QTest.mouseClick(self.panel.stars, Qt.MouseButton.LeftButton)
        self.assertEqual(self.panel.height(), full)
        self.assertIn("Läste planen", rows(self.panel))

    def test_the_message_bar_has_room_above_the_panel(self):
        bar = QgsMessageBar()
        bar.pushWarning("Rita Detaljplan", "Ett meddelande från QGIS")
        for minimized in (False, True):
            self.panel.minimize(minimized)
            self.assertGreaterEqual(self.panel.geometry().top(), bar.sizeHint().height())
        bar.deleteLater()

    def test_the_map_cursor_is_not_used_over_the_panel(self):
        self.canvas.setCursor(Qt.CursorShape.OpenHandCursor)
        for widget in (self.panel, self.panel.status, self.panel.log, self.panel.log.viewport(), self.panel.install_button):
            self.assertEqual(widget.cursor().shape(), Qt.CursorShape.ArrowCursor)

    def test_a_second_window_does_not_take_over_the_channel(self):
        self.assertIn("annat QGIS-fönster", ToolServer(self.tools, self.channel).open())
        self.assertFalse(self.call("las_planen")["error"])

    def test_an_old_extension_is_pointed_out_once(self):
        for _ in range(2):
            self.send(b'{"build": "0", "tool": "las_planen"}\n')
        self.assertEqual(rows(self.panel).count(OTHER_VERSION), 1)


class ChatGptAppTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.config = self.folder / "codex" / "config.toml"
        patch = mock.patch.dict(os.environ, CODEX_HOME=str(self.config.parent))
        patch.start()
        self.addCleanup(patch.stop)

    def install(self):
        chatgpt_app.install(self.folder / "brygga", "kanalen")
        return tomllib.loads(self.config.read_text(encoding="utf-8"))

    def test_a_first_installation_points_to_files_that_exist(self):
        self.assertFalse(chatgpt_app.needs_update())
        entry = self.install()["mcp_servers"]["rita-detaljplan"]
        self.assertTrue(Path(entry["command"]).is_file())
        self.assertTrue(Path(entry["args"][1]).is_file())
        self.assertEqual(entry["args"][2], "kanalen")
        self.assertFalse(chatgpt_app.needs_update())
        listing = self.folder / "brygga" / "tools.json"
        listing.write_text('{"build": "0"}', encoding="utf-8")
        self.assertTrue(chatgpt_app.needs_update())
        listing.unlink()
        self.assertTrue(chatgpt_app.needs_update())

    def test_the_rest_of_the_file_is_untouched_and_the_original_kept(self):
        original = """# min fil
model = "x"
[mcp_servers."rita-detaljplan"]  # den gamla
command = "borta"
args = [
  "a",
]
enabled = false
[mcp_servers.rita-detaljplan.tools.rita]
approval_mode = "prompt"
[mcp_servers.annan]
command = "b"
"""
        self.config.parent.mkdir()
        self.config.write_text(original, encoding="utf-8")
        got = self.install()
        self.assertIn("# min fil", self.config.read_text(encoding="utf-8"))
        self.assertEqual(got["mcp_servers"]["annan"], {"command": "b"})
        ours = got["mcp_servers"]["rita-detaljplan"]
        self.assertEqual((ours["enabled"], ours["tools"]), (False, {"rita": {"approval_mode": "prompt"}}))
        self.assertNotEqual(ours["command"], "borta")
        self.assertEqual(self.config.with_name(chatgpt_app.BACKUP).read_text(encoding="utf-8"), original)
        first = self.config.read_bytes()
        self.install()
        self.assertEqual(self.config.read_bytes(), first, "en andra installation ändrar inget")

    def test_a_file_that_cannot_be_changed_safely_is_left_alone(self):
        self.config.parent.mkdir()
        for original in ("trasig = ", 'mcp_servers = {annan = {command = "b"}}\n',
                         'mcp_servers.rita-detaljplan.command = "x"\n', 'text = """\n[mcp_servers.rita-detaljplan]\na\n"""\n'):
            self.config.write_text(original, encoding="utf-8")
            with self.assertRaises(chatgpt_app.ConfigError, msg=original):
                self.install()
            self.assertEqual(self.config.read_text(encoding="utf-8"), original)


class ClaudeAppTests(unittest.TestCase):
    PACKAGE = "Claude_{}_x64__pzs8sxrjxfjjc"

    def _windows(self, folder, versions):
        """Låtsas vara Windows med de här versionerna av Claude i registret."""
        names = [self.PACKAGE.format(v) for v in versions] + ["Other_1.0.0.0_x64__abc"]
        key = mock.MagicMock()
        key.__enter__.return_value = "packages"
        opened = []

        def open_key(_root, name):
            opened.append(name)
            return key

        registry = mock.Mock(OpenKey=open_key, QueryInfoKey=lambda _key: (len(names), 0, 0),
                             EnumKey=lambda _key, index: names[index],
                             QueryValueEx=lambda _key, _value: (str(folder / opened[-1]), 1))
        for patch in (mock.patch.object(sys, "platform", "win32"), mock.patch.dict(sys.modules, winreg=registry),
                      mock.patch.dict(os.environ, LOCALAPPDATA=str(folder))):
            patch.start()
            self.addCleanup(patch.stop)

    def _program(self, folder):
        folder.mkdir(parents=True)
        (folder / "claude.exe").write_bytes(b"")
        return folder / "claude.exe"

    def test_newest_package_gets_the_bundle(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            self._windows(folder, ["2.9.0.0", "2.10.0.0"])
            self._program(folder / self.PACKAGE.format("2.9.0.0") / "app")
            newest = self._program(folder / self.PACKAGE.format("2.10.0.0") / "app")
            with mock.patch.object(claude_app.QProcess, "startDetached", return_value=(True, 1)) as start:
                self.assertTrue(claude_app.open_bundle(folder / "a b.mcpb"))
            self.assertEqual(start.call_args.args, (str(newest), [str(folder / "a b.mcpb")]))

    def test_older_installation_and_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            self._windows(folder, [])
            self.assertFalse(claude_app.open_bundle(folder / "x.mcpb"))
            program = self._program(folder / "AnthropicClaude" / "app-1.2.3")
            with mock.patch.object(claude_app.QProcess, "startDetached", return_value=(True, 1)) as start:
                self.assertTrue(claude_app.open_bundle(folder / "x.mcpb"))
            self.assertEqual(start.call_args.args, (str(program), [str(folder / "x.mcpb")]))


class BundleTests(AiCase):
    def test_the_bundle_has_what_the_manifest_points_to(self):
        with zipfile.ZipFile(build(self.dir)) as bundle:
            self.assertEqual(sorted(bundle.namelist()), ["icon.png", "index.js", "manifest.json", "tools.json"])
            manifest = json.loads(bundle.read("manifest.json"))
            self.assertEqual([t["name"] for t in manifest["tools"]], [t["name"] for t in TOOLS])
            self.assertEqual(manifest["version"], plugin_version())

    def test_the_toolbar_button_opens_and_closes_the_panel(self):
        self.addCleanup(self.toolbar.close_assistant)
        with mock.patch("rita_detaljplan.core.mcp_server.channel_name", return_value=f"rita-{uuid.uuid4().hex[:12]}"):
            self.toolbar.toggle_assistant()
        self.assertTrue(self.toolbar.assistant.server.listening)
        self.toolbar.assistant.minimize(True)
        self.toolbar.toggle_assistant()
        self.assertFalse(self.toolbar.assistant.minimized, "knappen tar fram en minimerad panel, den stänger den inte")
        self.toolbar.assistant.server.present.emit("Claude", False)
        self.assertIn("ansluten", self.toolbar.act_ai.toolTip())
        self.toolbar.toggle_assistant()
        self.assertFalse(self.toolbar.assistant.server.listening)
        self.assertTrue(self.toolbar.assistant.isHidden())
        self.assertNotIn("ansluten", self.toolbar.act_ai.toolTip())
        self.assertEqual(self.toolbar.groups.groups[-1].title, "AI")

    @unittest.skipUnless(NODE, "Node behövs (följer med Claude-appen)")
    def test_the_bridge_for_claude_reaches_the_plan(self):
        with zipfile.ZipFile(build(self.dir)) as bundle:
            bundle.extractall(self.dir / "mcpb")
        self.reaches_the_plan([NODE, str(self.dir / "mcpb" / "index.js")])

    def test_the_bridge_for_chatgpt_reaches_the_plan(self):
        with mock.patch.dict(os.environ, CODEX_HOME=str(self.dir)):
            config = chatgpt_app.install(self.dir / "brygga", ToolServer(self.tools).address)
        entry = tomllib.loads(config.read_text(encoding="utf-8"))["mcp_servers"]["rita-detaljplan"]
        self.reaches_the_plan([entry["command"], *entry["args"]])

    def small_pdf(self):
        path = self.dir / "karta.pdf"
        writer = QPdfWriter(str(path))
        painter = QPainter(writer)
        painter.drawText(200, 200, "e1")
        painter.end()
        return str(path)

    def reaches_the_plan(self, command):
        self.draw("detaljplan", PLAN)
        server = ToolServer(self.tools)
        self.addCleanup(server.close)

        def ask(*messages):
            process = subprocess.Popen(command, stdin=subprocess.PIPE,
                                       stdout=subprocess.PIPE)
            answers = []
            reader = threading.Thread(target=lambda: answers.extend(process.stdout.readline() for m in messages if "id" in m))
            reader.start()
            process.stdin.write("".join(json.dumps({"jsonrpc": "2.0", **m}) + "\n" for m in messages).encode())
            process.stdin.flush()
            end = time.time() + 20
            while reader.is_alive() and time.time() < end:
                pump(0.01)
            process.stdin.close()
            self.assertEqual(process.wait(5), 0)
            process.stdout.close()
            return {a["id"]: a for a in map(json.loads, answers)}

        read = {"id": 3, "method": "tools/call", "params": {"name": "las_planen"}}
        closed = ask({"id": 1, "method": "server/discover"}, read)
        self.assertEqual(closed[1]["error"]["code"], -32601)  # då faller en nyare app tillbaka på initialize
        self.assertIn("AI-assistent", closed[3]["result"]["content"][0]["text"])
        self.assertTrue(closed[3]["result"]["isError"])
        self.assertEqual(server.open(), "")
        greetings = []
        server.present.connect(lambda *greeting: greetings.append(greeting))
        got = ask({"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "clientInfo": {"name": "x"}}},
                  {"method": "notifications/initialized"}, {"id": 2, "method": "tools/list"}, read,
                  {"id": 4, "method": "tools/call", "params": {"name": "visa_pdf", "arguments": {"fil": self.small_pdf()}}})
        words, picture = got[4]["result"]["content"]
        self.assertIn("sida 1 av 1", words["text"])
        self.assertEqual((picture["type"], picture["mimeType"]), ("image", "image/jpeg"))
        self.assertFalse(QImage.fromData(base64.b64decode(picture["data"])).isNull())
        self.assertEqual(len(got[3]["result"]["content"]), 1)
        self.assertEqual(got[1]["result"]["protocolVersion"], "2025-06-18")
        self.assertEqual(got[2]["result"]["tools"], TOOLS)
        self.assertIn("Planområde 10000.0 m2", got[3]["result"]["content"][0]["text"])
        self.assertFalse(got[3]["result"]["isError"])
        self.settle()
        self.assertEqual(greetings, [("x", False), ("", False)], "ansluten medan appen är igång, sedan inte")


if __name__ == "__main__":
    unittest.main()
