"""Ikonerna för ljust och mörkt tema, och knapparna som delas av flera verktyg."""
import re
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


def colours(path: Path) -> set:
    return set(re.findall(r"#[0-9a-fA-F]{6}\b", path.read_text(encoding="utf-8")))


class IconTests(unittest.TestCase):
    def test_every_icon_has_an_up_to_date_variant_for_a_dark_theme(self):
        from tools import build_dark_icons
        light = {p.name for p in ICONS.glob("*.svg")}
        self.assertEqual({p.name for p in (ICONS / "dark").glob("*.svg")}, light)
        for name in light:
            self.assertEqual((ICONS / "dark" / name).read_text(encoding="utf-8"),
                             build_dark_icons.dark((ICONS / name).read_text(encoding="utf-8")),
                             f"{name}: kör python tools/build_dark_icons.py")

    def test_the_yellow_is_the_one_housing_has_on_the_map(self):
        self.assertIn("#ffe485", colours(ICONS / "use.svg"))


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
