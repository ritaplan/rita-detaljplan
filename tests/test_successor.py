"""Efterträdare till bestämmelser från äldre kataloger (core.successor), och att importen använder dem när de är entydiga."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from plan_case import HAVE_QGIS, PlanCase, pick  # noqa: E402
from rita_detaljplan.core import bestammelse as bm  # noqa: E402
from rita_detaljplan.core import catalog as cat  # noqa: E402
from rita_detaljplan.core import successor  # noqa: E402

if HAVE_QGIS:
    from rita_detaljplan.controller import PlanController

SQUARE = [[0, 0], [10, 0], [10, 10], [0, 10], [0, 0]]


def entry(entry_id, kod, text, typ="Egenskapsbestämmelse", geometrityp="Yta/Volym", **extra):
    return cat.CatalogEntry(id=entry_id, kod=kod, formulering=text, typ=typ, anvandningsform="Kvartersmark",
                            geometrityp=geometrityp, borjar_galla=extra.pop("borjar_galla", "2020-10-01"), **extra)


def old(entry_id, kod, text, replaced_by, typ="Egenskapsbestämmelse", **extra):
    """En post från en äldre katalog: upphörd, ingen geometrityp, och en hänvisning till efterträdaren."""
    return entry(entry_id, kod, text, typ=typ, geometrityp="", borjar_galla="2015-01-02", slutar_galla="2020-09-30",
                 ersatts_av=tuple(replaced_by), **extra)


FREE = entry("aaaaaaaa-0000-4000-8000-000000000001", "DP_T_Hojd_Annan", "[högsta höjd:text]", beteckning="h#")
LEGACY = entry("aaaaaaaa-0000-4000-8000-000000000002", "DP_T_Utnytt_Aldre",
               "Annan utnyttjandegrad är angiven som [äldre bestämmelse:text]. Bestämmelsen har inte tolkats "
               "[orsak:text].", beteckning="e#")
FLOORS = entry("aaaaaaaa-0000-4000-8000-000000000003", "DP_T_Van_Aldre",
               "Högsta antal våningar är angivet som [antal:decimaltal]. Bestämmelsen har inte tolkats [orsak:text].",
               beteckning="[romerska siffror:text]", uttryckt_varde="Max")
OTHER = entry("aaaaaaaa-0000-4000-8000-000000000004", "DP_T_Annat_Annan", "[annat:text]", beteckning="a#")
MIDDLE = old("bbbbbbbb-0000-4000-8000-000000000001", "DP_T_Mellan", "Mellanled", [FREE.id])  # upphörd, pekar vidare

OLD_HEIGHT = old("bbbbbbbb-0000-4000-8000-000000000002", "DP_T_Gammal_Hojd",
                 "Högsta byggnadshöjd är [hojd:decimaltal] meter", [MIDDLE.id], beteckning="h#")
OLD_FLOORS = old("bbbbbbbb-0000-4000-8000-000000000003", "DP_T_Gammal_Van",
                 "Högsta antal våningar är angivet som [antal:decimaltal].", [FLOORS.id],
                 beteckning="[antal:decimaltal]")
OLD_AMBIGUOUS = old("bbbbbbbb-0000-4000-8000-000000000004", "DP_T_Tvetydig", "[omfattning:text]",
                    [FREE.id, OTHER.id], beteckning="[omfattning:text]#")
OLD_ORPHAN = old("bbbbbbbb-0000-4000-8000-000000000005", "DP_T_Utan_Efterman", "Gammal bestämmelse", [],
                 beteckning="[beteckning:text]")
OLD_LEGACY = old("bbbbbbbb-0000-4000-8000-000000000006", "DP_T_Gammal_Utnytt", "Utnyttjande", [LEGACY.id])

ALL = [FREE, LEGACY, FLOORS, OTHER, MIDDLE, OLD_HEIGHT, OLD_FLOORS, OLD_AMBIGUOUS, OLD_ORPHAN, OLD_LEGACY]


def small_catalog(*extra):
    return cat.Catalog(1, "test", "2026-01-01", [*ALL, *extra])


class SuccessorTests(unittest.TestCase):
    def setUp(self):
        self.catalog = small_catalog()

    def test_the_references_are_followed_through_an_entry_that_has_ceased_too(self):
        self.assertEqual([e.kod for e in successor.current_successors(self.catalog, OLD_HEIGHT)], ["DP_T_Hojd_Annan"])
        self.assertIs(successor.successor(self.catalog, OLD_HEIGHT, "egenskap_yta"), FREE)

    def test_several_current_successors_are_not_chosen_between(self):
        self.assertEqual(len(successor.current_successors(self.catalog, OLD_AMBIGUOUS)), 2)
        self.assertIsNone(successor.successor(self.catalog, OLD_AMBIGUOUS, "egenskap_yta"))

    def test_no_successor_gives_none(self):
        self.assertIsNone(successor.successor(self.catalog, OLD_ORPHAN, "egenskap_yta"))

    def test_the_successor_must_fit_the_layer_of_the_area(self):
        self.assertIsNone(successor.successor(self.catalog, OLD_HEIGHT, "anvandning_yta"))

    def test_a_reference_loop_does_not_hang(self):
        first = old("cccccccc-0000-4000-8000-000000000001", "A", "a", ["cccccccc-0000-4000-8000-000000000002"])
        second = old("cccccccc-0000-4000-8000-000000000002", "B", "b", [first.id])
        catalog = cat.Catalog(1, "test", "2026-01-01", [first, second])
        self.assertEqual(successor.current_successors(catalog, first), [])

    def test_a_free_text_entry_gets_the_whole_text_of_the_file_as_its_value(self):
        (value,) = successor.values_for(FREE, [{"beskrivning": "hojd", "variabelvarde": "3.5"}],
                                        "Högsta byggnadshöjd är 3,5 meter")
        self.assertEqual(value.value, "Högsta byggnadshöjd är 3,5 meter")

    def test_an_entry_for_older_provisions_gets_the_text_and_a_fixed_reason(self):
        values = successor.values_for(LEGACY, [], "Högst en huvudbyggnad")
        self.assertEqual([v.value for v in values], ["Högst en huvudbyggnad", successor.REASON])
        self.assertEqual(bm.check(LEGACY, values), [])

    def test_a_number_in_the_file_follows_along_by_name_with_its_type_and_unit(self):
        values = successor.values_for(FLOORS, [{"beskrivning": "antal", "variabelvarde": "3", "vardetyp": "max",
                                                "enhet": "antal"}], "Högsta antal våningar är angivet som III.")
        self.assertEqual((values[0].value, values[0].vardetyp, values[0].enhet), ("3", "max", "antal"))
        self.assertEqual(values[1].value, successor.REASON)

    def test_a_number_the_file_lacks_is_not_made_up(self):
        self.assertIsNone(successor.values_for(FLOORS, [], "Högsta antal våningar är angivet som III."))

    def test_floors_are_labelled_with_roman_numerals(self):
        values = successor.values_for(FLOORS, [{"beskrivning": "antal", "variabelvarde": "3", "vardetyp": "max",
                                                "enhet": "antal"}], "")
        self.assertEqual(successor.label_text(FLOORS, values), "III")
        self.assertEqual([successor.roman(n) for n in (1, 2, 4, 9, 14)], ["I", "II", "IV", "IX", "XIV"])

    def test_a_label_the_author_would_choose_gets_a_fallback_that_is_numbered(self):
        values = successor.values_for(FREE, [], "Högsta byggnadshöjd är 3,5 meter")
        self.assertIsNone(successor.label_text(FREE, values), "h# har ingen variabel: katalogens egen beteckning gäller")
        tokens = entry("dddddddd-0000-4000-8000-000000000001", "DP_T_Fri", "[x:text]", beteckning="[beteckning:text]#")
        self.assertEqual(successor.label_text(tokens, [bm.VariableValue(tokens.variables[0], "x")]),
                         successor.FALLBACK_LABEL)


class GraphicSymbolTests(unittest.TestCase):
    """Äldre grafiska bestämmelser (prickmark, korsmark, ringmark, utfartsförbud) ritas med nuvarande symbol."""

    CATALOG = cat.Catalog.load(ROOT / "rita_detaljplan" / "data" / "planbestammelsekatalog.json")

    def test_every_old_graphic_exists_in_the_catalogue_and_maps_to_a_symbol_the_map_can_draw(self):
        from rita_detaljplan.core import rows
        names = {e.symbol for e in self.CATALOG.entries if e.symbol}
        drawable = {"Marken får inte förses med byggnad/byggnadsverk", "Marken får endast förses med viss typ av byggnadsverk",
                    "Marken får endast förses med byggnadsverk under mark", "Utfart får inte finnas"}
        for old_name, current in rows.DRAWN_AS.items():
            self.assertIn(old_name, names, old_name)
            self.assertIn(current, drawable, old_name)

    def test_an_old_prickmark_is_drawn_as_a_current_prickmark_but_keeps_its_own_entry(self):
        from rita_detaljplan.core import rows
        entry = next(e for e in self.CATALOG.entries if e.kod == "DP_KM_Eg_Plac_Prickmark_A")
        row = rows.build_carried_row(entry, "egenskap_yta", "Marken får inte förses med byggnad", None)
        self.assertEqual(row["symbol"], "Marken får inte förses med byggnad/byggnadsverk")
        self.assertEqual(row["planbestammelsekatalogreferens"], entry.id, "den gamla referensen följer med")

    def carried(self, kod, values, table="egenskap_punkt"):
        from rita_detaljplan.core import rows
        entry = next(e for e in self.CATALOG.entries if e.kod == kod)
        return rows.build_carried_row(entry, table, entry.formulering, json.dumps(values))

    def test_a_slope_or_height_from_a_file_shows_its_value_on_the_map(self):
        """Katalogen har ingen beteckning för markens höjd och lutning: plankartan visar värdet, också när bestämmelsen
        läses in från en fil och behålls som den står (t.ex. en lutning som levererats som punkt)."""
        slope = [{"datatyp": "decimaltal", "variabelvarde": "1", "beskrivning": "lutning1"},
                 {"datatyp": "decimaltal", "variabelvarde": "2,5", "beskrivning": "lutning2"}]
        self.assertEqual(self.carried("DP_KM_Eg_MarkensAnordOchVeg_Markforhallanden_StorstaLutning", slope)["beteckning"],
                         "1:2,5")
        height = [{"datatyp": "decimaltal", "variabelvarde": "31.8", "beskrivning": "höjd"}]
        self.assertEqual(self.carried("DP_KM_Eg_MarkensAnordOchVeg_Markforhallanden_MarkhojdNollplan", height)["beteckning"],
                         "+31,8")

    def test_an_old_slope_shows_its_value_as_the_catalog_of_its_time_wrote_it(self):
        def one(kod):
            return self.carried(kod, [{"datatyp": "decimaltal", "variabelvarde": "5", "beskrivning": "lutning"}])["beteckning"]
        self.assertEqual(one("DP_KM_Eg_Mark_St_Lutning"), "1:5")
        self.assertEqual(one("DP_KM_Eg_Mark_St_Lutning_Proc"), "5 %")
        self.assertEqual(one("DP_KM_Eg_Mark_St_Lutning_Grad"), "5°")

    def test_a_height_without_a_value_gets_no_label(self):
        self.assertIsNone(self.carried("DP_KM_Eg_Mark_Plushojd_A", [])["beteckning"], "inget värde i filen att visa")

    def test_an_entry_with_a_mixed_graphic_is_not_redrawn(self):
        from rita_detaljplan.core import rows
        mixed = next(e for e in self.CATALOG.entries if e.symbol == "Marken får byggas under/över med ett bjälklag som planteras")
        self.assertEqual(rows.drawn_symbol(mixed), mixed.symbol)


@unittest.skipUnless(HAVE_QGIS, "QGIS Python behövs")
class _ImportCase(PlanCase):
    """En plan, en katalog med äldre poster och hjälpmedel för att importera till den."""

    def setUp(self):
        super().setUp()
        self.use = pick(self.catalog, "DP_KM_J2")
        self.old_use = old("bbbbbbbb-0000-4000-8000-0000000000aa", "DP_T_Gammal_Anv", "Industri", [self.use.id],
                           typ="Användningsbestämmelse", beteckning="J")
        self.catalog_with_old = cat.Catalog(self.catalog.release_id, self.catalog.release_name, self.catalog.published,
                                            [*self.catalog.entries, *ALL, self.old_use])
        self.errors, self.warnings = [], []
        self.controller = PlanController(self.errors.append, self.warnings.append)
        self.addCleanup(self.controller.detach)

    @staticmethod
    def provision(kind, entry_id, text, **extra):
        from test_import_ngp import feature_of
        return feature_of(kind, entry_id, text, **extra)

    def run_import(self, *features):
        from test_import_ngp import collection
        return self.controller.import_ngp(collection(*features), self.catalog_with_old)

    def rows(self):
        from rita_detaljplan.core import assignments
        return assignments.read_rows(self.controller.project)

@unittest.skipUnless(HAVE_QGIS, "QGIS Python behövs")
class SuccessorImportTests(_ImportCase):
    def test_an_old_provision_with_one_successor_gets_it_and_keeps_the_text_of_the_file(self):
        summary = self.run_import(self.provision("användningsbestämmelse", self.old_use.id, "Industri"),
                                  self.provision("egenskapsbestämmelse", OLD_HEIGHT.id,
                                                 "Högsta byggnadshöjd är 3,5 meter"))
        self.assertEqual((summary.provisions, summary.skipped, summary.translated, summary.old), (2, 0, 2, 0))
        rows = {r["planbestammelsekatalogreferens"]: r for r in self.rows()}
        self.assertEqual(set(rows), {self.use.id, FREE.id}, "dagens referenser, inte de gamla")
        self.assertIn("Högsta byggnadshöjd är 3,5 meter", rows[FREE.id]["bestammelsevarde"], "filens text är värdet")
        self.assertFalse(rows[FREE.id]["avviker"])

    def test_it_is_shown_on_the_map_as_an_ordinary_provision(self):
        self.run_import(self.provision("användningsbestämmelse", self.old_use.id, "Industri"),
                        self.provision("egenskapsbestämmelse", OLD_HEIGHT.id, "Högsta byggnadshöjd är 3,5 meter"))
        (use,) = self.layers["anvandning_yta"].getFeatures()
        (prop,) = self.layers["egenskap_yta"].getFeatures()
        self.assertEqual(use["beteckning"], "J")
        self.assertEqual(prop["beteckning"], "h1")

    def test_floors_get_roman_numerals_on_the_map(self):
        self.run_import(self.provision("användningsbestämmelse", self.old_use.id, "Industri"),
                        self.provision("egenskapsbestämmelse", OLD_FLOORS.id, "Högsta antal våningar är angivet som III.",
                                       bestammelsevarde=[{"datatyp": "decimaltal", "variabelvarde": "3",
                                                          "beskrivning": "antal", "vardetyp": "max",
                                                          "enhet": "antal"}]))
        (prop,) = self.layers["egenskap_yta"].getFeatures()
        self.assertEqual(prop["beteckning"], "III")

    def test_the_report_names_the_old_and_the_new_entry(self):
        summary = self.run_import(self.provision("användningsbestämmelse", self.old_use.id, "Industri"),
                                  self.provision("egenskapsbestämmelse", OLD_HEIGHT.id, "Högsta byggnadshöjd är 3,5 meter"))
        text = " ".join(summary.notes)
        self.assertIn("2 bestämmelser", text)
        self.assertIn("DP_T_Gammal_Hojd → DP_T_Hojd_Annan", text)
        self.assertIn("Boverkets egen hänvisning", text)

    def test_with_several_possible_successors_the_provision_is_kept_as_it_is(self):
        summary = self.run_import(self.provision("användningsbestämmelse", self.old_use.id, "Industri"),
                                  self.provision("egenskapsbestämmelse", OLD_AMBIGUOUS.id, "Omfattning enligt plan"))
        self.assertEqual((summary.translated, summary.old), (1, 1))
        self.assertIn(OLD_AMBIGUOUS.id, {r["planbestammelsekatalogreferens"] for r in self.rows()})

    def test_a_kept_provision_whose_label_the_author_would_choose_gets_a_numbered_fallback(self):
        self.run_import(self.provision("användningsbestämmelse", self.old_use.id, "Industri"),
                        self.provision("egenskapsbestämmelse", OLD_AMBIGUOUS.id, "Omfattning enligt plan"))
        (prop,) = self.layers["egenskap_yta"].getFeatures()
        self.assertEqual(prop["beteckning"], "ö1")

    def test_a_kept_floor_count_is_labelled_with_its_number(self):
        orphan_floors = old("bbbbbbbb-0000-4000-8000-0000000000bb", "DP_T_Van_Utan", "Våningar [antal:decimaltal]", [],
                            beteckning="[antal:decimaltal]")
        self.catalog_with_old = cat.Catalog(1, "t", "2026", [*self.catalog_with_old.entries, orphan_floors])
        self.run_import(self.provision("användningsbestämmelse", self.old_use.id, "Industri"),
                        self.provision("egenskapsbestämmelse", orphan_floors.id, "Våningar 2",
                                       bestammelsevarde=[{"datatyp": "decimaltal", "variabelvarde": "2",
                                                          "beskrivning": "antal", "vardetyp": "max",
                                                          "enhet": "antal"}]))
        (prop,) = self.layers["egenskap_yta"].getFeatures()
        self.assertEqual(prop["beteckning"], "2")

    def test_the_property_comes_after_its_use_whatever_the_order_in_the_file(self):
        summary = self.run_import(self.provision("egenskapsbestämmelse", OLD_HEIGHT.id, "Högsta byggnadshöjd är 3,5 meter"),
                                  self.provision("användningsbestämmelse", self.old_use.id, "Industri"))
        self.assertEqual((summary.translated, summary.old, summary.skipped), (2, 0, 0))


@unittest.skipUnless(HAVE_QGIS, "QGIS Python behövs")
class ImportReportTests(_ImportCase):
    """Importrapporten: raderna i sammanfattningen och dialogen som visar dem."""

    def mixed_import(self):
        return self.run_import(
            self.provision("användningsbestämmelse", self.old_use.id, "Industri"),
            self.provision("egenskapsbestämmelse", OLD_HEIGHT.id, "Högsta byggnadshöjd är 3,5 meter"),
            self.provision("egenskapsbestämmelse", OLD_AMBIGUOUS.id, "Omfattning enligt plan"),
            self.provision("egenskapsbestämmelse", OLD_ORPHAN.id, "Gammal bestämmelse utan efterträdare"),
            self.provision("egenskapsbestämmelse", "finns-inte", "Okänd gammal bestämmelse"))

    def lines(self, summary):
        return {line.old_code: line for line in summary.report}

    def test_every_provision_in_the_file_has_a_line_with_its_outcome(self):
        from rita_detaljplan.controller import KEPT, SKIPPED, TRANSLATED
        lines = self.lines(self.mixed_import())
        self.assertEqual(lines["DP_T_Gammal_Anv"].outcome, TRANSLATED)
        self.assertEqual(lines["DP_T_Gammal_Hojd"].outcome, TRANSLATED)
        self.assertEqual(lines["DP_T_Tvetydig"].outcome, KEPT)
        self.assertEqual(lines["DP_T_Utan_Efterman"].outcome, KEPT)
        self.assertEqual(lines["finns-inte"].outcome, SKIPPED)

    def test_a_translated_line_says_what_it_became_and_how_the_values_were_filled(self):
        line = self.lines(self.mixed_import())["DP_T_Gammal_Hojd"]
        self.assertEqual((line.new_code, line.label, line.old_text),
                         ("DP_T_Hojd_Annan", "h1", "Högsta byggnadshöjd är 3,5 meter"))
        self.assertIn("Högsta byggnadshöjd är 3,5 meter", line.note)

    def test_a_kept_line_says_why_nothing_was_chosen(self):
        lines = self.lines(self.mixed_import())
        self.assertIn("2 tänkbara efterträdare", lines["DP_T_Tvetydig"].note)
        self.assertIn("gissning", lines["DP_T_Tvetydig"].note)
        self.assertIn("ingen efterträdare", lines["DP_T_Utan_Efterman"].note)

    def test_a_skipped_line_says_why(self):
        self.assertIn("finns inte i katalogen", self.lines(self.mixed_import())["finns-inte"].note)

    def test_the_counts_add_up(self):
        summary = self.mixed_import()
        self.assertEqual(sum(line.count for line in summary.report), 5)
        self.assertEqual((summary.translated, summary.old, summary.skipped, summary.unchanged), (2, 2, 1, 0))
        self.assertEqual(summary.epsg, 3006)

    def test_identical_provisions_on_several_areas_are_one_line_with_a_count(self):
        from test_import_ngp import OTHER_SQUARE
        summary = self.run_import(
            self.provision("användningsbestämmelse", self.old_use.id, "Industri"),
            self.provision("användningsbestämmelse", self.old_use.id, "Industri", coords=OTHER_SQUARE),
            self.provision("egenskapsbestämmelse", OLD_HEIGHT.id, "Högsta byggnadshöjd är 3,5 meter"),
            self.provision("egenskapsbestämmelse", OLD_HEIGHT.id, "Högsta byggnadshöjd är 3,5 meter",
                           coords=OTHER_SQUARE))
        (line,) = [line for line in summary.report if line.old_code == "DP_T_Gammal_Hojd" and line.label == "h1"]
        self.assertEqual(line.count, 2)

    def test_the_dialog_shows_the_lines_the_counts_and_the_warnings(self):
        from rita_detaljplan.gui.import_report_dialog import ImportReportDialog
        dialog = ImportReportDialog(self.mixed_import(), "gammal.json")
        self.addCleanup(dialog.deleteLater)
        self.assertIn("gammal.json", dialog.heading.text())
        self.assertIn("2 bytta mot en efterträdare", dialog.counts.text())
        self.assertIn("2 behölls som de är", dialog.counts.text())
        self.assertEqual(dialog.table.rowCount(), 5)
        self.assertEqual(dialog.coordinates.text(), "Koordinatsystem: EPSG:3006, som i filen.")
        texts = [dialog.table.item(row, 3).text() for row in range(dialog.table.rowCount())]
        self.assertTrue(any("DP_T_Gammal_Hojd" in text and "3,5 meter" in text for text in texts))

    def test_a_folded_implementation_time_is_stated_apart_from_the_counted_provisions(self):
        from dataclasses import replace
        from rita_detaljplan.controller import FOLDED, ReportLine
        from rita_detaljplan.gui.import_report_dialog import ImportReportDialog
        summary = self.mixed_import()
        summary = replace(summary, folded=1, report=(*summary.report, ReportLine(
            FOLDED, "egenskap_yta", "DP_PO_Ad_Genomforande", "Genomförandetiden är 5 år .",
            note="Genomförandetiden (60 månader) står redan i planens uppgifter.")))
        dialog = ImportReportDialog(summary, "")
        self.addCleanup(dialog.deleteLater)
        self.assertIn("Dessutom gick 1 bestämmelse upp i planens egna uppgifter", dialog.counts.text())
        self.assertIn(FOLDED, dialog.filters)
        self.assertEqual(dialog.table.rowCount(), 6)

    def test_the_filters_hide_outcomes(self):
        from rita_detaljplan.controller import KEPT, SKIPPED, TRANSLATED
        from rita_detaljplan.gui.import_report_dialog import ImportReportDialog
        dialog = ImportReportDialog(self.mixed_import(), "")
        self.addCleanup(dialog.deleteLater)
        self.assertEqual(set(dialog.filters), {TRANSLATED, KEPT, SKIPPED})
        dialog.filters[TRANSLATED].setChecked(False)
        self.assertEqual(dialog.table.rowCount(), 3)
        self.assertEqual(len(dialog.rows()), 5, "text och CSV har alla rader, oavsett filtret")

    def test_the_report_can_be_copied_as_text_and_saved_as_csv(self):
        from rita_detaljplan.gui.import_report_dialog import COLUMNS, ImportReportDialog
        dialog = ImportReportDialog(self.mixed_import(), "gammal.json")
        self.addCleanup(dialog.deleteLater)
        text = dialog.text()
        self.assertIn("DP_T_Gammal_Hojd", text)
        self.assertIn("DP_T_Hojd_Annan", text)
        path = self.dir / "rapport.csv"
        dialog.write_csv(path)
        lines = path.read_text(encoding="utf-8-sig").splitlines()
        self.assertEqual(lines[0], ";".join(COLUMNS))
        self.assertEqual(len(lines), 6)

    def test_a_reprojection_is_stated(self):
        from rita_detaljplan.gui.import_report_dialog import ImportReportDialog
        summary = self.mixed_import()
        from dataclasses import replace
        dialog = ImportReportDialog(replace(summary, epsg_from=(3007,)), "")
        self.addCleanup(dialog.deleteLater)
        self.assertIn("EPSG:3007", dialog.coordinates.text())
        self.assertIn("räknades om", dialog.coordinates.text())


if __name__ == "__main__":
    unittest.main()
