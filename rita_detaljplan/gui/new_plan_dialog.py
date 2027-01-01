"""Dialogruta för att skapa en ny detaljplan."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from qgis.core import QgsCoordinateReferenceSystem
from qgis.gui import QgsFileWidget
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import (QCheckBox, QComboBox, QDialogButtonBox, QHBoxLayout, QLabel, QLineEdit,
                                 QRadioButton, QVBoxLayout, QWidget)

from ..core import catalog as cat
from ..core import geopackage, storage
from . import theme
from .cover_window import CoverWindow, crs_name, labelled, side_by_side
from .kommun_combo import KommunCombo


@dataclass(frozen=True)
class NewPlanValues:
    directory: Path
    filnamn: str
    kommun: str
    kommunkod: str
    epsg: int
    kind: str = "geopackage"  # "geopackage" (lokal fil) eller "postgis" (en plan i ett delat schema i en databas)
    connection: str = ""  # PostGIS: namnet på QGIS-anslutningen
    schema: str = ""  # PostGIS: schemat planen läggs i (delas av flera planer; skapas om det inte redan finns)
    plan: str = ""  # PostGIS: planens identifierare inom schemat
    digitising: bool = False  # digitaliseringsläge: en äldre plan som ska digitaliseras
    catalog_version: str = ""  # katalogversion (datum, se ``catalog.VERSIONS``); "" = den senaste
    new_plan: bool = False  # en importerad leverans är underlag till en ny plan och får en ny identitet


PURPOSE_LABEL = "Importera som"
PURPOSE_TIP = ("Samma plan: planen och bestämmelserna behåller sin identitet, så att planen är samma plan i NGP när du levererar den "
               "igen. Välj det för en ändring av detaljplan, eller för att arbeta vidare på planen.\n"
               "Ny detaljplan: filen är bara underlag. Allt får nya identiteter, och planen blir en egen plan i NGP.")


def purpose_combo() -> QComboBox:
    """Vad en importerad leverans ska bli. Värdet är True om det är en ny plan, med nya identiteter."""
    combo = QComboBox()
    combo.addItem("Samma plan (ändring av detaljplan)", False)
    combo.addItem("Ny detaljplan (filen är underlag)", True)
    combo.setToolTip(PURPOSE_TIP)
    return combo


CATALOG_VERSION_TIP = ("Vilken version av Boverkets planbestämmelsekatalog planen ritas med. Bara de bestämmelser som "
                       "gällde då visas när du tilldelar bestämmelser. Välj den senaste för en ny plan; en äldre version "
                       "behövs när du arbetar vidare på en plan som påbörjades med en äldre katalog. Går att ändra "
                       "senare under Planens uppgifter.")


def fill_catalog_versions(combo: QComboBox, current: str = "") -> None:
    """Fyller en lista med katalogversionerna (den senaste först) och väljer ``current``."""
    combo.clear()
    for version in ("", *reversed([date for date, _ in cat.VERSIONS])):
        combo.addItem(cat.version_label(version), version)
    index = combo.findData(current)
    combo.setCurrentIndex(index if index >= 0 else 0)


def safe_filename(name: str) -> str:
    """Gör ett plannamn/beteckning till ett filnamn (behåller å, ä, ö)."""
    return re.sub(r"[^\w\-]+", "_", name.strip(), flags=re.UNICODE).strip("_")


GAP = 10  # mellan fälten


class NewPlanDialog(CoverWindow):
    def __init__(self, parent=None):
        super().__init__("Rita Detaljplan", parent)
        self.setWindowTitle("Ny detaljplan")

        self.kommun = KommunCombo()
        self.kommun.setToolTip("Kommunen planen ligger i. Kommunkoden används som producent vid leverans till NGP.")
        self.planbeteckning = QLineEdit()
        self.planbeteckning.setPlaceholderText("Kommunens beteckning eller ett arbetsnamn")
        self.planbeteckning.setToolTip("Planens beteckning. Den blir också namnet på projektfilen.")
        self.folder = QgsFileWidget()
        self.folder.setToolTip("Mappen där projektfilen sparas.")
        self.folder.setStorageMode(QgsFileWidget.StorageMode.GetDirectory)
        self.crs = QComboBox()
        for epsg in geopackage.epsg_codes():
            self.crs.addItem(crs_name(QgsCoordinateReferenceSystem(f"EPSG:{epsg}").description()), epsg)
            self.crs.setItemData(self.crs.count() - 1, f"EPSG:{epsg}", Qt.ItemDataRole.ToolTipRole)
        self.crs.setCurrentIndex(0)

        # -- var planen ska lagras ---------------------------------------------------------
        self.use_file = QRadioButton("Lokal fil")
        self.use_file.setToolTip("Planen sparas som en GeoPackage-fil (.gpkg).")
        self.use_postgis = QRadioButton("PostGIS-databas")
        self.use_file.setChecked(True)
        self.connection = QComboBox()
        self.schema = QLineEdit()
        self.schema.setPlaceholderText("schemanamn, t.ex. detaljplaner")
        self.schema.setToolTip("Schemat i databasen som planen läggs i. Delas av alla planer som lagts där: finns "
                               "det redan återanvänds det (måste ha samma koordinatsystem), annars skapas det. "
                               "Gemener a–z, siffror och understreck.")
        self.plan = QLineEdit()
        self.plan.setPlaceholderText("plan-id, t.ex. kv_vaktaren_1_2")
        self.plan.setToolTip("Planens egen identifierare inom schemat (måste vara unik där). Gemener a–z, siffror "
                             "och understreck.")
        self._schema_edited = False
        self._plan_edited = False
        self.postgis_note = QLabel()
        self.postgis_note.setWordWrap(True)
        theme.mute(self.postgis_note)
        names = sorted(storage.postgis_connections())
        for name in names:
            self.connection.addItem(name, name)
        if not names:
            self.use_postgis.setEnabled(False)
            self.use_postgis.setToolTip("Det finns inga PostgreSQL-anslutningar i QGIS. Lägg till en under "
                                        "Lager → Lägg till lager → Lägg till PostgreSQL-lager → Ny.")
        self.postgis_box = QWidget()
        database = QVBoxLayout(self.postgis_box)
        database.setContentsMargins(0, 0, 0, 0)
        database.setSpacing(GAP)
        database.addLayout(labelled("Anslutning", self.connection))
        database.addLayout(side_by_side(labelled("Schema", self.schema), labelled("Plan-id", self.plan)))
        self.postgis_box.setVisible(False)
        where = QHBoxLayout()
        where.setSpacing(18)
        where.addWidget(self.use_file)
        where.addWidget(self.use_postgis)
        where.addStretch(1)

        self.catalog_version = QComboBox()
        fill_catalog_versions(self.catalog_version)
        self.catalog_version.setItemText(0, "Senaste (rekommenderas)")
        self.catalog_version.setToolTip(CATALOG_VERSION_TIP)
        self.digitising = QCheckBox("Jag digitaliserar en äldre plan")
        self.digitising.setToolTip("Digitaliseringsläge för en äldre plan: motiv till planbestämmelserna krävs inte, och tolkningsbestämmelserna (Boverkets bestämmelser för äldre planer) visas direkt när du tilldelar bestämmelser. Slå av läget innan en ny plan levereras: NGP kräver motiv för planer påbörjade efter 2021.")

        self.purpose = purpose_combo()
        self.purpose_box = QWidget()
        purpose = QVBoxLayout(self.purpose_box)
        purpose.setContentsMargins(0, 0, 0, 0)
        purpose.addLayout(labelled(PURPOSE_LABEL, self.purpose))
        self.purpose_box.setVisible(False)  # bara vid import av en leverans

        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Skapa")
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Avbryt")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)

        fields = QVBoxLayout()
        fields.setSpacing(GAP)
        fields.addWidget(self.purpose_box)
        fields.addLayout(labelled("Kommun", self.kommun))
        fields.addLayout(labelled("Planbeteckning", self.planbeteckning))
        fields.addLayout(labelled("Lagras i", where))
        fields.addWidget(self.postgis_box)
        fields.addLayout(labelled("Mapp", self.folder))
        fields.addLayout(side_by_side(labelled("Koordinatsystem", self.crs), labelled("Katalogversion", self.catalog_version)))
        fields.addWidget(self.digitising)
        fields.addStretch(1)
        self.set_content(fields, self.buttons)

        self.kommun.currentTextChanged.connect(self._update_ok)
        self.planbeteckning.textChanged.connect(self._update_ok)
        self.folder.fileChanged.connect(self._update_ok)
        self.use_postgis.toggled.connect(self._on_storage_changed)
        self.connection.currentIndexChanged.connect(self._update_ok)
        self.schema.textEdited.connect(self._on_schema_edited)
        self.schema.textChanged.connect(self._update_ok)
        self.plan.textEdited.connect(self._on_plan_edited)
        self.plan.textChanged.connect(self._update_ok)
        self.planbeteckning.textChanged.connect(self._suggest_plan)
        self._update_ok()

    def is_postgis(self) -> bool:
        return self.use_postgis.isChecked()

    def _on_storage_changed(self, *_):
        self.postgis_box.setVisible(self.is_postgis())
        if self.is_postgis() and not self._schema_edited and not self.schema.text():
            self.schema.setText("detaljplaner")  # ett schema delat av alla planer; kan bytas ut fritt
        self._suggest_plan()
        self._update_ok()

    def _on_schema_edited(self, *_):
        self._schema_edited = True  # användaren har valt schemanamn själv: föreslå inte över det

    def _on_plan_edited(self, *_):
        self._plan_edited = True  # användaren har valt plan-id själv: föreslå inte över det

    def _suggest_plan(self, *_):
        if not self._plan_edited:
            self.plan.setText(storage.schema_name(self.planbeteckning.text()))

    def _update_ok(self) -> None:
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(self.is_valid())

    def is_valid(self) -> bool:
        if self.is_postgis() and not (self.connection.currentData() and storage.is_valid_schema(self.schema.text())
                                      and storage.is_valid_plan_id(self.plan.text())):
            return False
        return bool(
            self.kommun.selected() is not None
            and safe_filename(self.planbeteckning.text())
            and self.folder.filePath().strip()
        )

    def set_epsg(self, epsg: int) -> bool:
        """Väljer koordinatsystemet en importerad fil anger, och säger i tipset att ett annat val räknar om planen.
        Ger False (och lämnar valet som det är) om koden inte är ett av de tillåtna."""
        index = self.crs.findData(int(epsg), Qt.ItemDataRole.UserRole)
        if index < 0:
            return False
        self.crs.setCurrentIndex(index)
        self.crs.setToolTip(f"Filen anger EPSG:{int(epsg)}, som är förvalt. Väljer du ett annat koordinatsystem räknas "
                            "planen om till det.")
        return True

    def values(self) -> NewPlanValues:
        kommun = self.kommun.selected()
        return NewPlanValues(
            directory=Path(self.folder.filePath()),
            filnamn=safe_filename(self.planbeteckning.text()),
            kommun=kommun.namn,
            kommunkod=kommun.kod,
            epsg=int(self.crs.currentData(Qt.ItemDataRole.UserRole)),
            kind="postgis" if self.is_postgis() else "geopackage",
            connection=self.connection.currentData() or "" if self.is_postgis() else "",
            schema=self.schema.text().strip() if self.is_postgis() else "",
            plan=self.plan.text().strip() if self.is_postgis() else "",
            digitising=self.digitising.isChecked(),
            catalog_version=self.catalog_version.currentData() or "",
            new_plan=bool(self.purpose.currentData()),
        )
