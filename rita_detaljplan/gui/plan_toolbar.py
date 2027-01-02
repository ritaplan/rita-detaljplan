"""Verktygsfältet för planarbetet, längst upp i QGIS: ikoner i namngivna grupper (Plan, Redigera, Rita, Bestämmelser,
Leverera). Texten finns i verktygstipsen, och verktyg som hör ihop delar knapp (se ``tool_groups``).

Hierarkin styr knapparna: användning kan inte ritas förrän planområdet finns, och egenskap inte förrän en
användning finns. En avstängd knapp förklarar varför i sitt verktygstips. Läget (planområdets storlek, hur stor
del som har en användning, hur många ytor som saknar bestämmelse) visas i QGIS statusrad.
"""
from __future__ import annotations

from contextlib import contextmanager
from collections import Counter
from pathlib import Path
from typing import Callable, Optional

from qgis.core import Qgis, QgsApplication, QgsProject, QgsTask
from qgis.gui import QgsGui, QgsMapToolCapture, QgsRubberBand
from qgis.PyQt import sip
from qgis.PyQt.QtCore import Qt, QTimer, pyqtSignal
from qgis.PyQt.QtGui import QColor, QCursor
from qgis.PyQt.QtWidgets import (QAction, QActionGroup, QMenu, QToolBar, QToolButton, QWidget)

from ..controller import (EDIT_TABLES, HELPER_AREA, HELPER_LAYER, HELPER_POINT, PLAN_LAYER, Candidate,
                          PlanController)
from ..core import catalog as cat
from ..core import checkout as co
from ..core import export_ngp, kommuner, settings, validation, versions
from ..core import ngp_client as ngp
from ..core.ai_tools import PlanTools
from ..core.undo import UndoHistory
from ..core.project import collapse_plan_group, find_plan_group, plan_groups, table_of
from .dialog_window import MessageBox as QMessageBox
from .file_choice import FileDialog as QFileDialog  # filrutan, som AI-assistenten kan besvara
from .assign_panel import AssignPanel, AssignWindow
from .assign_tool import AssignTool
from .assistant_host import AssistantHost
from .assistant_panel import AssistantPanel
from .pdf_list_window import PdfListWindow
from .copy_tool import CopyTool
from .checkout_actions import CheckoutActions
from .delivery_dialog import DeliveryDialog
from .edit_bar import EditBar, Tool
from .check_shield import CheckShield
from .dock import add_panel, raise_panel, remove_panel
from .fill_tool import FillTool
from .icons import icon
from .ngp_dialog import ARCHIVE, BOUNDARY, DXF, FILE, NgpDialog, NgpRequest
from .label_tool import LabelTool
from .notices import push
from .plan_check_panel import PlanCheckPanel
from .richtext import plain
from .select_tool import SelectTool
from .tool_groups import ToolButton, ToolGroups
from .tool_shortcuts import ToolShortcuts
from .topology_panel import TopologyPanel
from .topology_preview import TopologyPreview
from .undo_actions import UndoActions
from .validation_panel import ValidationPanel
from .window_driver import ours, users_choice


SECONDARY_BUTTON = "egenskap_yta_sekundar"  # ritar i lagret egenskap_yta, men ytorna får sekundär egenskapsgräns
LAYER_OF = {SECONDARY_BUTTON: "egenskap_yta"}  # knapp -> lager, när de inte är samma

# (knapp (oftast lagrets tabell), ikon, verktygstips)
DRAW_BUTTONS = (
    (PLAN_LAYER, "plan.svg", "Rita planområdet (planens yttre gräns)."),
    (cat.USE_LAYER, "use.svg", "Rita användningsområden inom planområdet."),
    ("egenskap_yta", "property.svg", "Rita egenskapsområden inom användningsområdena."),
    (SECONDARY_BUTTON, "property_secondary.svg",
     "Rita sekundära egenskapsområden: avgränsas med sekundär egenskapsgräns (streck och plustecken), som får korsa "
     "vanliga egenskapsgränser, t.ex. ett markreservat som skär genom ett område där höjden regleras."),
    ("egenskap_linje", "line.svg", "Rita egenskapslinjer (utfartsförbud och stängsel) på en användningsyta."),
    ("egenskap_punkt", "point.svg", "Rita egenskapspunkter (t.ex. markens höjd över nollplanet) på en användningsyta."),
)
HELPER_BUTTON = (HELPER_LAYER, "helper.svg",
                 "Rita hjälplinjer (konstruktionslinjer som inte följer med till NGP). Pilen bredvid knappen ger hjälpytor "
                 "och hjälppunkter.")
HELPER_MORE_BUTTONS = (
    (HELPER_AREA, "helper_area.svg", "Rita hjälpytor (ingår aldrig i leveransen). Ge dem en bestämmelse med "
                                     "Planbestämmelser så blir de användnings- eller egenskapsytor."),
    (HELPER_POINT, "helper_point.svg", "Rita hjälppunkter (referenser som aldrig ingår i leveransen)."),
)
HELPER_NAMES = {HELPER_LAYER: "Hjälplinje", HELPER_AREA: "Hjälpyta", HELPER_POINT: "Hjälppunkt"}

# Namn i QGIS kortkommandodialog (Inställningar → Kortkommandon) för pluginets verktyg. Inga förvalda genvägar: användaren
# väljer själv, så inget krockar med QGIS egna eller andra tilläggs genvägar. Undantaget är ritverktygen längst ned i kartan.
SHORTCUT_PREFIX = "Rita Detaljplan: "
# Ritverktygens förval, efter namnet i menyn. Kurva, Frihand, Spårning, Mät avstånd och Mät area har redan egna i QGIS.
# Upptaget medan man ritar, fast det inte syns i QGIS kortkommandodialog: A, C, D, P, X och Y (Avancerad digitalisering),
# O och Skift+R (brytpunktsverktyget).
EDIT_SHORTCUTS = {
    "Markera": "V", "Avmarkera alla": "Shift+V", "Raka linjer": "L", "Rektangel": "B", "Cirkel": "Shift+B", "Ellips": "E",
    "Månghörning": "Shift+E", "Brytpunkter": "N", "Omforma": "Shift+N", "Fasa eller avrunda hörn": "U", "Flytta": "F",
    "Kopiera": "Shift+F", "Rotera": "W", "Skala": "Shift+W", "Parallellförskjut": "G", "Dela": "K", "Slå ihop": "J",
    "Trimma och förläng": "Shift+K", "Lägg till hål": "H", "Ta bort hål": "Shift+H", "Parallell": "I",
    "Vinkelrätt": "Shift+I", "Mät vinkel": "Ctrl+Shift+K",
}
# de av QGIS verktyg som saknas i QGIS kortkommandodialog
UNLISTED = ("Rektangel", "Cirkel", "Ellips", "Månghörning", "Parallell", "Vinkelrätt")
SHORTCUT_DRAW_NAMES = {
    PLAN_LAYER: "Rita planområdet", cat.USE_LAYER: "Rita användningsområden", "egenskap_yta": "Rita egenskapsområden",
    SECONDARY_BUTTON: "Rita sekundära egenskapsområden", "egenskap_linje": "Rita egenskapslinjer",
    "egenskap_punkt": "Rita egenskapspunkter", HELPER_LAYER: "Rita hjälplinjer", HELPER_AREA: "Rita hjälpytor",
    HELPER_POINT: "Rita hjälppunkter",
}
IMPORT_TIP = ("Importera geometrier: kopierar ytor, linjer och punkter från ett annat lager eller en datakälla (DXF, "
              "Shape, GeoPackage, WFS …) till Hjälplager, utan attribut. Ge dem sedan en bestämmelse med "
              "Planbestämmelser.")
FILL_USE_TIP ="Fyll resten: klicka i den del av planområdet som saknar användning för att fylla den."
FILL_PROPERTY_TIP = "Fyll resten: klicka i den del av ett användningsområde som saknar egenskapsyta för att fylla den."
SELECT_TIP = ("Markera: klicka eller dra en rektangel för att markera ytor och linjer (välj yta om flera ligger "
              "på varandra vid ett klick). Ctrl-klick eller Skift-klick lägger till. Högerklick avmarkerar allt.")
LABEL_TIP = ("Text: klicka eller dra en rektangel för att markera bestämmelsernas texter, dra en markerad text för "
             "att flytta den (även utanför sin yta: en tunn ledlinje visar då vägen dit). Delete återställer till "
             "automatisk placering.")
DELIVER_TIP = ("Leverans och export: kontrollera planen mot Lantmäteriets regler, leverera den till NGP (kräver "
               "producentbehörighet), spara den som JSON-fil eller samla den i ett arkivpaket. Inställningarna för "
               "leveransen finns också här.")
NO_PLAN = "Öppna eller skapa en detaljplan först."
NEEDS_EDITING = "Börja rita planbestämmelser (pennan) först: verktyget kräver en pågående redigeringssession."
DESELECT_TIP = "Avmarkera alla: ta bort markeringen av alla planytor och linjer."
START_TIP = "Börja rita planbestämmelser: alla planlager öppnas för redigering."
STOP_TIP = "Avsluta redigeringen och spara (eller kasta) ändringarna."
COPY_TIP = ("Kopiera bestämmelser: klicka på en egenskapsyta (eller egenskapslinje) och sedan på ytan som ska få samma "
            "bestämmelser. Verktyget ligger kvar så att du kan kopiera till flera ytor; högerklick eller Esc väljer en ny källa.")
AI_ON_TIP = "AI-assistent: ansluten. Klicka för att stänga panelen och kopplingen."
AI_TIP = ("AI-assistent: låter Claude eller ChatGPT läsa och rita i planen. Öppnar en panel som visar vad som görs. Planen går att "
          "nå bara medan panelen är öppen.")
ASSIGN_TIP = ("Tilldela bestämmelser: klicka på en yta i kartan för att se och ändra dess "
              "bestämmelser, och sedan på nästa.")
HIDE_LABELS_TIP = ("Dölj texterna: stänger tillfälligt av beteckningarna på kartan (E1, e2 …) så att de inte ligger i "
                   "vägen när du ritar. Klicka igen för att visa dem.")
SHOW_LABELS_TIP = "Texterna är dolda. Klicka för att visa beteckningarna på kartan igen."
LABEL_TABLES = (cat.USE_LAYER, "egenskap_yta", "egenskap_linje", "egenskap_punkt")  # lagren som har texter på kartan
NEW_TIP = "Ny detaljplan…"
OPEN_TIP = "Öppna detaljplan (GeoPackage)…"
DATABASE_TIP = "Databashanteraren: öppna, importera och exportera planer i en PostGIS-databas…"
CHECK_TIP = ("Kontrollera planen: NGP-kontrollen visar vad som avviker från Lantmäteriets regler, och topologikontrollen hittar "
             "och rättar små glapp, överlapp och brytpunkter. Ligger som en panel i nederkant och kan vara öppen medan du "
             "redigerar.")
CHECKOUT_TIP = ("Checka ut: lås planen i databasen och redigera en lokal kopia (snabbare). En plan som öppnats från "
                "databasen är skrivskyddad tills den checkats ut.")
ISSUE_MARK_MS = 2500  # så länge "Visa i kartan" ritar ut var ett fel är
CHECKOUT_FILE_TIP = ("Checka ut och in gäller planer i en databas. Den här planen ligger i en lokal fil och kan "
                     "redigeras direkt.")
CHECKIN_TIP = "Checka in: skriv planen tillbaka till databasen, släpp låset och ta bort den lokala kopian (eller kasta den)."
INFO_TIP = ("Planens uppgifter: kommun, namn, syfte, status, beslut och handlingar, och vad som återstår före "
            "leverans.")
NOT_REMEMBERED = ("Pluginet kunde inte spara att planen är levererad. Nästa leverans får därför samma versionsnummer. ")
ERRORS_STOP = "Fel stoppar leveransen hos NGP, så planen kommer troligen inte igenom."
PLANBESKRIVNING_TIP = ("Tagga planbeskrivning: öppnar programmet för att tagga planbeskrivningar med den här planen. Det taggar "
                       "planbeskrivningen (Word) enligt BFS 2020:8, kopplar motiven till planens bestämmelser och kan lägga "
                       "syfte och motiv på planen.")


def _unless_plan(has_plan: bool, reason: str) -> str:
    """Tipset för en avstängd knapp: att ingen plan är öppen går före varje annan orsak."""
    return reason if has_plan else NO_PLAN


class PlanToolBar(QToolBar):
    plan_changed = pyqtSignal()  # en annan plan har blivit aktiv, och dess lager är på plats

    def __init__(self, iface, controller: PlanController, catalog_provider: Callable[[], cat.Catalog],
                 on_new: Optional[Callable[[], None]] = None, on_open: Optional[Callable[[], None]] = None,
                 on_info: Optional[Callable[[], None]] = None, parent=None,
                 on_settings: Optional[Callable[[], None]] = None,
                 on_archive: Optional[Callable[..., object]] = None,
                 on_import: Optional[Callable[[], None]] = None,
                 on_database: Optional[Callable[[], None]] = None,
                 on_boundary: Optional[Callable[[], object]] = None,
                 on_dxf: Optional[Callable[[], object]] = None):
        super().__init__("Rita Detaljplan", parent)
        self.setObjectName("DetaljplanToolBar")
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        # QGIS egen ikonstorlek (Inställningar → Alternativ → Allmänt): inte ett fast värde, annars stämmer den
        # inte när användaren har ställt in en annan storlek än standard.
        self.setIconSize(iface.iconSize())
        self.iface = iface
        self._on_settings = on_settings
        self._on_archive = on_archive
        self._on_boundary, self._on_dxf = on_boundary, on_dxf
        self.controller = controller
        self.catalog_provider = catalog_provider
        self.status_text = ""
        self._status_cache = None  # (nyckel, text), se _cached_status_text
        self._refresh_suspended = 0  # se refresh_suspended
        self._shortcuts: list[QAction] = []  # se register_shortcuts
        self._proxies: dict[QAction, QAction] = {}  # verktyg -> ombudet i QGIS kortkommandodialog
        self._shortcut_manager = self._shortcut_parent = None
        self._shortcuts_given = False
        self._refresh_pending = False
        self._shown_plan: Optional[str] = None
        self._plan_timer = QTimer(self)  # en gång per plan: lagren läggs till ett i taget
        self._plan_timer.setSingleShot(True)
        self._plan_timer.setInterval(150)
        self._plan_timer.timeout.connect(self.plan_changed)
        self._issue_band = QgsRubberBand(iface.mapCanvas(), Qgis.GeometryType.Polygon)  # "Visa i kartan" för en avvikelse
        self._issue_band.setColor(QColor(179, 38, 30))
        self._issue_band.setFillColor(QColor(0, 0, 0, 0))  # bara kontur: planens egna färger ska synas under
        self._issue_band.setWidth(3)
        self._issue_timer = QTimer(self)  # markeringen visar var felet är och försvinner sedan av sig själv
        self._issue_timer.setSingleShot(True)
        self._issue_timer.setInterval(ISSUE_MARK_MS)
        self._issue_timer.timeout.connect(self._clear_issue_mark)
        self._topology_preview = TopologyPreview(iface.mapCanvas())  # förslagen i topologikontrollen, före och efter
        self.commands: dict[str, Callable] = {}  # menyns kommandon, för AI-assistenten (se DetaljplanPlugin.initGui)
        self.assign_panel = self.assign_window = None  # skapas vid första klicket på en yta
        self.pdf_window: Optional[PdfListWindow] = None  # bestämmelser från en pdf
        self._assign_plan: Optional[str] = None  # planen som ytan i fönstret hör till
        self.check_panel = self.check_dock = None  # panelen i nederkant, skapas första gången den öppnas
        self.assistant: Optional[AssistantPanel] = None  # AI-assistenten, skapas första gången den öppnas

        # ny plan och öppna finns alltid tillgängliga; resten hör till en öppen plan
        self.act_new = QAction(icon("new.svg"), NEW_TIP, self)
        self.act_new.setToolTip(NEW_TIP)
        self.act_open = QAction(icon("open.svg"), OPEN_TIP, self)
        self.act_open.setToolTip("Öppna detaljplan: från fil, databas eller en av de senaste planerna")
        self.act_database = QAction(icon("database.svg"), "Databashanteraren", self)
        self.act_database.setToolTip(DATABASE_TIP)
        self.act_checkout = QAction(icon("checkout.svg"), "Checka ut", self)
        self.act_checkout.setToolTip(CHECKOUT_TIP)
        self.checkout = CheckoutActions(controller, self._report, self, after=self.refresh)

        self.act_start = QAction(icon("start.svg"), "Börja rita planbestämmelser", self)
        self.act_stop = QAction(icon("stop.svg"), "Avsluta redigering", self)
        self.act_start.setToolTip(START_TIP)
        self.act_stop.setToolTip(STOP_TIP)
        # reglerna reagerar inte på det som ångras: planen ska bli precis som den var
        self.history = UndoHistory(around=controller.unruled, parent=self)
        self.undo_actions = UndoActions(iface, self.history, self._plan_key, self._report, self)
        self.act_undo, self.act_redo = self.undo_actions.act_undo, self.undo_actions.act_redo
        self.history.changed.connect(self._plan_edited)
        self.act_info = QAction(icon("info.svg"), "Planens uppgifter", self)
        self.act_info.setToolTip(INFO_TIP)
        self.act_validate = QAction("Kontrollera planen", self)
        self.act_validate.setToolTip(CHECK_TIP)
        self.shield = CheckShield([self.act_validate])
        self.act_deliver = QAction(icon("deliver.svg"), "Leverans och export", self)
        self.act_deliver.setToolTip(DELIVER_TIP)
        self.act_planbeskrivning = QAction(icon("planbeskrivning.svg"), "Tagga planbeskrivning", self)
        self.act_planbeskrivning.setToolTip(PLANBESKRIVNING_TIP)
        self.planbeskrivning_window = None  # programmets fönster, om det är öppet
        self._tasks: list = []
        self._mark_file = False  # filen från Leverans och export räknas som en leverans
        # markera/avmarkera alla: egna verktyg (inte QGIS egna). Samma knappar läggs till både här och i det
        # raden med ritverktyg (se _fill_edit_bar) – en QAction kan sitta i flera
        # verktygsfält samtidigt, de visar bara samma ikryssade/aktiva läge oavsett vilken av dem man klickar på.
        self.act_select = QAction(icon("select.svg"), "Markera", self)
        self.act_select.setCheckable(True)
        self.act_select.setToolTip(SELECT_TIP)
        self.act_deselect = QAction(icon("deselect.svg"), "Avmarkera alla", self)
        self.act_deselect.setToolTip(DESELECT_TIP)
        self.act_label = QAction(icon("text.svg"), "Text", self)
        self.act_label.setCheckable(True)
        self.act_label.setToolTip(LABEL_TIP)
        self.act_hide_labels = QAction(icon("labels.svg"), "Dölj texter", self)
        self.act_hide_labels.setCheckable(True)
        self.act_hide_labels.setToolTip(HIDE_LABELS_TIP)
        self.act_hide_labels.toggled.connect(self._labels_toggled)

        self.draw_group = QActionGroup(self)
        self.draw_group.setExclusive(False)
        self.draw_actions: dict[str, QAction] = {}

        def add_draw_button(table: str, icon_name: str, tip: str):
            action = QAction(icon(icon_name), HELPER_NAMES.get(table) or SHORTCUT_DRAW_NAMES[table], self)
            action.setCheckable(True)
            action.setToolTip(tip)
            action.setData(tip)
            self.draw_group.addAction(action)
            self.draw_actions[table] = action

        for button in DRAW_BUTTONS:
            add_draw_button(*button)

        # fyll användning/egenskap: egna verktyg (inte QGIS egna)
        self.act_fill_use = QAction(icon("fill_use.svg"), "Fyll användning", self)
        self.act_fill_use.setCheckable(True)
        self.act_fill_use.setToolTip(FILL_USE_TIP)
        self.act_fill_property = QAction(icon("fill_property.svg"), "Fyll egenskap", self)
        self.act_fill_property.setCheckable(True)
        self.act_fill_property.setToolTip(FILL_PROPERTY_TIP)
        for button in (HELPER_BUTTON, *HELPER_MORE_BUTTONS):
            add_draw_button(*button)
        self.act_import = QAction(icon("import_geometry.svg"), "Importera geometrier", self)
        self.act_import.setToolTip(IMPORT_TIP)

        self.act_assign = QAction(icon("assign.svg"), "Tilldela bestämmelser", self)
        self.act_assign.setCheckable(True)
        self.act_assign.setToolTip(ASSIGN_TIP)
        self.act_copy = QAction(icon("copy.svg"), "Kopiera bestämmelser", self)
        self.act_copy.setCheckable(True)
        self.act_copy.setToolTip(COPY_TIP)

        self._ai_connected = False
        self.act_ai = QAction(icon("ai.svg"), "AI-assistent", self)
        self.act_ai.setToolTip(AI_TIP)
        self._build_groups()

        self.assign_tool = AssignTool(iface.mapCanvas(), controller, self.open_assign_window, self._report)
        self.copy_tool = CopyTool(iface.mapCanvas(), controller, self.choose_candidate, self._report)
        self.fill_tool = FillTool(iface.mapCanvas(), controller, controller.fill_property, self._report,
                                  on_done=self._deactivate_fill)
        self.fill_use_tool = FillTool(iface.mapCanvas(), controller, controller.fill_use_at, self._report,
                                      on_done=self._deactivate_fill_use)
        self.label_tool = LabelTool(iface.mapCanvas(), controller, self._report)
        self.select_tool = SelectTool(iface.mapCanvas(), controller, self.choose_candidate, self._report,
                                      self._after_select)

        self.act_checkout.triggered.connect(lambda _checked=False: self.toggle_checkout())
        for action, callback in ((self.act_new, on_new), (self.act_open, on_open), (self.act_database, on_database),
                                 (self.act_info, on_info), (self.act_import, on_import)):
            if callback is not None:
                action.triggered.connect(lambda _checked=False, cb=callback: cb())
        self.act_start.triggered.connect(self.start)
        self.act_stop.triggered.connect(self.stop)
        for table, action in self.draw_actions.items():
            action.triggered.connect(lambda checked, t=table: self.draw(t, checked))
        self.draw_actions[SECONDARY_BUTTON].toggled.connect(
            lambda on: setattr(self.controller, "secondary_mode", bool(on)))  # nya egenskapsytor blir sekundära
        self.act_assign.triggered.connect(self.toggle_assign)
        self.act_copy.triggered.connect(self.toggle_copy)
        self.act_ai.triggered.connect(lambda _checked=False: self.toggle_assistant())
        self.act_fill_use.triggered.connect(self.toggle_fill_use)
        self.act_select.triggered.connect(self.toggle_select)
        self.act_deselect.triggered.connect(lambda _checked=False: self.controller.clear_selection())
        self.act_validate.triggered.connect(lambda _checked=False: self.validate())
        self.act_deliver.triggered.connect(lambda _checked=False: self.deliver())
        self.act_planbeskrivning.triggered.connect(lambda _checked=False: self.open_planbeskrivning())
        self.act_label.triggered.connect(self.toggle_label)
        self.act_fill_property.triggered.connect(self.toggle_fill_property)
        self.controller.changed.connect(self.refresh)
        QgsProject.instance().layersAdded.connect(self.refresh)  # metod, inte lambda: kopplas bort när verktygsfältet tas bort
        iface.mapCanvas().mapToolSet.connect(self._on_tool_set)

        # parallell/vinkelrätt: exakt samma QAction som knapparna i QGIS egen CAD-panel (Avancerad digitalisering)
        # redan använder – inte en egen ombyggnad. De är växlingsknappar för ett CAD-läge (kräver att snappning är
        # på): aktiverar man läget och för muspekaren över en befintlig linje under ritning låser QGIS själv vinkeln
        # mot den. Vår knapp och panelens egen knapp pekar på samma ``QAction``, så de visar alltid samma
        # ikryssade/aktiva läge, oavsett vilken av dem man klickar på.
        self.act_parallel = self._cad_action("mParallelAction")
        self.act_perpendicular = self._cad_action("mPerpendicularAction")

        # dynamiska rutor (som i AutoCAD): CAD-panelens egen "Floater" visar längd/vinkel som flytande, redigerbara
        # rutor vid muspekaren under ritning (Tab växlar mellan dem, och man skriver rakt in i dem). Ingen egen
        # knapp för den – den ska bara vara på som standard – så den slås på direkt (se _enable_floater).
        self._enable_floater()

        # spårning: exakt samma QAction som knappen i QGIS eget snappningsverktygsfält (en del av huvudfönstret,
        # inte CAD-panelen) – hittad genom att fråga användaren köra `iface.mainWindow().findChildren(QAction)`
        # i QGIS egen Python-konsol, eftersom snappningsverktygsfältet (till skillnad från CAD-panelen) inte går
        # att bygga upp fristående för att undersöka.
        self.act_trace = self._main_window_action("EnableTracingAction")

        # dela objekt/lägg till hål: QGIS egna verktyg (inte ombyggda), precis som flytta/kopiera ovan.
        self.act_split = self.iface.actionSplitFeatures()
        self.act_add_ring = self.iface.actionAddRing()

        # trimma/förläng objekt, slå ihop valda objekt: som spårning, knappar i huvudfönstret (inte CAD-panelen) –
        # hittade genom att fråga användaren köra `iface.mainWindow().findChildren(QAction)` i QGIS egen
        # Python-konsol.
        self.act_trim = self._main_window_action("mActionTrimExtendFeature")
        self.act_merge = self._main_window_action("mActionMergeFeatures")

        # brytpunkter: QGIS eget verktyg för att lägga till/flytta/ta bort brytpunkter, riktat mot det aktiva
        # lagret (samma sorts aktivt-lager-semantik som våra andra verktyg redan bygger på, se _prepare_draw/
        # _after_select) i stället för "alla lager"-varianten.
        self.act_vertex = self.iface.actionVertexToolActiveLayer()

        # Ritverktygen flyter längst ned i kartan (se edit_bar.py). Raden är barn till kartduken, så den försvinner inte med
        # verktygsfältet: en kvarglömd rad med sitt händelsefilter på kartduken har kraschat testsviten.
        self.edit_bar = EditBar(iface.mapCanvas(), iface.iconSize())
        self._fill_edit_bar()
        canvas, bar = iface.mapCanvas(), self.edit_bar

        def remove_edit_bar():
            if not sip.isdeleted(bar):
                if not sip.isdeleted(canvas):
                    canvas.removeEventFilter(bar)
                sip.delete(bar)  # inte deleteLater: det kräver ett varv till av händelseslingan

        self.destroyed.connect(remove_edit_bar)

        self.refresh()

    def _build_groups(self) -> None:
        """Knapparna i den ordning man arbetar. Allt som ritar samma sorts objekt delar en knapp, som visar det man valde sist."""
        draw = self.draw_actions
        properties = [draw["egenskap_yta"], draw[SECONDARY_BUTTON]]
        fills = [self.act_fill_use, self.act_fill_property]
        helpers = [draw[table] for table in (HELPER_LAYER, HELPER_AREA, HELPER_POINT)]
        self.groups = ToolGroups(self)
        self.groups.add("Plan", self.act_new, self.act_open, ToolButton([self.act_database, self.act_checkout]),
                        self.act_info)
        self.groups.add("Redigera", ToolButton([self.act_start, self.act_stop], menu=False), self.act_undo, self.act_redo,
                        self.act_select, self.act_deselect)
        self.groups.add("Rita", draw[PLAN_LAYER], draw[cat.USE_LAYER], ToolButton(properties, sticky=properties),
                        draw["egenskap_linje"], draw["egenskap_punkt"], *fills,
                        ToolButton([*helpers, self.act_import], sticky=helpers))
        self.groups.add("Bestämmelser", self.act_assign, self.act_copy, ToolButton([self.act_label, self.act_hide_labels]))
        self.groups.add("Leverera", self.act_validate, self.act_deliver, self.act_planbeskrivning)
        self.groups.add("AI", self.act_ai)

    def _fill_edit_bar(self) -> None:
        """Ritverktygens grupper. Uppe i verktygsfältet ligger det som hör till planen och bestämmelserna, här det som ändrar
        formen på något ritat. Markera finns på båda ställena, eftersom det väljer lagret som de andra verktygen arbetar i.
        Alla verktyg utom Markera och Avmarkera alla är QGIS egna."""
        def tool(action, name, **more):
            action = self._main_window_action(action) if isinstance(action, str) else action
            return Tool(action, name, **more) if action is not None else None

        def shape(identity, name):
            return tool(self._shape_action(identity), name)

        self.edit_bar.add_group(
            [tool(self.act_select, "Markera"), tool(self.act_deselect, "Avmarkera alla", once=True),
             tool("mActionDeleteSelected", "Ta bort markerade", once=True, fixed="Delete")])
        self.edit_bar.add_group(
            [tool("mActionDigitizeWithSegment", "Raka linjer"), tool("mActionDigitizeWithCurve", "Kurva"),
             tool("mActionStreamDigitize", "Frihand"), shape("rectangle-from-3-points-distance", "Rektangel"),
             shape("circle-by-a-center-point-and-another-point", "Cirkel"), shape("ellipse-center-2-points", "Ellips"),
             shape("regular-polygon-from-center-point", "Månghörning")])
        self.edit_bar.add_group(
            [tool(self.act_vertex, "Brytpunkter"), tool("mActionReshapeFeatures", "Omforma"),
             tool("mActionChamferFillet", "Fasa eller avrunda hörn")],
            [tool("mActionMoveFeature", "Flytta"), tool("mActionMoveFeatureCopy", "Kopiera"),
             tool("mActionRotateFeature", "Rotera"), tool("mActionScaleFeature", "Skala"),
             tool("mActionOffsetCurve", "Parallellförskjut")],
            [tool(self.act_split, "Dela"), tool(self.act_merge, "Slå ihop", once=True),
             tool(self.act_trim, "Trimma och förläng")],
            [tool(self.act_add_ring, "Lägg till hål"), tool("mActionDeleteRing", "Ta bort hål")])
        self.edit_bar.add_group(
            [tool(self.act_trace, "Spårning")],
            [tool(self.act_parallel, "Parallell"), tool(self.act_perpendicular, "Vinkelrätt")])
        self.edit_bar.add_group(
            [tool("mActionMeasure", "Mät avstånd"), tool("mActionMeasureArea", "Mät area"),
             tool("mActionMeasureAngle", "Mät vinkel")])

    def _shape_action(self, identity: str) -> Optional[QAction]:
        """En av formerna i QGIS verktygsfält Digitalisering Former. Knapparna där saknar namn men bär formens id."""
        window = self.iface.mainWindow()
        shapes = window.findChild(QToolBar, "mShapeDigitizeToolBar") if window is not None else None
        for button in shapes.findChildren(QToolButton) if shapes is not None else ():
            for action in (*button.actions(), *(button.menu().actions() if button.menu() is not None else ())):
                if action.data() == identity:
                    button.addAction(action)  # QGIS lyssnar på sin knapp, inte på formen: annars byter ett klick här inte form
                    return action
        return None

    # -- ångra -------------------------------------------------------------------------
    def _plan_key(self) -> Optional[str]:
        """Den aktiva planens nyckel i historiken: planområdets lager."""
        layer = self.controller.layer(PLAN_LAYER)
        return layer.id() if layer is not None else None

    def _plan_edited(self) -> None:
        """Något i planen har ändrats, ångrats eller sparats: den senaste kontrollen gäller inte längre."""
        self.shield.changed()
        self.refresh()

    def _watch_layers(self) -> None:
        """Historiken följer lagren i alla laddade planer, så att den finns kvar när man byter aktiv plan."""
        plans = {}
        for group in plan_groups(self.controller.project):
            layers = [node.layer() for node in group.findLayers()
                      if node.layer() is not None and table_of(node.layer()) in EDIT_TABLES]
            key = next((layer.id() for layer in layers if table_of(layer) == PLAN_LAYER), None)
            if key is not None:
                plans[key] = layers
        self.history.watch(plans)
        self.undo_actions.refresh()

    # -- meddelanden ------------------------------------------------------------------
    def _report(self, text: str, warning: bool = False):
        push(self.iface.messageBar(), "Rita Detaljplan", text,
             Qgis.MessageLevel.Warning if warning else Qgis.MessageLevel.Info)

    # -- uppdatera läget --------------------------------------------------------------
    def has_plan(self) -> bool:
        return self.controller.layer(PLAN_LAYER) is not None

    # -- kortkommandon ------------------------------------------------------------------
    def shortcut_actions(self) -> list[tuple[str, QAction]]:
        """Verktygsradens egna åtgärder med det namn de visas under i QGIS kortkommandodialog."""
        named = [("Ny detaljplan", self.act_new), ("Öppna detaljplan", self.act_open),
                 ("Checka ut / checka in", self.act_checkout), ("Börja rita planbestämmelser", self.act_start),
                 ("Avsluta redigering", self.act_stop), ("Ångra", self.act_undo), ("Gör om", self.act_redo),
                 ("Planens uppgifter", self.act_info),
                 ("Kontrollera planen", self.act_validate), ("Leverans och export", self.act_deliver),
                 ("Tagga planbeskrivning", self.act_planbeskrivning), ("Markera", self.act_select),
                 ("Avmarkera alla", self.act_deselect), ("Text", self.act_label), ("Dölj texter", self.act_hide_labels)]
        named += [(name, self.draw_actions[table]) for table, name in SHORTCUT_DRAW_NAMES.items()]
        named += [("Fyll användning", self.act_fill_use), ("Fyll egenskap", self.act_fill_property),
                  ("Importera geometrier", self.act_import), ("Planbestämmelser", self.act_assign),
                  ("Kopiera bestämmelser", self.act_copy), ("AI-assistent", self.act_ai)]
        named += [(tool.name, tool.action) for tool in self.edit_bar.tools if tool.name in UNLISTED]
        return named

    def register_shortcuts(self, manager=None) -> list[QAction]:
        """Gör verktygen tillgängliga i QGIS kortkommandodialog, så att användaren kan tilldela dem genvägar.

        Varje funktion får en osynlig ombudsåtgärd med ett unikt namn som utlöser den riktiga knappen. Dialogen visar
        bara ``QAction`` (inte ``QShortcut``), och registrerades de riktiga knapparna skulle QGIS skriva över deras tips
        och spara genvägen på knappens text. Ett tryck gör samma sak som ett klick."""
        self.unregister_shortcuts()
        manager = manager or QgsGui.shortcutsManager()
        parent = self.iface.mainWindow()
        if not isinstance(parent, QWidget):
            parent = self
        self._shortcut_manager, self._shortcut_parent = manager, parent
        for name, action in self.shortcut_actions():
            proxy = QAction(action.icon(), SHORTCUT_PREFIX + name, parent)  # samma ikon som knappen visas i dialogen
            proxy.triggered.connect(lambda _checked=False, target=action: target.trigger())
            parent.addAction(proxy)  # en åtgärd behöver sitta i ett fönster för att dess genväg ska fungera
            if manager.registerAction(proxy, ""):
                self._shortcuts.append(proxy)
                self._proxies[action] = proxy
            else:
                parent.removeAction(proxy)
                sip.delete(proxy)
        tools = self.edit_bar.tools
        self.edit_bar.shortcuts = ToolShortcuts(manager, lambda: self._proxies,
                                                lambda: {tool.action: tool.name for tool in tools})
        return list(self._shortcuts)

    def _give_shortcuts(self) -> None:
        """Ritverktygens förvalda kortkommandon. De sätts första gången man redigerar en plan: när pluginet laddas känner QGIS
        kortkommandodialog ännu inte till QGIS egna verktyg, och den som inte ritar planer får inga nya kortkommandon."""
        if self._shortcuts_given or self.edit_bar.shortcuts is None:
            return
        self._shortcuts_given = True
        self.edit_bar.shortcuts.give_defaults((tool.name, tool.action, EDIT_SHORTCUTS[tool.name])
                                              for tool in self.edit_bar.tools if tool.name in EDIT_SHORTCUTS)

    def unregister_shortcuts(self) -> None:
        """Tar bort genvägarna (och därmed deras plats i kortkommandodialogen)."""
        for proxy in self._shortcuts:
            try:
                self._shortcut_manager.unregisterAction(proxy)
                self._shortcut_parent.removeAction(proxy)
                sip.delete(proxy)  # direkt (inte deleteLater): hanteraren ska inte hinna se både gamla och nya
            except (RuntimeError, AttributeError):  # redan borttagen
                pass
        self._shortcuts.clear()
        self._proxies.clear()

    @contextmanager
    def refresh_suspended(self):
        """Skjuter upp uppdateringarna av verktygsraden medan en plan läses in (varje tillagt lager ger en) och gör en
        enda när planen är inläst. Över en databas kostar varje uppdatering sekunder."""
        self._refresh_suspended += 1
        try:
            yield
        finally:
            self._refresh_suspended -= 1
            if not self._refresh_suspended and self._refresh_pending:
                self.refresh()

    def refresh(self, *_):
        """Ställer in alla knappar efter läget: om en plan finns, var den ligger, om redigering pågår och vad som är ritat."""
        if self._refresh_suspended:
            self._refresh_pending = True
            return
        self._refresh_pending = False
        self._refresh_icon_size()
        self._watch_layers()
        has_plan = self.has_plan()
        where = co.state(self.controller.project) if has_plan else co.FILE
        if where == co.DATABASE:
            co.enforce_read_only(self.controller.project)
        self._refresh_checkout_button(where, has_plan)
        editing = has_plan and self.controller.editing
        if editing:
            # Görs om vid varje uppdatering, inte bara vid verktygsbyte: efter en omstart av QGIS räckte engångsanrop inte.
            self._enable_snapping()
            self._enable_cad()
        light = self.controller.light_summary() if has_plan else None  # en billig räkning, inte alla ytor
        plan_ready = bool(light and light.has_plan)
        self._refresh_plan_actions(has_plan, editing, plan_ready)
        self._refresh_selection_actions(has_plan, editing)
        self.act_start.setEnabled(has_plan and not editing)
        self.act_stop.setEnabled(editing)
        self._refresh_draw_actions(has_plan)
        # QGIS egna, delade knappar (parallell, vinkelrät, spåra, flytande) styrs av QGIS själv: de stängs inte av här.
        self._refresh_fill_actions(has_plan)
        import_ok = has_plan and editing
        self.act_import.setEnabled(import_ok)
        self.act_import.setToolTip(IMPORT_TIP if import_ok else _unless_plan(has_plan, NEEDS_EDITING))
        self._refresh_assign_actions(has_plan, editing, has_use=bool(light and editing and light.has_use))
        self._show_status(self._cached_status_text(where) if has_plan else "")
        if editing:
            self._give_shortcuts()
        self.edit_bar.follow_editing(editing)
        if self._plan_key() != self._shown_plan:
            self._shown_plan = self._plan_key()
            self._drop_pdf_window()  # listan hör till planen
            self._plan_timer.start()

    def _refresh_icon_size(self) -> None:
        """QGIS ikonstorlek läses om varje gång: direkt efter en omstart av QGIS kunde den vara för liten när
        verktygsfältet byggdes. Qt gör ingenting om storleken redan stämmer."""
        size = self.iface.iconSize()
        self.setIconSize(size)
        self.edit_bar.set_icon_size(size)

    def _refresh_checkout_button(self, where: str, has_plan: bool) -> None:
        """Knappen syns alltid men är grå när planen ligger i en lokal fil (eller ingen plan är öppen): då finns inget
        att checka ut eller in."""
        checked_out = where == co.LOCAL
        self.act_checkout.setVisible(True)
        self.act_checkout.setEnabled(where != co.FILE)
        self.act_checkout.setText("Checka in" if checked_out else "Checka ut")
        self.act_checkout.setIcon(icon("checkin.svg" if checked_out else "checkout.svg"))
        if checked_out:
            self.act_checkout.setToolTip(CHECKIN_TIP)
        elif where != co.FILE:
            self.act_checkout.setToolTip(CHECKOUT_TIP)
        else:
            self.act_checkout.setToolTip(CHECKOUT_FILE_TIP if has_plan else NO_PLAN)

    def _refresh_plan_actions(self, has_plan: bool, editing: bool, plan_ready: bool) -> None:
        """Knappar som kräver ett färdigt planområde: planens uppgifter, kontrollen, leverans och planbeskrivning."""
        draw_first = "Rita planområdet först."
        self.act_info.setEnabled(plan_ready)
        self.act_info.setToolTip(INFO_TIP if plan_ready else _unless_plan(has_plan, draw_first))
        self.act_validate.setEnabled(plan_ready)  # alltid tillgänglig när planområdet är ritat, också medan man redigerar
        self.shield.follow(self._plan_key())
        if self.check_panel is not None and self.shield.result is None:
            self.check_panel.mark_stale()
        self.act_validate.setToolTip(f"{CHECK_TIP} {self.shield.tip}" if plan_ready else _unless_plan(has_plan, draw_first))
        self.act_hide_labels.setEnabled(has_plan)
        self._apply_label_visibility()
        for action, tip in ((self.act_deliver, DELIVER_TIP), (self.act_planbeskrivning, PLANBESKRIVNING_TIP)):
            action.setEnabled(plan_ready)
            action.setToolTip(tip if plan_ready else _unless_plan(has_plan, draw_first))

    def _refresh_selection_actions(self, has_plan: bool, editing: bool) -> None:
        """Markeringsverktygen: kräver en pågående redigering."""
        usable = has_plan and editing
        for action, tip in ((self.act_select, SELECT_TIP), (self.act_label, LABEL_TIP),
                            (self.act_deselect, DESELECT_TIP)):
            action.setEnabled(usable)
            action.setToolTip(tip if usable else _unless_plan(has_plan, NEEDS_EDITING))
            self._release_if_unusable(action, usable)

    def _refresh_draw_actions(self, has_plan: bool) -> None:
        for table, action in self.draw_actions.items():
            ok, reason = self.controller.can_draw(LAYER_OF.get(table, table)) if has_plan else (False, NO_PLAN)
            action.setEnabled(ok)
            action.setToolTip(action.data() if ok else reason)
            if not ok and action.isChecked():
                # Blir otillgänglig medan den är aktiv (t.ex. när hierarkin ändras mitt i en ritning): stäng av knappen OCH
                # det riktiga ritverktyget, annars fortsätter QGIS fånga klick i kartan.
                action.setChecked(False)
                self.iface.actionPan().trigger()

    def _refresh_fill_actions(self, has_plan: bool) -> None:
        for action, table, tip in ((self.act_fill_use, "anvandning_yta", FILL_USE_TIP),
                                   (self.act_fill_property, "egenskap_yta", FILL_PROPERTY_TIP)):
            ok, reason = self.controller.can_draw(table) if has_plan else (False, NO_PLAN)
            action.setEnabled(ok)
            action.setToolTip(tip if ok else reason)
            self._release_if_unusable(action, ok)

    def _refresh_assign_actions(self, has_plan: bool, editing: bool, has_use: bool) -> None:
        """Planbestämmelser och Kopiera bestämmelser."""
        if not has_plan:
            assign_ok, assign_reason = False, NO_PLAN
        elif not editing:
            assign_ok, assign_reason = False, "Börja rita planbestämmelser först."
        elif not has_use and not self.controller.has_assignable_helpers():
            assign_ok, assign_reason = False, "Rita planområdet och användningsytor först."
        else:
            assign_ok, assign_reason = True, ASSIGN_TIP
        self.act_assign.setEnabled(assign_ok)
        self.act_assign.setToolTip(assign_reason)
        self._release_if_unusable(self.act_assign, assign_ok)
        self._sync_assign_window(assign_ok)
        copy_ok = assign_ok and has_use  # att kopiera bestämmelser kräver färdiga planobjekt, inte bara hjälpobjekt
        self.act_ai.setEnabled(has_plan)
        self._show_ai()
        self.act_copy.setEnabled(copy_ok)
        self.act_copy.setToolTip(COPY_TIP if copy_ok else (assign_reason if not assign_ok else
                                                           "Rita planområdet och användningsytor först."))
        self._release_if_unusable(self.act_copy, copy_ok)

    def _release_if_unusable(self, action: QAction, usable: bool) -> None:
        """En knapp som blir otillgänglig medan den är nedtryckt släpps, och tilldelningsverktyget kopplas bort."""
        if not usable and action.isChecked():
            action.setChecked(False)
            self._unset_assign_tool()

    def _show_status(self, text: str):
        if text != self.status_text:
            self.status_text = text
            bar = self.iface.statusBarIface()
            if bar is not None:
                bar.showMessage(text, 0)

    def _cached_status_text(self, where: str) -> str:
        """Statustexten kräver att alla ytor läses (``summary``), vilket över en databas tar sekunder. En plan som
        läses direkt från databasen är skrivskyddad, så texten räknas bara om när planens lager byts ut (ny plan,
        utcheckning eller incheckning)."""
        if where != co.DATABASE:
            self._status_cache = None
            return self._status_text()
        plan_layer = self.controller.layer(PLAN_LAYER)
        key = (plan_layer.id() if plan_layer is not None else None, len(plan_groups(self.controller.project)))
        if self._status_cache is None or self._status_cache[0] != key:
            self._status_cache = (key, self._status_text())
        return self._status_cache[1]

    def _status_text(self) -> str:
        state = self.controller.summary()
        parts = []
        if len(plan_groups(self.controller.project)) > 1:  # annars onödigt brus: det vanliga är bara en plan
            parts.append(f"Plan: {self._active_plan_name()}")
        if not state.has_plan:
            parts.append("Planområde saknas")
            return "  ·  ".join(parts)
        parts.append(f"Planområde {state.plan_area:,.0f} m²".replace(",", " "))
        parts.append("Användning: " + (f"{state.coverage:.0%} av planområdet" if state.has_use else "saknas"))
        if state.unassigned:
            parts.append(f"{state.unassigned} saknar bestämmelse")
        return "  ·  ".join(parts)

    def _active_plan_name(self) -> str:
        """Den aktiva planens namn – flera planer kan vara laddade samtidigt (se core.project.plan_groups), så
        dialoger som jobbar mot "planen" (planens uppgifter, kontrollen, NGP-leverans) visar den i sin
        fönstertitel för att det ska gå att se vilken plan man faktiskt jobbar med."""
        group = find_plan_group(self.controller.project)
        return group.name() if group is not None else "ingen plan"

    def _titled(self, dialog):
        """Lägger den aktiva planens namn sist i en dialogs fönstertitel (se ``_active_plan_name``), men bara om
        fler än en plan är laddad – annars är det underförstått vilken plan det gäller."""
        if len(plan_groups(self.controller.project)) > 1:
            dialog.setWindowTitle(f"{dialog.windowTitle()} – {self._active_plan_name()}")
        return dialog

    # -- kommandon --------------------------------------------------------------------
    def toggle_checkout(self):
        """Databasplan: checkar ut planen för redigering, eller (om den redan är utcheckad) checkar in den."""
        if co.state(self.controller.project) == co.LOCAL:
            return self.checkout.check_in()
        return self.checkout.check_out()

    def start(self):
        if self._choose_plan_to_edit():
            self.start_active()

    def start_active(self):
        """Börjar redigera den aktiva planen."""
        if co.state(self.controller.project) == co.DATABASE and not self.checkout.check_out():
            return  # en plan i en databas redigeras bara i en utcheckad lokal kopia
        if not self.controller.start_editing():
            self._report("Kunde inte öppna alla planlager för redigering.", True)
            return
        self._enable_snapping()
        self._enable_cad()

    def _choose_plan_to_edit(self) -> bool:
        """Är flera planer laddade samtidigt (se ``core.project.plan_groups``) frågar den här vilken som ska bli
        aktiv och alltså redigeras – annars (bara en, eller ingen alls) finns inget att välja. Returnerar False om
        användaren avbryter menyn."""
        groups = plan_groups(self.controller.project)
        if len(groups) <= 1:
            return True
        return self._pick_plan_group(groups) is not None

    def switch_plan(self):
        """Fristående kommando (menyn Rita Detaljplan → Byt aktiv plan…) för att byta aktiv plan utan att starta
        en redigeringssession – t.ex. för att kontrollera eller leverera en annan laddad plan än den man senast
        redigerade. Till skillnad från pennans väljare (``_choose_plan_to_edit``) säger den till om det inte
        finns något att välja, i stället för att bara tyst göra ingenting."""
        groups = plan_groups(self.controller.project)
        if len(groups) <= 1:
            self._report("Ingen plan är laddad." if not groups else "Bara en plan är laddad: inget att byta till.",
                        False)
            return
        chosen = self._pick_plan_group(groups)
        if chosen is not None:
            self._report(f"Bytte aktiv plan till {chosen.name()}.", False)

    def _pick_plan_group(self, groups):
        """Visar en meny med planernas namn och byter till den valda (se ``core.project.activate_plan_group``).
        Returnerar den valda gruppen, eller None om menyn avbröts."""
        menu = QMenu(self)
        actions = {menu.addAction(group.name()): group for group in groups}
        chosen = menu.exec(QCursor.pos())
        if chosen is None:
            return None
        group = actions[chosen]
        self.controller.activate_plan(group)
        self.refresh()
        return group

    def _enable_snapping(self):
        """Slår på QGIS egen snappning när redigeringen startar: Parallell/Vinkelrätt/Spårning kräver den för att
        fungera alls ("Snapping must be enabled...", se deras egna verktygstips), men ingen egen knapp för
        snappning behövs i vår panel – den ska bara vara på. Snappning mot korsningar (där två ritade linjer
        korsar utan att dela en nod, t.ex. en egenskapsgräns över en användningsgräns) slås på av samma skäl:
        annars missar man lätt att de möts exakt."""
        project = QgsProject.instance()
        config = project.snappingConfig()
        changed = False
        if not config.enabled():
            config.setEnabled(True)
            changed = True
        if not config.intersectionSnapping():
            config.setIntersectionSnapping(True)
            changed = True
        if changed:
            project.setSnappingConfig(config)

    def _enable_cad(self):
        """Slår på Avancerad digitalisering (CAD-panelen) när redigeringen startar – annars är den avstängd som
        standard och Parallell/Vinkelrätt/Floater fungerar inte förrän man råkar öppna panelen själv.

        Använder den riktiga på/av-knappen (``mEnableAction``, samma som "Enable advanced digitizing tools" i
        panelen) i stället för att bara kalla den underliggande Python-metoden ``dock.enable()`` – precis som med
        Floater visade det sig att bara ``.trigger()`` på den riktiga knappen faktiskt får det att fästa (så länge
        inget ritverktyg är aktivt ännu vet inte ``enable()`` ensam om att verkligen slå på låsningarna). Panelen
        (sidopanelen) döljs INTE här (se docstring-historik i git): ett tidigare försök att skjuta upp ett
        ``dock.hide()`` visade sig ibland hindra att aktiveringen fäster.

        Själva triggningen (``_enable_cad_now``) skjuts upp till nästa varv av händelseloopen
        (``QTimer.singleShot(0, ...)``): anropad direkt synkront, t.ex. från ``_on_tool_set`` när ett nytt
        ritverktyg just blivit aktivt, kunde ``enable_action.trigger()`` köras utan att ``isChecked()`` faktiskt
        ändrades (QGIS hann inte bli klar med sin egen aktivering av det nya ritverktyget än) – bekräftat med
        loggning efter en full omstart av QGIS och datorn, där detta annars kunde göra att Avancerad
        digitalisering aldrig slogs på alls. Samma sorts race som ``dock.hide()`` hade."""
        QTimer.singleShot(0, self._enable_cad_now)

    def _enable_cad_now(self):
        dock = self.iface.cadDockWidget()
        if dock is None:
            return
        enable_action = dock.findChild(QAction, "mEnableAction")
        if enable_action is not None and not enable_action.isChecked():
            enable_action.trigger()
        else:
            dock.enable()

    def _ask_save(self) -> "QMessageBox.StandardButton":
        """Frågan när redigeringen avslutas. Vad som återstår före leverans visas inte här: det står i Planens
        uppgifter och i kontrollen mot NGP."""
        box = QMessageBox(self)
        box.setWindowTitle("Avsluta redigering")
        box.setText("Vill du spara ändringarna i planen?")
        box.setStandardButtons(QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard
                               | QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(QMessageBox.StandardButton.Save)
        return QMessageBox.StandardButton(box.exec())

    def stop(self):
        """Avslutar redigeringen: frågar om ändringarna ska sparas om det finns några."""
        answer = QMessageBox.StandardButton.Save
        if self.controller.has_edits():
            answer = self._ask_save()
            if answer == QMessageBox.StandardButton.Cancel:
                return
        errors = self.controller.stop_editing(answer == QMessageBox.StandardButton.Save)
        self._uncheck_tools()
        panel_open = self.check_panel is not None and self.check_panel.isVisible()
        if panel_open:
            self.check_panel.reload()  # objektens id ändras när planen sparas
        if errors:
            self._report("Kunde inte spara: " + " ".join(errors), True)
        elif answer == QMessageBox.StandardButton.Save:
            found = self.check_panel.validation.issues if panel_open else self.run_check()
            self._report(f"Sparade planen. Kontroll: {validation.summary(found).rstrip('.')}."
                         + (" Klicka på Kontrollera planen för att se dem." if found else ""),
                         any(i.severity == validation.ERROR for i in found))
        else:
            self._report("Kastade ändringarna.")

    def draw(self, table: str, checked: bool = True):
        if not checked:
            # avaktiverar man den aktiva ritknappen (klickar den igen) ska det faktiska ritverktyget också
            # avslutas – annars fortsätter QGIS eget ritverktyg (actionAddFeature) fånga klick i kartan trots att
            # knappen ser avstängd ut. Pennan (Avsluta ritning) byter till kartans "vanliga" verktyg, vilket
            # avbryter en pågående digitalisering precis som att byta ritverktyg mitt i alltid gör.
            self.iface.actionPan().trigger()
            return
        if self._prepare_draw(table):
            self.iface.actionAddFeature().trigger()

    def _prepare_draw(self, table: str) -> bool:
        """Kontrollerar hierarkin, markerar rätt knapp, gör tabellens lager aktivt och stänger av andra verktyg –
        allt ``draw`` behöver innan det startar själva ritverktyget."""
        ok, reason = self.controller.can_draw(LAYER_OF.get(table, table))
        action = self.draw_actions[table]
        if not ok:
            action.setChecked(False)
            self._report(reason, True)
            return False
        for other, other_action in self.draw_actions.items():
            other_action.setChecked(other == table)
        self._uncheck_assign()
        self._uncheck_copy()
        self._uncheck_fill()
        self._uncheck_fill_use()
        self._uncheck_select()
        self._uncheck_label()
        self.iface.setActiveLayer(self.controller.layer(LAYER_OF.get(table, table)))
        QTimer.singleShot(0, lambda: collapse_plan_group(self.controller.project))  # aktivt lager fäller annars ut
        return True

    def _cad_action(self, name: str):
        """Hämtar en av QGIS egna, redan färdiga knappar i CAD-panelen (t.ex. ``mParallelAction``), så att våra
        egna knappar (se ``_fill_edit_bar``) pekar på exakt samma ``QAction`` i stället för att bygga om dess
        beteende: samma ikon, samma verktygstips, samma ikryssade läge – oavsett var man klickar den."""
        dock = self.iface.cadDockWidget()
        return dock.findChild(QAction, name) if dock is not None else None

    def _main_window_action(self, name: str):
        """Som ``_cad_action``, men för knappar som sitter i själva QGIS huvudfönster (t.ex. Aktivera spårning i
        snappningsverktygsfältet) i stället för i CAD-panelen."""
        window = self.iface.mainWindow()
        return window.findChild(QAction, name) if window is not None else None

    def _enable_floater(self):
        """Slår på CAD-panelens "Floater" som standard (``mFloaterAction``) – de flytande, redigerbara rutorna vid
        muspekaren under ritning, som i AutoCAD – och stänger av XY-koordinaterna i den (``Show XY Coordinates``,
        inget stabilt objektnamn i QGIS: matchar på texten i stället) så bara längd och vinkel visas. Längd och
        vinkel är redan påslagna som QGIS eget förval. Använder ``.trigger()`` i stället för ``setChecked()`` rakt
        av, eftersom det är det som faktiskt kör QGIS egen på/av-logik (visar/döljer rutorna).

        Panelen själv (den dockade sidopanelen, skild från Floater-rutorna på kartan) döljs INTE här längre (se
        _enable_cad för varför) – att slå på Floater råkar visa panelen, men det är bättre än att riskera att
        aktiveringen inte fäster."""
        dock = self.iface.cadDockWidget()
        if dock is None:
            return
        floater = dock.findChild(QAction, "mFloaterAction")
        if floater is not None and not floater.isChecked():
            floater.trigger()
        for action in dock.findChildren(QAction):
            if action.text() == "Show XY Coordinates" and action.isChecked():
                action.trigger()
                break

    def toggle_assign(self, checked: bool):
        """Knappen slår på verktyget. Fönstret öppnas när man klickar på en yta och stängs när man klickar på knappen igen."""
        if not checked:
            self._unset_assign_tool()
            self._close_assign_window()
            return
        for action in self.draw_actions.values():
            action.setChecked(False)
        self._uncheck_copy()
        self._uncheck_fill()
        self._uncheck_fill_use()
        self._uncheck_select()
        self._uncheck_label()
        self.iface.mapCanvas().setMapTool(self.assign_tool)

    def toggle_copy(self, checked: bool):
        if not checked:
            self._unset_assign_tool()
            return
        for action in self.draw_actions.values():
            action.setChecked(False)
        self._uncheck_assign()
        self._uncheck_fill()
        self._uncheck_fill_use()
        self._uncheck_select()
        self._uncheck_label()
        self.iface.mapCanvas().setMapTool(self.copy_tool)

    def toggle_label(self, checked: bool):
        if not checked:
            self._unset_assign_tool()
            return
        for action in self.draw_actions.values():
            action.setChecked(False)
        self._uncheck_assign()
        self._uncheck_copy()
        self._uncheck_fill()
        self._uncheck_fill_use()
        self._uncheck_select()
        self.iface.mapCanvas().setMapTool(self.label_tool)

    def toggle_select(self, checked: bool):
        if not checked:
            self._unset_assign_tool()
            return
        for action in self.draw_actions.values():
            action.setChecked(False)
        self._uncheck_assign()
        self._uncheck_copy()
        self._uncheck_fill()
        self._uncheck_fill_use()
        self._uncheck_label()
        self.iface.mapCanvas().setMapTool(self.select_tool)

    def choose_candidate(self, candidates: list[Candidate]):
        """Meny vid pekaren med ytorna under klicket. Returnerar den valda ytan, eller None om menyn stängs."""
        menu = QMenu(self)
        actions = {}
        for candidate in candidates:
            actions[menu.addAction(candidate.title)] = candidate
        return actions.get(menu.exec(QCursor.pos()))

    def _after_select(self, candidate: Candidate):
        """Gör det markerade lagret aktivt så att redigeringsverktygen (flytta, noder, radera) gäller det."""
        layer = self.controller.layer(candidate.table)
        if layer is not None:
            self.iface.setActiveLayer(layer)
            QTimer.singleShot(0, lambda: collapse_plan_group(self.controller.project))

    def run_check(self) -> list[validation.Issue]:
        """Kontrollerar planen mot Lantmäteriets regler och visar resultatet på skölden."""
        self.history.flush()  # ändringar som är på väg in i historiken är med i kontrollen
        found = self.controller.validate(self.catalog_provider())
        count = Counter(issue.severity for issue in found)
        self.shield.checked(self._plan_key(), count[validation.ERROR], count[validation.WARNING])
        self.refresh()
        return found

    def validate(self):
        """Öppnar panelen Kontrollera planen i nederkant (se ``PlanCheckPanel``), eller kör kontrollerna igen om den redan är
        öppen. Den läser också det som ännu inte är sparat. Topologikontrollens rättningar startar redigeringen om den inte
        pågår och görs i redigeringsbufferten. Markerar man ett förslag visas det i kartan innan det görs (se
        ``TopologyPreview``)."""
        if self.check_panel is None:
            self._build_check_panel()
        else:
            self.check_panel.rebuild_switcher()
            self.check_panel.reload()
        raise_panel(self.check_dock)

    def _build_check_panel(self) -> None:
        def editing(change):
            def run(*args):
                if not self.controller.editing:
                    self.controller.start_editing()
                return change(*args)
            return run

        rules = ValidationPanel(self.run_check, self._show_issue,
                                find_swaps=lambda: self.controller.variant_swaps(self.catalog_provider()),
                                apply_swaps=self.controller.apply_variant_swaps,
                                divide=self.controller.divide_whole_uses)
        shapes = TopologyPanel(self.controller.topology_changes, editing(self.controller.apply_topology), self._show_item,
                               findings=self.controller.topology_findings, fill_use=editing(self.controller.fill_use),
                               remove_empty=editing(self.controller.remove_empty_areas), describe=self.controller.area_label,
                               preview=self._topology_preview.show)
        self.check_panel = PlanCheckPanel(rules, shapes, self.controller)
        self.check_dock = add_panel(self.iface, "Kontrollera planen", "RitaDetaljplanKontroll", self.check_panel)
        self.check_panel.set_title_bar(self.check_dock)
        self.check_dock.dockLocationChanged.connect(self.check_panel.docked_at)
        self.check_dock.visibilityChanged.connect(lambda visible: None if visible else self._topology_preview.clear())

    def toggle_assistant(self) -> None:
        """Öppnar eller stänger AI-assistentens panel, och med den kopplingen till AI-apparna."""
        if self.assistant is None:
            self.assistant = AssistantPanel(self.iface.mapCanvas(), PlanTools(self.controller, self.catalog_provider, AssistantHost(self)),
                                            self.history, self._plan_key, self.undo_actions.undo, self.undo_actions.redo)
            self.assistant.connected.connect(self._ai_changed)
        if self.assistant.isHidden():
            self.assistant.start()
        elif self.assistant.minimized:
            self.assistant.minimize(False)
        else:
            self.assistant.stop()

    def _ai_changed(self, connected: bool) -> None:
        self._ai_connected = connected
        self._show_ai()

    def _show_ai(self) -> None:
        self.act_ai.setToolTip(AI_ON_TIP if self._ai_connected else AI_TIP if self.act_ai.isEnabled() else NO_PLAN)

    def theme_changed(self, *_) -> None:
        """QGIS har bytt tema: färgerna följer med utan omstart."""
        self.edit_bar.follow_theme()
        if self.assistant is not None:
            self.assistant.follow_theme()
        if self.check_panel is not None:
            self.check_panel.dress()
        self._drop_assign_window()
        self._drop_pdf_window()

    def _drop_assign_window(self) -> None:
        """Fönstret byggs på nytt nästa gång det behövs."""
        window, self.assign_window = self.assign_window, None
        if window is not None:
            window.hide()
            window.deleteLater()
        self.assign_panel = None
        self.assign_tool.clear_highlight()

    def close_assistant(self) -> None:
        """Tar bort panelen när pluginet stängs av (den hör till kartduken, inte till verktygsfältet)."""
        if self.assistant is not None:
            self.assistant.close_down()
            sip.delete(self.assistant)
            self.assistant = None
            self._ai_changed(False)

    def panels(self) -> list:
        """Pluginets paneler i QGIS huvudfönster."""
        return [self.check_dock] if self.check_dock is not None else []

    def close_panel(self) -> None:
        """Tar bort panelen och fönstret när pluginet stängs av (de hör till huvudfönstret, inte till verktygsfältet)."""
        self._topology_preview.clear()
        remove_panel(self.iface, self.check_dock)
        self.check_panel = self.check_dock = None
        self._drop_assign_window()
        self._drop_pdf_window()

    def _show_item(self, item):
        """Markerar och zoomar till ytan ett förslag (``Change``) eller en avvikelse (``Issue``) gäller."""
        self._highlight(item.table, item.fid, getattr(item, "geometry", None))

    # -- NGP: spara som fil eller leverera -------------------------------------------------------
    def _build_ngp_request(self) -> NgpRequest:
        """Bygger ögonblicksbilden NgpDialog visar (kommun, version, om en leverans kan återupptas) – för
        den plan som råkar vara aktiv just nu. Anropas igen om man byter aktiv plan inne i dialogen (se
        ``NgpDialog._switch_plan``)."""
        values = self.controller.plan_values()
        kommun = kommuner.by_name(values.get("kommun"))
        resuming = self.controller.unfinished_delivery(settings.ngp_config().environment) is not None
        try:
            version = self.controller.export_version()[1].describe()
        except ValueError:  # planområdet är inte ritat
            version = ""
        return NgpRequest(values.get("namn") or "", kommun.namn if kommun else (values.get("kommun") or ""),
                          kommun.kod if kommun else "", resuming, version)

    def _ask_ngp(self, request: NgpRequest):
        """Frågar om planen ska levereras till NGP, sparas som fil, samlas i ett arkivpaket eller exporteras (gränsen
        eller plankartan). Returnerar UPLOAD, FILE, ARCHIVE, BOUNDARY, DXF eller None."""
        dialog = NgpDialog(request, settings.ngp_config, self._on_settings, self.iface.mainWindow(),
                           controller=self.controller, request_provider=self._build_ngp_request,
                           offer_archive=self._on_archive is not None,
                           offer_boundary=self._on_boundary is not None, offer_dxf=self._on_dxf is not None)
        accepted = dialog.exec()
        self._mark_file = dialog.mark_file.isChecked()
        return dialog.choice() if accepted else None

    def confirm_despite_errors(self, action: str, consequence: str) -> bool:
        """Kontrollerar planen innan den lämnar pluginet, och frågar om den har fel som Lantmäteriet stoppar. Returnerar True om den
        inte har några fel eller om användaren vill fortsätta (``action``, t.ex. "Leverera ändå"). *Kontrollera planen* öppnar
        panelen med felen i stället. Bara varningar frågar inte: de stoppar inte leveransen, och skölden visar dem."""
        count = Counter(issue.severity for issue in self.run_check())
        errors, warnings = count[validation.ERROR], count[validation.WARNING]
        if not errors:
            return True
        box = ours(plain(QMessageBox(self.iface.mainWindow())))
        box.setWindowTitle("Planen har fel")
        box.setIcon(QMessageBox.Icon.Warning)
        name = (self.controller.plan_values().get("namn") or "").strip()
        also = f" och {warnings} {'varning' if warnings == 1 else 'varningar'}" if warnings else ""
        box.setText(f"Planen {name or 'utan namn'} har {errors} fel{also}.")
        box.setInformativeText(consequence)
        check = box.addButton("Kontrollera planen", QMessageBox.ButtonRole.AcceptRole)  # den blå knappen: det man bör göra
        proceed = box.addButton(action, QMessageBox.ButtonRole.DestructiveRole)
        users_choice(proceed)
        cancel = box.addButton("Avbryt", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(check)
        box.setEscapeButton(cancel)
        box.exec()
        if box.clickedButton() is check:
            self.validate()
        return box.clickedButton() is proceed

    def _ask_export_path(self, default_name: str) -> str:
        home = QgsProject.instance().homePath() or ""
        path, _ = QFileDialog.getSaveFileName(self.iface.mainWindow(), "Spara leverans till NGP",
                                              str(Path(home) / default_name) if home else default_name,
                                              "JSON (*.json)")
        return path

    def save_json(self, errors: int = 0, delivered: bool = False) -> Optional[Path]:
        """Skriver leveransen (JSON, detaljplan 4.1) till en fil. Returnerar sökvägen, eller None om avbrutet. ``delivered``:
        filen ska levereras till NGP på annat sätt, så planen räknas som levererad."""
        name = (self.controller.plan_values().get("namn") or "detaljplan").strip()
        safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in name).strip("_") or "detaljplan"
        path = self._ask_export_path(f"{safe}.json")
        if not path:
            return None
        try:
            collection = self.controller.export_ngp()
            Path(path).write_text(export_ngp.dumps(collection), encoding="utf-8")
        except (OSError, ValueError) as exc:
            self._report(f"Kunde inte spara: {exc}", True)
            return None
        problem = self.controller.mark_delivered(collection) if delivered else ""
        if problem:
            self._report(NOT_REMEMBERED + problem, True)
        provisions, geometries = export_ngp.counts(collection)
        self._report(f"Sparade planen som {Path(path).name}: {provisions} bestämmelser med {geometries} geometrier"
                     + (f". Observera {errors} fel som NGP stoppar." if errors else "."), bool(errors))
        return Path(path)

    def _make_client(self, config: "ngp.NgpConfig") -> "ngp.NgpClient":  # kan bytas ut i tester
        return ngp.NgpClient(config)

    def _run_delivery(self, work, done) -> None:
        """Kör ``work(progress)`` i en bakgrundsuppgift och anropar ``done(exception, result)`` i huvudtråden."""
        holder = {}

        def run(task):
            return work(lambda text: task.setDescription(f"Levererar till NGP: {text}"))

        def finished(exception, result=None):
            self._tasks = [t for t in self._tasks if t is not holder.get("task")]
            done(exception, result)

        task = QgsTask.fromFunction("Levererar planen till NGP", run, on_finished=finished)
        holder["task"] = task
        self._tasks.append(task)
        QgsApplication.taskManager().addTask(task)

    def open_planbeskrivning(self):
        """Öppnar programmet Tagga planbeskrivning med den aktiva planen. Är det redan öppet läses planen om (den kan ha
        ändrats) och fönstret visas igen, i stället för att ett till öppnas."""
        from .planbeskrivning_host import open_window
        window = self.planbeskrivning_window
        if window is not None and not sip.isdeleted(window) and window.isVisible():
            window.files.reload_from_host()
            window.showNormal()
            window.raise_()
            window.activateWindow()
            return window
        self.planbeskrivning_window = open_window(self.controller, self.iface.mainWindow())
        return self.planbeskrivning_window

    def close_planbeskrivning(self) -> None:
        """Stänger programmets fönster (när pluginet laddas ur, så att inget fönster med gammal kod blir kvar)."""
        window = self.planbeskrivning_window
        if window is not None and not sip.isdeleted(window):
            window.close()
        self.planbeskrivning_window = None

    def deliver(self) -> bool:
        """Öppnar dialogen för NGP: leverera planen via Uppdatering-API:et (efter bekräftelse) eller spara som fil.
        Dialogen öppnas alltid, även om inställningarna för leverans inte är gjorda (då går filalternativet ändå).
        Man kan byta aktiv plan inne i dialogen (se ``NgpDialog``): allt nedan läses om efter att dialogen stängts,
        så att leveransen gäller den plan som råkar vara aktiv då – inte nödvändigtvis den som var aktiv när
        dialogen öppnades. Det tredje alternativet, *Skapa arkivpaket*, öppnar dialogen för arkivpaketet (``on_archive``). De två
        sista sparar planområdesgränsen (``on_boundary``) eller plankartan som DXF (``on_dxf``). Returnerar True om en leverans, en fil eller ett arkivpaket skapades/startades."""
        choice = self._ask_ngp(self._build_ngp_request())
        if choice is None:
            return False
        if choice == ARCHIVE:
            return self._on_archive is not None and self._on_archive(self.iface.mainWindow()) is not None
        if choice in (BOUNDARY, DXF):
            save = self._on_boundary if choice == BOUNDARY else self._on_dxf
            return save is not None and save() is not None
        values = self.controller.plan_values()
        kommun = kommuner.by_name(values.get("kommun"))
        if choice == FILE:
            if self._mark_file and not self.confirm_despite_errors("Spara ändå", ERRORS_STOP):
                return False
            errors = sum(1 for i in self.run_check() if i.severity == validation.ERROR)
            return self.save_json(errors, self._mark_file) is not None
        config = settings.ngp_config()  # kan ha ändrats via knappen Inställningar i dialogen
        problems = ([] if kommun else ["Kommunen är inte angiven i planens uppgifter."]) + config.problems()
        if problems:
            self._report("Leverans till NGP: " + " ".join(problems) + " Öppna Inställningar i NGP-dialogen.", True)
            return False
        if not self.confirm_despite_errors("Leverera ändå", ERRORS_STOP):
            return False
        try:
            collection = self.controller.export_ngp()
        except ValueError as exc:
            self._report(f"Leverans till NGP: {exc}", True)
            return False
        client = self._make_client(config)
        existing = self.controller.unfinished_delivery(config.environment)
        place = versions.place_of(QgsProject.instance())  # en annan plan kan bli aktiv medan leveransen pågår
        self._report("Levererar planen till NGP i bakgrunden …", False)

        def work(progress):
            return client.deliver(collection, kommun.kod, existing, progress)

        def done(exception, result=None):
            if exception is not None:
                text = str(exception) if isinstance(exception, ngp.NgpError) else f"{type(exception).__name__}: {exception}"
                self._report(f"Leveransen till NGP misslyckades. {text}", True)
                return
            self.controller.remember_delivery(result.mottagningsid, result.plan_id, config.environment, result.status.typ)
            if result.ok and config.environment != "ver":  # en leverans på prov är ingen ny version
                problem = self.controller.mark_delivered(collection, place)
                if problem:
                    self._report(NOT_REMEMBERED + problem, True)
            self._report(f"Leveransen till NGP ({config.title}) fick status {result.status.typ}.", not result.ok)
            self._titled(DeliveryDialog(result, config.title,
                                        lambda: client.refresh(result.mottagningsid, result.plan_id),
                                        self.iface.mainWindow())).exec()

        self._run_delivery(work, done)
        return True

    def _show_issue(self, issue):
        """Markerar och zoomar till ytan (eller den exakta delen) avvikelsen gäller."""
        self._highlight(issue.table, issue.fid, issue.geometry)

    def _clear_issue_mark(self) -> None:
        self._issue_timer.stop()
        self._issue_band.reset(Qgis.GeometryType.Polygon)

    def _highlight(self, table, fid, geometry=None) -> None:
        """Visar var en avvikelse eller ett förslag är: en exakt ``geometry`` (t.ex. den del av planområdet som
        saknar användning) ritas som en röd kontur i några sekunder, utan att markera någon yta – annars markeras och zoomas ytan
        ``fid`` som vanligt. Gäller det bara en del av en yta ska den delen visas, inte hela ytan (och, när planen
        har flera planområden, rätt del av rätt planområde)."""
        self._clear_issue_mark()
        if geometry is not None and not geometry.isEmpty():
            self._issue_band.setToGeometry(geometry, None)
            self._issue_timer.start()
            box = geometry.boundingBox()
            box.scale(1.3)
            self.iface.mapCanvas().setExtent(box)
            self.iface.mapCanvas().refresh()
            return
        self.controller.select(Candidate(table, fid, ""))
        layer = self.controller.layer(table)
        if layer is not None:
            self.iface.setActiveLayer(layer)
            QTimer.singleShot(0, lambda: collapse_plan_group(self.controller.project))
            self.iface.mapCanvas().zoomToSelected(layer)

    def toggle_fill_use(self, checked: bool):
        if not checked:
            self._unset_assign_tool()
            return
        for action in self.draw_actions.values():
            action.setChecked(False)
        self._uncheck_assign()
        self._uncheck_copy()
        self._uncheck_fill()
        self._uncheck_select()
        self._uncheck_label()
        self.iface.mapCanvas().setMapTool(self.fill_use_tool)

    def toggle_fill_property(self, checked: bool):
        if not checked:
            self._unset_assign_tool()
            return
        for action in self.draw_actions.values():
            action.setChecked(False)
        self._uncheck_assign()
        self._uncheck_copy()
        self._uncheck_fill_use()
        self._uncheck_select()
        self._uncheck_label()
        self.iface.mapCanvas().setMapTool(self.fill_tool)

    # -- fönstret Tilldela bestämmelser --------------------------------------------------
    def open_assign_window(self, candidates: list[Candidate], _tool: Optional[AssignTool] = None) -> None:
        """Visar ytorna under klicket i fönstret, som markerar den valda ytan i kartan."""
        if self.assign_window is None:
            self.assign_panel = AssignPanel(self.controller, self.catalog_provider, (), self.assign_tool.highlight,
                                            on_pick=self._pick_area, on_pdf_list=self.open_pdf_list)
            self.assign_window = AssignWindow(self.assign_panel, self.iface.mapCanvas(), self.iface.mainWindow())
            self.assign_window.shown.connect(self._assign_window_shown)
        self._assign_plan = self._plan_key()
        self.assign_panel.set_candidates(candidates)
        self.assign_panel.set_picking(self.iface.mapCanvas().mapTool() is self.assign_tool)
        self.assign_window.show()
        self.assign_window.fit()

    def open_pdf_list(self) -> None:
        """Bestämmelserna från en pdf, som AI-assistenten har lämnat eller som är importerade."""
        if self.pdf_window is None:
            self.pdf_window = PdfListWindow(self.controller, self.catalog_provider, self.iface.mainWindow())
        self.pdf_window.reload()
        self.pdf_window.show()
        self.pdf_window.raise_()

    def _drop_pdf_window(self) -> None:
        window, self.pdf_window = self.pdf_window, None
        if window is not None:
            window.hide()
            window.deleteLater()

    def _pick_area(self) -> None:
        self.act_assign.setChecked(True)
        self.toggle_assign(True)

    def _assign_window_shown(self, visible: bool) -> None:
        """Markeringen i kartan syns bara medan fönstret gör det. Verktyget är på, så att nästa klick öppnar fönstret igen."""
        if self.assign_window is not None and not visible:
            self.assign_tool.clear_highlight()
            if self.assign_window.isHidden():  # inte när QGIS bara har minimerats
                self.assign_panel.set_candidates([])

    def _close_assign_window(self) -> None:
        if self.assign_window is not None:
            self.assign_window.hide()

    def _sync_assign_window(self, usable: bool) -> None:
        """Fönstret följer planen. Det stängs när det inte längre går att tilldela, t.ex. när redigeringen avslutas eller
        ytan tas bort."""
        if self.assign_window is None or self.assign_window.isHidden():
            return
        if usable and self._assign_plan == self._plan_key():
            self.assign_panel.sync()
            if self.assign_panel.candidates:
                return
        self._close_assign_window()

    def _follow_tool(self, tool) -> None:
        """Fönstret visar om det går att klicka på ytor. Det stängs när man börjar rita eller använder ett annat av
        pluginets verktyg, så att det inte ligger i vägen, men ligger kvar när man bara flyttar kartan."""
        if self.assign_window is None or self.assign_window.isHidden():
            return
        self.assign_panel.set_picking(tool is self.assign_tool)
        others = (self.copy_tool, self.fill_tool, self.fill_use_tool, self.select_tool, self.label_tool)
        if tool in others or isinstance(tool, QgsMapToolCapture):
            self._close_assign_window()

    # -- verktygsbyten ----------------------------------------------------------------
    def _unset_assign_tool(self):
        self.iface.mapCanvas().unsetMapTool(self.assign_tool)
        self.iface.mapCanvas().unsetMapTool(self.copy_tool)
        self.iface.mapCanvas().unsetMapTool(self.fill_tool)
        self.iface.mapCanvas().unsetMapTool(self.fill_use_tool)
        self.iface.mapCanvas().unsetMapTool(self.select_tool)
        self.iface.mapCanvas().unsetMapTool(self.label_tool)

    def _uncheck_label(self):
        if self.act_label.isChecked():
            self.act_label.setChecked(False)

    def _uncheck_select(self):
        if self.act_select.isChecked():
            self.act_select.setChecked(False)

    def _uncheck_fill(self):
        if self.act_fill_property.isChecked():
            self.act_fill_property.setChecked(False)

    def _uncheck_fill_use(self):
        if self.act_fill_use.isChecked():
            self.act_fill_use.setChecked(False)

    def _deactivate_fill(self):
        self._uncheck_fill()
        self._unset_assign_tool()

    def _deactivate_fill_use(self):
        self._uncheck_fill_use()
        self._unset_assign_tool()

    def _uncheck_assign(self):
        if self.act_assign.isChecked():
            self.act_assign.setChecked(False)

    def _uncheck_copy(self):
        if self.act_copy.isChecked():
            self.act_copy.setChecked(False)

    def _uncheck_tools(self):
        for action in self.draw_actions.values():
            action.setChecked(False)
        self._uncheck_assign()
        self._uncheck_copy()
        self._uncheck_fill()
        self._uncheck_fill_use()
        self._uncheck_select()
        self._uncheck_label()
        self._unset_assign_tool()

    def _labels_toggled(self, hidden: bool) -> None:
        self.act_hide_labels.setToolTip(SHOW_LABELS_TIP if hidden else HIDE_LABELS_TIP)
        self._apply_label_visibility(repaint=True)

    def _apply_label_visibility(self, repaint: bool = False) -> None:
        """Texterna på kartan är dolda så länge knappen är nedtryckt. Görs om vid varje uppdatering eftersom en ny
        symbologi (t.ex. ny referensskala) slår på texterna igen."""
        show = not self.act_hide_labels.isChecked()
        for table in LABEL_TABLES:
            layer = self.controller.layer(table)
            if layer is None or layer.labeling() is None:
                continue
            if layer.labelsEnabled() != show:
                layer.setLabelsEnabled(show)
                layer.triggerRepaint()
            elif repaint:
                layer.triggerRepaint()

    def _on_tool_set(self, tool, _previous=None):
        """När användaren väljer något annat verktyg släpps våra knappar."""
        self._follow_tool(tool)
        if isinstance(tool, QgsMapToolCapture):
            # enable() (se _enable_cad) "fäster" bara på riktigt när ett ritverktyg faktiskt är aktivt – att bara
            # slå på det när redigeringen startar (innan något ritverktyg valts) räckte inte i praktiken.
            self._enable_cad()
        if tool in (self.assign_tool, self.copy_tool, self.fill_tool, self.fill_use_tool, self.select_tool, self.label_tool):
            return
        if tool is None or tool.action() != self.iface.actionAddFeature():
            for action in self.draw_actions.values():
                action.setChecked(False)
        self._uncheck_assign()
        self._uncheck_copy()
        self._uncheck_fill()
        self._uncheck_fill_use()
        self._uncheck_select()
        self._uncheck_label()
