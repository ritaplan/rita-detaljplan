"""Pluginets huvudklass: meny, verktygsfält, panel och kommandon."""
from __future__ import annotations

import json
from contextlib import nullcontext
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from qgis.core import Qgis, QgsApplication, QgsProject, QgsTask
from qgis.PyQt.QtCore import Qt, QTimer
from qgis.PyQt.QtGui import QCursor, QIcon
from qgis.PyQt.QtWidgets import QAction, QMenu

from .controller import PlanController
from .core import catalog as cat
from .core.catalog_store import CatalogError, CatalogService
from .core import (archive, checkout, example_sheet, example_sheet_layout, export_boundary, export_dxf, importer,
                   legend_layout, mosaic, progress, rules, storage)
from .core import import_ngp as import_ngp_module
from .core.recent_plans import RecentPlan, RecentPlans
from .core.project import (activate_plan_group, collapse_plan_group, create_plan_project, create_postgis_plan_project,
                           find_plan_group, load_plan, plan_groups, remove_plan)
from .gui.dialog_window import InputDialog as QInputDialog, MessageBox as QMessageBox
from .gui.file_choice import FileDialog as QFileDialog  # filrutan, som AI-assistenten kan besvara
from .gui.about_dialog import AboutDialog
from .gui.icons import icon
from .gui.import_dialog import ImportDialog
from .gui.import_report_dialog import ImportReportDialog
from .gui.archive_dialog import ArchiveDialog, build_archive
from .gui.notices import push
from .gui.window_driver import ours
from .gui.new_plan_dialog import NewPlanDialog
from .gui.layout_legend import LayoutLegendTool
from .gui.mosaic_dialog import MosaicDialog
from .gui.plan_info_dialog import PlanInfoDialog
from .gui.plan_toolbar import PlanToolBar
from .gui.progress_window import busy
from .gui.recent_menu import RecentMenu
from .gui.richtext import plain
from .gui.database_manager_dialog import DatabaseManagerDialog
from .gui.settings_dialog import SettingsDialog
from .gui.statusbar_guard import StatusBarHeightGuard

MENU = "&Rita Detaljplan"
RECENT_PLANS = "detaljplan_ngp/recent_plans"


class Outcome(Enum):
    """Hur det gick med en plan som öppnades ur databasen."""
    CHECKED_OUT = "utcheckad"
    READ_ONLY = "skrivskyddad"
    LOCKED = "utcheckad av någon annan"
    PROTECTED = "skyddad mot ändringar"
    ERROR = "kunde inte läsas"


@dataclass(frozen=True)
class OpenResult:
    plan_id: str
    outcome: Outcome
    locked_by: str = ""  # vem som har planen utcheckad (bara när utfallet är LOCKED)
    protected_by: str = ""  # vem som har skrivskyddat planen (bara när utfallet är PROTECTED)

    @property
    def loaded(self) -> bool:
        return self.outcome is not Outcome.ERROR
TITLE = "Rita Detaljplan"
BUNDLED_CATALOG = Path(__file__).parent / "data" / "planbestammelsekatalog.json"
BRAND_ICON = Path(__file__).parent / "icon.svg"


class DetaljplanPlugin:
    def __init__(self, iface):
        self.iface = iface
        self.actions: list[QAction] = []
        self.catalogs: CatalogService | None = None
        self.controller: PlanController | None = None
        self.toolbar: PlanToolBar | None = None
        self.layout_legend: LayoutLegendTool | None = None
        self.statusbar_guard: StatusBarHeightGuard | None = None
        self._tasks: list[QgsTask] = []
        self.recent = RecentPlans(RECENT_PLANS)  # senaste planer, i menyn under Öppna

    # -- livscykel ----------------------------------------------------------------
    def initGui(self):  # noqa: N802 - namnet krävs av QGIS
        self.controller = PlanController(self._error, self._warn, open_form=self._open_plan_form)
        self.toolbar = PlanToolBar(self.iface, self.controller, self._catalog, self.new_plan, self.open_plan,
                                   self.open_plan_info, self.iface.mainWindow(), on_settings=self.open_settings,
                                   on_archive=self.open_archive, on_import=self.import_geometry,
                                   on_database=self.open_database_manager,
                                   on_boundary=self.export_boundary, on_dxf=self.export_dxf)
        self.toolbar.commands = {"oppna_plan": self.open_plan_file, "importera_leverans": self.import_plan,
                                 "arkivpaket": self.open_archive, "kontrollera_arkivpaket": self.verify_archive,
                                 "planmosaik": self.open_mosaic, "ngp_installningar": self.open_settings,
                                 "uppdatera_katalogen": self.update_catalog, "stang_plan": self.close_plan,
                                 "om": self.open_about, "exempellayout": self.create_example_sheet,
                                 "exportera_dxf": self.export_dxf}
        self.toolbar.groups.button_for(self.toolbar.act_open).set_whole_menu(
            RecentMenu(self.recent, storage.postgis_connections, self.open_plan_file, self.open_database_manager,
                       self.open_recent, self.toolbar))
        self.toolbar.plan_changed.connect(self.remember_plan)
        QgsProject.instance().projectSaved.connect(self.remember_plan)  # projektfilen öppnas med planen nästa gång
        self.iface.addToolBar(self.toolbar, Qt.ToolBarArea.TopToolBarArea)
        self.toolbar.register_shortcuts()  # verktygen kan få egna genvägar i Inställningar → Kortkommandon
        # det andra verktygsfältet (self.toolbar.bottom_toolbar) läggs till och dockas längst ned av PlanToolBar
        # själv (se dess __init__) – precis som ett vanligt verktygsfält, inget eget addDockWidget-anrop här.
        self.layout_legend = LayoutLegendTool(self.iface, self.controller, self._catalog)
        self.layout_legend.attach()
        # statusraden får inte hoppa en pixel när laddningsstapeln visas: det startar om ritningen i all oändlighet
        self.statusbar_guard = StatusBarHeightGuard.install(self.iface.mainWindow())

        self._add_action("Ny detaljplan…", self.new_plan, icon("new.svg"))  # samma ikon som i verktygsfältet
        self._add_action("Öppna detaljplan (GeoPackage)…", self.open_plan, icon("open.svg"))
        self._add_action("Databashanteraren…", self.open_database_manager, icon("database.svg"))
        self._add_action("Importera leverans (JSON)…", self.import_plan, icon("import_plan.svg"))
        self._add_action("Importera geometrier…", self.import_geometry, icon("import_geometry.svg"))
        self._add_action("Byt aktiv plan…", self.switch_plan, icon("switch_plan.svg"))  # flera planer kan vara laddade samtidigt
        self._add_action("Stäng aktiv plan", self.close_plan, icon("close_plan.svg"))
        self.iface.addPluginToMenu(MENU, self._separator())
        tools = self.toolbar.toggleViewAction()
        # samma åtgärd visas i QGIS lista över verktygsfält: den behåller verktygsfältets namn, Rita Detaljplan
        self.iface.addPluginToMenu(MENU, tools)
        self.actions.append(tools)
        more_tools = self.toolbar.bottom_toolbar.toggleViewAction()
        self.iface.addPluginToMenu(MENU, more_tools)
        self.actions.append(more_tools)
        self._add_action("Uppdatera planbestämmelsekatalogen…", self.update_catalog, icon("refresh.svg"))
        self._add_action("Inställning anslutning NGP…", self.open_settings, icon("install.svg"))
        self._add_action("Skapa exempellayout för plankarta…", self.create_example_sheet, icon("layout.svg"))
        self._add_action("Exportera plankartan till DXF…", self.export_dxf, icon("export_dxf.svg"))
        self.iface.addPluginToMenu(MENU, self._separator())
        self._add_action("Skapa arkivpaket…", lambda _checked=False: self.open_archive(), icon("archive.svg"))
        self._add_action("Kontrollera arkivpaket…", self.verify_archive, icon("archive_check.svg"))
        self.iface.addPluginToMenu(MENU, self._separator())
        self._add_action("Om Rita Detaljplan…", self.open_about, icon("about.svg"))
        self._brand_menu()
        self.iface.currentThemeChanged.connect(self.toolbar.theme_changed)

    def unload(self):
        if self.toolbar is not None:
            QgsProject.instance().projectSaved.disconnect(self.remember_plan)
        if self.toolbar is not None:
            self.iface.currentThemeChanged.disconnect(self.toolbar.theme_changed)
        if self.statusbar_guard is not None:
            self.statusbar_guard.release()
            self.statusbar_guard = None
        if self.layout_legend is not None:
            self.layout_legend.detach()
            self.layout_legend = None
        if self.controller is not None:
            self.controller.detach()
            self.controller = None
        if self.toolbar is not None:
            self.toolbar.close_planbeskrivning()
            self.toolbar.close_panel()
            self.toolbar.close_assistant()
            self.toolbar.undo_actions.close()
            self.toolbar.unregister_shortcuts()
            # det andra verktygsfältet (bottom_toolbar) städas automatiskt: se PlanToolBar.__init__, som kopplar
            # det till att verktygsfältet självt förstörs.
            main_window = self.iface.mainWindow()
            if main_window is not None:
                main_window.removeToolBar(self.toolbar)
            self.toolbar.deleteLater()
            self.toolbar = None
        for action in self.actions:
            self.iface.removePluginMenu(MENU, action)
            self.iface.removeToolBarIcon(action)
        self.actions.clear()

    def _brand_menu(self):
        """Märket framför Rita Detaljplan i menyn Insticksprogram (QGIS skapar undermenyn utan ikon)."""
        plugin_menu = self.iface.pluginMenu()
        if plugin_menu is None:
            return
        for entry in plugin_menu.actions():
            if entry.menu() is not None and entry.menu().title() == MENU:
                entry.setIcon(QIcon(str(BRAND_ICON)))
                return

    def open_about(self):
        AboutDialog(self.iface.mainWindow()).exec()

    def _separator(self):
        action = QAction(self.iface.mainWindow())
        action.setSeparator(True)
        self.actions.append(action)
        return action

    def _add_action(self, text, callback, icon=None, toolbar=False):
        action = QAction(icon, text, self.iface.mainWindow()) if icon else QAction(text, self.iface.mainWindow())
        action.triggered.connect(callback)
        self.iface.addPluginToMenu(MENU, action)
        if toolbar:
            self.iface.addToolBarIcon(action)
        self.actions.append(action)
        return action

    # -- meddelanden --------------------------------------------------------------
    def _info(self, text, seconds=None):
        push(self.iface.messageBar(), TITLE, text, Qgis.MessageLevel.Success, seconds)

    def _warn(self, text):
        push(self.iface.messageBar(), TITLE, text, Qgis.MessageLevel.Warning)

    def _error(self, text):
        push(self.iface.messageBar(), TITLE, text, Qgis.MessageLevel.Critical)

    def _open_plan_form(self, layer, feature):
        """Öppnar planens uppgifter (kommun, namn, syfte, status …) när planområdet ritats första gången."""
        self.open_plan_info()

    def open_plan_info(self):
        if self.controller is None or self.controller.plan_feature() is None:
            self._warn("Rita planområdet först. Planens uppgifter hör till planområdet.")
            return
        PlanInfoDialog(self.controller, self.iface.mainWindow()).exec()
        self.remember_plan()  # namnet eller statusen kan vara ändrade

    def choose_sheet_format(self, suggested: tuple[str, str]):
        """Frågar efter pappersformat och riktning; ``suggested`` är förvalt. None om man avbryter."""
        choices = example_sheet.formats()
        labels = [example_sheet.format_label(*choice) for choice in choices]
        label, ok = QInputDialog.getItem(self.iface.mainWindow(), "Skapa exempellayout för plankarta",
                                         "Pappersformat:", labels, choices.index(suggested), False)
        return choices[labels.index(label)] if ok and label in labels else None

    def create_example_sheet(self, _checked=False, chosen=None):
        """Skapar en exempellayout för plankartan (karta, teckenförklaring, norrpil, skalstock och titelruta) med den
        aktiva planen, i det format man väljer, och öppnar den i layoutläget. Den är en utgångspunkt att anpassa, se
        ``core.example_sheet``. ``chosen``: formatet är redan valt."""
        if self.controller is None or self.controller.plan_feature() is None:
            self._warn("Rita planområdet först. Exempellayouten visar planen.")
            return None
        try:
            data = self.controller.sheet_data()
            chosen = chosen or self.choose_sheet_format(example_sheet.suggested_format(data["bounds"], data["scale"]))
            if chosen is None:
                return None
            paper, orientation = chosen
            result = example_sheet_layout.create(self.controller.project, catalog=self._catalog(), paper=paper,
                                                 orientation=orientation, **data)
        except (legend_layout.LegendError, RuntimeError) as exc:
            self._error(f"Kunde inte skapa exempellayouten: {exc}")
            return None
        self.iface.openLayoutDesigner(result.layout)
        self._info(f"Skapade layouten {result.layout.name()}. Anpassa den efter kommunens grafiska profil och spara den "
                   "som mall med Layout → Spara som mall.")
        if result.warnings:
            self._warn(" ".join(result.warnings))
        return result

    def export_dxf(self, _checked=False):
        """Sparar den aktiva planens karta som en DXF-fil för CAD-program (se ``core.export_dxf``). Returnerar sökvägen, eller
        None om inget sparades."""
        if self.controller is None or self.controller.plan_feature() is None:
            self._warn("Rita planområdet först. Exporten gäller en plan.")
            return None
        data = self.controller.sheet_data()
        chosen, _filter = QFileDialog.getSaveFileName(self.iface.mainWindow(), "Exportera plankartan till DXF",
                                                      self._suggested_file(data["plan"], ".dxf"), "DXF (*.dxf)")
        if not chosen:
            return None
        path = Path(chosen)
        layers = {table: layer for table in export_dxf.TABLES if (layer := self.controller.layer(table)) is not None}
        try:
            with busy(self.iface.mainWindow(), "Exporterar till DXF"):
                export_dxf.export(layers, data["scale"], path)
        except export_dxf.DxfError as exc:
            self._error(f"Kunde inte exportera till DXF. {exc}")
            return None
        self._info(f"Sparade plankartan som {path.name}, i {data['crs'].description()} (meter). Linjer, mönster och texter har "
                   f"rätt storlek i skala 1:{data['scale']:.0f}.")
        return path

    @staticmethod
    def _suggested_file(plan: dict, suffix: str) -> str:
        """Förslag på fil i projektets mapp, efter planens namn."""
        name = (plan.get("namn") or "detaljplan").strip()
        safe = ("".join(c if c.isalnum() or c in "-_" else "_" for c in name).strip("_") or "detaljplan") + suffix
        home = QgsProject.instance().homePath()
        return str(Path(home) / safe) if home else safe

    def export_boundary(self):
        """Sparar planområdesgränsen som en egen fil (Shape eller DXF) till Lantmäteriet, se ``core.export_boundary``. Returnerar
        sökvägen, eller None om inget sparades."""
        if self.controller is None or self.controller.plan_feature() is None:
            self._warn("Rita planområdet först. Exporten gäller en plan.")
            return None
        plan, layer = self.controller.plan_values(), self.controller.layer("detaljplan")
        chosen, kind = QFileDialog.getSaveFileName(self.iface.mainWindow(), "Spara planområdesgränsen",
                                                   self._suggested_file(plan, f"_{export_boundary.NAME}{export_boundary.SHAPE}"),
                                                   "Shape (*.shp);;DXF (*.dxf)")
        if not chosen:
            return None
        path = Path(chosen)
        if path.suffix.lower() not in (export_boundary.SHAPE, export_boundary.DXF):
            path = path.with_name(path.name + (export_boundary.DXF if kind.startswith("DXF") else export_boundary.SHAPE))
            if path.exists():  # filrutan frågade om ett annat namn
                self._warn(f"{path.name} finns redan. Välj ett annat namn.")
                return None
        try:
            files = export_boundary.export(rules.plan_geometry(layer), layer.crs(), path, plan.get("namn") or "",
                                           plan.get("beteckning") or "")
        except export_boundary.BoundaryError as exc:
            self._error(f"Kunde inte spara planområdesgränsen. {exc}")
            return None
        text = f"Sparade planområdesgränsen som {path.name}, i {layer.crs().description()}."
        if len(files) > 1:
            text += f" Skicka med alla filer som hör till: {', '.join(file.suffix for file in files)}."
        else:
            text += " Koordinatsystemet står inte i en DXF, så skriv det i mejlet."
        self._info(text, seconds=15)  # vad som ska skickas med hinner läsas
        return path

    def open_archive(self, parent=None):
        """Samlar planen och dess handlingar i ett arkivpaket med bevarandemetadata (se ``core.archive``). ``parent``:
        fönstret dialogen ska ligga över (NGP-dialogen när den öppnar den, annars QGIS huvudfönster). Returnerar
        paketet, eller None om inget skapades."""
        if self.controller is None or self.controller.plan_feature() is None:
            self._warn("Rita planområdet först. Arkivpaketet gäller en plan.")
            return None
        if not self.toolbar.confirm_despite_errors("Skapa ändå", "Arkivpaketet går att skapa, men planen sparas med felen kvar. "
                                                   "Rätta dem först om planen fortfarande går att ändra."):
            return None
        dialog = ArchiveDialog(self.controller, parent or self.iface.mainWindow())
        if not dialog.exec():
            return None
        try:
            with busy(parent or self.iface.mainWindow(), "Skapar arkivpaketet", cancellable=True):
                package = build_archive(self.controller, dialog.options(), progress=progress.report)
        except progress.Cancelled:
            self._info("Avbröt arkivpaketet. Inget sparades.")
            return None
        except archive.ArchiveError as exc:
            self._error(str(exc))
            return None
        self._info(f"Arkivpaketet {package.folder.name} är skapat med {len(package.records)} filer i "
                   f"{package.folder.parent}.")
        if package.notes:
            self._warn("Att tänka på: " + " ".join(package.notes))
        return package

    def verify_archive(self):
        """Räknar om kontrollsummorna i ett arkivpaket och visar om något ändrats."""
        home = QgsProject.instance().homePath() or ""
        chosen = QFileDialog.getExistingDirectory(self.iface.mainWindow(), "Välj arkivpaketets mapp", home)
        if not chosen:
            return
        try:
            report = archive.verify_package(Path(chosen))
        except archive.ArchiveError as exc:
            self._warn(str(exc))
            return
        box = ours(plain(QMessageBox(self.iface.mainWindow())))
        box.setWindowTitle("Kontrollera arkivpaket")
        box.setIcon(QMessageBox.Icon.Information if report.clean else QMessageBox.Icon.Warning)
        box.setText("Arkivpaketet är oförändrat." if report.clean else "Arkivpaketet skiljer sig från hur det skapades.")
        box.setInformativeText(report.text())
        box.exec()

    def open_settings(self):
        """Inställning anslutning NGP (produktion, verifiering och sökning)."""
        SettingsDialog(self.iface.mainWindow()).exec()

    # -- planer -------------------------------------------------------------------
    def _adopt_as_project_file(self, qgz: Path) -> bool:
        """Om det öppna projektet aldrig sparats (man började t.ex. med ett tomt projekt, möjligen med en
        grundkarta tillagd) sparas det nu som den nya planens egna projektfil – annars skulle bara planens tomma
        "fröprojekt" (skrivet av ``create_plan_project``/``create_postgis_plan_project``) ligga kvar orört på
        disk, medan den riktiga, öppna kartan (med grundkartan också) förblir osparad. Rör inget om projektet
        redan är sparat som något annat, t.ex. när planen läggs till i ett större, befintligt projekt."""
        project = QgsProject.instance()
        if project.fileName():
            return False
        return project.write(str(qgz))

    def new_plan(self):
        dialog = NewPlanDialog(self.iface.mainWindow())
        if not dialog.exec():
            return
        v = dialog.values()
        try:
            if v.kind == "postgis":
                plan_storage, qgz = create_postgis_plan_project(v.directory, v.filnamn, v.connection, v.schema,
                                                                v.plan, v.kommun, v.kommunkod, v.epsg)
            else:
                plan_storage, qgz = create_plan_project(v.directory, v.filnamn, v.kommun, v.kommunkod, v.epsg)
        except FileExistsError:
            self._error(f"Det finns redan en plan med namnet {v.filnamn} i mappen.")
            return
        except storage.PostgisError as exc:
            self._error(f"Kunde inte skapa detaljplanen i databasen: {exc}")
            return
        except (OSError, ValueError) as exc:
            self._error(f"Kunde inte skapa detaljplanen: {exc}")
            return
        # läggs till bredvid en ev. tidigare laddad plan (och blir den aktiva, se load_plan/activate_plan_group) –
        # rör inte andra lager (t.ex. en grundkarta) eller andra laddade planer: byter inte projekt
        load_plan(plan_storage, QgsProject.instance())
        QTimer.singleShot(0, lambda: collapse_plan_group(QgsProject.instance()))
        if self.controller is not None:
            self.controller.attach()
            if v.digitising:
                self.controller.set_digitising(True)
            if v.catalog_version:
                self.controller.set_catalog_version(v.catalog_version)
        if self.toolbar is not None:
            self.toolbar.refresh()
            self.toolbar.show()
        if self._adopt_as_project_file(qgz):
            self._info(f"Skapade och sparade {qgz.name} (med den öppna kartans övriga lager). Klicka på pennan i "
                       "verktygsfältet och rita planområdet.")
        else:
            self._info(f"Skapade {qgz.name} och la till planen i den öppna kartan. Klicka på pennan i "
                       "verktygsfältet och rita planområdet.")

    def import_geometry(self):
        """Importerar geometri (utan attribut) från ett annat lager eller en datakälla till planens hjälplager, i
        redigeringsbufferten. Hjälpytor och hjälplinjer får sedan en bestämmelse med Planbestämmelser och blir då
        planobjekt. Returnerar resultatet, eller None om inget importerades."""
        if self.controller is None or self.controller.layer("detaljplan") is None:
            self._warn("Öppna eller skapa en detaljplan först.")
            return None
        if not self.controller.editing:
            self._warn("Börja rita planbestämmelser först (pennan): det importerade läggs i redigeringsbufferten.")
            return None
        targets = {kind: self.controller.layer(table) for kind, table in importer.TARGET_TABLES.items()}
        if any(layer is None for layer in targets.values()):
            self._warn("Planen saknar hjälplagren. Öppna den med Öppna detaljplan (GeoPackage)…, så läggs de till.")
            return None
        group = find_plan_group(self.controller.project)
        own = [node.layer() for node in group.findLayers() if node.layer() is not None] if group is not None else []
        dialog = ImportDialog(self.iface, own, self.iface.mainWindow(), targets["polygon"].crs().postgisSrid() or 3006)
        accepted = dialog.exec()
        source, selected_only = dialog.source(), dialog.selected_only.isChecked()
        close_lines = dialog.close_lines.isEnabled() and dialog.close_lines.isChecked()
        dialog.release()
        dialog.deleteLater()
        if not accepted or source is None:
            return None
        result = importer.import_geometries(source, targets, selected_only, self.controller.project, close_lines)
        root = self.controller.project.layerTreeRoot()
        for kind, count in result.counts.items():
            node = root.findLayer(targets[kind].id())
            if count and node is not None:
                node.setItemVisibilityCheckedParentRecursive(True)
        text = result.text() + (" Spara med Avsluta redigering (disketten) när du är nöjd, eller ångra med Ctrl+Z i "
                                "lagret." if result.total else "")
        (self._info if result.total and not result.invalid else self._warn)(text)
        self.controller._changed()
        return result

    def import_plan(self):
        """Skapar en ny detaljplan och fyller den med en leverans i Lantmäteriets JSON-format (samma form som
        pluginet självt exporterar, se ``core.import_ngp``). Filen kan komma från ett annat verktyg (t.ex. ArcGIS
        Pro) som följer Nationell informationsspecifikation Detaljplan 4.1."""
        path, _ = QFileDialog.getOpenFileName(self.iface.mainWindow(), "Importera leverans", "", "JSON (*.json)")
        if not path:
            return
        try:
            collection = json.loads(Path(path).read_text(encoding="utf-8-sig"))  # BOM: några verktyg skriver den
            plan = import_ngp_module.parse(collection)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, import_ngp_module.ImportError_) as exc:
            self._error(f"Kunde inte läsa filen: {exc}")
            return

        dialog = NewPlanDialog(self.iface.mainWindow())
        dialog.setWindowTitle("Importera leverans")
        dialog.purpose_box.setVisible(True)
        if plan.attrs.get("kommun"):
            dialog.kommun.set_kommun(plan.attrs["kommun"])
        dialog.planbeteckning.setText(plan.attrs.get("beteckning") or plan.attrs.get("namn") or "")
        if plan.epsg:
            dialog.set_epsg(plan.epsg)  # filens koordinatsystem förvalt; ett annat val räknar om planen
        if not dialog.exec():
            return
        v = dialog.values()
        try:
            if v.kind == "postgis":
                plan_storage, qgz = create_postgis_plan_project(v.directory, v.filnamn, v.connection, v.schema,
                                                                v.plan, v.kommun, v.kommunkod, v.epsg)
            else:
                plan_storage, qgz = create_plan_project(v.directory, v.filnamn, v.kommun, v.kommunkod, v.epsg)
        except FileExistsError:
            self._error(f"Det finns redan en plan med namnet {v.filnamn} i mappen.")
            return
        except storage.PostgisError as exc:
            self._error(f"Kunde inte skapa detaljplanen i databasen: {exc}")
            return
        except (OSError, ValueError) as exc:
            self._error(f"Kunde inte skapa detaljplanen: {exc}")
            return
        # läggs till bredvid en ev. tidigare laddad plan (och blir den aktiva, se load_plan/activate_plan_group) –
        # rör inte andra lager (t.ex. en grundkarta) eller andra laddade planer: byter inte projekt
        load_plan(plan_storage, QgsProject.instance())
        QTimer.singleShot(0, lambda: collapse_plan_group(QgsProject.instance()))
        if self.controller is not None:
            self.controller.attach()
        if self.toolbar is not None:
            self.toolbar.refresh()
            self.toolbar.show()
        adopted = self._adopt_as_project_file(qgz)
        try:
            summary = self.controller.import_ngp(collection, self._catalog(), v.new_plan)
        except (import_ngp_module.ImportError_, RuntimeError) as exc:
            self._error(f"Kunde inte importera leveransen: {exc}")
            return
        text = f"Importerade {summary.provisions} bestämmelser på {summary.areas} ytor från {Path(path).name}."
        if adopted:
            text += f" Sparade {qgz.name} (med den öppna kartans övriga lager)."
        if summary.skipped:
            text += f" {summary.skipped} kunde inte tolkas."
        (self._warn if summary.skipped or summary.notes or summary.warnings else self._info)(text)
        # hur översättningen gjordes, bestämmelse för bestämmelse
        report = ImportReportDialog(summary, Path(path).name, self.iface.mainWindow())
        report.exec()
        report.deleteLater()

    def open_plan(self):
        """Öppnar en plan: från en GeoPackage-fil eller (om det finns databasanslutningar) från en PostGIS-databas."""
        if not storage.postgis_connections():
            self.open_plan_file()
            return
        menu = QMenu(self.iface.mainWindow())
        file_action = menu.addAction(icon("open.svg"), "Lokal fil (GeoPackage)…")
        db_action = menu.addAction(icon("checkout.svg"), "PostGIS-databas…")
        chosen = menu.exec(QCursor.pos())
        if chosen is file_action:
            self.open_plan_file()
        elif chosen is db_action:
            self.open_database_manager()

    def open_mosaic(self, connection: str | None = None, schema: str | None = None):
        """Visar alla planer i ett schema som en skrivskyddad planmosaik (se ``core.mosaic``). ``connection`` och
        ``schema`` är det som redan är valt när man kommer från dialogen för att öppna en plan ur databasen."""
        if not storage.postgis_connections():
            self._warn("Det finns ingen sparad PostgreSQL-anslutning i QGIS. Lägg till en under Datakällshanteraren.")
            return
        dialog = MosaicDialog(self.iface.mainWindow(), connection=connection, schema=schema)
        if not dialog.exec() or dialog.selection() is None:
            return
        connection, schema, statuses = dialog.selection()
        canvas = self.iface.mapCanvas()
        canvas.freeze(True)  # kartan ritas om en gång när hela mosaiken är inläst
        try:
            opened = mosaic.load_mosaic(QgsProject.instance(), connection, schema, statuses)
        except (ValueError, storage.PostgisError) as exc:
            self._error(str(exc))
            return
        finally:
            canvas.freeze(False)
        extent = mosaic.full_extent(opened)
        if extent is not None:
            canvas.setExtent(extent)
        canvas.refresh()
        self._info(f"Öppnade planmosaiken för schemat {schema}: {dialog.plan_count()} planer "
                   f"({', '.join(mosaic.status_label(s) for s in statuses)}). Den är skrivskyddad: öppna en plan med "
                   "Öppna för att redigera den.")

    def open_database_manager(self):
        """Databashanteraren: planerna i en PostGIS-databas. Härifrån öppnas planer (utcheckade eller skrivskyddade) och
        planmosaiken, och planer importeras och exporteras (de två sista sköter dialogen själv)."""
        dialog = DatabaseManagerDialog(self.iface.mainWindow(), catalog_provider=self._catalog)
        if not dialog.exec():
            return
        if dialog.mosaic_requested is True:
            self.open_mosaic(*dialog.mosaic_target())
            return
        selections = dialog.selections()
        want_checkout = dialog.checkout_requested is True
        canvas = self.iface.mapCanvas()
        # Kartan ritas inte om medan planerna laddas: vid utcheckning pekas lagren om till den lokala kopian, och med
        # flera planer ritas den annars om efter varje plan.
        freeze = want_checkout or len(selections) > 1
        if freeze:
            canvas.freeze(True)
        try:
            results = []
            for connection, schema, plan_id in selections:
                results.append(self._open_one_postgis(connection, schema, plan_id, want_checkout))
                if want_checkout and self.toolbar is not None and self.toolbar.checkout.cancelled:
                    break  # avbröt utcheckningen: hämta inte resten heller
        finally:
            if freeze:
                canvas.freeze(False)
                canvas.refresh()
        self._report_postgis(results)

    def _open_one_postgis(self, connection: str, schema: str, plan_id: str, want_checkout: bool) -> OpenResult:
        """Laddar en plan ur databasen (och checkar ut den om användaren bad om det)."""
        plan = storage.PostgisStorage(connection, schema, plan_id)
        # läggs till bredvid en ev. tidigare laddad plan och blir den aktiva (se load_plan/activate_plan_group) –
        # är flera planer laddade frågar pennan vilken som ska redigeras.
        try:
            # verktygsraden uppdateras en gång när planen är inläst, inte för varje lager som läggs till
            with self.toolbar.refresh_suspended() if self.toolbar is not None else nullcontext(), \
                    busy(self.iface.mainWindow(), "Öppnar planen"):
                progress.report(f"Läser {plan_id} ur databasen", now=True)
                load_plan(plan, QgsProject.instance())
            lock = checkout.read_lock(plan)
            protection = checkout.read_protection(plan)
        except (ValueError, storage.PostgisError) as exc:
            self._error(f"{plan_id}: {exc}")
            return OpenResult(plan_id, Outcome.ERROR)
        QTimer.singleShot(0, lambda: collapse_plan_group(QgsProject.instance()))
        if self.controller is not None:
            self.controller.attach()
        if self.toolbar is not None:
            self.toolbar.refresh()
        if protection is not None:  # en skrivskyddad plan checkas inte ut, även om användaren bad om det
            return OpenResult(plan_id, Outcome.PROTECTED, protected_by=protection.describe())
        if want_checkout and self.toolbar is not None and (lock is None or checkout.is_own_lock(lock)):
            # Användaren bad om utcheckning i dialogen: ingen ny fråga. Gäller planen som just laddades (den är aktiv).
            if self.toolbar.checkout.check_out(confirm=False):
                return OpenResult(plan_id, Outcome.CHECKED_OUT)
        if lock is not None:
            return OpenResult(plan_id, Outcome.LOCKED, lock.describe())
        return OpenResult(plan_id, Outcome.READ_ONLY)

    def _report_postgis(self, results: list[OpenResult]) -> None:
        loaded = [r for r in results if r.loaded]
        if not loaded:
            return  # felen är redan visade
        if len(results) == 1:
            result = results[0]
            if result.outcome is Outcome.LOCKED:
                self._warn(f"Laddade planen {result.plan_id}, men den är utcheckad av {result.locked_by} och därför "
                           "skrivskyddad.")
            elif result.outcome is Outcome.PROTECTED:
                self._warn(f"Laddade planen {result.plan_id}, men den är skrivskyddad ({result.protected_by}). Bryt "
                           "skrivskyddet i Databashanteraren för att kunna redigera den.")
            elif result.outcome is Outcome.READ_ONLY:
                self._info(f"Laddade planen {result.plan_id} från databasen. Den är skrivskyddad: klicka på Checka ut "
                           "(eller på pennan) för att redigera en lokal kopia.")
            return
        out = sum(1 for r in loaded if r.outcome is Outcome.CHECKED_OUT)
        locked = len(loaded) - out
        parts = [f"{number} {one if number == 1 else many}" for number, one, many in
                 ((out, "utcheckad", "utcheckade"), (locked, "skrivskyddad", "skrivskyddade")) if number]
        self._info(f"Laddade {len(loaded)} {'plan' if len(loaded) == 1 else 'planer'} från databasen: "
                   f"{' och '.join(parts)}. Den senast laddade planen är den aktiva.")
        for result in loaded:
            if result.outcome is Outcome.LOCKED:
                self._warn(f"{result.plan_id} är utcheckad av {result.locked_by} och därför skrivskyddad.")
            elif result.outcome is Outcome.PROTECTED:
                self._warn(f"{result.plan_id} är skrivskyddad ({result.protected_by}).")

    def open_plan_file(self):
        path, _ = QFileDialog.getOpenFileName(self.iface.mainWindow(), "Öppna detaljplan", "", "GeoPackage (*.gpkg)")
        if path:
            self._open_file(path)

    def _open_file(self, path) -> None:
        # läggs till bredvid en ev. tidigare laddad plan och blir den aktiva (se load_plan/activate_plan_group) –
        # är flera planer laddade frågar pennan vilken som ska redigeras.
        try:
            load_plan(path, QgsProject.instance())
        except ValueError as exc:
            self._error(str(exc))
            return
        QTimer.singleShot(0, lambda: collapse_plan_group(QgsProject.instance()))
        if self.controller is not None:
            self.controller.attach()
        self._info(f"Laddade {Path(path).name}")

    # -- senaste planer --------------------------------------------------------------
    def remember_plan(self) -> None:
        """Lägger den aktiva planen överst bland de senaste planerna. En utcheckad plan hör till databasen, inte till den
        lokala kopian."""
        project = QgsProject.instance()
        group = find_plan_group(project)
        source = checkout.group_source(project, group) if group is not None else None
        if source is None or self.controller is None:
            return
        values = self.controller.plan_values()
        where = {"path": str(source.path)} if source.kind == "geopackage" else {
            "connection": source.connection_name, "schema": source.schema, "plan_id": source.plan_id}
        self.recent.add(RecentPlan(name=values["namn"] or group.name() or source.name, kommun=values["kommun"] or "",
                                   status=values["status"] or "", project=project.fileName(), **where))

    def _loaded_plan(self, source):
        """Gruppen för en plan som redan är laddad i projektet, eller None."""
        project = QgsProject.instance()
        return next((group for group in plan_groups(project) if checkout.group_source(project, group) == source), None)

    def _activate_loaded(self, source) -> bool:
        group = self._loaded_plan(source)
        if group is None:
            return False
        if group != find_plan_group(QgsProject.instance()):
            if self.controller.editing:
                self._warn("Avsluta redigeringen innan du byter plan.")
                return True
            self.controller.activate_plan(group)
        self.toolbar.refresh()
        self.remember_plan()
        self._info(f"Planen {group.name()} är öppen och aktiv.")
        return True

    def open_recent(self, recent: RecentPlan) -> None:
        """Öppnar en av de senaste planerna. Är den redan laddad blir den aktiv. Är kartan tom öppnas projektet planen låg i,
        så att bakgrundskartan kommer med. Annars läggs planen till i det öppna projektet."""
        source = (storage.PostgisStorage(recent.connection, recent.schema, recent.plan_id) if recent.in_database
                  else storage.GeoPackageStorage(recent.path))
        if self._activate_loaded(source):
            return
        project = QgsProject.instance()
        if recent.project and not project.mapLayers() and not project.isDirty() and Path(recent.project).is_file():
            self.iface.addProject(recent.project)
            if self._activate_loaded(source):
                return
        if recent.in_database:
            self._report_postgis([self._open_one_postgis(recent.connection, recent.schema, recent.plan_id, False)])
        else:
            self._open_file(recent.path)

    def switch_plan(self):
        """Byter aktiv plan: frågar vilken, om fler än en är laddad (se ``PlanToolBar.switch_plan``). Till
        skillnad från pennan startar den ingen redigeringssession – bara för att t.ex. kontrollera eller leverera
        en annan laddad plan."""
        if self.toolbar is not None:
            self.toolbar.switch_plan()

    def close_plan(self):
        """Stänger den aktiva planen: tar bort dess lager ur projektet, men rör inte filen/databasen den kom från
        – den går att öppna igen. Andra laddade planer, om några, ligger kvar och en av dem blir aktiv i stället.
        Frågar om att spara först om det finns en pågående redigeringssession."""
        project = QgsProject.instance()
        if not plan_groups(project):
            self._warn("Ingen plan är laddad.")
            return
        if self.controller is not None and self.controller.editing:
            if self.toolbar is not None:
                self.toolbar.stop()
            if self.controller.editing:
                return  # avbröt frågan om att spara: låt planen vara öppen
        name = find_plan_group(project).name()
        remove_plan(project)
        remaining = plan_groups(project)
        if remaining:
            activate_plan_group(project, remaining[0])
        if self.controller is not None:
            self.controller.attach()
        if self.toolbar is not None:
            self.toolbar.refresh()
        self._info(f"Stängde planen {name}.")

    # -- katalog ------------------------------------------------------------------
    def _catalog(self) -> cat.Catalog:
        if self.catalogs is None:
            cache_dir = Path(QgsApplication.qgisSettingsDirPath()) / "detaljplan_ngp"
            self.catalogs = CatalogService(cache_dir, BUNDLED_CATALOG)
        return self.catalogs.load()

    def update_catalog(self):
        self._catalog()  # skapar tjänsten
        service = self.catalogs

        def run(task):
            return service.update()

        def finished(exception, result=None):
            if exception is not None:
                text = str(exception) if isinstance(exception, CatalogError) else f"{type(exception).__name__}: {exception}"
                self._error(f"Kunde inte uppdatera planbestämmelsekatalogen. {text}")
            else:
                self._info(result.message)
            self._tasks = [t for t in self._tasks if t is not task]

        task = QgsTask.fromFunction("Uppdaterar planbestämmelsekatalogen", run, on_finished=finished)
        self._tasks.append(task)
        QgsApplication.taskManager().addTask(task)
        self._info("Hämtar planbestämmelsekatalogen från Boverket …")
