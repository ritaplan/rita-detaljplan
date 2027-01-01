"""Dialogen "Planens uppgifter", med flikarna Plan, Kvalitet, Beslut och Handlingar (allt som levereras till NGP
utöver geometrin och bestämmelserna).

Fliken Plan: kommun, namn, syfte, status och plantyp, med tydliga krav inför leverans. Obligatoriska fält är markerade
med * och en checklista visar löpande vad som återstår. Fliken Kvalitet: planens kvalitetsbeskrivning och
användbarhet (se ``gui.quality_panel``) – bestämmelser har sin egen, i tilldelningsdialogen. Fliken Beslut:
beslutsinformationen. Fliken Handlingar: planbeskrivning, plankarta och underlag. Att spara är aldrig blockerat av
att något saknas (man kan fylla i resten senare), bara av värden som är felaktigt skrivna, t.ex. ett datum som inte
är ett datum."""
from __future__ import annotations

from qgis.PyQt.QtCore import QSize, Qt, QTimer
from qgis.PyQt.QtGui import QGuiApplication
from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..controller import PlanController
from ..core import codelists as cl
from ..core import requirements, settings
from ..core.project import restyle
from . import theme
from .decision_dialog import DecisionPanel
from .dialog_window import DialogWindow, card
from .kommun_combo import KommunCombo
from .motive_tab import MotiveTab
from .new_plan_dialog import CATALOG_VERSION_TIP, fill_catalog_versions
from .plan_switcher import build_plan_switcher
from .quality_panel import QualityPanel
from .side_tabs import SideTabs
from .richtext import esc

SYFTE_MAX = 4000  # fältlängd enligt specifikationen
_REQUIRED = {key for key, _ in requirements.REQUIRED_PLAN_FIELDS} | {"genomforandetid", "datumPaborjat"}


def _label(text: str, key: str) -> str:
    return f"{text} <span style='color:{theme.colour('error')}'>*</span>" if key in _REQUIRED else text


def mark_required(widget, missing: bool) -> None:
    """Gul bakgrund på en ruta som är obligatorisk och just nu tom."""
    widget.setStyleSheet(theme.required_style() if missing else "")


TITLE_ROOM = 48  # rubrikradens höjd, med marginal
# kraven som hör till varje avsnitt i menyn, i menyns ordning
TAB_KEYS = (("kommun", "namn", "syfte", "status", "typ", "beteckning", "genomforandetid"),
            ("digitaliseringsniva", "anvandbarhet"), ("datumPaborjat",), ("planbeskrivning", "beslutshandling"), ("motiv",))


class PurposeEdit(QPlainTextEdit):
    """Syftet: tre rader, och fler när dialogen görs större. Längre text rullas."""

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt-namn
        return QSize(super().sizeHint().width(), 3 * self.fontMetrics().lineSpacing() + 14)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(super().minimumSizeHint().width(), self.sizeHint().height())


class PlanInfoDialog(DialogWindow):
    def __init__(self, controller: PlanController, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.setWindowTitle("Planens uppgifter")
        self.setMinimumWidth(600)

        self.kommun = KommunCombo()
        self.beteckning = QLineEdit()
        self.beteckning.setPlaceholderText("Kommunens beteckning på planen (krävs vid laga kraft)")
        self.namn = QLineEdit()
        self.namn.setPlaceholderText("Planens namn, t.ex. fastighetsbeteckning eller kvartersnamn")
        self.syfte = PurposeEdit()
        self.syfte.setPlaceholderText("Vad detaljplanen ska möjliggöra och hur den förhåller sig till platsen")
        self.syfte_count = QLabel()
        theme.mute(self.syfte_count)
        self.status = QComboBox()
        self.status.addItems(cl.PLANSTATUS)
        self.typ = QComboBox()
        self.typ.addItems(cl.PLANTYP)

        form = QFormLayout()
        form.addRow(_label("Kommun", "kommun"), self.kommun)
        form.addRow(_label("Namn", "namn"), self.namn)
        form.addRow(_label("Syfte", "syfte"), self.syfte)
        form.addRow("", self.syfte_count)
        form.addRow(_label("Status", "status"), self.status)
        form.addRow(_label("Plantyp", "typ"), self.typ)
        form.addRow(_label("Beteckning", "beteckning"), self.beteckning)
        self.decision = DecisionPanel(controller, self)
        form.addRow(_label("Genomförandetid", "genomforandetid"), self.decision.plan_slot)
        self.plan_form = form
        self.quality = QualityPanel(self)
        self._required_widgets = {"kommun": self.kommun, "namn": self.namn, "syfte": self.syfte,
                                  "status": self.status, "typ": self.typ,
                                  "genomforandetid": self.decision.impl_value,
                                  "digitaliseringsniva": self.quality.digitaliseringsniva,
                                  "anvandbarhet": self.quality.anvandbarhet}

        self.scale = QComboBox()
        self.scale.setEditable(True)
        for value in settings.SCALES:
            self.scale.addItem(settings.scale_text(value), value)
        self.set_scale(settings.reference_scale())
        self.scale_error = QLabel()
        self.scale_error.setStyleSheet(theme.text_style("error"))
        scale_note = QLabel("Linjer och texter ritas så att de ser rätt ut när plankartan skrivs ut i den här skalan, "
                            "oavsett hur mycket du zoomar. Standard är 1:1000. Gäller alla planer.")
        scale_note.setWordWrap(True)
        theme.mute(scale_note)
        note_font = scale_note.font()
        note_font.setPointSizeF(max(note_font.pointSizeF() - 1.0, 7.0))
        scale_note.setFont(note_font)
        scale_form = QFormLayout()
        scale_form.addRow("Referensskala", self.scale)
        view_box = QGroupBox("Visning i kartan")
        view_layout = QVBoxLayout(view_box)
        view_layout.addLayout(scale_form)
        view_layout.addWidget(self.scale_error)
        view_layout.addWidget(scale_note)

        self.digitising = QCheckBox("En äldre plan som digitaliseras (digitaliseringsläge)")
        self.digitising.setToolTip("Digitaliseringsläge för en äldre plan: motiv till planbestämmelserna krävs inte, och tolkningsbestämmelserna (Boverkets bestämmelser för äldre planer) visas direkt när du tilldelar bestämmelser. Slå av läget innan en ny plan levereras: NGP kräver motiv för planer påbörjade efter 2021.")
        self.digitising.setChecked(controller.digitising)
        self.digitising.toggled.connect(self._refresh)
        form.addRow("Läge", self.digitising)  # förklaringen står i verktygstipset: håller dialogen låg
        self.catalog_version = QComboBox()
        fill_catalog_versions(self.catalog_version, controller.catalog_version)
        self.catalog_version.setToolTip(CATALOG_VERSION_TIP)
        form.addRow("Katalogversion", self.catalog_version)

        # checklistan i två kolumner med lite mindre text, så att dialogen inte blir högre än skärmen
        self.checklist = QLabel()  # vänstra kolumnen
        self.checklist_right = QLabel()
        small = self.checklist.font()
        small.setPointSizeF(max(small.pointSizeF() - 1.0, 7.0))
        columns = QHBoxLayout()
        for column in (self.checklist, self.checklist_right):
            column.setWordWrap(True)
            column.setTextFormat(Qt.TextFormat.RichText)
            column.setFont(small)
            column.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
            columns.addWidget(column, 1)
        box = QGroupBox("Före leverans till NGP")
        box_layout = QVBoxLayout(box)
        box_layout.addLayout(columns)
        note = QLabel("<i>Du kan spara när som helst och fylla i resten senare. Fälten markerade med "
                      f"<span style='color:{theme.colour('error')}'>*</span> är obligatoriska för leverans och gula tills "
                      "de är ifyllda.</i>")
        note.setWordWrap(True)

        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.button(QDialogButtonBox.StandardButton.Save).setText("Spara")
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Avbryt")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)

        plan_tab = QWidget()
        plan_layout = QVBoxLayout(plan_tab)
        plan_layout.addWidget(card(form))
        plan_layout.addWidget(box)
        plan_layout.addWidget(view_box)
        plan_layout.addWidget(note)
        plan_scroll = QScrollArea()  # fliken rullar om skärmen är för låg: Spara-knappen ska alltid synas
        plan_scroll.setWidgetResizable(True)
        plan_scroll.setFrameShape(QFrame.Shape.NoFrame)
        plan_scroll.setWidget(plan_tab)
        self.tabs = SideTabs()
        self.tabs.add(plan_scroll, "Plan", "side-plan")
        self.tabs.add(self.quality, "Kvalitet", "side-quality")
        self.tabs.add(self.decision.decision_box, "Beslut", "side-decision")
        self.tabs.add(self.decision.documents_box, "Handlingar", "side-documents")
        self.motives = MotiveTab(controller.provisions(), self)
        self.tabs.add(self.motives, "Motiv till planbestämmelser", "side-motives")

        layout = QVBoxLayout(self)
        switcher = build_plan_switcher(controller, self._switch_plan, self)
        if switcher is not None:
            layout.addWidget(switcher)
        layout.addWidget(self.tabs)
        layout.addWidget(self.buttons)
        self.decision.changed.connect(self._update_save)
        self.decision.decisions_changed.connect(self._place_implementation)
        self._place_implementation()
        self.decision.changed.connect(self._refresh)
        self.status.currentTextChanged.connect(self._update_motives)
        self.decision.changed.connect(self._update_motives)
        self.motives.changed.connect(self._update_motives)
        self.motives.changed.connect(self._refresh)
        self.scale.editTextChanged.connect(self._update_save)
        self._update_save()

        self._load()
        for widget in (self.namn, self.beteckning):
            widget.textChanged.connect(self._refresh)
        self.syfte.textChanged.connect(self._refresh)
        self.kommun.currentTextChanged.connect(self._refresh)
        self.status.currentIndexChanged.connect(self._refresh)
        self.typ.currentIndexChanged.connect(self._refresh)
        self.quality.digitaliseringsniva.currentIndexChanged.connect(self._refresh)
        self.quality.anvandbarhet.currentIndexChanged.connect(self._refresh)
        self._refresh()
        self._update_motives()
        self._fit_to_screen()

    def _fit_to_screen(self) -> None:
        """Dialogen öppnas så hög som fliken Plan kräver, men aldrig högre än skärmen (högst 90 %): är skärmen för låg
        rullar fliken, så att Spara-knappen alltid syns."""
        screen = QGuiApplication.primaryScreen()
        limit = int(screen.availableGeometry().height() * 0.9) if screen is not None else 800
        plan_scroll = self.tabs.widget(0)
        chrome = self.sizeHint().height() - plan_scroll.sizeHint().height()
        wanted = chrome + plan_scroll.widget().sizeHint().height()
        self.resize(max(self.sizeHint().width(), 700), min(wanted, limit - TITLE_ROOM))  # rubrikraden läggs till när dialogen visas

    # -- innehåll ---------------------------------------------------------------------
    def _load(self):
        values = self.controller.plan_values()
        self.kommun.set_kommun(values["kommun"])
        self.namn.setText(values["namn"] or "")
        self.beteckning.setText(values["beteckning"] or "")
        self.syfte.setPlainText(values["syfte"] or "")
        if values["status"] in cl.PLANSTATUS:
            self.status.setCurrentText(values["status"])
        if values["typ"] in cl.PLANTYP:
            self.typ.setCurrentText(values["typ"])
        self.quality.load(self.controller.quality_values())

    def values(self) -> dict:
        kommun = self.kommun.selected()
        return {
            "kommun": kommun.namn if kommun else (self.kommun.currentText().strip() or None),
            "namn": self.namn.text().strip() or None,
            "beteckning": self.beteckning.text().strip() or None,
            "syfte": self.syfte.toPlainText().strip()[:SYFTE_MAX] or None,
            "status": self.status.currentText(),
            "typ": self.typ.currentText(),
        }

    def checklist_text(self) -> str:
        """Checklistans text (båda kolumnerna), en rad per krav, avdelade med <br>."""
        return "<br>".join(part for part in (self.checklist.text(), self.checklist_right.text()) if part)

    def checklist_items(self) -> list[requirements.Requirement]:
        adoption = self.decision.adoption()
        return self.controller.requirements(self.values(), adoption.get("genomforandetid") or 0,
                                            adoption.get("datumPaborjat"),
                                            self.decision.documents, self.quality.values(), self.motives.counts(),
                                            digitising=self.digitising.isChecked())

    def _refresh(self, *_):
        length = len(self.syfte.toPlainText())
        self.syfte_count.setText(f"{length} av {SYFTE_MAX} tecken")
        self.syfte_count.setStyleSheet(theme.text_style("error") if length > SYFTE_MAX else "")
        lines = []
        by_field = {}
        requirements_now = self.checklist_items()
        for index, keys in enumerate(TAB_KEYS):  # avsnitt utan krav får ingen bock
            if self.decision.several:
                keys = (*keys, "genomforandetid") if index == 2 else [k for k in keys if k != "genomforandetid"]
            wanted = [req.ok for req in requirements_now if req.key in keys]
            self.tabs.set_done(index, bool(wanted) and all(wanted))
        for req in requirements_now:
            mark, colour = ("✔", theme.colour("good")) if req.ok else ("✘", theme.colour("error"))
            lines.append(f"<span style='color:{colour}'><b>{mark}</b></span> {esc(req.text)}")
            if req.field:
                by_field[req.field] = req.ok
        half = (len(lines) + 1) // 2
        self.checklist.setText("<br>".join(lines[:half]))
        self.checklist_right.setText("<br>".join(lines[half:]))
        for key, widget in self._required_widgets.items():
            elsewhere = key == "genomforandetid" and self.decision.index > 0  # kravet gäller det första beslutet
            mark_required(widget, not by_field.get(key, True) and not elsewhere)

    def _update_motives(self, *_) -> None:
        """Motiven krävs vid laga kraft: då markeras saknade motiv (och fliken) tills de är ifyllda."""
        required = self.status.currentText() == "laga kraft"
        if required != self.decision.laga_kraft:
            self.decision.set_laga_kraft(required)
        self.tabs.setTabText(3, "Handlingar ✘" if required and self.decision.missing_documents() else "Handlingar")
        self.motives.set_required(required)
        self.tabs.setTabText(4, "Motiv till planbestämmelser ✘" if required and self.motives.missing()
                             else "Motiv till planbestämmelser")

    def set_scale(self, value: int) -> None:
        index = self.scale.findData(value)
        if index >= 0:
            self.scale.setCurrentIndex(index)
        else:
            self.scale.setEditText(settings.scale_text(value))

    def scale_value(self):
        """Referensskalan som den är angiven, eller None om texten inte är en skala."""
        parsed = settings.parse_scale(self.scale.currentText())
        return None if parsed is None else settings.clamp_scale(parsed)

    def _place_implementation(self) -> None:
        """Har planen flera beslut står genomförandetiden vid vart och ett, på fliken Beslut."""
        self.plan_form.setRowVisible(self.decision.plan_slot, not self.decision.several)

    def _update_save(self, *_) -> None:
        """Felskrivna värden i beslutet (datum, genomförandetid) eller en felaktig skala hindrar sparande."""
        problems = self.decision.problems()
        scale_ok = self.scale_value() is not None
        self.scale_error.setText("" if scale_ok else "Ange en skala som 1:1000.")
        self.scale_error.setVisible(not scale_ok)
        self.tabs.setTabText(2, "Beslut ✘" if problems else "Beslut")
        self.buttons.button(QDialogButtonBox.StandardButton.Save).setEnabled(not problems and scale_ok)

    # -- byt aktiv plan -----------------------------------------------------------------
    def _switch_plan(self) -> None:
        """Byter till en annan laddad plan (se ``build_plan_switcher``): enklast och säkrast är att stänga
        dialogen och öppna en ny för den nyss aktiverade planen, i stället för att försöka läsa om alla flikar
        (plan, beslut, handlingar, motiv) i den befintliga – som att klicka Avbryt och öppna Planens uppgifter
        igen, för den plan man bytte till."""
        self.reject()
        QTimer.singleShot(0, lambda: PlanInfoDialog(self.controller, self.parent()).exec())

    # -- spara ------------------------------------------------------------------------
    def accept(self):
        if self.decision.problems():
            self.tabs.setCurrentIndex(2)
            return
        scale = self.scale_value()
        if scale is None:
            self.tabs.setCurrentIndex(0)
            return
        if scale != settings.reference_scale():
            settings.set_reference_scale(scale)
            restyle(self.controller.project, scale)
        self.controller.start_editing()  # hela planen, som pennan: annars går bara de ändrade tabellerna att rita i
        self.controller.set_plan_values(self.values())
        if self.digitising.isChecked() != self.controller.digitising:
            self.controller.set_digitising(self.digitising.isChecked())
        if (self.catalog_version.currentData() or "") != self.controller.catalog_version:
            self.controller.set_catalog_version(self.catalog_version.currentData() or "")
        self.controller.set_quality(self.quality.values())
        self.decision.apply()
        motives = self.motives.values()
        if motives:
            self.controller.set_motives(motives)
        super().accept()
