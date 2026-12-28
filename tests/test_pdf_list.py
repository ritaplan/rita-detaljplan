"""Bestämmelser från en pdf: AI:n lämnar en lista, användaren granskar och importerar den, och bestämmelserna läggs på ytor."""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from plan_case import INSIDE, LEFT, PLAN, filled  # noqa: E402
from test_ai_assistant import AiCase  # noqa: E402

from qgis.PyQt.QtCore import Qt  # noqa: E402
from rita_detaljplan.core import catalog as cat  # noqa: E402
from rita_detaljplan.core import pdf_list  # noqa: E402
from rita_detaljplan.core.ai_tools import ToolError  # noqa: E402
from rita_detaljplan.core.project import MODE_SCOPE  # noqa: E402
from rita_detaljplan.gui import pdf_list_window  # noqa: E402

FULL = cat.Catalog.load(Path(__file__).resolve().parent.parent / "rita_detaljplan" / "data" / "planbestammelsekatalog.json")
AREA = "DP_KM_Eg_Utnytt_StorstaAreaKvm_Brutto"
NOISE = "DP_KM_Eg_Skydd_Buller_Annan"
HEIGHT = "DP_KM_Eg_Hojd_HogstaHojd_Nockhojd"


def of(kod):
    return next(e for e in FULL.search("", include_interpretation=True) if e.kod == kod)


class PdfCase(AiCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.catalog = FULL

    def setUp(self):
        super().setUp()
        self.addCleanup(self.toolbar._drop_pdf_window)
        self.addCleanup(self.toolbar._drop_assign_window)

    def give(self, *items, **more):
        return self.run_tool("bestammelser_fran_pdf", bestammelser=list(items), **more)

    def area(self, label, size, **more):
        return {"text": f"Största bruttoarea {size} kvm", "beteckning": label, "bestammelse": of(AREA).id, "varden": [size], **more}

    @property
    def window(self):
        return self.toolbar.pdf_window

    def cell(self, row, column):
        return self.window.table.item(row, column)

    def accept(self):
        self.window.btn_import.click()
        self.settle()

    def build(self):
        self.draw("detaljplan", PLAN)
        use = self.draw("anvandning_yta", LEFT)
        self.controller.add_bestammelse("anvandning_yta", use.id(), of("DP_KM_B2"), [])
        return self.draw("egenskap_yta", INSIDE)


class ReviewTests(PdfCase):
    def test_the_list_opens_with_an_outcome_per_row_and_nothing_is_in_the_plan(self):
        answer = self.give(
            self.area("e3", "9100"),
            {"text": "Högst 55 dBA vid fasad", "beteckning": "m1", "bestammelse": of(NOISE).id, "varden": ["Högst 55 dBA vid fasad"]},
            {"text": "Högsta nockhöjd ?? m", "beteckning": "h1", "bestammelse": of(HEIGHT).id, "kontrollera": "Siffran är oläslig."},
            {"text": "Balkonger får kraga ut"}, fil="C:\\planer\\plankarta.pdf", borja_om="ja")
        self.assertTrue(self.window.isVisible())
        self.assertFalse(self.window.isModal())
        self.assertEqual([self.cell(r, 1).text() for r in range(4)], ["Fanns i katalogen", "Fritext", "Kontrollera", "Kontrollera"])
        self.assertEqual([self.cell(r, 0).checkState() == Qt.CheckState.Checked for r in range(4)], [True, True, False, False])
        self.assertEqual(self.cell(0, 4).text(), "e3", "pdf:ens siffra behålls")
        self.assertIn("4 nya bestämmelser från plankarta.pdf", self.window.heading.text())
        self.assertIn("Siffran är oläslig.", self.cell(2, 5).text())
        self.assertFalse(self.cell(3, 0).flags() & Qt.ItemFlag.ItemIsUserCheckable, "utan bestämmelse går den inte att ta med")
        self.assertIn("går inte att importera än", answer)
        self.assertEqual(self.window.btn_import.text(), "Importera 2 bestämmelser")
        self.assertEqual(self.controller.unused_pdf_rows(), [])
        self.assertEqual(self.controller.all_rows(), [])

    def test_ticked_rows_are_kept_in_the_project_and_the_others_are_dropped(self):
        self.give(self.area("e1", "100"), self.area("e2", "200"))
        self.cell(0, 0).setCheckState(Qt.CheckState.Unchecked)
        self.assertEqual(self.window.btn_import.text(), "Importera 1 bestämmelse")
        self.accept()
        self.assertTrue(self.window.isHidden())
        self.assertEqual([r["beteckning"] for r in self.controller.unused_pdf_rows()], ["e2"])
        self.controller.pdf_list = pdf_list.PdfList(self.controller)  # som när projektet öppnas igen
        self.toolbar.open_pdf_list()
        self.assertEqual(self.cell(0, 4).text(), "e2")
        self.assertEqual(self.window.btn_import.text(), "Spara listan")
        self.cell(0, 0).setCheckState(Qt.CheckState.Unchecked)
        self.accept()
        self.assertEqual(self.controller.unused_pdf_rows(), [])

    def test_the_ai_can_change_a_row_and_an_error_changes_nothing(self):
        self.give(self.area("e1", "100"))
        self.give({"nummer": 1, "varden": ["150"]})
        self.assertIn("150", self.cell(0, 3).text())
        self.assertEqual(self.window.table.rowCount(), 1)
        self.give({"nummer": 1, "bestammelse": of(NOISE).id, "varden": ["fritext"], "beteckning": "m1"})
        self.assertEqual(self.cell(0, 1).text(), "Fritext")
        for bad in ({"text": "x", "bestammelse": "påhittad"}, {"nummer": 7}, {"text": ""}, {"text": "x", "okänt": "y"}, "text",
                    self.area("e2", "5", vardetyp="ungefär"), {"text": "x", "bestammelse": of(AREA).id, "varden": ["1", "2"]},
                    {"text": "x", "varden": [1]}, {"text": "x", "nummer": True}):
            with self.assertRaises(ToolError, msg=str(bad)):
                self.give(self.area("e9", "9"), bad)
            self.assertEqual(len(self.controller.pdf_list.items(self.catalog)), 1)

    def test_a_double_click_opens_the_ordinary_dialog_and_the_row_is_then_the_users(self):
        self.give({"text": "Största bruttoarea oläsligt", "beteckning": "e1", "bestammelse": of(AREA).id, "kontrollera": "Oläsligt."})

        def fill(dialog):
            dialog._editors[0]["value"].setText("120")
            return 1

        with mock.patch.object(pdf_list_window.BestammelseDialog, "exec", fill):
            self.window.table.selectRow(0)
            self.window.table.itemDoubleClicked.emit(self.cell(0, 3))
        self.assertEqual(self.cell(0, 1).text(), "Fanns i katalogen")
        self.assertEqual(self.cell(0, 0).checkState(), Qt.CheckState.Checked)
        self.assertIn("120", self.cell(0, 3).text())

    def test_only_the_user_can_press_import(self):
        self.give(self.area("e1", "100"))
        text = self.run_tool("las_fonster", fonster="pdf")
        line = next(row for row in text.splitlines() if "Importera 1" in row)
        self.assertIn("bara användaren", line)
        with self.assertRaises(ToolError):
            self.run_tool("styr_fonster", tryck=line.split(" | ")[0])
        self.assertEqual(self.controller.unused_pdf_rows(), [])

    def test_the_implementation_time_goes_to_the_plan_information(self):
        self.give(self.area("e1", "100"), genomforandetid=60)
        self.assertIn("5 år", self.window.months.text())
        self.accept()
        self.assertEqual(self.controller.implementation_months(), 60)
        self.give(self.area("e2", "200"), genomforandetid=120)
        self.assertFalse(self.window.months.isEnabled(), "det som redan står i planen skrivs inte över")
        self.accept()
        self.assertEqual(self.controller.implementation_months(), 60)

    def test_closing_keeps_the_new_rows_until_the_list_is_opened_again(self):
        self.give(self.area("e1", "100"))
        self.window.reject()
        self.give()
        self.assertEqual(self.window.table.rowCount(), 1)

    def test_a_damaged_list_in_the_project_is_ignored(self):
        key = self.controller.pdf_list.plan
        for text in ("{", "5", '[1, {"rad": 2}, {"rad": {"planbestammelsekatalogreferens": 3}}]'):
            self.controller.project.writeEntry(MODE_SCOPE, key, text)
            self.assertEqual(self.controller.unused_pdf_rows(), [])
            self.assertEqual(self.controller.pdf_list.items(self.catalog), [])


class NumberTests(PdfCase):
    def test_two_rows_from_the_same_provision_get_different_labels(self):
        self.give(self.area("e1", "100"), {"text": "Minst 75", "beteckning": "e1", "bestammelse": of("DP_KM_Eg_Utnytt_MinstaAreaKvm_BruttoKvm").id,
                                           "varden": ["75"]}, self.area("e2", "200"))
        self.assertEqual([self.cell(r, 4).text() for r in range(3)], ["e1", "e3 (e1 i pdf:en)", "e2"])
        self.accept()
        self.toolbar.open_pdf_list()
        self.assertEqual([self.cell(r, 4).text() for r in range(3)], ["e1", "e3 (e1 i pdf:en)", "e2"])

    def test_the_label_is_the_same_on_the_map_and_other_provisions_do_not_take_it(self):
        fid = self.build().id()
        self.give(self.area("e3", "300"), self.area("e1", "100"))
        self.accept()
        other = of("DP_KM_Eg_Utnytt_StorstaAreaKvm_BruttoFastigh")
        own = self.controller.add_bestammelse("egenskap_yta", fid, other, filled(other))
        self.assertEqual(own["beteckning"], "e2")
        self.run_tool("tilldela", yta=f"egenskap_yta:{fid}", bestammelse="pdf:1")
        self.assertEqual({r["beteckning"] for r in self.controller.rows_of("egenskap_yta", fid)}, {"e2", "e3"})


class AssignTests(PdfCase):
    def panel(self, fid, table="egenskap_yta"):
        self.run_tool("oppna_fonster", fonster="tilldela", yta=f"{table}:{fid}")
        return self.toolbar.assign_panel

    def test_a_click_puts_it_on_the_area_and_it_moves_to_those_already_in_the_plan(self):
        area = self.build()
        self.give(self.area("e3", "300"), {"text": "Bostäder", "beteckning": "B", "bestammelse": of("DP_KM_B2").id})
        self.accept()
        panel = self.panel(area.id())
        self.assertEqual([b.text() for b in panel.pdf_buttons], ["+ e3"], "bara det som passar ytan och inte är använt")
        panel.pdf_buttons[0].click()
        self.settle()
        self.assertEqual([r["beteckning"] for r in self.controller.rows_of("egenskap_yta", area.id())], ["e3"])
        self.assertEqual(panel.pdf_buttons, [])
        self.assertTrue(panel.pdf_box.isHidden(), "allt är använt")
        other = self.draw("egenskap_yta", "MultiPolygon(((10 50, 40 50, 40 80, 10 80, 10 50)))")
        self.assertIn("+ e3", [b.text() for b in self.panel(other.id()).used_buttons])

    def test_the_whole_list_is_reached_from_the_window(self):
        area = self.build()
        self.give(self.area("e3", "300"))
        self.accept()
        panel = self.panel(area.id())
        panel._pdf_layout.itemAt(1).widget().click()
        self.assertTrue(self.window.isVisible())

    def test_the_ai_sees_what_is_imported_and_can_assign_it(self):
        area = self.build()
        self.give(self.area("e3", "300"))
        self.assertNotIn("Importerade från pdf", self.run_tool("las_planen"))
        with self.assertRaises(ToolError):
            self.run_tool("tilldela", yta=f"egenskap_yta:{area.id()}", bestammelse="pdf:1")
        self.accept()
        self.assertIn("pdf:1 | e3 – Största bruttoarea är 300 m². | i pdf:en: e3 | inte använd än", self.run_tool("las_planen"))
        self.run_tool("tilldela", yta=f"egenskap_yta:{area.id()}", bestammelse="pdf:1")
        self.assertNotIn("inte använd än", self.run_tool("las_planen"))


class SearchTests(PdfCase):
    def test_several_searches_without_an_area(self):
        answer = self.run_tool("sok_bestammelse", text="nockhöjd\nvattentät\nbuller")
        self.assertIn("# nockhöjd", answer)
        self.assertIn("# vattentät: inga träffar", answer)
        self.assertIn(of(NOISE).id, answer)
        self.assertNotIn("har inte tolkats", answer)

    def test_the_provisions_for_older_plans_are_found_when_asked_for_or_in_digitising_mode(self):
        self.assertIn("har inte tolkats", self.run_tool("sok_bestammelse", text="buller", tolkning="ja"))
        self.controller.set_digitising(True)
        self.assertIn("har inte tolkats", self.run_tool("sok_bestammelse", text="buller"))


if __name__ == "__main__":
    unittest.main()
