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

    def test_the_map_is_to_the_left_above_or_hidden_so_that_the_fields_always_fit(self):
        canvas = self.over(780, 780)
        self.dialog.name.setText("Rita")  # provskärmen är bara 800 punkter bred
        self.dialog.show()
        for width, height, place in ((780, 780, "left"), (500, 790, "above"), (500, 420, "hidden")):
            with self.subTest(place):
                canvas.resize(width, height)
                settle()
                side, card = self.dialog.side, self.dialog.card.geometry()
                self.assertEqual(side.isVisible(), place != "hidden")
                if place == "left":
                    self.assertEqual(side.geometry().right() + 1, card.left())
                    self.assertEqual(card.height(), self.dialog.height())
                    self.assertLessEqual(self.dialog._fields.layout().totalMinimumSize().width(), cover_window.CARD)
                elif place == "above":
                    self.assertEqual(side.geometry().bottom() + 1, card.top())
                else:
                    self.assertEqual(card, self.dialog.rect())

    def test_the_database_fields_do_not_change_the_window(self):
        canvas = self.over(780, 780)
        self.dialog.show()
        self.dialog.use_postgis.setChecked(True)
        settle()
        self.check_place(canvas)
        self.assertTrue(self.dialog.postgis_box.isVisible())

    def test_the_map_gives_way_to_the_fields_in_a_small_map(self):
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
        self.assertLessEqual(self.dialog.height(), max(self.dialog._card_height(), cover_window.HEIGHT))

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
