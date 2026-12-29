"""Byt till rätt variant: samma bestämmelse för en annan användningsform (core.variants), och knapparna för det."""
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from plan_case import HAVE_QGIS, filled, pick  # noqa: E402

if HAVE_QGIS:
    from rita_detaljplan.core import assignments, export_ngp, validation, variants
    from rita_detaljplan.core.project import apply_attributes
    from rita_detaljplan.gui.validation_panel import ValidationPanel
    from test_export import ExportCase
else:
    ExportCase = unittest.TestCase

TEAR_DOWN = "Rivningsforbud_Rivningsforbud_Byggnad"  # "Byggnad får inte rivas", finns för båda formerna
SMALL = "MultiPolygon(((60 10, 80 10, 80 30, 60 30, 60 10)))"


@unittest.skipUnless(HAVE_QGIS, "QGIS Python behövs")
class VariantCase(ExportCase):
    def setUp(self):
        super().setUp()
        self.bundled = export_ngp._bundled_catalog()
        self.plot = pick(self.bundled, "DP_KM_Eg_" + TEAR_DOWN)
        self.street = pick(self.bundled, "DP_AP_Eg_" + TEAR_DOWN)

    def carry(self, fid, entry, motiv="Kulturmiljön"):
        """Som importen lägger en bestämmelse för fel användningsform: den behålls som den står."""
        row = assignments.add_carried(self.controller.project, "egenskap_yta", fid, entry, entry.formulering, None, motiv)
        return row["_fid"]

    def row(self, row_fid):
        return next(r for r in assignments.read_rows(self.controller.project) if r["_fid"] == row_fid)

    def swaps(self):
        return self.controller.variant_swaps(self.bundled)

    def form_errors(self):
        return [i for i in self.controller.validate(self.bundled) if i.kind == validation.WRONG_FORM_KIND]


class SwapTests(VariantCase):
    def test_the_counterpart_has_the_same_text_for_the_other_form(self):
        self.assertEqual(variants.counterpart(self.bundled, self.street, "egenskap_yta", "Kvartersmark").id, self.plot.id)
        self.assertEqual(variants.counterpart(self.bundled, self.plot, "egenskap_yta", "Allmän plats").id, self.street.id)

    def test_a_provision_without_the_same_text_has_no_counterpart(self):
        dotted = pick(self.bundled, contains="Marken får inte förses med byggnad", form="Kvartersmark")
        self.assertIsNone(variants.counterpart(self.bundled, dotted, "egenskap_yta", "Allmän plats"))

    def test_the_counterpart_must_belong_to_the_same_layer(self):
        self.assertIsNone(variants.counterpart(self.bundled, self.street, "egenskap_linje", "Kvartersmark"))

    def test_only_a_provision_of_the_wrong_form_is_offered(self):
        self.assertEqual(self.swaps(), [])
        fid = self.carry(self.prop.id(), self.street)
        self.assertEqual([(s.row_fid, s.new.id) for s in self.swaps()], [(fid, self.plot.id)])

    def test_a_swap_changes_the_catalogue_entry_and_nothing_else(self):
        fid = self.carry(self.prop.id(), self.street)
        self.controller.set_bestammelse_height(fid, 1.0, 9.0)
        before = self.row(fid)
        self.assertEqual(len(self.form_errors()), 1)
        self.assertEqual(self.controller.apply_variant_swaps(self.swaps()), (1, []))
        after = self.row(fid)
        self.assertEqual((after["planbestammelsekatalogreferens"], after["anvandningsform"]), (self.plot.id, "Kvartersmark"))
        for key in ("objektidentitet", "bestammelseformulering", "bestammelsevarde", "motiv", "ordning", "hojdUnderkant",
                    "hojdOverkant", "avviker"):
            self.assertEqual(after[key], before[key], key)
        self.assertEqual((self.form_errors(), self.swaps()), ([], []))

    def test_values_are_kept_even_when_the_text_has_them_filled_in(self):
        entry = pick(self.bundled, "DP_AP_Eg_UtformAP_Mark_Plushojd")
        point = self.draw("egenskap_punkt", "MultiPoint((20 80))")
        value = ('[{"datatyp": "decimaltal", "variabelvarde": "31.8", "beskrivning": "höjd", "vardetyp": "exakt", '
                 '"enhet": "meter"}]')
        row = assignments.add_carried(self.controller.project, "egenskap_punkt", point.id(), entry,
                                      "Markens höjd över nollplanet ska vara 31,8 meter", value)
        self.assertEqual(self.controller.apply_variant_swaps(self.swaps()), (1, []))
        after = self.row(row["_fid"])
        self.assertEqual((after["anvandningsform"], after["bestammelsevarde"], after["beteckning"]),
                         ("Kvartersmark", value, "+31,8"))

    def test_the_same_provision_on_two_areas_keeps_one_label(self):
        other = self.draw("egenskap_yta", SMALL)
        fids = [self.carry(self.prop.id(), self.street), self.carry(other.id(), self.street)]
        before = {self.row(fid)["beteckning"] for fid in fids}
        self.assertEqual(self.controller.apply_variant_swaps(self.swaps())[0], 2)
        after = {self.row(fid)["beteckning"] for fid in fids}
        self.assertEqual((len(before), len(after)), (1, 1))
        self.assertEqual(after, before, "samma bokstav för båda formerna: siffran är kvar")

    def test_a_label_the_plan_already_uses_is_not_taken(self):
        first = self.draw("egenskap_yta", SMALL)
        own = self.controller.add_bestammelse("egenskap_yta", first.id(), self.plot, filled(self.plot))["_fid"]
        fid = self.carry(self.prop.id(), self.street)
        self.controller.apply_variant_swaps(self.swaps())
        self.assertEqual(self.row(fid)["beteckning"], self.row(own)["beteckning"], "nu samma bestämmelse")
        self.assertEqual(validation.check_labels(validation.collect(self.controller.project)), [])

    def test_a_duplicate_is_left_and_explained(self):
        self.controller.add_bestammelse("egenskap_yta", self.prop.id(), self.plot, filled(self.plot))
        fid = self.carry(self.prop.id(), self.street)
        done, problems = self.controller.apply_variant_swaps(self.swaps())
        self.assertEqual((done, len(problems)), (0, 1))
        self.assertIn(assignments.ALREADY_THERE, problems[0])
        self.assertEqual(self.row(fid)["planbestammelsekatalogreferens"], self.street.id, "orörd")

    def test_nothing_is_offered_when_the_property_lies_on_two_other_forms(self):
        fid = self.carry(self.prop.id(), self.street)
        data = validation.collect(self.controller.project)
        row = next(r for r in data.rows if r["_fid"] == fid)
        area = next(a for a in data.areas if a.identity == row["yta"])
        with mock.patch.object(validation, "wrong_forms", return_value=[(area, row, {"Kvartersmark", "Vattenområde"})]):
            self.assertEqual(variants.find(data, self.bundled), [])


class DialogTests(VariantCase):
    def dialog(self):
        dialog = ValidationPanel(lambda: self.controller.validate(self.bundled), lambda issue: None,
                                  find_swaps=self.swaps, apply_swaps=self.controller.apply_variant_swaps)
        self.addCleanup(dialog.deleteLater)
        return dialog

    def select(self, dialog, kind):
        for i in range(dialog.list.count()):
            dialog.list.setCurrentRow(i)
            if dialog.selected_issue().kind == kind:
                return dialog.list.item(i).text()
        self.fail("raden finns inte")

    def test_the_buttons_are_hidden_without_anything_to_swap(self):
        dialog = self.dialog()
        self.assertTrue(dialog.btn_swap.isHidden() and dialog.btn_swap_all.isHidden())

    def test_the_row_says_that_it_can_be_swapped_and_the_button_does_it(self):
        fid = self.carry(self.prop.id(), self.street)
        dialog = self.dialog()
        self.assertFalse(dialog.btn_swap.isHidden())
        self.assertTrue(dialog.btn_swap_all.isHidden(), "bara en")
        self.assertFalse(dialog.btn_swap.isEnabled(), "ingen rad är markerad")
        self.assertIn("finns också för kvartersmark och kan bytas", self.select(dialog, validation.WRONG_FORM_KIND))
        self.assertTrue(dialog.btn_swap.isEnabled())
        dialog.btn_swap.click()
        self.assertEqual(self.row(fid)["anvandningsform"], "Kvartersmark")
        self.assertIn("1 bestämmelse bytt", dialog.result.text())
        self.assertTrue(dialog.btn_swap.isHidden())

    def test_all_are_swapped_only_after_a_yes(self):
        other = self.draw("egenskap_yta", SMALL)
        fids = [self.carry(self.prop.id(), self.street), self.carry(other.id(), self.street)]
        dialog = self.dialog()
        self.assertEqual(dialog.btn_swap_all.text(), "Byt alla (2)…")
        with mock.patch.object(dialog, "_confirm", return_value=False):
            dialog.btn_swap_all.click()
        self.assertEqual({self.row(f)["anvandningsform"] for f in fids}, {"Allmän plats"})
        with mock.patch.object(dialog, "_confirm", return_value=True):
            dialog.btn_swap_all.click()
        self.assertEqual({self.row(f)["anvandningsform"] for f in fids}, {"Kvartersmark"})

    def test_the_question_lists_what_will_be_swapped(self):
        from qgis.PyQt.QtWidgets import QMessageBox
        self.carry(self.prop.id(), self.street)
        dialog = self.dialog()
        seen = []
        with mock.patch.object(QMessageBox, "exec", lambda box: seen.append(box.informativeText())):
            self.assertFalse(dialog._confirm(self.swaps()))
        self.assertIn("från allmän plats till kvartersmark (1 st)", seen[0])

    def test_a_plan_that_cannot_be_edited_says_so(self):
        self.carry(self.prop.id(), self.street)
        dialog = self.dialog()
        dialog._apply_swaps = mock.Mock(side_effect=assignments.AssignmentError("Planen går inte att redigera just nu."))
        self.select(dialog, validation.WRONG_FORM_KIND)
        dialog.btn_swap.click()
        self.assertIn("går inte att redigera", dialog.result.text())


class LineLimitTests(VariantCase):
    """Vertikal avgränsning får finnas på punkt, linje och yta (DP-0015)."""

    def test_the_import_keeps_the_limit_on_lines(self):
        from rita_detaljplan.core import import_ngp as im
        delivery = self.export()
        lines = areas = 0
        for feature in delivery["features"][1:]:
            properties = feature["properties"]
            properties["vertikalAvgransning"] = "nedåt"
            kind = properties["bestammelsegeometri"][0]["geometri"]["typ"]
            lines, areas = lines + (kind == "linje"), areas + (kind == "yta")
        plan = im.parse(delivery)
        limits = [(a.table, p.vertikal_avgransning) for a in plan.areas for p in a.provisions]
        self.assertIn("egenskap_linje", {table for table, _limit in limits})
        self.assertEqual({limit for _table, limit in limits}, {"nedåt"}, "linjer och ytor behåller sin")
        self.assertEqual((lines, areas), (1, 3))
        self.assertEqual([w for w in plan.warnings if "vertikal avgränsning" in w.lower()], [])

    def test_a_height_on_a_line_is_reported_and_the_limit_is_kept(self):
        from rita_detaljplan.core import import_ngp as im
        delivery = self.export()
        for feature in delivery["features"][1:]:
            geometry = feature["properties"]["bestammelsegeometri"][0]["geometri"]
            if geometry["typ"] == "linje":
                feature["properties"]["vertikalAvgransning"] = "uppåt"
                geometry["position"]["coordinates"] = [[*point[:2], 4.5] for point in geometry["position"]["coordinates"]]
        plan = im.parse(delivery)
        line = next(a for a in plan.areas if a.table == "egenskap_linje")
        self.assertEqual(line.provisions[0].vertikal_avgransning, "uppåt")
        self.assertFalse(line.provisions[0].extent.limited)
        self.assertEqual(len([w for w in plan.warnings if w.startswith("Höjdvärdet på 1 linje")]), 1, plan.warnings)

    def test_a_limit_on_a_line_is_delivered_without_remarks(self):
        line = self.controller.rows_of("egenskap_linje", self.line.id())[0]
        apply_attributes(assignments.rows_layer(self.controller.project), [line["_fid"]], {"vertikalAvgransning": "nedåt"})
        self.assertEqual([i for i in self.controller.validate(self.bundled) if i.code == "DP-0015"], [])
        delivered = [f["properties"] for f in self.export()["features"][1:]
                     if f["properties"]["bestammelsegeometri"][0]["geometri"]["typ"] == "linje"]
        self.assertEqual([p.get("vertikalAvgransning") for p in delivered], ["nedåt"])


if __name__ == "__main__":
    unittest.main()
