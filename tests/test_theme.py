"""Färgerna i dialogerna går att läsa i ljust och mörkt tema (gui.theme)."""
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from qgis_app import get_app  # noqa: E402

get_app()

from qgis.PyQt.QtGui import QColor, QGuiApplication, QPalette  # noqa: E402
from qgis.PyQt.QtWidgets import QLabel  # noqa: E402

from rita_detaljplan.gui import theme  # noqa: E402

# bakgrunder i QGIS teman: dialogen och listorna i standardtemat, Blend of Gray och Night Mapping
LIGHT, DARK = ("#ffffff", "#efefef"), ("#323232", "#202020", "#4a4a4a")


def luminance(colour: str) -> float:
    parts = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in QColor(colour).getRgbF()[:3]]
    return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]


def contrast(a: str, b: str) -> float:
    high, low = sorted((luminance(a), luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


class ThemeTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(QGuiApplication.setPalette, QGuiApplication.palette())

    def use(self, background: str) -> None:
        palette = QPalette()
        palette.setColor(QPalette.ColorRole.Window, QColor(background))
        QGuiApplication.setPalette(palette)

    def test_all_text_colours_have_enough_contrast(self):
        for index, backgrounds in enumerate((LIGHT, DARK)):
            for kind, pair in theme.COLOURS.items():
                for background in backgrounds:
                    self.assertGreaterEqual(contrast(pair[index], background), 4.5, f"{kind} mot {background}")

    def test_the_field_colours_set_both_background_and_text(self):
        for style in (*theme.REQUIRED, *theme.INVALID):
            background, text = re.findall("#[0-9a-f]{6}", style)
            self.assertGreaterEqual(contrast(background, text), 4.5, style)

    def test_the_colour_follows_the_theme(self):
        self.use("#efefef")
        self.assertEqual(theme.colour("error"), theme.COLOURS["error"][0])
        self.use("#323232")
        self.assertEqual(theme.colour("error"), theme.COLOURS["error"][1])

    def test_icons_already_shown_follow_when_the_theme_changes(self):
        from unittest import mock

        from qgis.PyQt.QtWidgets import QToolBar

        from rita_detaljplan.gui import icons
        bar = QToolBar()
        self.addCleanup(bar.deleteLater)
        ours, foreign = bar.addAction(icons.icon("open.svg"), "Öppna"), bar.addAction("Annan")
        def shown():
            return ours.icon().pixmap(24, 24).toImage()
        before = shown()
        with mock.patch.object(theme, "is_dark", return_value=True):
            icons.refresh(bar)
            dark = shown()
            self.assertEqual(dark, icons.icon("open.svg").pixmap(24, 24).toImage())
        self.assertNotEqual(before, dark)
        self.assertTrue(foreign.icon().isNull())
        icons.refresh(bar)
        self.assertEqual(shown(), before)

    def test_the_qgis_theme_goes_before_a_palette_that_does_not_match(self):
        import tempfile
        from unittest import mock

        from qgis.core import QgsApplication
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        (Path(folder.name) / "variables.qss").write_text("@background: #323232\n@text: #aaa\n", encoding="utf-8")
        self.use("#efefef")
        with mock.patch.object(QgsApplication, "themeName", return_value="Night Mapping"), \
                mock.patch.object(QgsApplication, "uiThemes", return_value={"Night Mapping": folder.name}):
            self.assertTrue(theme.is_dark())
        self.assertFalse(theme.is_dark())

    def test_muted_text_is_not_disabled(self):
        label = theme.mute(QLabel("Förklaring"))
        self.assertTrue(label.isEnabled())
        self.assertIn(theme.colour("muted"), label.styleSheet())

    def test_no_dialog_greys_out_text_or_uses_a_fixed_red(self):
        for path in sorted((ROOT / "rita_detaljplan" / "gui").glob("*.py")):
            if path.name == "theme.py":
                continue
            text = path.read_text(encoding="utf-8")
            self.assertNotRegex(text, r"(?i)(note|hint|intro|label|description)\.setEnabled\(False\)", path.name)
            self.assertNotRegex(text, r"color: ?#(b3261e|b00020)", path.name)


if __name__ == "__main__":
    unittest.main()
