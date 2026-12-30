"""Fönstret "Tilldela bestämmelser": klicka på en yta i kartan, se dess bestämmelser och lägg till fler.

Fönstret låser inte kartan: nästa klick byter yta. En yta kan ha flera bestämmelser: en användningsyta
kan vara kombinerad (B + C) och en egenskapsyta har vanligen flera egenskapsbestämmelser. Ändringarna görs direkt i planen
(i redigeringssessionen) och kan ångras. Fönstret följer med när planen ändras på annat sätt (se ``sync``).
"""
from __future__ import annotations

from typing import Callable, Iterable, Optional

from qgis.core import QgsExpression, QgsFeatureRequest
from qgis.PyQt.QtCore import QCoreApplication, QEvent, QObject, QPoint, QSize, QSortFilterProxyModel, Qt, QTimer, pyqtSignal
from qgis.PyQt.QtGui import QAction, QBrush, QColor
from qgis.PyQt.QtWidgets import (
    QBoxLayout,
    QCheckBox,
    QComboBox,
    QCompleter,
    QDialogButtonBox,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTabBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..controller import HELPER_AREA, HELPER_LAYER, HELPER_POINT, HELPER_TABLES, Candidate, PlanController
from ..core import assignments
from ..core import bestammelse as bm
from ..core import catalog as cat
from ..core import rows, settings
from . import theme
from .bestammelse_dialog import BestammelseDialog
from .check_panel import Notice
from .dialog_window import TOP, WIDTH, DialogWindow, roomy
from .flow_layout import FlowLayout
from .height_dialog import HeightDialog
from .icons import icon
from .quality_panel import QualityDialog
from .regulates_dialog import RegulatesPlanDialog
from .richtext import as_text, plain
from .variable_form import VariableForm

TABS = {cat.USE_LAYER: "Användning", "egenskap_yta": "Egenskaper", "egenskap_linje": "Linje", "egenskap_punkt": "Punkt",
        HELPER_LAYER: "Hjälplinje", HELPER_AREA: "Hjälpyta", HELPER_POINT: "Hjälppunkt"}
NEXT_HINT = "Klicka på nästa yta i kartan, så byter fönstret till den."
ROUNDING = 2  # så många pixlar kan systemet ändra en höjd när skärmen är skalad, t.ex. 150 %
MAX_USED_BUTTONS = 12  # fler bestämmelser som redan finns i planen nås med knappen Fler


def entry_text(entry: cat.CatalogEntry) -> str:
    """Text i rullistan: "R – Motorsportbana (Kvartersmark)"."""
    label = entry.label_base or "–"
    kind = "tolkning, " if entry.tolkning else ""
    return f"{label} – {entry.formulering}  ({kind}{entry.anvandningsform})"


LEAST_ROWS = 5  # så många rader visar listan över ytans bestämmelser från början
POPUP_WIDTH = 720  # mm-oberoende pixelbredd: så att långa bestämmelsetexter inte klipps i rullistan


class WordSearchFilter(QSortFilterProxyModel):
    """Filtrerar rullistans rader: en rad visas om **varje** ord i söktexten finns någonstans i radens text, oavsett
    ordning eller var i texten (inte bara i det första ordet). Rubrikraderna filtreras alltid bort här; de hör bara
    hemma i själva rullistan, inte i sökförslagen."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._words: list[str] = []
        self.setDynamicSortFilter(True)

    def set_search_text(self, text: str) -> None:
        self._words = [w for w in text.lower().split() if w]
        self.invalidateFilter()

    def filterAcceptsRow(self, source_row: int, source_parent) -> bool:
        model = self.sourceModel()
        index = model.index(source_row, 0, source_parent)
        if not (model.flags(index) & Qt.ItemFlag.ItemIsSelectable):
            return False  # rubrik
        if not self._words:
            return True
        text = (index.data(Qt.ItemDataRole.DisplayRole) or "").lower()
        return all(word in text for word in self._words)


class OnScreen(QObject):
    """Flyttar en bred lista åt vänster när den annars skulle hamna utanför skärmen: fönstret kan ligga längst till höger."""

    def eventFilter(self, popup, event) -> bool:  # noqa: N802 - Qt-namn
        if event.type() in (QEvent.Type.Show, QEvent.Type.Move, QEvent.Type.Resize) and popup.isWindow() \
                and popup.screen() is not None:
            space, frame = popup.screen().availableGeometry(), popup.frameGeometry()
            left = max(space.left(), min(frame.left(), space.right() - frame.width()))
            if left != frame.left():
                popup.move(left, frame.top())
        return False


class RowsList(QListWidget):
    """Ytans bestämmelser: listan har plats för några rader från början och växer när de blir fler."""

    def __init__(self):
        super().__init__()
        self.setWordWrap(True)
        self.setResizeMode(QListWidget.ResizeMode.Adjust)  # bryter raderna på nytt när bredden ändras
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        for signal in (self.model().rowsInserted, self.model().rowsRemoved, self.model().modelReset):
            signal.connect(self._rows_changed)  # en metod, inte en lambda: kopplingen försvinner med listan

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt-namn
        # sizeHintForRow räknar inte med att texten bryts, så radernas höjd mäts med listans bredd
        metrics, frame = self.fontMetrics(), 2 * self.frameWidth()
        row = metrics.height() + 8  # med luften i raden
        width = max(self.width() - frame - 16, 60)
        heights = [metrics.boundingRect(0, 0, width, 10000, Qt.TextFlag.TextWordWrap, self.item(i).text()).height() + 8
                   for i in range(self.count())]
        return QSize(200, max(sum(heights), LEAST_ROWS * row) + frame + 4)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(120, self.sizeHint().height())

    def _rows_changed(self, *_) -> None:
        self.updateGeometry()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width():
            self.updateGeometry()  # raderna bryts på ett annat ställe


class AssignPanel(QWidget):
    """``on_select`` får ytan som panelen visar (eller None), så att den kan markeras i kartan. ``on_pick`` körs när man vill
    börja klicka på ytor igen efter att ha använt ett annat verktyg."""

    def __init__(self, controller: PlanController, catalog_provider: Callable[[], cat.Catalog],
                 candidates: Iterable[Candidate] = (), on_select: Optional[Callable[[Optional[Candidate]], None]] = None,
                 parent=None, on_pick: Optional[Callable[[], None]] = None,
                 on_pdf_list: Optional[Callable[[], None]] = None):
        super().__init__(parent)
        self.controller = controller
        self.catalog_provider = catalog_provider
        self.candidates: list[Candidate] = []
        self.on_select = on_select
        self._identities: dict[tuple, str] = {}  # (tabell, fid) -> objektidentitet: fid ändras när planen sparas
        self._preferred: Optional[str] = None  # fliken man valde sist gäller också nästa yta
        self._entries: list[cat.CatalogEntry] = []
        self._shown_rows: list[tuple] = []
        self._shown_forms: Optional[frozenset] = None

        # -- vilken yta ---------------------------------------------------------------
        self.heading = plain(QLabel())
        self.heading.setWordWrap(True)
        font = self.heading.font()
        font.setBold(True)
        font.setPointSizeF(font.pointSizeF() + 1.5)
        self.heading.setFont(font)
        self.tabs = QTabBar()
        self.tabs.setAccessibleName("Yta")
        self.tabs.setExpanding(True)
        self.tabs.setDrawBase(False)

        # -- tilldelade bestämmelser --------------------------------------------------
        self.rows_list = RowsList()
        self.btn_edit = QPushButton("Ändra…")
        self.btn_remove = QPushButton("Ta bort")
        self.btn_up = QPushButton("▲")
        self.btn_up.setToolTip("Flytta upp: bestämmelsen kommer tidigare i beteckningen.")
        self.btn_down = QPushButton("▼")
        self.btn_down.setToolTip("Flytta ned: bestämmelsen kommer senare i beteckningen.")
        for button in (self.btn_up, self.btn_down):
            button.setFixedWidth(30)
            button.setProperty("compact", True)
        self.act_reindex = QAction("Indexera om", self)
        self.act_reindex.setToolTip("Numrera om indexet i beteckningen (t.ex. F1/F2) så att det följer den här "
                                    "ordningen i stället för i vilken ordning bestämmelserna lades till.")
        self.act_quality = QAction("Kvalitet…", self)
        self.act_quality.setToolTip("Kvalitetsbeskrivning och användbarhet för den här bestämmelsen (krävs vid "
                                    "laga kraft).")
        self.act_height = QAction("Höjd…", self)
        self.act_height.setToolTip("Underkant och överkant i meter (RH2000) för bestämmelsen. Utan höjd gäller den på "
                                   "alla höjder. Gäller bara ytor.")
        self.act_regulates = QAction("Reglerar annan plan…", self)
        self.act_regulates.setToolTip("Anger att den här egenskapsbestämmelsen reglerar (hör ihop med) en annan "
                                      "detaljplan, t.ex. vid samordning mellan grannplaner. Valfritt.")
        self.btn_more = QToolButton()
        self.btn_more.setText("Mer")
        self.btn_more.setProperty("button", True)
        self.btn_more.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.btn_more.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        more = QMenu(self.btn_more)
        more.setToolTipsVisible(True)
        more.addActions([self.act_quality, self.act_height, self.act_regulates, self.act_reindex])
        self.btn_more.setMenu(more)
        rows_buttons = QHBoxLayout()
        rows_buttons.setSpacing(4)
        for button in (self.btn_edit, self.btn_remove, self.btn_up, self.btn_down, self.btn_more):
            rows_buttons.addWidget(button)
        rows_buttons.addStretch(1)
        assigned_box = QGroupBox("Ytans bestämmelser")
        assigned_layout = QVBoxLayout(assigned_box)
        assigned_layout.addWidget(self.rows_list)
        assigned_layout.addLayout(rows_buttons)

        # -- bestämmelser från en pdf, som inte ligger på någon yta än ------------------
        self.pdf_box = QGroupBox("Från pdf")
        self.pdf_box.setProperty("card", "none")
        self.pdf_box.setToolTip("Bestämmelser som är importerade från en pdf, passar ytan och inte är använda än. När en har lagts "
                                "på en yta finns den i stället under Finns redan i planen.")
        self._pdf_layout = FlowLayout(self.pdf_box)
        self._pdf_layout.setContentsMargins(assigned_layout.contentsMargins())
        self._pdf_rows: list[dict] = []
        self.pdf_buttons: list[QPushButton] = []
        self._on_pdf_list = on_pdf_list

        # -- redan använda bestämmelser -----------------------------------------------
        self.used_box = QGroupBox("Finns redan i planen")
        self.used_box.setProperty("card", "none")
        self.used_box.setToolTip("Bestämmelser som redan används någon annanstans i planen. Samma bestämmelse får samma "
                                 "beteckning överallt.")
        self._used_layout = FlowLayout(self.used_box)
        self._used_layout.setContentsMargins(assigned_layout.contentsMargins())
        self._used_rows: list[dict] = []
        self.used_buttons: list[QPushButton] = []

        # -- lägg till ----------------------------------------------------------------
        self.chk_interpretation = QCheckBox("Visa tolkningsbestämmelser (äldre planer)")
        self.chk_interpretation.setToolTip(
            "Tolkningsbestämmelserna är Boverkets sätt att återge en äldre plans bestämmelser i dagens katalog. Använd dem "
            "när du digitaliserar en plan som är upprättad enligt äldre regler. Valet kommer ihåg till nästa gång.")
        self.chk_interpretation.setChecked(settings.show_interpretation() or controller.digitising)
        self.entry_combo = QComboBox()
        self.entry_combo.setEditable(True)
        self.entry_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.entry_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.entry_combo.setMinimumContentsLength(12)  # annars blir panelen lika bred som den längsta bestämmelsen
        self.entry_combo.setMaxVisibleItems(24)  # större ruta: fler rader syns utan att behöva rulla
        self.entry_combo.lineEdit().setPlaceholderText("Sök, till exempel nockhöjd")
        self._search_filter = WordSearchFilter(self.entry_combo)
        self._search_filter.setSourceModel(self.entry_combo.model())
        completer = QCompleter(self._search_filter, self.entry_combo)
        # Filtreringen sköts helt av WordSearchFilter (ord var som helst, oavsett ordning); completerns egen
        # filtrering stängs av så att den inte dessutom kräver att hela söktexten står i följd i texten.
        completer.setCompletionMode(QCompleter.CompletionMode.UnfilteredPopupCompletion)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.entry_combo.setCompleter(completer)
        self.entry_combo.lineEdit().textEdited.connect(self._search_filter.set_search_text)
        for view in (self.entry_combo.view(), completer.popup()):
            view.setMinimumWidth(POPUP_WIDTH)
        self._on_screen = OnScreen(self)
        for popup in (self.entry_combo.view().window(), completer.popup()):
            popup.installEventFilter(self._on_screen)
        self.variables = VariableForm(narrow=True)
        self.filter_note = plain(QLabel())
        self.filter_note.setWordWrap(True)
        theme.mute(self.filter_note)
        self.info = plain(QLabel())
        self.info.setWordWrap(True)
        theme.mute(self.info)
        self.btn_add = QPushButton("Lägg till")
        self.btn_add.setProperty("primary", True)
        self.btn_details = QPushButton("Anpassa formulering…")
        self.btn_details.setToolTip("Öppnar den fullständiga dialogen där du kan bläddra bland alla bestämmelser och anpassa "
                                    "ordalydelsen. Har du valt en bestämmelse i rullistan öppnas den förvald. Motivet skrivs "
                                    "under Planens uppgifter, på fliken Motiv till planbestämmelser.")
        add_buttons = QHBoxLayout()
        add_buttons.addWidget(self.btn_details)
        add_buttons.addStretch(1)
        add_buttons.addWidget(self.btn_add)
        add_box = QGroupBox("Lägg till bestämmelse")
        add_layout = QVBoxLayout(add_box)
        add_layout.addWidget(self.entry_combo)
        add_layout.addWidget(self.chk_interpretation)
        add_layout.addWidget(self.filter_note)
        add_layout.addWidget(self.info)
        add_layout.addWidget(self.variables)
        self.chk_all = QCheckBox()
        self.chk_all.setToolTip("Du har markerat flera ytor av samma typ med Markera. Bestämmelsen läggs då på alla "
                                "markerade ytor på en gång, med samma beteckning.")
        self.chk_all.setVisible(False)
        add_layout.addWidget(self.chk_all)
        add_layout.addLayout(add_buttons)

        self.problems = Notice()
        self.problems.setStyleSheet(theme.text_style("error"))
        self.notice = Notice()
        theme.mute(self.notice)
        self.rows_list.setAccessibleName("Ytans bestämmelser")
        self.entry_combo.setAccessibleName("Bestämmelse att lägga till")
        self.hint = plain(QLabel(NEXT_HINT))
        self.hint.setWordWrap(True)
        theme.mute(self.hint)
        self.btn_pick = QPushButton("Välj yta i kartan")
        self.btn_pick.setToolTip("Slår på verktyget Tilldela, så att du kan klicka på ytor i kartan.")
        self.btn_pick.setVisible(on_pick is not None)
        if on_pick is not None:
            self.btn_pick.clicked.connect(lambda _checked=False: on_pick())

        self.content = QWidget()
        content = QVBoxLayout(self.content)
        content.setContentsMargins(0, 0, 0, 0)
        content.addWidget(self.heading)
        content.addWidget(self.tabs)
        self._left, self._right = QVBoxLayout(), QVBoxLayout()  # under varandra, eller bredvid (``set_wide``)
        for widget in (assigned_box, self.notice, self.problems):
            self._left.addWidget(widget)
        for widget in (add_box, self.pdf_box, self.used_box):
            self._right.addWidget(widget)
        self._columns = QBoxLayout(QBoxLayout.Direction.TopToBottom)
        self._columns.addLayout(self._left, 1)
        self._columns.addLayout(self._right, 1)
        content.addLayout(self._columns)
        self.wide = False
        inner = QWidget()
        layout = QVBoxLayout(inner)
        layout.setContentsMargins(0, 0, 4, 0)
        layout.addWidget(self.content)
        layout.addWidget(self.hint)
        layout.addWidget(self.btn_pick)
        layout.addStretch(1)
        scroll = QScrollArea()
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setWidget(inner)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.inner, self.scroll = inner, scroll
        self.setMinimumWidth(inner.minimumSizeHint().width() + scroll.verticalScrollBar().sizeHint().width())
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

        self.tabs.currentChanged.connect(self._on_area)
        self.tabs.tabBarClicked.connect(self._tab_clicked)
        self.entry_combo.currentIndexChanged.connect(self._on_entry)
        self.variables.changed.connect(self._update_state)
        self.rows_list.itemSelectionChanged.connect(self._update_state)
        self.btn_add.clicked.connect(self.add_selected)
        self.chk_interpretation.toggled.connect(self._on_interpretation_toggled)
        self.btn_details.clicked.connect(self.add_with_details)
        self.btn_edit.clicked.connect(self.edit_selected)
        self.act_quality.triggered.connect(lambda _checked=False: self.edit_quality())
        self.act_height.triggered.connect(lambda _checked=False: self.edit_height())
        self.act_regulates.triggered.connect(lambda _checked=False: self.edit_regulates())
        self.btn_remove.clicked.connect(self.remove_selected)
        self.btn_up.clicked.connect(lambda: self.move_selected(-1))
        self.btn_down.clicked.connect(lambda: self.move_selected(1))
        self.act_reindex.triggered.connect(lambda _checked=False: self.reindex_rows())
        self.set_candidates(candidates)

    def set_wide(self, wide: bool) -> None:
        """Två spalter, för en låg skärm: ytans bestämmelser till vänster och det man lägger till till höger."""
        if wide == self.wide:
            return
        self.wide = wide
        self._columns.setDirection(QBoxLayout.Direction.LeftToRight if wide else QBoxLayout.Direction.TopToBottom)
        self._columns.setSpacing(18 if wide else 6)
        for box in (self.pdf_box, self.used_box):
            (self._left if wide else self._right).addWidget(box)
        if wide:
            self._left.addStretch(1)
            self._right.addStretch(1)
        else:
            for column in (self._left, self._right):
                for index in reversed(range(column.count())):
                    if column.itemAt(index).spacerItem() is not None:
                        column.takeAt(index)

    # -- vald yta ---------------------------------------------------------------------
    def set_candidates(self, candidates: Iterable[Candidate]) -> None:
        """Visar ytorna under ett klick, en per flik."""
        self.candidates = list(candidates)
        self._identities = {}
        for candidate in self.candidates:
            self._remember(candidate)
        first = next((i for i, c in enumerate(self.candidates) if c.table == self._preferred), 0)
        self._fill_tabs(first)
        self._on_area()

    def _fill_tabs(self, current: int) -> None:
        """Flikarna för ytorna. Användningen ligger alltid först, så att den har samma plats för varje yta."""
        self.tabs.blockSignals(True)
        while self.tabs.count():
            self.tabs.removeTab(0)
        names = [TABS[c.table] for c in self.candidates]
        for index in sorted(range(len(self.candidates)), key=lambda i: self.candidates[i].table != cat.USE_LAYER):
            name = names[index]
            if names.count(name) > 1:
                name = f"{name} {names[:index].count(name) + 1}"
            tab = self.tabs.addTab(name)
            self.tabs.setTabData(tab, index)
            self.tabs.setTabToolTip(tab, self.candidates[index].title)
            if index == current:
                self.tabs.setCurrentIndex(tab)
        self.tabs.setVisible(len(self.candidates) > 1)
        self.tabs.blockSignals(False)
        self.content.setVisible(bool(self.candidates))

    def _tab_clicked(self, tab: int) -> None:
        index = self.tabs.tabData(tab) if tab >= 0 else None
        if index is not None:
            self._preferred = self.candidates[index].table

    def set_picking(self, on: bool) -> None:
        """Om verktyget Tilldela är på. Annars visas knappen som slår på det igen."""
        self.btn_pick.setVisible(not on)
        self.hint.setVisible(on)

    def candidate(self) -> Optional[Candidate]:
        index = self.tabs.tabData(self.tabs.currentIndex()) if self.tabs.count() else None
        return self.candidates[index] if index is not None and 0 <= index < len(self.candidates) else None

    # -- planen ändras medan panelen är öppen -----------------------------------------------
    def _remember(self, candidate: Candidate) -> None:
        layer = self.controller.layer(candidate.table)
        if layer is None or layer.fields().indexOf("objektidentitet") < 0:
            return
        feature = layer.getFeature(candidate.fid)
        if feature.isValid() and feature["objektidentitet"]:
            self._identities[candidate.table, candidate.fid] = str(feature["objektidentitet"])

    def _still_there(self, candidate: Candidate) -> Optional[Candidate]:
        """Ytan som den ser ut nu. En ny yta får ett annat fid när planen sparas och hittas då på sin objektidentitet."""
        layer = self.controller.layer(candidate.table)
        if layer is None:
            return None
        fid, identity = candidate.fid, self._identities.get((candidate.table, candidate.fid))
        if not layer.getFeature(fid).isValid():
            if identity is None:
                return None
            wanted = QgsExpression.createFieldEqualityExpression("objektidentitet", identity)
            found = next(layer.getFeatures(QgsFeatureRequest().setFilterExpression(wanted)), None)
            if found is None:
                return None
            fid = found.id()
        return Candidate(candidate.table, fid, self.controller.describe_area(candidate.table, fid))

    def sync(self) -> None:
        """Läser om det som har ändrats i planen, t.ex. efter Ångra eller när planen sparats. Det man håller på att skriva
        i sökrutan ligger kvar om urvalet av bestämmelser är detsamma."""
        if not self.candidates:
            return
        current, before = self.candidate(), self.candidates
        now = [self._still_there(c) for c in before]
        if None in now:
            kept = [c for c in now if c is not None]
            self.set_candidates(kept)
            return
        self.candidates = now
        if [(c.table, c.fid) for c in now] != [(c.table, c.fid) for c in before]:
            self._identities = {}
            for candidate in now:
                self._remember(candidate)
        candidate = now[before.index(current)]
        self.heading.setText(candidate.title)
        if self._forms(candidate) != self._shown_forms:
            self._reload_entries()
        if self._row_keys(candidate) != self._shown_rows:
            self._reload_rows()
        else:
            self._reload_used()
        self._update_others()
        if self.on_select is not None:
            self.on_select(candidate)

    def _forms(self, candidate: Candidate) -> Optional[frozenset]:
        """Det som avgör vilka bestämmelser som går att välja på ytan."""
        if candidate.table in HELPER_TABLES:
            return None
        if candidate.table == cat.USE_LAYER:
            return frozenset(e.id for e in self.controller.entries_for(self.catalog_provider(), candidate.table, candidate.fid,
                                                                       self.chk_interpretation.isChecked()))
        return frozenset(self.controller.allowed_forms(candidate.table, candidate.fid) or ())

    def _row_keys(self, candidate: Candidate) -> list[tuple]:
        return [(row["_fid"], rows.describe(row)) for row in self.controller.rows_of(candidate.table, candidate.fid)]

    def _on_area(self, *_):
        candidate = self.candidate()
        if self.on_select is not None:
            self.on_select(candidate)
        self.heading.setText(candidate.title if candidate is not None else "")
        self._reload_entries()
        self._reload_rows()
        self._others_shown = 0
        self._update_others()
        self.problems.setText("")
        self.notice.setText("")

    def _others(self) -> list[Candidate]:
        """De andra markerade ytorna av samma typ som den valda ytan, om den valda ytan själv är markerad (annars har
        man inte tänkt sig flera)."""
        candidate = self.candidate()
        if candidate is None:
            return []
        selected = self.controller.selected_candidates(candidate.table)
        if candidate.fid not in {c.fid for c in selected}:
            return []
        return [c for c in selected if c.fid != candidate.fid]

    def _update_others(self) -> None:
        """Visar valet att lägga bestämmelsen på alla markerade ytor när flera ytor av samma typ är markerade."""
        others = self._others()
        self.chk_all.setVisible(bool(others))
        if others:
            count = len(others)
            self.chk_all.setText(f"Lägg även på de {count} andra markerade ytorna" if count > 1
                                 else "Lägg även på den andra markerade ytan")
        if len(others) != self._others_shown:  # annars gäller det man själv har valt
            self.chk_all.setChecked(True)
        self._others_shown = len(others)

    def _targets(self) -> list[Candidate]:
        """Ytorna som en ny bestämmelse läggs på: den valda, och de andra markerade om valet är ibockat."""
        candidate = self.candidate()
        if candidate is None:
            return []
        return [candidate, *self._others()] if not self.chk_all.isHidden() and self.chk_all.isChecked() else [candidate]

    def _add_to_targets(self, entry, values, motiv, formulation, label) -> bool:
        """Lägger bestämmelsen på alla valda ytor. En yta där den inte passar hoppas över och förklaras; de andra får
        den ändå. Returnerar sant om den lades till på minst en yta."""
        targets = self._targets()
        done, failed, whole_use, converted = 0, [], False, []
        for target in targets:
            try:
                if target.table in HELPER_TABLES:
                    # ett hjälpobjekt blir ett planobjekt i det lager bestämmelsen hör till
                    converted.append((target, self.controller.assign_helper(
                        target.table, target.fid, entry, values, motiv, formulation, label)))
                elif target.table == cat.USE_LAYER and entry.layer_name != cat.USE_LAYER:
                    # en egenskap för hela användningsområdet: läggs på varje byggbar del av användningsytan
                    self.controller.add_to_whole_use(target.fid, entry, values, motiv, formulation, label)
                    whole_use = True
                else:
                    self.controller.add_bestammelse(target.table, target.fid, entry, values, motiv, formulation, label)
                done += 1
            except assignments.AssignmentError as exc:
                failed.append((target, str(exc)))
        self.notice.setText("")
        if converted:
            self._replace_candidates(converted)
        if not failed:
            self.problems.setText("")
            if converted:
                where = ", ".join(sorted({new.title.split(" · ")[0].lower() for _, new in converted}))
                self.notice.setText(f"{'Hjälpobjektet blev' if len(converted) == 1 else 'Hjälpobjekten blev'} {where} "
                                    "och ligger nu bland planens objekt.")
            elif whole_use:
                self.notice.setText("Egenskapen lades på egenskapsytor i hela användningsområdet, en för varje del där det går "
                                    "att bygga. Den visas bland egenskapsytorna, inte i listan över användningens "
                                    "bestämmelser.")
            elif len(targets) > 1:
                self.notice.setText(f"Bestämmelsen lades på {done} ytor.")
            return True
        if len(targets) == 1:
            self.problems.setText(failed[0][1])
            return False
        lines = [f"{target.title}: {reason}" for target, reason in failed[:3]]
        more = f" (och {len(failed) - 3} till)" if len(failed) > 3 else ""
        self.problems.setText(f"Bestämmelsen lades på {done} av {len(targets)} ytor. Inte på:\n"
                              + "\n".join(lines) + more)
        return done > 0

    def _replace_candidates(self, converted: list) -> None:
        """Ett hjälpobjekt som fått en bestämmelse är nu ett planobjekt med ett nytt id: panelen fortsätter med det nya
        objektet, så att fler bestämmelser kan läggas på."""
        for old, new in converted:
            for index, candidate in enumerate(self.candidates):
                if (candidate.table, candidate.fid) == (old.table, old.fid):
                    self.candidates[index] = new
                    self._remember(new)
        self._fill_tabs(self.tabs.tabData(self.tabs.currentIndex()))
        self._on_area()

    def _reload_entries(self):
        candidate = self.candidate()
        self._entries = self.controller.entries_for(self.catalog_provider(), candidate.table, candidate.fid,
                                                    self.chk_interpretation.isChecked()) if candidate else []
        self._shown_forms = self._forms(candidate) if candidate else None
        self.filter_note.setText(self._filter_text(candidate))
        self.filter_note.setVisible(bool(self.filter_note.text()))
        self.entry_combo.blockSignals(True)
        self.entry_combo.clear()
        self._row_of_entry = {}
        heading = subheading = None
        for entry in self._entries:
            if (entry.typ_rubrik, entry.anvandningsform) != heading:
                heading, subheading = (entry.typ_rubrik, entry.anvandningsform), None
                self._add_heading(f"{entry.typ_rubrik} – {entry.anvandningsform}", level=0)
            if entry.kategori and entry.kategori != subheading:
                subheading = entry.kategori
                self._add_heading(entry.kategori, level=1)
            self.entry_combo.addItem(entry_text(entry), entry.id)
            index = self.entry_combo.count() - 1
            self.entry_combo.setItemData(index, entry.kod, Qt.ItemDataRole.ToolTipRole)
            self._row_of_entry[index] = entry
        if candidate is not None and candidate.table == cat.USE_LAYER:
            # egenskaper som uttryckligen gäller hela användningsområdet kan väljas direkt på en användningsyta
            whole = self.controller.whole_use_entries(self.catalog_provider(), candidate.fid)
            if whole:
                self._add_heading("Egenskap för hela användningsområdet", level=0)
            for entry in whole:
                self.entry_combo.addItem(entry_text(entry), entry.id)
                index = self.entry_combo.count() - 1
                self.entry_combo.setItemData(index, entry.kod, Qt.ItemDataRole.ToolTipRole)
                self._row_of_entry[index] = entry
            self._entries = [*self._entries, *whole]
        self.entry_combo.setCurrentIndex(-1)
        self.entry_combo.clearEditText()
        self.entry_combo.blockSignals(False)
        self._search_filter.set_search_text("")
        self.variables.set_entry(None)
        self.info.setText("")
        self.info.hide()
        self._update_state()

    def _on_interpretation_toggled(self, checked: bool) -> None:
        settings.set_show_interpretation(checked)
        self._reload_entries()

    def _add_heading(self, text: str, level: int) -> None:
        """Rubrik i rullistan: syns men går inte att välja."""
        self.entry_combo.addItem(text)
        item = self.entry_combo.model().item(self.entry_combo.count() - 1)
        item.setFlags(Qt.ItemFlag.ItemIsEnabled)  # inte valbar
        font = item.font()
        font.setBold(level == 0)
        font.setItalic(level == 1)
        item.setFont(font)
        if level == 0:
            item.setBackground(QBrush(QColor(90, 140, 200, 60)))  # genomskinlig: passar båda teman
        item.setData(text, Qt.ItemDataRole.ToolTipRole)

    def combo_index(self, entry: cat.CatalogEntry) -> int:
        """Radnumret i rullistan för en bestämmelse (rubrikerna räknas med), eller -1."""
        return next((i for i, e in self._row_of_entry.items() if e.id == entry.id), -1)

    def _filter_text(self, candidate) -> str:
        """Förklarar urvalet i rullistan: bara bestämmelser för ytans användningsform visas."""
        if candidate is not None and candidate.table in HELPER_TABLES:
            if candidate.table == HELPER_LAYER:
                return "Hjälplinjen blir en egenskapslinje i planen när du lägger på en bestämmelse."
            return ("Hjälpytan blir en användningsyta eller en egenskapsyta i planen, beroende på bestämmelsen du väljer. "
                    "Den klipps då mot planområdet och användningarna, som när du ritar.")
        if candidate is None or candidate.table == cat.USE_LAYER:
            return ""
        forms = self.controller.allowed_forms(candidate.table, candidate.fid)
        if forms:
            return "Visar bara bestämmelser för " + " och ".join(sorted(f.lower() for f in forms)) + "."
        return ("Användningen under ytan har ingen bestämmelse än, så alla egenskaper visas. Tilldela användningen "
                "en bestämmelse först för att bara få de som passar (kvartersmark eller allmän plats).")

    def _reload_rows(self):
        candidate = self.candidate()
        item = self.rows_list.currentItem()
        marked = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        self.rows_list.clear()
        self._reload_used()
        if candidate is None:
            return
        self._shown_rows = self._row_keys(candidate)
        for row in self.controller.rows_of(candidate.table, candidate.fid):
            item = QListWidgetItem(rows.describe(row))
            item.setData(Qt.ItemDataRole.UserRole, row["_fid"])
            item.setToolTip(as_text(row.get("bestammelsekod") or ""))
            self.rows_list.addItem(item)
            if row["_fid"] == marked:
                self.rows_list.setCurrentItem(item)
        self.heading.setText(self.controller.describe_area(candidate.table, candidate.fid))  # visar antal och beteckning
        self._update_state()

    def _reload_used(self) -> None:
        """En knapp för varje bestämmelse som redan används i planen och som passar ytan."""
        candidate = self.candidate()
        allowed = {e.id for e in self.controller.entries_for(self.catalog_provider(), candidate.table, candidate.fid,
                                                             True)} if candidate else set()
        self._reload_pdf(candidate, allowed)
        self._used_rows = [r for r in self.controller.plan_provisions(candidate.table, candidate.fid)
                           if r.get("planbestammelsekatalogreferens") in allowed] if candidate else []
        self.used_buttons = self._fill_buttons(self._used_layout, self._used_rows)
        self.used_box.setVisible(bool(self._used_rows))

    def _reload_pdf(self, candidate: Optional[Candidate], allowed: set) -> None:
        """En knapp för varje bestämmelse från en pdf som passar ytan och inte är använd än, och en som visar hela listan."""
        waiting = self.controller.unused_pdf_rows() if candidate else []
        if candidate is not None and candidate.table == cat.USE_LAYER and waiting:
            allowed = allowed | {e.id for e in self.controller.whole_use_entries(self.catalog_provider(), candidate.fid)}
        self._pdf_rows = [r for r in waiting if r["planbestammelsekatalogreferens"] in allowed]
        self.pdf_buttons = self._fill_buttons(self._pdf_layout, self._pdf_rows)
        if waiting and self._on_pdf_list is not None:
            whole = QPushButton("Visa listan…")
            whole.setToolTip("Öppnar listan över alla bestämmelser från pdf:en, där du kan ändra dem och ta bort dem du inte behöver.")
            whole.clicked.connect(lambda _checked=False: self._on_pdf_list())
            self._pdf_layout.addWidget(whole)
        self.pdf_box.setVisible(bool(waiting))

    def _fill_buttons(self, layout: FlowLayout, found: list[dict]) -> list[QPushButton]:
        """En knapp per bestämmelse, som lägger den på ytan. De som inte får plats ligger under Fler."""
        while layout.count():
            widget = layout.takeAt(0).widget()
            widget.hide()  # en knapp som just klickades får leva tills klicket är klart
            widget.deleteLater()
        buttons = []
        for row in found[:MAX_USED_BUTTONS]:
            text = self._describe(row)
            label = (row.get("beteckning") or "").strip() or text
            button = QPushButton("+ " + (label if len(label) <= 24 else label[:23] + "…"))
            button.setToolTip(as_text(f"Lägg till {text}"))
            button.clicked.connect(lambda _checked=False, chosen=row: self.add_used(chosen))
            layout.addWidget(button)
            buttons.append(button)
        if len(found) > MAX_USED_BUTTONS:
            more = QToolButton()
            more.setText("Fler")
            more.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
            menu = QMenu(more)
            for row in found[MAX_USED_BUTTONS:]:
                menu.addAction(self._describe(row).replace("&", "&&")).triggered.connect(
                    lambda _checked=False, chosen=row: self.add_used(chosen))
            more.setMenu(menu)
            layout.addWidget(more)
        return buttons

    @staticmethod
    def _describe(row: dict) -> str:
        """Bestämmelsen i ord, med pdf:ens beteckning om den är en annan."""
        other = row.get("pdf") or ""
        return rows.describe(row) + (f" ({other} i pdf:en)" if other and other != row.get("beteckning") else "")

    def add_used(self, row: dict) -> None:
        """Lägger en redan använd bestämmelse på ytan: samma text, värden och beteckning som den har på andra ytor i
        planen."""
        catalog = self.catalog_provider()
        entry = catalog.get(row["planbestammelsekatalogreferens"])
        if entry is None:
            self.problems.setText("Bestämmelsen finns inte i den katalog som är laddad. Uppdatera katalogen först.")
            return
        values = bm.values_from_attributes(entry, row.get("bestammelsevarde"))
        formulation = row["bestammelseformulering"] if row.get("avviker") else None
        if self._add_to_targets(entry, values, None, formulation, rows.label_text(entry, row)):
            self._reload_entries()
            self._reload_rows()

    # -- vald bestämmelse i rullistan ---------------------------------------------------
    def current_entry(self) -> Optional[cat.CatalogEntry]:
        index = self.entry_combo.currentIndex()
        entry = self._row_of_entry.get(index)  # rubrikerna har ingen bestämmelse
        if entry is None or self.entry_combo.itemText(index) != self.entry_combo.currentText():
            return None  # rubrik, eller texten har ändrats efter valet
        return entry

    def _on_entry(self, *_):
        entry = self.current_entry()
        self.variables.set_entry(entry)
        self.info.setText(entry.allmanna_rad.strip().split("\n")[0] if entry and entry.allmanna_rad else "")
        self.info.setVisible(bool(self.info.text()))
        self.entry_combo.lineEdit().setCursorPosition(0)  # en lång text visas från början
        self._update_state()

    def _update_state(self, *_):
        entry = self.current_entry()
        self.btn_add.setEnabled(entry is not None and not self.variables.problems())
        self.btn_details.setEnabled(entry is None or not entry.is_technical)
        selected = self.rows_list.currentItem() is not None
        self.btn_edit.setEnabled(selected)
        self.act_quality.setEnabled(selected)
        selected_row = self._selected_row()
        self.act_height.setEnabled(selected_row is not None and selected_row.get("tabell") in
                                   (cat.USE_LAYER, "egenskap_yta"))
        self.act_regulates.setEnabled(selected_row is not None and selected_row.get("tabell") in cat.PROPERTY_LAYERS)
        self.btn_remove.setEnabled(selected)
        row = self.rows_list.currentRow()
        self.btn_up.setEnabled(selected and row > 0)
        self.btn_down.setEnabled(selected and row < self.rows_list.count() - 1)
        self.act_reindex.setEnabled(self.rows_list.count() > 1)

    # -- kommandon ----------------------------------------------------------------------
    def _run(self, action) -> bool:
        try:
            action()
        except assignments.AssignmentError as exc:
            self.problems.setText(str(exc))
            return False
        self.problems.setText("")
        return True

    def add_selected(self):
        candidate, entry = self.candidate(), self.current_entry()
        if candidate is None or entry is None:
            return
        if self._add_to_targets(entry, self.variables.values(), None, None, self.variables.label()):
            self._reload_entries()
            self._reload_rows()

    def add_with_details(self):
        """Öppnar den fullständiga dialogen för att välja och anpassa en bestämmelse innan den läggs till. Är en
        bestämmelse vald i rullistan öppnas den förvald, med de värden som redan fyllts i."""
        candidate, entry = self.candidate(), self.current_entry()
        if candidate is None:
            return
        dialog = BestammelseDialog(self.controller.versioned(self.catalog_provider()), self._catalog_layer(candidate),
                                   entry,
                                   self.variables.values() if entry is not None else None, None, self,
                                   label=self.variables.label() if entry is not None else None)
        if entry is None and self.chk_interpretation.isChecked():
            dialog.chk_interp.setChecked(True)
        if not dialog.exec():
            return
        if self._add_to_targets(dialog.selected_entry(), dialog.values(), None, dialog.custom_formulation(),
                                dialog.label()):
            self._reload_entries()
            self._reload_rows()

    @staticmethod
    def _catalog_layer(candidate: Candidate) -> Optional[str]:
        """Lagret som begränsar bestämmelserna i den fullständiga dialogen. En hjälplinje kan bara bli en egenskapslinje
        och en hjälppunkt en egenskapspunkt; en hjälpyta kan bli flera slags objekt, så där begränsas inget."""
        if candidate.table == HELPER_LAYER:
            return "egenskap_linje"
        if candidate.table == HELPER_POINT:
            return "egenskap_punkt"
        return None if candidate.table in HELPER_TABLES else candidate.table

    def _selected_row(self) -> Optional[dict]:
        item = self.rows_list.currentItem()
        candidate = self.candidate()
        if item is None or candidate is None:
            return None
        fid = item.data(Qt.ItemDataRole.UserRole)
        return next((r for r in self.controller.rows_of(candidate.table, candidate.fid) if r["_fid"] == fid), None)

    def move_selected(self, steps: int) -> None:
        """Flyttar den markerade bestämmelsen upp (-1) eller ned (1) och behåller den markerad."""
        item = self.rows_list.currentItem()
        candidate = self.candidate()
        if item is None or candidate is None:
            return
        row_fid = item.data(Qt.ItemDataRole.UserRole)
        if self._run(lambda: self.controller.move_bestammelse(row_fid, steps)):
            self._reload_rows()
            for index in range(self.rows_list.count()):
                if self.rows_list.item(index).data(Qt.ItemDataRole.UserRole) == row_fid:
                    self.rows_list.setCurrentRow(index)
                    break

    def reindex_rows(self):
        """Numrerar om indexet (t.ex. F1/F2) i beteckningen efter listans nuvarande ordning."""
        candidate = self.candidate()
        if candidate is None:
            return
        if self._run(lambda: self.controller.reindex_bestammelser(candidate.table, candidate.fid)):
            self._reload_rows()

    def edit_selected(self):
        row = self._selected_row()
        catalog = self.catalog_provider()
        entry = catalog.get(row["planbestammelsekatalogreferens"]) if row else None
        if row is None:
            return
        if entry is None:
            self.problems.setText("Bestämmelsen finns inte i den katalog som är laddad. Uppdatera katalogen först.")
            return
        if entry.carried:
            self.problems.setText("Bestämmelsen kommer från en äldre planbestämmelsekatalog (eller är administrativ) och "
                                  "behålls som den är: den kan inte ändras här. Ta bort den och välj en ny bestämmelse "
                                  "om du vill byta den. Motivet ändrar du under Planens uppgifter.")
            return
        values = bm.values_from_attributes(entry, row.get("bestammelsevarde"))
        formulation = row["bestammelseformulering"] if row.get("avviker") else None
        dialog = BestammelseDialog(self.controller.versioned(catalog), row["tabell"], entry, values, formulation, self,
                                   label=rows.label_text(entry, row))
        if not dialog.exec():
            return
        if self._run(lambda: self.controller.update_bestammelse(row["_fid"], dialog.selected_entry(), dialog.values(),
                                                                None, dialog.custom_formulation(), dialog.label())):
            self._reload_entries()
            self._reload_rows()

    def edit_quality(self):
        """Kvalitetsbeskrivning och användbarhet för den markerade bestämmelsen (se ``QualityDialog``) – fristående
        från ``edit_selected``, som bara ändrar bestämmelsens innehåll (kod, värden, formulering)."""
        row = self._selected_row()
        if row is None:
            return
        QualityDialog(row["_fid"], self.controller, self).exec()

    def edit_height(self):
        """Höjd (underkant och överkant) för den markerade bestämmelsen (se ``HeightDialog``). Listan läses om, så att
        höjden syns i raden."""
        row = self._selected_row()
        if row is None:
            return
        if HeightDialog(row["_fid"], self.controller, self).exec():
            self._reload_rows()

    def edit_regulates(self):
        """Vilken annan detaljplan den markerade egenskapsbestämmelsen reglerar (se ``RegulatesPlanDialog``) –
        bara för egenskapsbestämmelser (se ``_update_state``, som styr när knappen är påslagen)."""
        row = self._selected_row()
        if row is None:
            return
        RegulatesPlanDialog(row["_fid"], self.controller, self).exec()

    def remove_selected(self):
        row = self._selected_row()
        if row is None:
            return
        if self._run(lambda: self.controller.remove_bestammelse(row["_fid"])):
            self._reload_entries()
            self._reload_rows()


class AssignWindow(DialogWindow):
    """Fönstret runt panelen. Det är alltid så högt som innehållet kräver, eller högre om användaren har dragit ut det,
    och ligger där användaren senast ställde det."""

    MARGIN = 14
    TALL = 770  # så högt kan fönstret bli i en spalt; finns inte den höjden får det två
    shown = pyqtSignal(bool)

    def __init__(self, panel: AssignPanel, canvas: QWidget, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Tilldela bestämmelser")
        self.setWindowIcon(icon("assign.svg"))
        self.panel = panel
        self._canvas = canvas
        self._placed = False
        self._fitting = self._dragged = self._dragging = False
        self._least = 0  # höjden som användaren har dragit ut fönstret till
        self._asked = QSize()  # storleken som fit bad om senast
        self._fit_timer = QTimer(self)
        self._fit_timer.setSingleShot(True)
        self._fit_timer.timeout.connect(self.fit)
        panel.inner.installEventFilter(self)
        panel.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)  # se ``fit``
        self._buttons = QDialogButtonBox()
        self.btn_done = self._buttons.addButton("Klar", QDialogButtonBox.ButtonRole.RejectRole)
        self.btn_done.setAutoDefault(False)  # Retur i sökrutan ska inte stänga fönstret
        self._buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(panel, 1)
        layout.addWidget(self._buttons)

    def fit(self) -> None:
        """Höjden följer innehållet, så att inget behöver rullas fram. Räcker inte skärmen nedanför QGIS
        meddelanden går det att rulla."""
        if self.title_bar is None or not self.isVisible():
            return
        self._dragging = False
        bottom = self.screen().availableGeometry().bottom() - self.MARGIN
        top = min(self._top(), bottom - self.minimumSizeHint().height())
        inner, scroll = self.panel.inner, self.panel.scroll
        field = self._field()
        self.panel.set_wide(field.height() < self.TALL)  # två spalter hellre än att skymma panelerna runt kartan
        room = self.screen().availableGeometry().size()
        kept = self.remembered_size()
        normal = max(min(roomy(WIDTH, room), field.width()), self.minimumSizeHint().width()) if kept is None else min(max(kept.width(), self.minimumSizeHint().width()), room.width())
        if kept is not None and not self._placed:
            self._least = kept.height()
        self._fitting = True
        try:
            for _ in range(5):  # texter och listor bryts om efter bredden, så höjden kan behöva räknas om
                QCoreApplication.sendPostedEvents(None, QEvent.Type.LayoutRequest.value)
                inner.layout().activate()
                content = inner.heightForWidth(scroll.width()) if inner.hasHeightForWidth() else inner.sizeHint().height()
                content = max(content, inner.minimumSizeHint().height())
                height = max(self.height() + content - scroll.viewport().height(), self._least)
                # Bara när skärmen inte räcker. Annars hinner rullisten synas innan fönstret har blivit högre, och raderna
                # hoppar i sidled.
                scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded if height > bottom - top
                                                  else Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
                height = min(height, bottom - top)
                width = self.width() if self._placed else normal
                if (width, height) == (self.width(), self.height()):
                    break
                asked, self._asked = self._asked, QSize(width, height)
                if asked == self._asked and width == self.width() and abs(height - self.height()) <= ROUNDING:
                    break  # skalningen har avrundat höjden: samma fråga igen får fönstret att skaka
                self.resize(width, height)
        finally:
            self._fitting = False
        self._remember_size()  # fönstret kan ligga öppet tills QGIS stängs
        if self._placed and self.y() + self.height() > bottom:
            self.move(self.x(), bottom - self.height())

    def _top(self) -> int:
        """Så högt upp som fönstret får ligga utan att skymma QGIS meddelanden, som visas överst i kartan."""
        return self._canvas.mapToGlobal(QPoint(0, TOP)).y()

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 - Qt-namn
        if event.type() == QEvent.Type.LayoutRequest and not self._fitting and not self._dragging:
            self._fit_timer.start(0)  # t.ex. när den valda bestämmelsen har fler fält
        return super().eventFilter(obj, event)

    def user_resizes(self) -> None:
        super().user_resizes()
        self._dragged = True

    def _chosen_size(self) -> QSize:
        """Höjden som användaren har dragit till, inte den som innehållet har gett."""
        return QSize(self.width(), self._least)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self._fitting:
            return
        if self._dragged:
            self._dragging = True
            self._least = event.size().height()
        self._fit_timer.start(150 if self._dragged else 0)  # när användaren har dragit klart, eller systemet har ändrat storleken

    def _over(self) -> QWidget:
        return self._canvas

    def place(self) -> None:
        """Första gången på samma ställe som de andra dialogerna, sedan där användaren har ställt det."""
        if self._placed:
            return
        self.fit()
        super().place()
        self._placed = self.isVisible()  # innan dess är höjden inte klar

    def showEvent(self, event) -> None:  # noqa: N802 - Qt-namn
        super().showEvent(event)
        self.shown.emit(True)

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self.shown.emit(False)
