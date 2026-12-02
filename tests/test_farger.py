"""Färgerna för användningsområden: den valda färgplattan, att katalogens färgnamn stämmer med BFS 2020:6, och att paletten
håller ihop så att ingen färg tar över kartan (kräver QGIS Python)."""
import itertools
import json
import math
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from plan_case import HAVE_QGIS, PlanCase  # noqa: E402

if HAVE_QGIS:
    from qgis.core import QgsProject
    from qgis.PyQt.QtGui import QColor

    from rita_detaljplan.core.project import upgrade_symbology
    from rita_detaljplan.core.symbology import FARGER, NO_COLOUR_NAMES, has_current_colours

CATALOG = ROOT / "rita_detaljplan" / "data" / "planbestammelsekatalog.json"

# Färgnamn per användning i BFS 2020:6, avsnitt 4 till 6 (Boverkets allmänna råd om redovisning av reglering i detaljplan).
# Katalogen skriver GCVÄG där föreskriften skriver GC-VÄG.
BFS_2020_6 = {
    "TORG": "Ljusgrå", "VÄG": "Ljusgrå", "GATA": "Ljusgrå", "GCVÄG": "Ljusgrå", "P-PLATS": "Ljusgrå",
    "PARK": "Ljusgrön", "NATUR": "Ljusgrön", "SKYDD": "Ljusgrön",
    "B": "Gul", "C": "Brun", "D": "Röd", "E": "Blågrå", "F": "Grå", "G": "Grå", "H": "Brun", "J": "Blågrå", "K": "Brun",
    "L": "Grön", "M": "Lila", "N": "Grön", "O": "Orange", "P": "Grå", "R": "Orange", "S": "Röd", "T": "Grå", "U": "Röd",
    "V": "Grå", "Z": "Beige", "Y": "Rosa", "W": "Blå",
}

# Färgplattan ("lite mer färg"): bokens akvarellfärger utjämnade till ett gemensamt band av ljushet och mättnad.
# Färgplatta: användarens palett (kolumnen Kulör), mappad till BFS 2020:6:s färgnamn. Y (annan kvartersmark) saknas i
# tabellen och behåller sin rosa; parkering på kvartersmark (P) är Grå (tabellen anger en ljusare grå för P).
PALETT = {
    "Gul": (255, 228, 133),
    "Brun": (179, 169, 148),
    "Beige": (220, 207, 166),
    "Orange": (235, 181, 127),
    "Röd": (219, 154, 142),
    "Rosa": (249, 180, 191),
    "Lila": (195, 177, 214),
    "Blå": (169, 207, 234),
    "Blågrå": (154, 172, 184),
    "Grön": (143, 203, 138),
    "Ljusgrön": (169, 224, 155),
    "Grå": (187, 191, 189),
    "Ljusgrå": (220, 224, 221),
    # bara i upphörda bestämmelser (äldre kataloger)
    "Cerise": (224, 160, 196),
    "Blågrön": (146, 206, 196),
    "Mörkgrön": (128, 184, 140),
    "Ljusblå": (186, 226, 250),
}
BEIGE = (220, 207, 166)  # Z verksamheter


def oklab(rgb):
    """sRGB (0-255) till OKLab (L, a, b)."""
    def linear(c):
        c /= 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (linear(c) for c in rgb)
    l = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3)
    m = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3)
    s = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3)
    return (0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s,
            1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s,
            0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s)


def distance(a, b):
    """Färgavstånd i OKLab gånger 100 (2 knappt märkbart, 5 tydligt, 10 klart skilda)."""
    return 100 * math.dist(oklab(a), oklab(b))


def uses():
    """(beteckning, färgnamn, formulering) för varje pågående användningsbestämmelse i katalogen (utom fritext). De upphörda
    följer äldre föreskrifter och har andra färger, se ``test_the_ceased_provisions_only_add_colour_names``."""
    entries = json.loads(CATALOG.read_text(encoding="utf-8"))["entries"]
    return [((e["beteckning"] or "").rstrip("#"), e["farg"], e["formulering"]) for e in entries
            if e["typ"] == "Användningsbestämmelse" and e.get("farg") and not e.get("slutar_galla")
            and not (e["beteckning"] or "").startswith("[")]


@unittest.skipUnless(HAVE_QGIS, "QGIS Python behövs")
class ColourTests(unittest.TestCase):
    def test_the_catalogue_uses_the_colour_names_of_bfs_2020_6(self):
        wrong = [f"{letter} {text}: katalogen {name}, BFS 2020:6 {BFS_2020_6.get(letter)}"
                 for letter, name, text in uses() if BFS_2020_6.get(letter) != name]
        self.assertEqual(wrong, [])
        self.assertEqual({letter for letter, _name, _text in uses()}, set(BFS_2020_6), "samma användningar")

    def test_the_colour_names_have_the_chosen_palette(self):
        self.assertEqual(dict(FARGER), PALETT)

    def test_z_is_beige_o_and_r_are_orange_and_y_is_a_muted_rose(self):
        self.assertEqual(FARGER[BFS_2020_6["Z"]], BEIGE)
        red, green, blue = FARGER["Beige"]
        self.assertGreater(red, green, "beige är gulbrun")
        self.assertGreater(green, blue)
        self.assertLessEqual(red - green, 20, "beige är en dämpad gulbrun ton, inte orange")
        for letter in ("O", "R"):
            self.assertEqual(BFS_2020_6[letter], "Orange", letter)
        self.assertEqual(BFS_2020_6["Y"], "Rosa")

    def test_the_table_has_exactly_the_colour_names_of_the_catalogue(self):
        """Alla färgnamn utom "ingen färg" (äldre katalogers Ofärgad och Omålad) har en färg, och inga fler."""
        entries = json.loads(CATALOG.read_text(encoding="utf-8"))["entries"]
        self.assertEqual({e["farg"] for e in entries if e.get("farg")} - set(NO_COLOUR_NAMES), set(FARGER))

    def test_the_ceased_provisions_only_add_colour_names(self):
        entries = json.loads(CATALOG.read_text(encoding="utf-8"))["entries"]
        current = {e["farg"] for e in entries if e.get("farg") and not e.get("slutar_galla")}
        ceased = {e["farg"] for e in entries if e.get("farg") and e.get("slutar_galla")}
        self.assertLessEqual(current, set(FARGER))
        self.assertEqual(ceased - current - set(NO_COLOUR_NAMES), {"Cerise", "Blågrön", "Mörkgrön", "Ljusblå"})

    def test_no_colour_takes_over_the_map(self):
        """Alla färger är ljusa och dämpade: ett smalt band av ljushet och en gräns för mättnaden (OKLCH)."""
        for name, rgb in FARGER.items():
            lightness, a, b = oklab(rgb)
            chroma = math.hypot(a, b)
            self.assertGreaterEqual(lightness, 0.70, f"{name} är för mörk")
            self.assertLessEqual(lightness, 0.96, name)
            self.assertLessEqual(chroma, 0.12, f"{name} är för intensiv")

    def test_the_colours_go_together_and_can_still_be_told_apart(self):
        """Inget par ligger närmare än 5 (tydligt skilda), och bandet av ljushet är smalt så att paletten hänger ihop."""
        closest = min((distance(a, b), x, y) for (x, a), (y, b) in itertools.combinations(FARGER.items(), 2))
        self.assertGreaterEqual(closest[0], 5, f"för lika: {closest[1]} och {closest[2]}")
        lightness = [oklab(rgb)[0] for rgb in FARGER.values()]
        self.assertLessEqual(max(lightness) - min(lightness), 0.26)


@unittest.skipUnless(HAVE_QGIS, "QGIS Python behövs")
class SavedProjectColourTests(PlanCase):
    def beige(self):
        use = self.layers["anvandning_yta"]
        category = next(c for c in use.renderer().categories() if c.value() == "Beige")
        colour = category.symbol().symbolLayer(0).color()
        return colour.red(), colour.green(), colour.blue()

    def test_a_project_saved_with_the_old_colours_is_restyled_with_the_new_when_opened(self):
        use = self.layers["anvandning_yta"]
        self.assertTrue(has_current_colours(use))
        self.assertEqual(self.beige(), FARGER["Beige"])
        renderer = use.renderer()
        categories = renderer.categories()
        index = next(i for i, c in enumerate(categories) if c.value() == "Beige")
        old = categories[index].symbol().clone()
        old.symbolLayer(0).setColor(QColor(255, 203, 131))  # Z verksamheter som den ritades förut (orange)
        renderer.updateCategorySymbol(index, old)
        self.assertEqual(self.beige(), (255, 203, 131))
        self.assertFalse(has_current_colours(use))
        self.assertTrue(upgrade_symbology(QgsProject.instance()), "ritas om")
        self.assertTrue(has_current_colours(use))
        self.assertEqual(self.beige(), BEIGE)


@unittest.skipUnless(HAVE_QGIS, "QGIS Python behövs")
class SavedProjectSymbolClassTests(PlanCase):
    def test_a_project_saved_with_a_renderer_that_classes_on_one_symbol_is_restyled_when_opened(self):
        from qgis.core import QgsCategorizedSymbolRenderer
        from rita_detaljplan.core.symbology import has_current_symbol_class
        for table in ("egenskap_yta", "egenskap_linje"):
            layer = self.layers[table]
            self.assertTrue(has_current_symbol_class(layer, table), table)
            old = layer.renderer().clone()
            old.setClassAttribute("coalesce(\"symbol\", '')")  # som äldre versioner klassade: på ett enda värde
            layer.setRenderer(old)
            self.assertFalse(has_current_symbol_class(layer, table), table)
            self.assertTrue(upgrade_symbology(QgsProject.instance()), f"{table} ritas om")
            self.assertTrue(has_current_symbol_class(layer, table), table)
            self.assertIsInstance(layer.renderer(), QgsCategorizedSymbolRenderer)


@unittest.skipUnless(HAVE_QGIS, "QGIS Python behövs")
class SavedProjectLabelPositionTests(PlanCase):
    def test_a_project_saved_with_texts_that_follow_the_visible_part_is_restyled_when_opened(self):
        from qgis.core import Qgis
        from rita_detaljplan.core.symbology import has_fixed_label_position
        for table in ("anvandning_yta", "egenskap_yta"):
            layer = self.layers[table]
            self.assertTrue(has_fixed_label_position(layer, table), table)
            old = layer.labeling().clone()
            settings = old.settings()
            settings.placement = Qgis.LabelPlacement.Horizontal  # som egenskapsytornas texter var förut
            settings.centroidWhole = False
            settings.geometryGeneratorEnabled = False
            old.setSettings(settings)
            layer.setLabeling(old)
            self.assertFalse(has_fixed_label_position(layer, table), table)
            self.assertTrue(upgrade_symbology(QgsProject.instance()), f"{table} ritas om")
            self.assertTrue(has_fixed_label_position(layer, table), table)


if __name__ == "__main__":
    unittest.main()
