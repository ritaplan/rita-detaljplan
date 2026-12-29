"""Bestämmelser från en pdf: AI:n lämnar en lista, användaren granskar och importerar den, och bestämmelserna läggs på ytor."""
import base64
import os
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from plan_case import INSIDE, LEFT, PLAN, filled  # noqa: E402
from test_ai_assistant import AiCase  # noqa: E402

from osgeo import gdal  # noqa: E402
from qgis.PyQt.QtCore import QMarginsF, QRectF, QSizeF, Qt  # noqa: E402
from qgis.PyQt.QtGui import QColor, QImage, QPageSize, QPainter, QPdfWriter  # noqa: E402
from rita_detaljplan.core import catalog as cat  # noqa: E402
from rita_detaljplan.core import corrections, old_plans, pdf_list, pdf_page  # noqa: E402
from rita_detaljplan.core.ai_pdf_tools import OLDER_WORDS  # noqa: E402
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

    def test_words_from_older_plans_lead_to_todays_provisions(self):
        """Koderna är de som kommunerna själva har valt för orden i sina digitaliserade planer i NGP."""
        for word, kod in (("byggnadshöjd", "DP_KM_Eg_Hojd_HogstaHojd_Annan"), ("bostadsändamål", "DP_KM_B2"),
                          ("allmänt ändamål", "DP_KM_Y2_Annan"), ("småindustri", "DP_KM_Z2_Aldre"), ("samlingslokal", "DP_KM_C2"),
                          ("gatuhöjd", "DP_AP_Eg_UtformAP_Mark_Plushojd"), ("huvudbyggnad", "DP_KM_Eg_Utnytt_AnnanUtnytt_Annan"),
                          ("korsprickning", "DP_KM_Eg_BegransningAvMarkensUtnyttjande_TypByggnadsverk_Korsmark"),
                          ("fristående hus", "DP_KM_Eg_Utform_EnOchTva_Friliggande"), ("taklutning", "DP_KM_Eg_Takvinkel_Storsta_Storsta")):
            answer = self.run_tool("sok_bestammelse", text=word, tolkning="ja")
            self.assertIn(of(kod).id, answer, word)
            self.assertRegex(answer, "finns inte i katalogen, visar|Krav: |Så har kommuner översatt")

    def test_every_replacement_word_is_in_the_catalogue_and_no_replaced_word_is(self):
        for old, new in OLDER_WORDS.items():
            for word in new:
                self.assertTrue(FULL.search(word, include_interpretation=True), word)
            self.assertFalse(FULL.search(old, include_interpretation=True), old)


    def test_a_whole_sentence_from_an_older_plan_is_understood(self):
        answer = self.run_tool("sok_bestammelse", tolkning="ja", text="Av tomt som omfattar med F betecknat område får högst en femtedel "
                               "bebyggas.\nPå med F betecknat område får huvudbyggnad icke inrymma mer än en bostadslägenhet. I gårdsbyggnad får "
                               "bostad icke inredas.\nDetta är ingen bestämmelse alls")
        for kod in ("DP_KM_Eg_Utnytt_StorstaAreaProc_ByggnadsAnv", "DP_KM_Eg_LghFordelningOchStorlek_LghFordelning_Annan",
                    "DP_KM_Eg_ByggnadersAnvandning_ByggnAnv_Annan"):
            self.assertIn(of(kod).id, answer)
        self.assertEqual(answer.count("flera krav"), 1)
        self.assertIn("Detta är ingen bestämmelse alls: inga träffar", answer)


class OldPlanTests(PdfCase):
    def test_every_era_has_a_guide_and_there_are_no_gaps(self):
        for before, after in zip(old_plans.ERAS, old_plans.ERAS[1:]):
            self.assertEqual(before.last + 1, after.first)
        self.assertIn("vind får inredas", self.run_tool("aldre_plan", ar=1955))
        self.assertIn("vind får inte inredas", self.run_tool("aldre_plan", ar=1972))
        self.assertNotIn("Brukar regleras", self.run_tool("aldre_plan", ar=1990))
        with self.assertRaises(ToolError):
            self.run_tool("aldre_plan", ar=64)

    def test_every_topic_leads_to_provisions_that_can_be_chosen_today(self):
        codes = {e.kod for e in FULL.search("", include_interpretation=True)}
        for topic in old_plans.TOPICS:
            self.assertEqual([c for c in topic.codes if c not in codes], [], topic.name)
        self.assertLessEqual(set(old_plans.USUAL), {t.name for t in old_plans.TOPICS})

    def test_old_wordings_are_recognised(self):
        for text, names in (("Å med I eller II betecknat område får byggnad icke uppföras till större höjd än respektive 4,4 och 7,6 meter.",
                             ["byggnadshöjd"]),
                            ("Med punktprickning betecknad mark får icke bebyggas", ["mark som inte får bebyggas"]),
                            ("Marken får inte bebyggas", ["mark som inte får bebyggas"]),
                            ("Tomtplats får ej givas mindre areal än 2.000 kvadratmeter.", ["minsta tomtstorlek"]),
                            ("Med F betecknat område får bebyggas endast med hus som uppföras fristående", ["fristående hus"]),
                            ("På med n betecknat område får vind icke inredas utöver angivet våningsantal", ["inredning av vind"])):
            self.assertEqual([t.name for t in old_plans.topics(text)][:len(names)], names, text)

    def test_figures_that_are_not_in_the_text_are_noticed(self):
        for text, values, missing in (("högst en femtedel bebyggas", ["20"], []), ("minst två tredjedelar lämnas obebyggda", ["33"], []),
                                      ("högst två våningar", ["2"], []), ("II", ["2"], []), ("Iv", ["1"], []), ("höjd än 4,4 meter", ["4.4"], []),
                                      ("mindre areal än 2.000 kvm", ["2000"], []), ("1 200 m2", ["1200"], []), ("1/4 av tomten", ["25"], []),
                                      ("höjd än 7,3 meter", ["7,5"], ["7,5"]), ("siffra i romb", ["8,0"], ["8,0"])):
            self.assertEqual(old_plans.unsupported(text, values), missing, text)
        self.assertEqual(old_plans.figures(["Högsta byggnadshöjd är 8,0 meter", "högst 1 200 m2"]), ["8,0", "1200"])

    def test_odd_heights_and_angles_are_noticed(self):
        self.assertIn("975", old_plans.odd("Högsta byggnadshöjd i meter", ["975"]))
        self.assertIn("33", old_plans.odd("Byggnad får uppföras till högst den höjd i meter som siffran anger", ["33"]))
        self.assertEqual(old_plans.odd("Byggnadshöjd, siffra i romb 8,0", ["8,0"]), "")
        self.assertEqual(old_plans.odd("Byggnadshöjd +33,5 över nollplanet", ["33,5"]), "")
        self.assertIn("85", old_plans.odd("Tak får ges en lutning av högst 85 grader", ["85"]))

    def test_the_list_says_what_looks_wrong(self):
        self.run_tool("aldre_plan", ar=1965)
        height = of("DP_KM_Eg_Hojd_HogstaHojd_Annan").id
        answer = self.run_tool("bestammelser_fran_pdf", bestammelser=[
            {"text": "Byggnad får icke uppföras till större höjd än 7,3 meter", "bestammelse": height,
             "varden": ["Högsta byggnadshöjd är 7,5 meter"]},
            {"text": "På med F betecknat område får huvudbyggnad icke inrymma mer än en bostadslägenhet. I gårdsbyggnad får bostad icke inredas.",
             "bestammelse": of("DP_KM_Eg_LghFordelningOchStorlek_LghFordelning_Annan").id, "varden": ["Högst en bostadslägenhet"]},
            {"text": "Tomtplats får ej givas mindre areal än 800 m²"}])
        self.assertIn("Rad 1: 7,5 står inte i text", answer)
        self.assertIn("Rad 2: texten verkar också handla om bostad i uthus", answer)
        self.assertIn("Rad 3: kan vara minsta tomtstorlek", answer)
        absent = next(line for line in answer.splitlines() if line.startswith("Inget i listan handlar om"))
        self.assertIn("utfartsförbud", absent)
        self.assertNotIn("byggnadshöjd", absent)


class PageTests(PdfCase):
    """En pdf i A1, två sidor: röd till vänster och blå till höger, med en grön ruta i nedre högra hörnet på första sidan."""

    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "plan å.pdf"
        writer = QPdfWriter(str(self.path))
        writer.setPageSize(QPageSize(QSizeF(840, 594), QPageSize.Unit.Millimeter))
        writer.setPageMargins(QMarginsF(0, 0, 0, 0))
        painter = QPainter(writer)
        w, h = writer.width(), writer.height()
        painter.fillRect(QRectF(0, 0, w / 2, h), QColor("red"))
        painter.fillRect(QRectF(w / 2, 0, w / 2, h), QColor("blue"))
        painter.fillRect(QRectF(w * 0.9, h * 0.9, w * 0.1, h * 0.1), QColor("lime"))
        writer.newPage()
        painter.end()

    def test_a_tiny_part_of_a_huge_sheet_is_enlarged_and_not_white(self):
        """Över en viss storlek ger poppler en vit bild utan fel. Då ritas arket mindre och utklippet förstoras."""
        with mock.patch.object(pdf_page, "MAX_SHEET", 4000):
            picture = QImage.fromData(pdf_page.render(str(self.path), 1, (94, 94, 96, 96))[0])
        self.assertGreater(picture.width(), 200)
        colour = picture.pixelColor(picture.width() // 2, picture.height() // 2)
        self.assertGreater(colour.green(), 200)
        self.assertLess(max(colour.red(), colour.blue()), 60)

    def picture(self):
        data = base64.b64decode(self.tools.image["data"])
        self.assertLessEqual(len(data), pdf_page.MAX_BYTES)
        return QImage.fromData(data)

    def colour(self, picture, x, y):
        c = picture.pixelColor(int(picture.width() * x), int(picture.height() * y))
        return tuple(round(v / 255) for v in (c.red(), c.green(), c.blue()))

    def test_the_whole_page_and_how_to_go_on(self):
        answer = self.run_tool("visa_pdf", fil=str(self.path))
        self.assertIn("plan å.pdf, sida 1 av 2, hela sidan.", answer)
        self.assertIn("[0, 0, 35, 52], [31, 0, 69, 52]", answer)
        picture = self.picture()
        self.assertAlmostEqual(picture.width(), pdf_page.LONG_SIDE, delta=3)
        self.assertEqual((self.colour(picture, 0.2, 0.5), self.colour(picture, 0.7, 0.5)), ((1, 0, 0), (0, 0, 1)))

    def test_a_part_is_enlarged_and_turned(self):
        self.run_tool("visa_pdf", fil=str(self.path))
        self.run_tool("visa_pdf", **{"del": [80, 80, 100, 100]})  # samma fil som sist
        picture = self.picture()
        self.assertAlmostEqual(picture.width(), pdf_page.LONG_SIDE, delta=3)
        self.assertEqual((self.colour(picture, 0.2, 0.2), self.colour(picture, 0.8, 0.8)), ((0, 0, 1), (0, 1, 0)))
        self.run_tool("visa_pdf", vrid=90, **{"del": [80, 80, 100, 100]})
        self.assertEqual(self.colour(self.picture(), 0.2, 0.8), (0, 1, 0))
        self.assertGreater(self.picture().height(), self.picture().width())

    def test_a_noisy_scan_is_made_small_enough_to_send(self):
        noise = QImage(pdf_page.LONG_SIDE, 1200, QImage.Format.Format_RGB888)
        raw = os.urandom(noise.sizeInBytes())
        noise = QImage(raw, noise.width(), noise.height(), noise.bytesPerLine(), noise.format()).copy()
        self.assertLessEqual(len(pdf_page._jpeg(noise)), pdf_page.MAX_BYTES)

    def test_what_cannot_be_shown_is_explained(self):
        broken = self.path.with_name("trasig.pdf")
        broken.write_bytes(b"inte en pdf")
        for data, said in (({"fil": "plan.pdf"}, "Ange hela sökvägen"), ({"fil": str(self.path.with_suffix(".txt"))}, "ingen pdf"),
                           ({"fil": r"\\server\plan.pdf"}, "nätverksadress"), ({"fil": "//server/plan.pdf"}, "nätverksadress"),
                           ({"fil": str(broken)}, "gick inte att öppna"), ({"fil": str(self.path), "sida": 3}, "har 2 sidor"),
                           ({"fil": str(self.path), "del": [50, 0, 20, 100]}, "del ska vara"),
                           ({"fil": str(self.path), "del": [0, 0, "a", 100]}, "del ska vara"),
                           ({"fil": str(self.path), "vrid": 45}, "vrid ska vara")):
            with self.assertRaisesRegex(ToolError, said, msg=str(data)):
                self.run_tool("visa_pdf", **data)
            self.assertIsNone(self.tools.image)

    def test_the_user_picks_the_file_when_no_path_is_known(self):
        with mock.patch("rita_detaljplan.gui.file_choice.QFileDialog.getOpenFileNames", return_value=([str(self.path)], "")) as dialog:
            self.assertIn("filruta har öppnats", self.run_tool("visa_pdf"))
            self.assertIsNone(self.tools.image)
            self.assertIn("sida 2 av 2", self.run_tool("visa_pdf", sida=2))
            self.assertEqual(dialog.call_count, 1)
            self.run_tool("visa_pdf", byt="ja")
            self.assertEqual(dialog.call_count, 2)
        with mock.patch("rita_detaljplan.gui.file_choice.QFileDialog.getOpenFileNames", return_value=([], "")):
            self.run_tool("visa_pdf", byt="ja")  # avbruten: den förra pdf:en är kvar
        self.assertIn("plan å.pdf", self.run_tool("visa_pdf"))

    def test_what_has_not_been_read_is_remembered(self):
        self.run_tool("visa_pdf", fil=str(self.path))
        tiles = pdf_page.tiles(84, 59)
        self.assertEqual(len(tiles), 6)
        self.assertEqual(len(pdf_page.tiles(84, 119)), 12)  # A0 på höjden
        self.assertEqual(len(pdf_page.tiles(92, 163)), 20)
        answer = self.run_tool("visa_pdf", **{"del": [0, 0, 100, 60]})  # för stor del: siffrorna är fortfarande för små
        self.assertIn(str(list(tiles[0])), answer)
        for tile in tiles[:-1]:
            answer = self.run_tool("visa_pdf", **{"del": list(tile)})
        self.assertIn(f"tomt papper: {list(tiles[-1])}.", answer)
        said = self.run_tool("bestammelser_fran_pdf", bestammelser=[{"text": "Marken får inte bebyggas"}])
        self.assertIn(f"plan å.pdf, sida 1: inte läst förstorat i {list(tiles[-1])}", said)
        self.assertIn("sida 2 är inte visad", said)
        self.assertIn("Hela sidan är nu läst", self.run_tool("visa_pdf", **{"del": list(tiles[-1])}))

    def test_the_file_of_the_list_is_the_file_of_its_rows(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        other = Path(temporary.name) / "bestämmelser.pdf"
        other.write_bytes(self.path.read_bytes())
        self.run_tool("visa_pdf", fil=str(other))
        self.run_tool("visa_pdf", fil=str(self.path))
        rows = [{"text": "Bruttoarea", "beteckning": "7500", "bestammelse": of("DP_KM_Eg_Hojd_HogstaHojd_Annan").id, "varden": ["7500"],
                 "sida": 1, "del": [1, 1, 5, 5], **own} for own in ({}, {"fil": self.path.name})]
        self.run_tool("bestammelser_fran_pdf", fil=other.name, bestammelser=rows)
        self.assertEqual([Path(item.place[0]).name for item in self.controller.pdf_list.items(FULL)], [other.name, self.path.name])
        self.assertNotIn("7500", self.run_tool("las_siffror_igen"), "svaret får inte stå i frågan")

    def test_the_user_sees_where_each_row_is_and_the_figures_are_read_twice(self):
        height = of("DP_KM_Eg_Hojd_HogstaHojd_Annan").id
        with self.assertRaisesRegex(ToolError, "läst med visa_pdf"):
            self.run_tool("bestammelser_fran_pdf", bestammelser=[{"text": "x", "sida": 1, "del": [90, 90, 95, 95]}])
        self.run_tool("visa_pdf", fil=str(self.path))
        for wrong in ({"sida": 1}, {"sida": 9, "del": [90, 90, 95, 95]}, {"sida": 1, "del": [95, 90, 90, 95]}, {"sida": 1, "del": [1, 2, 3]}):
            with self.assertRaises(ToolError):
                self.run_tool("bestammelser_fran_pdf", bestammelser=[{"text": "x", **wrong}])
        rows = [{"text": f"Byggnadshöjd, siffra i romb {n}", "bestammelse": height, "varden": [f"Högsta byggnadshöjd är {n} meter"],
                 "sida": 1, "del": [92, 92, 96, 96]} for n in ("8,0", "4,0")]
        answer = self.run_tool("bestammelser_fran_pdf", bestammelser=[*rows, {"text": "Marken får inte bebyggas"}])
        self.assertIn("Rad 3: ange sida och del", answer)
        self.assertIn("Anropa las_siffror_igen", answer)
        shown = self.run_tool("las_siffror_igen")
        self.assertIn("Rad 1, 2 kvar", shown)
        self.assertNotIn("8,0", shown)
        self.assertEqual(self.colour(self.picture(), 0.5, 0.5), (0, 1, 0))
        self.assertIn("Rad 2, 1 kvar", self.run_tool("las_siffror_igen", nummer=1, siffror=["8.0"]))
        self.assertIn("läsningarna skiljer sig", self.run_tool("las_siffror_igen", nummer=2, siffror=["9,0"]))
        first, second, third = self.controller.pdf_list.items(FULL)
        self.assertEqual((first.outcome, second.outcome, second.chosen), (pdf_list.FREE, pdf_list.CHECK, False))
        self.assertIn("4,0 och 9,0", second.note)
        window = pdf_list_window.PdfListWindow(self.controller, lambda: FULL)
        self.addCleanup(window.deleteLater)
        window.reload()
        window.show()
        window.table.selectRow(0)
        self.assertTrue(window.clip.isVisible())
        self.assertFalse(window.clip.pixmap().isNull())
        window.table.selectRow(2)
        self.assertFalse(window.clip.isVisible())

    def test_the_map_and_its_provisions_can_be_picked_together(self):
        other = self.path.with_name("bestämmelser.pdf")
        other.write_bytes(self.path.read_bytes())
        with mock.patch("rita_detaljplan.gui.file_choice.QFileDialog.getOpenFileNames", return_value=([str(self.path), str(other)], "")):
            self.run_tool("visa_pdf")
        self.assertIn("Användaren har också valt bestämmelser.pdf", self.run_tool("visa_pdf"))
        self.assertIn("bestämmelser.pdf är vald men inte läst",
                      self.run_tool("bestammelser_fran_pdf", bestammelser=[{"text": "Marken får inte bebyggas"}]))
        self.assertIn("bestämmelser.pdf, sida 1 av 2", self.run_tool("visa_pdf", fil="bestämmelser.pdf"))

    def test_gdal_keeps_its_own_way_of_reporting_errors(self):
        before = gdal.GetUseExceptions()
        self.run_tool("visa_pdf", fil=str(self.path))
        self.assertEqual(gdal.GetUseExceptions(), before)
        self.assertFalse(self.path.with_name(self.path.name + ".aux.xml").exists())


class LearningTests(PdfCase):
    HEIGHT = "Å med BF betecknat område må byggnad ej uppföras till större höjd än 7,5 meter."

    def setUp(self):
        super().setUp()
        corrections.forget()
        self.addCleanup(corrections.forget)

    def choose(self, row, kod, *values):
        """Som när användaren byter bestämmelse i dialogen."""
        entry = of(kod)
        filled = [replace(value, value=text) for value, text in zip(pdf_list.bm.default_values(entry), values)]
        with mock.patch.multiple(pdf_list_window.BestammelseDialog, exec=lambda d: 1, selected_entry=lambda d: entry,
                                 values=lambda d: filled, custom_formulation=lambda d: None, label=lambda d: ""):
            self.window.table.selectRow(row)
            self.window.edit()

    def test_a_choice_is_suggested_the_next_time_the_wording_appears(self):
        self.give({"text": self.HEIGHT, "bestammelse": of(HEIGHT).id, "varden": ["7,5"]})
        self.choose(0, NOISE, "Högsta byggnadshöjd 7,5 meter")
        self.assertEqual(corrections.count(), 0, "inget sparas förrän raden importeras")
        self.accept()
        other = "På med Bö betecknat område får byggnad icke uppföras till större höjd än 4,0 meter."
        self.assertEqual(corrections.chosen_before(other), [of(NOISE).id])
        answer = self.run_tool("sok_bestammelse", text=other, tolkning="ja")
        self.assertIn("Användaren valde", answer)
        self.assertIn(of(NOISE).id, answer)
        self.assertIn("förra gången", self.give({"text": other, "bestammelse": of(HEIGHT).id, "varden": ["4,0"]}))
        self.assertNotIn("förra gången", self.give({"nummer": 2, "bestammelse": of(NOISE).id, "varden": ["x"]}))

    def test_a_wording_split_into_rows_keeps_all_its_provisions(self):
        text = "I gårdsbyggnad får bostad icke inredas och tak ej vara brant"
        self.give({"text": text, "bestammelse": of(AREA).id, "varden": ["1"]}, {"text": text, "bestammelse": of(HEIGHT).id, "varden": ["2"]})
        self.choose(0, NOISE, "Bostad får inte inredas")
        self.accept()
        self.assertEqual(corrections.chosen_before(text), [of(NOISE).id, of(HEIGHT).id])

    def test_the_ais_own_choice_is_not_remembered(self):
        self.give({"text": self.HEIGHT, "bestammelse": of(HEIGHT).id, "varden": ["7,5"]})
        self.choose(0, NOISE, "x")
        self.give({"nummer": 1, "bestammelse": of(HEIGHT).id, "varden": ["7,5"]})
        self.accept()
        self.assertEqual(corrections.count(), 0)

    def test_the_choices_can_be_forgotten_and_a_damaged_setting_is_ignored(self):
        self.give({"text": self.HEIGHT, "bestammelse": of(HEIGHT).id, "varden": ["7,5"]})
        self.assertTrue(self.window.btn_forget.isHidden())
        corrections.remember(self.HEIGHT, ["x"])
        self.window.reload()
        self.assertIn("(1)", self.window.btn_forget.text())
        with mock.patch.object(pdf_list_window.MessageBox, "question", return_value=pdf_list_window.MessageBox.StandardButton.Yes):
            self.window.btn_forget.click()
        self.assertEqual(corrections.count(), 0)
        self.assertTrue(self.window.btn_forget.isHidden())
        for bad in ("{", "[]", '{"a": 1}', '{"a": [1]}'):
            corrections.QgsSettings().setValue(corrections.KEY, bad)
            self.assertEqual(corrections.chosen_before("a"), [])

    def test_the_same_wording_in_other_plans_gives_what_municipalities_chose(self):
        answer = self.run_tool("sok_bestammelse", text="Med punktprickning betecknad mark får icke bebyggas.", tolkning="ja")
        self.assertIn("kommuner har valt den för samma formulering", answer)
        self.assertIn("Prickmark", " ".join(e.kod for e in FULL.search("", include_interpretation=True) if e.id in answer))
        self.assertEqual(old_plans.precedents("Med punktprickning betecknad mark får bebyggas."), [], "motsatsen är inte samma sak")
        for word, wrong in (("hamntrafik", "järnvägstrafik"), ("folkparksändamål", "parkeringsändamål"), ("idrottsändamål", "kontorsändamål")):
            wording = "Med X betecknat område får användas endast för {} och därmed samhörigt ändamål."
            self.assertIsNone(old_plans.closest(wording.format(word), [old_plans.normalise(wording.format(wrong))]), word)
        self.assertNotIn("antal lägenheter", {t.name for t in old_plans.topics("Industri, närboende får inte vållas olägenheter")})
        same = old_plans.normalise("Med B betecknat område får endast användas för bostadsändamål")
        self.assertEqual(old_plans.closest("Med B betecknat område får användas för bostadsändamålet", [same]), same)
        known = {e.kod for e in FULL.search("", include_interpretation=True)}
        for wording, choices in old_plans._precedents().items():
            self.assertEqual(old_plans.normalise(wording), wording)
            self.assertLessEqual({kod for kod, _ in choices}, known)

    def test_the_catalogue_is_offered_in_boverkets_order(self):
        def offered(text):
            answer = self.run_tool("sok_bestammelse", text=text)
            codes = {e.id: e.kod for e in FULL.search("", include_interpretation=True)}
            return [codes[line.split(" | ")[0]] for line in answer.splitlines() if line.split(" | ")[0] in codes]
        self.assertFalse(any(k.endswith("_Aldre") for k in offered("Marken får inte bebyggas under gården")), "en ny plan har inget att tolka")
        self.run_tool("aldre_plan", ar=1965)
        distance = offered("Byggnad får inte läggas närmare gräns mot granntomt än 4,5 meter")
        kinds = ["fritext" if k.endswith("_Annan") else "tolkning" if k.endswith("_Aldre") else "dagens" for k in distance]
        self.assertEqual(kinds, sorted(kinds, key=["dagens", "tolkning", "fritext"].index))
        self.assertEqual(set(kinds), {"dagens", "tolkning", "fritext"})
        self.assertTrue(offered("Med punktprickning betecknad mark får icke bebyggas.")[0].endswith("Prickmark_Aldre"))
        self.assertTrue(offered(self.HEIGHT)[0].endswith("HogstaHojd_Aldre"))
        houses = offered("Å tomt får endast en huvudbyggnad och ett uthus uppföras")  # rubriken heter själv "Annan"
        self.assertLess(houses.index("DP_KM_Eg_Utnytt_AnnanUtnytt_Aldre"), houses.index("DP_KM_Eg_Utnytt_AnnanUtnytt_Annan"))
        self.assertIn("DP_KM_Y2_Aldre", offered("Med H betecknat område får användas endast för handelsändamål och marknadsplats"))

    def test_an_interpretation_gets_the_plans_text(self):
        kept = next(e for e in FULL.search("", include_interpretation=True) if e.kod == "DP_KM_Eg_Plac_Byggnadsverk_Aldre")
        self.run_tool("aldre_plan", ar=1965)
        self.give({"text": "Uthus där det anses lämpligt", "bestammelse": kept.id})
        item = self.controller.pdf_list.items(FULL)[0]
        self.assertEqual(item.values[0].value, "Uthus där det anses lämpligt")
        self.assertEqual(item.problems(), [])
        free = next(e for e in FULL.search("") if e.kod == "DP_KM_Eg_Plac_Byggnadsverk_Annan")
        other = next(e for e in FULL.search("", include_interpretation=True) if e.kod == "DP_KM_Eg_Utnytt_AnnanUtnytt_Aldre")
        self.assertNotIn("fritext är till för nya planer", self.give({"text": "Endast en huvudbyggnad", "bestammelse": other.id}))
        self.assertNotIn("fritext är till för nya planer", self.give())
        self.assertIn("Rad 3: fritext är till för nya planer", self.give({"text": "Uthus vid gräns", "bestammelse": free.id, "varden": ["Uthus vid gräns"]}))

    def test_a_scanned_map_does_not_have_to_be_a_pdf(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        folder = Path(temporary.name)
        for name, driver, bands, options in (("färg.tif", "GTiff", 3, []), ("svartvit.tif", "GTiff", 1, ["NBITS=1"]), ("vit.tif", "GTiff", 1, [
                "NBITS=1", "PHOTOMETRIC=MINISWHITE"])):
            path, ink = str(folder / name), 1 if "NBITS=1" in options else 255
            made = gdal.GetDriverByName(driver).Create(path, 900, 600, bands, gdal.GDT_Byte, options)
            for band in range(1, bands + 1):
                made.GetRasterBand(band).WriteRaster(0, 0, 900, 600, bytes([ink if (at % 900) < 450 else 0 for at in range(900 * 600)]))
            made = None
            self.assertEqual(pdf_page.page_count(path), 1)
            shades = [QImage.fromData(pdf_page.render(path, 1, part)[0]).pixelColor(200, 200).lightness() for part in ((0, 0, 40, 40), (60, 0, 100, 40))]
            self.assertEqual(sorted(shade > 128 for shade in shades), [False, True], name)
            self.assertIn(name, self.run_tool("visa_pdf", fil=path))

    def test_a_choice_counts_for_the_same_kind_of_provision(self):
        self.run_tool("aldre_plan", ar=1965)
        today = next(e for e in FULL.search("") if e.kod.endswith("EjByggnadsverk_Prickmark"))
        corrections.remember("Med punktprickning betecknad mark får icke bebyggas.", [today.id])
        answer = self.run_tool("sok_bestammelse", text="Prickad mark på tomten skall lämnas obebyggd och får ej bebyggas med hus")
        self.assertIn("ANVÄNDAREN BRUKAR VÄLJA", next(line for line in answer.splitlines() if line.startswith(today.id)))


if __name__ == "__main__":
    unittest.main()
