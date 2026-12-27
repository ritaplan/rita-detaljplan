"""Pluginets fönster: samma stil för alla dialoger och frågor."""
import os
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:
    from qgis.testing import start_app
    start_app()
    from qgis.core import QgsSettings
    from qgis.PyQt.QtCore import Qt
    from qgis.PyQt.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QFrame, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
                                     QListWidget, QMainWindow, QMessageBox, QToolButton, QVBoxLayout, QWidget)

    from rita_detaljplan.gui import dialog_window
    from rita_detaljplan.gui.dialog_window import (BESIDE, SHARE, SMALL, TOP, WIDTH, AppWindow, DialogWindow, InputDialog,
                                                   MessageBox, style)
    from rita_detaljplan.gui.side_tabs import SideTabs
    HAVE_QGIS = True
except ImportError:
    HAVE_QGIS = False

PACKAGE = Path(__file__).resolve().parent.parent / "rita_detaljplan"


class SourceTests(unittest.TestCase):
    def test_every_dialog_and_question_uses_the_common_style(self):
        for path in PACKAGE.rglob("*.py"):
            if path.name in ("dialog_window.py", "dialogs.py", "window_driver.py"):
                continue
            text = path.read_text(encoding="utf-8")
            with self.subTest(path.name):
                self.assertIsNone(re.search(r"^class \w+\(QDialog\)", text, re.M))
                for names in re.findall(r"from [\w.]*QtWidgets import (\([^)]*\)|[^\n]*)", text):
                    self.assertNotRegex(names, r"\b(QMessageBox|QInputDialog|QProgressDialog)\b")


@unittest.skipUnless(HAVE_QGIS, "kräver QGIS")
class DialogWindowTests(unittest.TestCase):
    def dialog(self):
        dialog = DialogWindow()
        self.addCleanup(dialog.deleteLater)
        dialog.setWindowTitle("Kopiera plan")
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel("Text"))
        layout.addWidget(self.buttons)
        return dialog

    def test_the_window_has_its_own_title_bar_that_follows_the_title(self):
        dialog = self.dialog()
        dialog.show()
        self.assertTrue(dialog.windowFlags() & Qt.WindowType.FramelessWindowHint)
        self.assertEqual(dialog.title_bar.title.text(), "Kopiera plan")
        dialog.setWindowTitle("Kopiera <b>planer</b>")
        self.assertEqual(dialog.title_bar.title.text(), "Kopiera <b>planer</b>")
        self.assertEqual(dialog.title_bar.title.textFormat(), Qt.TextFormat.PlainText)

    def test_the_cross_closes_the_window_as_cancelled(self):
        dialog = self.dialog()
        rejected = mock.Mock()
        dialog.rejected.connect(rejected)
        dialog.show()
        dialog.title_bar.close_button.click()
        self.assertTrue(dialog.isHidden())
        rejected.assert_called_once()

    def test_only_the_button_that_does_the_work_is_coloured(self):
        dialog = self.dialog()
        dialog.show()
        self.assertTrue(self.buttons.button(QDialogButtonBox.StandardButton.Ok).property("primary"))
        self.assertFalse(self.buttons.button(QDialogButtonBox.StandardButton.Cancel).property("primary"))

    def test_a_chosen_size_applies_to_the_content_and_is_kept_when_shown_again(self):
        dialog = self.dialog()
        dialog.resize(420, 300)
        dialog.show()
        self.assertEqual(dialog.height(), 300 + dialog.title_bar.sizeHint().height())
        dialog.hide()
        dialog.resize(500, 400)
        dialog.show()
        self.assertEqual((dialog.width(), dialog.height()), (500, 400))

    def test_a_window_that_the_user_has_resized_opens_just_as_big_next_time(self):
        with mock.patch.object(dialog_window, "SIZES", f"prov_{os.getpid()}"):
            self.addCleanup(QgsSettings().remove, dialog_window.SIZES)
            first = self.dialog()
            first.show()
            first.resize(first.width() - 70, first.height() + 90)  # t.ex. skärmens val: ska inte sparas
            first.hide()
            self.assertIsNone(first.remembered_size())
            first.show()
            first.user_resizes()
            first.resize(first.width() - 30, first.height() + 40)
            first.hide()
            again = self.dialog()
            again.show()
            self.assertEqual(again.size(), first.size())
            self.assertTrue(again.title_bar.isVisible())

    def test_a_remembered_size_always_fits_the_screen_and_the_content(self):
        with mock.patch.object(dialog_window, "SIZES", f"prov_{os.getpid()}"):
            self.addCleanup(QgsSettings().remove, dialog_window.SIZES)
            for stored in ("9000x9000", "5x5", "skräp"):
                QgsSettings().setValue(f"{dialog_window.SIZES}/DialogWindow", stored)
                dialog = self.dialog()
                dialog.show()
                room = dialog.screen().availableGeometry().size()
                self.assertLessEqual(dialog.width(), room.width(), stored)
                self.assertLessEqual(dialog.height(), room.height(), stored)
                self.assertGreaterEqual(dialog.height(), dialog.layout().totalMinimumSize().height(), stored)

    def test_content_is_not_squeezed_even_when_it_is_higher_than_two_thirds_of_the_screen(self):
        dialog = self.dialog()
        for number in range(26):
            dialog.layout().addWidget(QCheckBox(str(number)))
        dialog.show()
        room = dialog.screen().availableGeometry().height()
        self.assertGreaterEqual(dialog.height(), min(dialog.layout().totalMinimumSize().height(), room))

    def test_a_dialogs_own_rules_are_added_to_the_common_ones(self):
        dialog = self.dialog()
        dialog.setStyleSheet("QLabel { color: red; }")
        self.assertTrue(dialog.styleSheet().startswith(style()))
        self.assertTrue(dialog.styleSheet().endswith("QLabel { color: red; }"))
        self.assertNotIn("@", style(), "alla färger ska vara ifyllda")

    def test_the_images_of_the_controls_exist(self):
        for name in re.findall(r'url\("([^"]+)"\)', style()):
            self.assertTrue(Path(name).is_file(), name)

    def test_every_dialog_opens_at_the_same_place_over_the_map_and_inside_the_screen(self):
        window = QMainWindow()
        self.addCleanup(window.deleteLater)
        canvas = QLabel()
        window.setCentralWidget(canvas)
        window.show()
        room = window.screen().availableGeometry()
        window.setGeometry(room)
        iface = mock.Mock()
        iface.mapCanvas.return_value, iface.mainWindow.return_value = canvas, window
        few, more, large = DialogWindow(window), DialogWindow(window), DialogWindow(window)
        more.setMinimumWidth(600)
        large.resize(5000, 5000)
        question = MessageBox(QMessageBox.Icon.Question, "Fråga", "Vill du spara?", QMessageBox.StandardButton.Yes, window)
        opened = (few, more, large, question)
        with mock.patch("qgis.utils.iface", iface):
            for dialog in opened:
                if dialog is not question:
                    QVBoxLayout(dialog).addWidget(QLabel("Text"))
                dialog.show()
        middle = canvas.mapToGlobal(canvas.rect().center()).x()
        below = canvas.mapToGlobal(canvas.rect().topLeft()).y() + TOP
        for dialog in opened:
            self.assertTrue(room.contains(dialog.geometry()), dialog.geometry())
            self.assertLessEqual(abs(dialog.geometry().center().x() - middle), 1)
        for dialog in (few, more, question):
            self.assertEqual(dialog.y(), below)
        share = int(room.width() * SHARE)
        self.assertEqual([d.width() for d in (few, more, large)], [min(SMALL, share), min(WIDTH, share), room.width() - 2 * BESIDE])

    def test_a_dialog_stays_inside_the_map_when_its_content_fits_there(self):
        """Panelerna bredvid kartan ska synas. Ryms inte innehållet i kartan går dialogen utanför, men aldrig utanför skärmen."""
        window = QMainWindow()
        self.addCleanup(window.deleteLater)
        middle, canvas = QWidget(), QLabel()
        row = QHBoxLayout(middle)
        side = QLabel("Lager")
        side.setFixedWidth(200)
        row.addWidget(side)
        row.addWidget(canvas, 1)
        window.setCentralWidget(middle)
        window.show()
        window.setGeometry(window.screen().availableGeometry())
        row.activate()
        iface = mock.Mock()
        iface.mapCanvas.return_value, iface.mainWindow.return_value = canvas, window
        wide, needs_more = DialogWindow(window), DialogWindow(window)
        QVBoxLayout(wide).addWidget(QLabel("Text"))
        wide.resize(5000, 5000)
        field = QLineEdit()
        field.setMinimumWidth(canvas.width() + 40)
        QVBoxLayout(needs_more).addWidget(field)
        with mock.patch("qgis.utils.iface", iface):
            wide.show()
            needs_more.show()
        left = canvas.mapToGlobal(canvas.rect().topLeft()).x()
        self.assertGreaterEqual(wide.x(), left)
        self.assertLessEqual(wide.geometry().right(), left + canvas.width())
        self.assertLessEqual(wide.geometry().bottom(), canvas.mapToGlobal(canvas.rect().bottomLeft()).y())
        self.assertGreater(needs_more.width(), canvas.width())
        self.assertTrue(window.screen().availableGeometry().contains(needs_more.geometry()))

    def test_a_remembered_size_works_for_a_dialog_with_wrapped_text(self):
        with mock.patch.object(dialog_window, "SIZES", f"prov_{os.getpid()}"):
            self.addCleanup(QgsSettings().remove, dialog_window.SIZES)
            QgsSettings().setValue(f"{dialog_window.SIZES}/DialogWindow", "500x5")
            dialog = self.dialog()
            text = QLabel("En lång förklaring. " * 30)
            text.setWordWrap(True)
            dialog.layout().insertWidget(0, text)
            dialog.show()
            self.assertEqual(dialog.width(), 500)
            self.assertGreaterEqual(dialog.height(), text.heightForWidth(text.width()) + self.buttons.height())

    def test_the_fields_stay_together_when_the_window_is_made_higher(self):
        dialog = self.dialog()
        first, second = QLineEdit(), QLineEdit()
        dialog.layout().insertWidget(1, first)
        dialog.layout().insertWidget(2, second)
        dialog.show()
        before = second.y() - first.y()
        dialog.resize(dialog.width(), dialog.height() + 200)
        dialog.layout().activate()
        self.assertEqual(second.y() - first.y(), before)

    def test_a_larger_window_has_the_same_style_and_its_buttons_in_the_header(self):
        window = AppWindow()
        self.addCleanup(window.deleteLater)
        header = QFrame()
        QHBoxLayout(header)
        window.set_header(header)
        window.setCentralWidget(header)
        window.show()
        self.assertTrue(window.windowFlags() & Qt.WindowType.FramelessWindowHint)
        self.assertTrue(window.styleSheet().startswith(style()))
        header.findChild(QToolButton, dialog_window.CLOSE).click()
        self.assertTrue(window.isHidden())

    def test_a_group_becomes_a_box_unless_it_holds_a_list(self):
        dialog = self.dialog()
        fields, rows = QGroupBox("Värden"), QGroupBox("Rader")
        for group, content in ((fields, QLineEdit()), (rows, QListWidget())):
            QVBoxLayout(group).addWidget(content)
            dialog.layout().addWidget(group)
        dialog.show()
        self.assertIsNone(fields.property("card"))
        self.assertEqual(rows.property("card"), "none", "listan är redan en ruta")

    def test_the_menu_to_the_left_shows_what_is_done_and_what_is_missing(self):
        tabs = SideTabs()
        self.addCleanup(tabs.deleteLater)
        tabs.resize(500, 300)
        tabs.add(QLabel("a"), "Plan", "side-plan")
        tabs.add(QLabel("b"), "Beslut", "side-decision")
        tabs.show()

        def mark():
            row = tabs.tabBar().tabRect(1)
            image = tabs.tabBar().grab().toImage()
            scale = image.devicePixelRatio()
            colour = image.pixelColor(int((row.right() - 2 * 8 - 12) * scale), int(row.center().y() * scale))
            return "röd" if colour.red() > 180 and colour.green() < 90 else "grön" if colour.green() > 120 and colour.red() < 80 else None
        self.assertIsNone(mark())
        tabs.set_done(1, True)
        self.assertEqual(mark(), "grön")
        tabs.setTabText(1, "Beslut ✘")
        self.assertEqual(mark(), "röd", "det som saknas går före bocken")
        self.assertFalse(tabs.tabIcon(1).isNull())

    def test_a_question_returns_the_button_and_marks_the_default(self):
        yes, no = QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No
        with mock.patch.object(MessageBox, "exec", return_value=yes.value):
            self.assertEqual(MessageBox.question(None, "Fråga", "Ska det göras?"), yes)
        box = MessageBox(QMessageBox.Icon.Question, "Fråga", "Ska det göras?", yes | no)
        self.addCleanup(box.deleteLater)
        box.setDefaultButton(no)
        box.show()
        self.assertTrue(box.button(no).property("primary"))
        self.assertFalse(box.button(yes).property("primary"))
        self.assertTrue(box.title_bar.close_button.isHidden(), "frågan besvaras med knapparna")
        self.assertGreaterEqual(box.height(), box.layout().totalMinimumSize().height())

    def test_an_input_question_returns_the_text_only_when_accepted(self):
        def answer(box):
            box.show()
            self.assertIsNotNone(box.title_bar)
            box.findChild(QLineEdit).setText("Laga kraft")
            return self.answer
        with mock.patch.object(InputDialog, "exec", answer):
            self.answer = QDialog.DialogCode.Accepted
            self.assertEqual(InputDialog.getText(None, "Skrivskydda", "Skäl:"), ("Laga kraft", True))
            self.answer = QDialog.DialogCode.Rejected
            self.assertEqual(InputDialog.getText(None, "Skrivskydda", "Skäl:"), ("", False))
        with mock.patch.object(InputDialog, "exec", return_value=QDialog.DialogCode.Accepted):
            self.assertEqual(InputDialog.getItem(None, "Format", "Pappersformat:", ["A1", "A3"], 1, False), ("A3", True))


if __name__ == "__main__":
    unittest.main()
