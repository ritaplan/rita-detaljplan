"""Rutan för en ny plan: omslaget med kartan, märket och versionen."""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from qgis.testing import start_app

app = start_app()

from qgis.PyQt.QtCore import QRect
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

    def test_the_window_grows_with_the_database_fields_but_stays_on_the_screen(self):
        self.dialog.show()
        self.dialog.use_postgis.setChecked(True)
        settle()
        room = self.dialog.screen().availableGeometry()
        self.assertLessEqual(self.dialog.height(), room.height())
        self.assertLessEqual(self.dialog.width(), room.width())
        if self.dialog._needed() <= room.height():
            self.assertGreaterEqual(self.dialog.height(), self.dialog._needed())
        inside = QRect(self.dialog.rect())
        self.assertTrue(inside.contains(self.dialog.card.geometry()))

    def test_the_map_has_the_red_of_the_brand_and_the_card_does_not(self):
        self.dialog.show()
        settle()
        red = self.dialog.grab().toImage()
        with mock.patch.object(NewPlanDialog, "TINT", ""):
            plain = self.dialog.grab().toImage()
        self.assertNotEqual(red.pixelColor(200, 100), plain.pixelColor(200, 100))
        card = self.dialog.card.geometry().center()
        self.assertEqual(red.pixelColor(card), plain.pixelColor(card))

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
