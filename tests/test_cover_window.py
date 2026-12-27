"""Rutan för en ny plan: omslaget med kartan, märket och versionen."""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from qgis.testing import start_app

app = start_app()

from qgis.PyQt.QtCore import QPoint, QRect
from qgis.PyQt.QtWidgets import QWidget
from rita_detaljplan.core import storage
from rita_detaljplan.gui import cover_window
from rita_detaljplan.gui.about_dialog import metadata
from rita_detaljplan.gui.new_plan_dialog import NewPlanDialog


def settle():
    for _ in range(5):
        app.processEvents()


class CoverTests(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(storage, "postgis_connections", return_value={"planer": mock.Mock()})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.dialog = NewPlanDialog()
        self.addCleanup(self.dialog.deleteLater)

    def test_the_cover_shows_the_picture_the_name_the_version_and_the_website(self):
        self.assertFalse(self.dialog._picture.isNull())
        self.assertEqual(self.dialog.name.text(), "Rita Detaljplan")
        self.assertIn(metadata()["version"], self.dialog.version.text())
        self.assertIn('href="https://ritaplan.xyz"', self.dialog.website.text())

    def test_the_map_has_the_red_of_the_brand_and_the_card_does_not(self):
        self.dialog.show()
        settle()
        red = self.dialog.grab().toImage()
        with mock.patch.object(NewPlanDialog, "TINT", ""):
            plain = self.dialog.grab().toImage()
        self.assertNotEqual(red.pixelColor(200, 100), plain.pixelColor(200, 100))
        card = self.dialog.card.geometry().center()
        self.assertEqual(red.pixelColor(card), plain.pixelColor(card))

    def over(self, width, height):
        """En karta som rutan ligger över."""
        canvas = QWidget()
        self.addCleanup(canvas.deleteLater)
        canvas.setGeometry(5, 5, width, height)
        canvas.show()
        settle()
        patcher = mock.patch.object(NewPlanDialog, "_over", return_value=canvas)
        patcher.start()
        self.addCleanup(patcher.stop)
        return canvas

    def check_place(self, canvas, beside=cover_window.BESIDE, above=cover_window.ABOVE):
        inside = QRect(canvas.mapToGlobal(QPoint(0, 0)), canvas.size())
        self.assertEqual(self.dialog.geometry(), inside.adjusted(beside, above, -beside, -above))
        self.assertTrue(self.dialog.rect().contains(self.dialog.card.geometry()), "fälten ska alltid synas")
        if self.dialog.side.isVisible():
            self.assertTrue(self.dialog.rect().contains(self.dialog.side.geometry()))
            self.assertFalse(self.dialog.side.geometry().intersects(self.dialog.card.geometry()))

    def test_the_window_fills_the_map_and_follows_when_it_changes(self):
        canvas = self.over(780, 780)
        self.dialog.show()
        settle()
        self.check_place(canvas)
        for width, height in ((790, 500), (520, 780), (600, 420)):
            with self.subTest((width, height)):
                canvas.resize(width, height)
                settle()
                self.check_place(canvas)
        canvas.move(40, 20)
        settle()
        self.check_place(canvas)

    def test_the_database_fields_make_the_card_higher_but_not_the_window(self):
        canvas = self.over(780, 780)
        self.dialog.show()
        settle()
        low = self.dialog.card.height()
        self.dialog.use_postgis.setChecked(True)
        settle()
        self.assertGreater(self.dialog.card.height(), low)
        self.check_place(canvas)
        self.dialog.use_file.setChecked(True)
        settle()
        self.assertEqual(self.dialog.card.height(), low)

    def test_the_logos_give_way_to_the_fields_in_a_small_map(self):
        canvas = self.over(500, 340)
        self.dialog.show()
        settle()
        self.assertFalse(self.dialog.side.isVisible())
        self.check_place(canvas, cover_window.AIR, cover_window.AIR)
        self.assertTrue(self.dialog.rect().contains(QRect(self.dialog._buttons.itemAt(0).widget().mapTo(
            self.dialog, QPoint(0, 0)), self.dialog._buttons.itemAt(0).widget().size())), "knapparna ska synas")

    def test_without_a_map_the_window_is_as_high_as_its_fields_and_on_the_screen(self):
        self.dialog.show()
        settle()
        self.assertTrue(self.dialog.screen().availableGeometry().contains(self.dialog.geometry()))
        self.assertLessEqual(self.dialog.height(), self.dialog._card_height() + 2 * cover_window.SPACE)

    def test_both_the_plugin_and_rita_plan_have_their_logos(self):
        for label in (self.dialog.logo, self.dialog.brand):
            self.assertFalse(label.pixmap().isNull())
        self.assertNotEqual(self.dialog.logo.pixmap().toImage(), self.dialog.brand.pixmap().toImage())

    def test_the_heading_follows_the_window_title(self):
        self.dialog.setWindowTitle("Importera leverans")
        self.assertEqual(self.dialog.title_bar.title.text(), "Importera leverans")

    def test_a_missing_picture_does_not_stop_the_window(self):
        with mock.patch.object(cover_window, "PICTURE", Path("finns_inte.jpg")):
            dialog = NewPlanDialog()
            self.addCleanup(dialog.deleteLater)
            dialog.show()
            self.assertFalse(dialog.grab().isNull())


if __name__ == "__main__":
    unittest.main()
