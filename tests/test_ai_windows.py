"""AI-assistenten läser och styr Rita Detaljplans fönster, medan dialogrutorna väntar på svar som vanligt (kräver QGIS)."""
import json
import re
import sys
import tempfile
import time
import unittest
import uuid
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from plan_case import INSIDE, LEFT, PLAN, RIGHT, pump  # noqa: E402
from test_ai_assistant import AiCase, ToolServer, fingerprint  # noqa: E402
from qgis.PyQt.QtNetwork import QLocalSocket  # noqa: E402
from qgis.PyQt.QtWidgets import (QApplication, QDialog, QFormLayout, QLineEdit, QMessageBox, QPushButton,  # noqa: E402
                                 QVBoxLayout)
from rita_detaljplan.core.ai_tools import TOOLS  # noqa: E402
from rita_detaljplan.core.ai_window_tools import WINDOWS  # noqa: E402
from rita_detaljplan.gui import file_choice, notices  # noqa: E402
from rita_detaljplan.gui.assistant_panel import ACTIVITY  # noqa: E402
from rita_detaljplan.gui.database_manager_dialog import DatabaseManagerDialog  # noqa: E402
from rita_detaljplan.gui.ngp_dialog import NgpDialog  # noqa: E402
from rita_detaljplan.gui.plan_info_dialog import PlanInfoDialog  # noqa: E402
from rita_detaljplan.gui.settings_dialog import SettingsDialog  # noqa: E402
from rita_detaljplan.gui.window_driver import DriverError, WindowDriver, ours  # noqa: E402
from rita_detaljplan.plugin import DetaljplanPlugin  # noqa: E402

LIMIT = 40  # sekunder för ett helt samtal


def number(text, name):
    """Numret på kontrollen med det namnet, som AI:n läser det ur svaret."""
    lines = [[part.strip() for part in line.split("|")] for line in text.splitlines()]
    controls = [parts for parts in lines if re.fullmatch(r"k\d+", parts[0])]
    for found in ([p for p in controls if p[2] == name], [p for p in controls if p[2].startswith(name)]):
        if found:
            return found[0][0]
    raise AssertionError(f"{name} saknas i:\n{text}")


class Talk:
    """AI-appens sida: ett samtal där nästa anrop görs när svaret kommit, också medan en dialogruta är öppen."""

    def __init__(self, channel, script):
        self.channel, self.script, self.error, self.done = channel, script, None, False
        self._step(None)

    def _step(self, answer):
        try:
            tool, data = self.script.send(answer)
        except StopIteration:
            self.done = True
            return
        except BaseException as exc:  # noqa: BLE001 - visas av testet, när dialogrutorna stängts
            self.error, self.done = exc, True
            return
        self.socket, self.buffer = QLocalSocket(), b""
        self.socket.readyRead.connect(self._read)
        self.socket.connectToServer(self.channel)
        self.socket.write(json.dumps({"build": fingerprint(), "client": "Claude", "tool": tool, "arguments": data}).encode() + b"\n")

    def _read(self):
        self.buffer += bytes(self.socket.readAll())
        if b"\n" in self.buffer:
            answer = json.loads(self.buffer)
            self.buffer = b""
            self._step((answer["text"], answer["error"]))


class WindowCase(AiCase):
    def setUp(self):
        super().setUp()
        self.channel = f"rita-test-{uuid.uuid4().hex[:12]}"
        self.server = ToolServer(self.tools, self.channel)
        self.addCleanup(self.server.close)
        self.assertEqual(self.server.open(), "")
        self.addCleanup(file_choice.answer, "")
        self.toolbar.act_info.triggered.connect(lambda: PlanInfoDialog(self.controller).exec())

    def talk(self, script):
        """Kör samtalet. Fönster som blir kvar stängs, så att ett fel inte låser testet."""
        from qgis.PyQt.QtCore import QTimer
        guard = QTimer()
        end = time.time() + LIMIT

        def watch():
            if time.time() > end or (talk.done and QApplication.activeModalWidget() is not None):
                window = QApplication.activeModalWidget()
                if window is not None:
                    window.close()

        talk = Talk(self.channel, script)
        guard.timeout.connect(watch)
        guard.start(200)
        while not talk.done and time.time() < end:
            pump(0.01)
        guard.stop()
        self.settle()
        if talk.error is not None:
            raise talk.error
        self.assertTrue(talk.done, "samtalet blev inte klart")

    def plan(self):
        self.area = self.draw("detaljplan", PLAN)
        self.left = self.draw("anvandning_yta", LEFT)
        self.settle()


class SteeringTests(WindowCase):
    def test_the_plans_facts_are_filled_in_over_two_tabs_and_saved(self):
        self.plan()

        def script():
            text, failed = yield "oppna_fonster", {"fonster": "planens_uppgifter"}
            self.assertFalse(failed, text)
            self.assertIn("Fönster: Planens uppgifter", text)
            self.assertIn("Flikar: Plan (vald), Kvalitet, Beslut", text)
            self.assertNotIn("(utan namn)", text)
            text, failed = yield "styr_fonster", {"falt": [{"kontroll": number(text, "Namn"), "varde": "Kvarnen"},
                                                           {"kontroll": number(text, "Syfte"), "varde": "Bostäder."}]}
            self.assertFalse(failed, text)
            self.assertIn('"Kvarnen"', text)
            text, failed = yield "styr_fonster", {"flik": "Beslut"}
            self.assertFalse(failed, text)
            self.assertIn("Beslut (vald)", text)
            self.assertNotIn("(utan namn)", text)
            text, failed = yield "styr_fonster", {"falt": [{"kontroll": number(text, "Diarienummer kommun"), "varde": "2026-1"},
                                                           {"kontroll": number(text, "Datum antagande"), "varde": "2026-01-02"}],
                                                  "tryck": number(text, "Spara")}
            self.assertFalse(failed, text)
            self.assertIn("Inget fönster är öppet", text)

        self.talk(script())
        self.assertEqual(self.controller.plan_values()["namn"], "Kvarnen")
        self.assertEqual(self.controller.decision_values()["diarienummerKommun"], "2026-1")

    def test_the_plan_is_locked_while_a_window_waits(self):
        self.plan()

        def script():
            yield "oppna_fonster", {"fonster": "planens_uppgifter"}
            text, failed = yield "fyll_resten", {"sort": "anvandning", "x": 70, "y": 50}
            self.assertTrue(failed)
            self.assertIn("Planens uppgifter", text)
            text, failed = yield "las_planen", {}
            self.assertFalse(failed, text)
            text, failed = yield "las_fonster", {}
            self.assertFalse(failed, text)
            text, failed = yield "styr_fonster", {"tryck": number(text, "Avbryt")}
            self.assertIn("Inget fönster", text)
            text, failed = yield "fyll_resten", {"sort": "anvandning", "x": 70, "y": 50}
            self.assertFalse(failed, text)

        self.talk(script())

    def test_a_provision_is_assigned_in_the_window(self):
        self.plan()

        def script():
            text, failed = yield "oppna_fonster", {"fonster": "tilldela", "yta": f"anvandning_yta:{self.left.id()}"}
            self.assertFalse(failed, text)
            self.assertNotIn("(utan namn)", text)
            self.assertIn("grupp: Lägg till bestämmelse", text)
            combo = number(text, "Bestämmelse att lägga till")
            text, failed = yield "styr_fonster", {"falt": [{"kontroll": combo, "varde": "kvartersmark"}]}
            self.assertTrue(failed)
            self.assertIn("välj ett av", text)
            text, failed = yield "styr_fonster", {"falt": [{"kontroll": combo, "varde": "B – Bostäder"}]}
            self.assertFalse(failed, text)
            adding = [line.split(" | ")[0] for line in text.splitlines() if line.endswith("| knapp | Lägg till")]
            text, failed = yield "styr_fonster", {"tryck": adding[-1]}
            self.assertFalse(failed, text)
            text, failed = yield "styr_fonster", {"tryck": number(text, "Klar")}
            self.assertFalse(failed, text)

        self.talk(script())
        self.assertEqual(len(self.controller.rows_of("anvandning_yta", self.left.id())), 1)

    def test_every_window_and_tool_has_a_way_in(self):
        for tool in TOOLS:
            self.assertIn(tool["name"], ACTIVITY)
            self.assertTrue(callable(getattr(self.tools, f"_{tool['name']}")))
        plugin = DetaljplanPlugin(self.iface)
        with mock.patch("rita_detaljplan.plugin.PlanToolBar", return_value=mock.MagicMock()) as bar, \
                mock.patch("rita_detaljplan.plugin.LayoutLegendTool"), mock.patch("rita_detaljplan.plugin.StatusBarHeightGuard"), \
                mock.patch.object(plugin, "_add_action"), mock.patch.object(plugin, "_brand_menu"), \
                mock.patch.object(self.iface, "addToolBar", create=True), mock.patch.object(self.iface, "addPluginToMenu", create=True):
            plugin.initGui()
            plugin.controller.detach()
        self.toolbar.commands = bar.return_value.commands
        host = self.tools.host
        for name in set(WINDOWS) - {"tilldela"}:
            action, _problem = host.window_action(name)
            self.assertTrue(callable(action), name)


class ControlTests(WindowCase):
    """Fönsterstyrningen direkt mot dialogrutorna."""

    def shown(self, dialog):
        self.addCleanup(dialog.deleteLater)
        self.addCleanup(dialog.close)
        dialog.setModal(True)
        dialog.show()
        self.settle()
        self.driver = WindowDriver()
        return self.driver.read()

    def test_rows_menus_and_what_only_the_user_does_in_the_database_window(self):
        dialog = DatabaseManagerDialog(connections={})
        text = self.shown(dialog)
        self.assertNotIn("(utan namn)", text)
        self.assertRegex(text, r"menyval i Exportera valda \| Som GeoPackage")
        for name in ("Ta bort plan", "Bryt lås", "Bryt skrivskydd"):
            key = number(text, name)
            self.assertRegex(text, rf"{key} \|.*bara användaren")
            with self.assertRaises(DriverError):
                self.driver.button(key)
        self.driver.fill(number(text, "Filtrera på text"), "kvarn")
        self.assertEqual(dialog.filter_text.text(), "kvarn")
        self.driver.fill(number(text, "Filtrera på utcheckning"), "bara lediga")
        self.assertEqual(dialog.filter_lock.currentText(), "Bara lediga")

    def test_the_delivery_is_the_users(self):
        self.plan()
        dialog = NgpDialog(self.toolbar._build_ngp_request(), self.config, lambda: None, offer_archive=True)
        text = self.shown(dialog)
        self.assertTrue(dialog.upload.isChecked() or dialog.upload.isEnabled())
        self.driver.fill(number(text, "Leverera till NGP"), "ja")
        with self.assertRaises(DriverError):
            self.driver.button(number(text, "Leverera"))
        self.driver.fill(number(text, "Spara som JSON-fil"), "ja")
        text = self.driver.read()
        self.driver.button(number(text, "Spara fil"))

    @staticmethod
    def config():
        from rita_detaljplan.core.ngp_client import NgpConfig
        config = mock.MagicMock(spec=NgpConfig)
        config.problems.return_value = []
        config.is_production, config.title, config.base_url, config.environment = False, "Verifiering", "https://x", "ver"
        return config

    def test_the_connection_settings_are_read_but_not_changed(self):
        dialog = SettingsDialog()
        text = self.shown(dialog)
        self.assertEqual(self.driver.choose_tab("Sökning"), "Sökning")
        for name in ("Leverans går till", "Spara"):
            with self.assertRaises(DriverError):
                key = number(text, name)
                self.driver.fill(key, "x") if name != "Spara" else self.driver.button(key)
        self.driver.button(number(text, "Avbryt"))

    def test_passwords_are_neither_read_nor_written(self):
        dialog = ours(QDialog())
        dialog.setWindowTitle("Hemligt")
        field = QLineEdit("hunter2")
        field.setEchoMode(QLineEdit.EchoMode.Password)
        QFormLayout(dialog).addRow("Lösenord", field)
        text = self.shown(dialog)
        self.assertNotIn("hunter2", text)
        with self.assertRaises(DriverError):
            self.driver.fill(number(text, "Lösenord"), "nytt")

    def test_other_windows_are_never_touched(self):
        foreign = QDialog()
        foreign.setWindowTitle("Huvudlösenord")
        QVBoxLayout(foreign).addWidget(QPushButton("OK"))
        with self.assertRaises(DriverError) as raised:
            self.shown(foreign)
        self.assertIn("Huvudlösenord", str(raised.exception))
        self.assertNotIn("k1", str(raised.exception))
        foreign.close()
        # inte heller när det öppnats från ett av pluginets fönster
        parent = DatabaseManagerDialog(connections={})
        self.addCleanup(parent.deleteLater)
        child = QDialog(parent)
        child.setWindowTitle("Inloggning")
        with self.assertRaises(DriverError):
            self.shown(child)

    def test_questions_that_cannot_be_undone_only_take_a_no(self):
        for title, role, allowed in (("Ta bort plan", QMessageBox.ButtonRole.DestructiveRole, False),
                                     ("Bryt låset", QMessageBox.ButtonRole.AcceptRole, False),
                                     ("Kasta utcheckningen", QMessageBox.ButtonRole.AcceptRole, False),
                                     ("Checka ut planen", QMessageBox.ButtonRole.AcceptRole, True)):
            with self.subTest(title):
                box = ours(QMessageBox())
                box.setWindowTitle(title)
                box.setText("Är du säker?")
                box.addButton("Ja", role)
                box.addButton("Avbryt", QMessageBox.ButtonRole.RejectRole)
                text = self.shown(box)
                self.assertIn("Är du säker?", text)
                self.driver.button(number(text, "Avbryt"))
                if allowed:
                    self.driver.button(number(text, "Ja"))
                else:
                    with self.assertRaises(DriverError):
                        self.driver.button(number(text, "Ja"))
                box.close()


class FileTests(WindowCase):
    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def test_the_delivery_file_is_saved_to_the_given_path(self):
        self.plan()
        target = self.folder / "plan.json"
        taken = self.folder / "finns.json"
        taken.write_text("orörd")

        def script():
            for path, name in ((taken, "finns redan"), (target, "plan.json")):
                text, failed = yield "oppna_fonster", {"fonster": "leverans"}
                self.assertFalse(failed, text)
                text, failed = yield "styr_fonster", {"falt": [{"kontroll": number(text, "Spara som JSON-fil"), "varde": "ja"}]}
                self.assertFalse(failed, text)
                text, failed = yield "styr_fonster", {"tryck": number(text, "Spara fil"), "fil": str(path)}
                self.assertEqual(failed, path is taken, text)
                self.assertIn(name, text)

        self.talk(script())
        self.assertEqual(taken.read_text(), "orörd")
        self.assertIn("features", json.loads(target.read_text(encoding="utf-8")))
        self.assertFalse(file_choice.waiting())

    def test_a_file_dialog_takes_one_answer_and_checks_it(self):
        there = self.folder / "plan.gpkg"
        there.write_bytes(b"x")
        for path, wanted in ((there, str(there)), (self.folder / "borta.gpkg", ""), (Path("plan.gpkg"), "")):
            file_choice.answer(str(path))
            self.assertEqual(file_choice.FileDialog.getOpenFileName(None, "", "", "GeoPackage (*.gpkg)")[0], wanted)
            self.assertEqual(bool(file_choice.problem), not wanted)
            self.assertFalse(file_choice.waiting())
        file_choice.answer(str(there))
        self.assertEqual(file_choice.FileDialog.getSaveFileName(None, "", "", "GeoPackage (*.gpkg)")[0], "")
        file_choice.answer(str(there))
        self.assertEqual(file_choice.FileDialog.getOpenFileName(None, "", "", "JSON (*.json)")[0], "")
        file_choice.answer(str(self.folder))
        self.assertEqual(file_choice.FileDialog.getExistingDirectory(None, ""), str(self.folder))
        with mock.patch("qgis.PyQt.QtWidgets.QFileDialog.getExistingDirectory", return_value="vald"):
            self.assertEqual(file_choice.FileDialog.getExistingDirectory(None, ""), "vald")


class LayoutTests(WindowCase):
    def test_the_plan_map_is_made_and_exported(self):
        self.plan()
        project = self.controller.project
        self.addCleanup(project.layoutManager().clear)
        plugin = DetaljplanPlugin(self.iface)
        plugin.controller = self.controller
        plugin._catalog = lambda: self.catalog
        self.toolbar.commands = {"exempellayout": plugin.create_example_sheet}
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(self.iface, "openLayoutDesigner", create=True) as opened:
            target = Path(folder) / "karta.pdf"

            def script():
                text, failed = yield "exportera_pdf", {"fil": str(target)}
                self.assertTrue(failed)
                text, failed = yield "skapa_plankarta", {"format": "A3 liggande"}
                self.assertFalse(failed, text)
                self.assertIn("Skapade layouten", text)
                text, failed = yield "teckenforklaring", {}
                self.assertFalse(failed, text)
                text, failed = yield "exportera_pdf", {"fil": str(target)}
                self.assertFalse(failed, text)
                text, failed = yield "exportera_pdf", {"fil": str(target)}
                self.assertTrue(failed)
                self.assertIn("finns redan", text)

            self.talk(script())
            self.assertGreater(target.stat().st_size, 1000)
            opened.assert_called_once()

    def test_messages_can_be_read_afterwards(self):
        notices.push(self.iface.messageBar(), "Rita Detaljplan", "Något hände.")

        def script():
            text, failed = yield "las_meddelanden", {}
            self.assertFalse(failed, text)
            self.assertIn("Klart: Något hände.", text)

        self.talk(script())


class DescriptionTests(WindowCase):
    """Tagga planbeskrivning: ett eget fönster som inte låser QGIS."""

    def test_the_description_is_opened_tagged_and_linked(self):
        from test_planbeskrivning_knapp import make_docx, para
        self.plan()
        self.addCleanup(self.toolbar.close_planbeskrivning)
        with tempfile.TemporaryDirectory() as folder:
            document = make_docx(Path(folder) / "beskrivning.docx", para("Syfte", "Rubrik1") + para("Syftet är bostäder.")
                                 + para("Trafik", "Rubrik1") + para("Gatan byggs om."))

            def script():
                text, failed = yield "oppna_fonster", {"fonster": "planbeskrivning"}
                self.assertFalse(failed, text)
                self.assertIn("Fönster:", text)
                self.assertNotIn("(utan namn)", text)
                text, failed = yield "styr_fonster", {"tryck": number(text, "Välj"), "fil": str(document)}
                self.assertFalse(failed, text)
                self.assertIn("beskrivning.docx", text)
                text, failed = yield "styr_fonster", {"tryck": number(text, "2 Taggning")}
                self.assertFalse(failed, text)
                self.assertRegex(text, r"rad 1 \(vald\): Syfte\s+rad 2: Trafik")
                text, failed = yield "styr_fonster", {"falt": [{"kontroll": number(text, "Avsnitt"), "varde": "2"}]}
                self.assertFalse(failed, text)
                self.assertRegex(text, r"kort \(valt\) \| .*Trafik / Gatan byggs om")
                text, failed = yield "styr_fonster", {"falt": [{"kontroll": number(text, "Tema"), "varde": "Konsekvenser"}]}
                self.assertFalse(failed, text)
                self.assertIn("1 av 2 avsnitt får en tagg", text)
                text, failed = yield "styr_fonster", {"tryck": number(text, "4 Kontroll")}
                self.assertFalse(failed, text)
                self.assertIn("Leveranskopia", text)
                copy = Path(folder) / "leverans.docx"
                text, failed = yield "styr_fonster", {"tryck": number(text, "Spara"), "fil": str(copy)}
                self.assertFalse(failed, text)
                self.assertIn("Ange fil igen", text)  # kontrollen har fel: en fråga kommer före filrutan
                self.assertFalse(copy.exists())
                text, failed = yield "styr_fonster", {"tryck": number(text, "Yes"), "fil": str(copy)}
                self.assertFalse(failed, text)
                self.assertTrue(copy.exists(), text)

            self.talk(script())


if __name__ == "__main__":
    unittest.main()
