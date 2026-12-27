"""Skölden på knappen Kontrollera planen: färgen följer den senaste kontrollen (kräver QGIS)."""
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from qgis_app import get_app  # noqa: E402

get_app()

from qgis.PyQt.QtWidgets import QAction  # noqa: E402

from rita_detaljplan.gui.check_shield import CHANGED, UNCHECKED, CheckShield, shield_icon  # noqa: E402
from rita_detaljplan.gui.icons import ICONS  # noqa: E402


def colour(icon) -> str:
    """Färgen på själva skölden, till vänster om tecknet."""
    return icon.pixmap(48, 48).toImage().pixelColor(12, 20).name()


class ShieldTests(unittest.TestCase):
    def test_each_result_has_its_own_icon(self):
        icons = [shield_icon(r) for r in (None, (1, 3), (0, 2), (0, 0))]
        self.assertEqual(len({colour(i) for i in icons}), 4)
        for path in ICONS.glob("validate*.svg"):
            self.assertTrue(ET.parse(path).getroot().tag.endswith("svg"), path.name)

    def test_the_shield_follows_the_check_the_changes_and_the_plan(self):
        action = QAction("Kontrollera planen")
        shield = CheckShield([action])
        self.assertEqual((colour(action.icon()), shield.tip), (colour(shield_icon(None)), UNCHECKED))
        shield.checked("a", 2, 1)
        self.assertEqual(colour(action.icon()), colour(shield_icon((2, 1))))
        self.assertIn("2 fel och 1 varning.", shield.tip)
        shield.follow("a")
        self.assertIsNotNone(shield.result)
        self.assertTrue(shield.changed())
        self.assertFalse(shield.changed(), "redan grå")
        self.assertEqual((colour(action.icon()), shield.tip), (colour(shield_icon(None)), CHANGED))
        shield.checked("a", 0, 0)
        self.assertEqual(colour(action.icon()), colour(shield_icon((0, 0))))
        shield.follow("b")
        self.assertEqual((shield.result, shield.tip), (None, UNCHECKED), "en annan plan")


if __name__ == "__main__":
    unittest.main()
