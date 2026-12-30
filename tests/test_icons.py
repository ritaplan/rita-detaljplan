"""Ikonerna, och knapparna som delas av flera verktyg."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:
    from qgis.PyQt.QtGui import QAction
    from qgis.PyQt.QtWidgets import QToolBar

    from rita_detaljplan.gui.tool_groups import ToolButton, ToolGroups
    HAVE_QGIS = True
except ImportError:
    HAVE_QGIS = False

ROOT = Path(__file__).resolve().parent.parent
ICONS = ROOT / "rita_detaljplan" / "icons"


class IconTests(unittest.TestCase):
    """Samma ikon används i ljust och mörkt tema."""

    def test_there_is_one_file_for_each_icon(self):
        self.assertFalse((ICONS / "dark").exists())

    def test_every_entry_in_the_plugin_menu_has_an_icon(self):
        import re
        source = (ROOT / "rita_detaljplan" / "plugin.py").read_text(encoding="utf-8")
        entries = re.findall(r'self\._add_action\("([^"]+)", .*', source)
        self.assertGreater(len(entries), 10)
        for line in re.findall(r'self\._add_action\("[^"]+", .*', source):
            if "shield.add(" in source.split(line)[0][-30:]:
                continue  # skölden visar hur den senaste kontrollen gick
            name = re.search(r'icon\("([\w-]+\.svg)"\)', line)
            self.assertIsNotNone(name, line)
            self.assertTrue((ICONS / name.group(1)).is_file(), line)

    def test_the_icons_in_the_handbook_exist(self):
        import re
        pages = [ROOT / "docs" / "anvandning.md", *sorted((ROOT / "docs" / "handbok").glob("*.md"))]
        found = [(page, src) for page in pages
                 for src in re.findall(r'<img src="([^"]+/icons/[^"]+)"', page.read_text(encoding="utf-8"))]
        self.assertTrue(found)
        for page, src in found:
            self.assertTrue((page.parent / src).resolve().is_file(), f"{page.name}: {src} finns inte")

    @unittest.skipUnless(HAVE_QGIS, "kräver QGIS")
    def test_nothing_is_cut_off_at_the_edge_of_an_icon(self):
        """Den vita kanten är bredare än teckningen och kan annars hamna utanför bilden, som den gjorde för hjälplinjen."""
        import re

        from qgis.PyQt.QtCore import QByteArray, QRectF
        from qgis.PyQt.QtGui import QImage, QPainter
        from qgis.PyQt.QtSvg import QSvgRenderer
        for path in sorted(ICONS.glob("*.svg")):
            text, count = re.subn(r'viewBox="0 0 24 24" width="24" height="24"', 'viewBox="-4 -4 32 32"',
                                  path.read_text(encoding="utf-8"))
            if not count:
                continue
            image = QImage(160, 160, QImage.Format.Format_ARGB32)  # 5 bildpunkter per enhet, ikonen börjar på 20
            image.fill(0)
            painter = QPainter(image)
            QSvgRenderer(QByteArray(text.encode())).render(painter, QRectF(0, 0, 160, 160))
            painter.end()
            outside = sum(image.pixelColor(x, y).alpha() > 128 for x in range(160) for y in range(160)
                          if not (18 <= x <= 141 and 18 <= y <= 141))
            self.assertEqual(outside, 0, f"{path.name}: en del av teckningen ligger utanför bilden")

    @unittest.skipUnless(HAVE_QGIS, "kräver QGIS")
    def test_the_outline_of_every_icon_shows_against_a_dark_background(self):
        """Ytterst ligger en ljus kant: utan den försvinner svarta linjer i mörkt tema."""
        from qgis.PyQt.QtCore import QSize
        from qgis.PyQt.QtGui import QIcon
        from qgis.testing import start_app
        start_app()
        size = 96
        for path in sorted(ICONS.glob("*.svg")):
            image = QIcon(str(path)).pixmap(QSize(size, size)).toImage()
            size = image.width()
            edge = []
            for y in range(1, size - 1):
                row = [x for x in range(1, size - 1) if image.pixelColor(x, y).alpha() > 250]
                if row:
                    edge += [image.pixelColor(x, y).lightness() for x in (row[0], row[-1])]
            light = sum(value > 150 for value in edge) / len(edge)
            self.assertGreater(light, 0.8, f"{path.name}: teckningen saknar ljus kant")


@unittest.skipUnless(HAVE_QGIS, "kräver QGIS")
class ToolButtonTests(unittest.TestCase):
    def setUp(self):
        from qgis.testing import start_app
        start_app()
        self.bar = QToolBar()
        self.addCleanup(self.bar.deleteLater)
        self.a, self.b, self.c = (QAction(text, self.bar) for text in "abc")

    def test_the_button_shows_a_tool_that_can_be_used(self):
        button = ToolButton([self.a, self.b])
        self.assertIs(button.defaultAction(), self.a)
        self.a.setEnabled(False)
        self.assertIs(button.defaultAction(), self.b)
        self.assertTrue(button.isEnabled())
        self.b.setEnabled(False)
        self.assertIs(button.defaultAction(), self.a)
        self.assertFalse(button.isEnabled())

    def test_the_button_shows_the_tool_that_is_on(self):
        self.b.setCheckable(True)
        button = ToolButton([self.a, self.b])
        self.b.setChecked(True)
        self.assertIs(button.defaultAction(), self.b)
        self.b.setChecked(False)
        self.assertIs(button.defaultAction(), self.a)

    def test_only_a_sticky_tool_stays_on_the_button(self):
        button = ToolButton([self.a, self.b, self.c], sticky=[self.a, self.b])
        self.c.trigger()
        self.assertIs(button.defaultAction(), self.a)
        self.b.trigger()
        self.assertIs(button.defaultAction(), self.b)

    def test_the_groups_know_their_tools_and_stand_in_a_column_along_the_side(self):
        from qgis.PyQt.QtCore import Qt
        groups = ToolGroups(self.bar)
        shared = ToolButton([self.b, self.c])
        group = groups.add("Rita", self.a, shared)
        self.assertEqual(groups.tools, [self.a, self.b, self.c])
        self.assertIs(groups.button_for(self.c), shared)
        self.assertEqual(group.accessibleName(), "Rita")
        wide = group.sizeHint()
        self.bar.setOrientation(Qt.Orientation.Vertical)
        self.assertLess(group.sizeHint().width(), wide.width())
        self.assertGreater(group.sizeHint().height(), wide.height())


if __name__ == "__main__":
    unittest.main()
