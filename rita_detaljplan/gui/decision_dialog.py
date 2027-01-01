"""Beslut och handlingar: beslutsinformation och dokument (planbeskrivning, plankarta, underlag) som levereras till NGP
tillsammans med planen. Panelen ingår som flikar i dialogen "Planens uppgifter" (``PlanInfoDialog``). Allt är valfritt att
fylla i tills planen ska levereras (vid laga kraft krävs det, se Kontrollera planen)."""
from __future__ import annotations

import re
from typing import Optional

from qgis.PyQt.QtCore import QObject, Qt, pyqtSignal
from qgis.PyQt.QtWidgets import (QCheckBox, QComboBox, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel,
                                 QLineEdit, QListWidget, QListWidgetItem, QPushButton, QSpinBox, QVBoxLayout, QWidget)

from ..controller import PlanController
from ..core import codelists as cl
from ..core import decisions as decisions_module
from ..core import documents as documents_module
from ..core import model
from . import theme
from .amendment_notes_dialog import AmendmentNotesDialog
from .date_edit import DateLineEdit
from .dialog_window import DialogWindow
from .provision_decisions_dialog import ProvisionDecisionsDialog

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
UUID_RE = re.compile(r"^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$")
ROLE_TITLES = {"planbeskrivning": "Planbeskrivning", "beslutshandling": "Beslutshandling",
               "planeringsunderlag": "Planeringsunderlag"}
MAX_IMPLEMENTATION_MONTHS = 180  # 15 år


def _mark(edit: QLineEdit, *, missing: bool = False, invalid: bool = False) -> None:
    if invalid:
        edit.setStyleSheet(theme.invalid_style())
    elif missing:
        edit.setStyleSheet(theme.required_style())
    else:
        edit.setStyleSheet("")


def valid_date(text: str) -> bool:
    """ÅÅÅÅ-MM-DD och ett riktigt datum."""
    from datetime import date
    if not DATE_RE.match(text or ""):
        return False
    try:
        date.fromisoformat(text)
    except ValueError:
        return False
    return True


def _combo(values, blank: bool = True) -> QComboBox:
    combo = QComboBox()
    if blank:
        combo.addItem("", None)
    for value in values:
        combo.addItem(value, value)
    return combo


def _text(value) -> str:
    return "" if value is None else str(value)


class DocumentDialog(DialogWindow):
    """En handling: planbeskrivning, beslutshandling (plankarta, protokoll) eller planeringsunderlag."""

    def __init__(self, parent=None, values: Optional[dict] = None, decisions: Optional[list[dict]] = None):
        """``decisions``: planens beslut, om det är flera. Då går det att välja vilket en beslutshandling hör till."""
        super().__init__(parent)
        self.setWindowTitle("Handling")
        self.setMinimumWidth(460)
        values = values or {}
        self.roll = QComboBox()
        for role in model.DOKUMENTROLLER:
            self.roll.addItem(ROLE_TITLES[role], role)
        self.innehall = QWidget()  # innehållet är en lista: plankarta, beslutsprotokoll och/eller övrigt
        innehall_layout = QHBoxLayout(self.innehall)
        innehall_layout.setContentsMargins(0, 0, 0, 0)
        self.innehall_boxes = {}
        for name, title in (("plankarta", "Plankarta"), ("beslutsprotokoll", "Beslutsprotokoll"),
                            ("övrigt", "Övrigt (t.ex. laga kraftbevis)")):
            box = QCheckBox(title)
            self.innehall_boxes[name] = box
            innehall_layout.addWidget(box)
        innehall_layout.addStretch(1)
        self.beslut = QComboBox()
        self.beslut.addItem("Alla beslut", None)
        for number, decision in enumerate(decisions or [], 1):
            self.beslut.addItem(describe_decision(decision, number), str(decision.get("nummer") or number))
        self.huvudomrade = _combo(cl.HUVUDOMRADE)
        self.underlagstyp = _combo(cl.UNDERLAGSTYP)
        self.namn = QLineEdit()
        self.kortnamn = QLineEdit()
        self.datum = DateLineEdit()
        self.handelse = _combo(cl.RESURSHANDELSE)
        self.lank = QLineEdit()
        self.lank.setPlaceholderText("https://…")
        self.identitet = QLineEdit()
        self.identitet.setPlaceholderText("Sätts när handlingen laddats upp till NGP")
        self.specifik = QLineEdit()
        self.specifik.setPlaceholderText("t.ex. sidor eller kapitel, separerade med semikolon")
        self.error = QLabel()
        self.error.setStyleSheet(theme.text_style("error"))
        self.error.setWordWrap(True)

        form = QFormLayout()
        form.addRow("Typ av handling *", self.roll)
        form.addRow("Innehåll (beslutshandling), ett eller flera", self.innehall)
        if decisions:
            form.addRow("Hör till beslut", self.beslut)
        form.addRow("Huvudområde (underlag)", self.huvudomrade)
        form.addRow("Underlagstyp", self.underlagstyp)
        form.addRow("Namn *", self.namn)
        form.addRow("Kortnamn", self.kortnamn)
        form.addRow("Datum", self.datum)
        form.addRow("Händelse", self.handelse)
        form.addRow("Länk (https)", self.lank)
        form.addRow("Referensidentitet", self.identitet)
        form.addRow("Specifik referens", self.specifik)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText("OK")
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Avbryt")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.error)
        layout.addWidget(self.buttons)

        self._load(values)
        for widget in (self.namn, self.datum, self.lank, self.identitet):
            widget.textChanged.connect(self._validate)
        for combo in (self.roll, self.huvudomrade, self.handelse):
            combo.currentIndexChanged.connect(self._validate)
        for box in self.innehall_boxes.values():
            box.toggled.connect(self._validate)
        self.roll.currentIndexChanged.connect(self._enable_fields)
        self._enable_fields()
        self._validate()

    def _load(self, values: dict) -> None:
        several = values.get("beslut")
        if several and self.beslut.findData(several) < 0:  # handlingen hör till flera av besluten, ur en importerad plan
            self.beslut.addItem("Beslut " + _text(several).replace(";", ","), several)
        for name in documents_module.contents(values.get("innehall")):
            self.innehall_boxes[name].setChecked(True)
        for combo, key in ((self.roll, "roll"), (self.huvudomrade, "huvudomrade"),
                           (self.underlagstyp, "underlagstyp"), (self.handelse, "handelse"),
                           (self.beslut, "beslut")):
            index = combo.findData(values.get(key))
            if index >= 0:
                combo.setCurrentIndex(index)
        for edit, key in ((self.namn, "namn"), (self.kortnamn, "kortnamn"), (self.datum, "datum"),
                          (self.lank, "lank"), (self.identitet, "referensIdentitet"), (self.specifik, "specifikReferens")):
            edit.setText(_text(values.get(key))[:10] if key == "datum" else _text(values.get(key)))

    def _enable_fields(self, *_) -> None:
        role = self.roll.currentData()
        self.innehall.setEnabled(role == "beslutshandling")
        self.huvudomrade.setEnabled(role == "planeringsunderlag")
        self.underlagstyp.setEnabled(role == "planeringsunderlag")

    def problems(self) -> list[str]:
        role = self.roll.currentData()
        found = []
        if not self.namn.text().strip():
            found.append("Namn saknas.")
        if role == "beslutshandling" and not self.selected_contents():
            found.append("Ange vad beslutshandlingen innehåller (plankarta, beslutsprotokoll och/eller övrigt).")
        if role == "planeringsunderlag" and not self.huvudomrade.currentData():
            found.append("Ange huvudområde för planeringsunderlaget.")
        date, event = self.datum.text().strip(), self.handelse.currentData()
        if date and not valid_date(date):
            found.append("Datum ska anges som ÅÅÅÅ-MM-DD.")
        if bool(date) != bool(event):
            found.append("Datum och händelse hör ihop: ange båda eller ingen.")
        link = self.lank.text().strip()
        if link and not link.lower().startswith("https://"):
            found.append("Länken ska börja med https://.")
        identity = self.identitet.text().strip()
        if identity and not UUID_RE.match(identity):
            found.append("Referensidentiteten ska vara ett UUID.")
        return found

    def selected_contents(self) -> list[str]:
        return [name for name, box in self.innehall_boxes.items() if box.isChecked()]

    def _validate(self, *_) -> None:
        found = self.problems()
        self.error.setText("\n".join(found))
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(not found)

    def values(self) -> dict:
        role = self.roll.currentData()
        return {
            "roll": role,
            "innehall": documents_module.join(self.selected_contents()) if role == "beslutshandling" else None,
            "beslut": self.beslut.currentData() if role == "beslutshandling" else None,
            "huvudomrade": self.huvudomrade.currentData() if role == "planeringsunderlag" else None,
            "underlagstyp": self.underlagstyp.currentData() if role == "planeringsunderlag" else None,
            "namn": self.namn.text().strip(),
            "kortnamn": self.kortnamn.text().strip() or None,
            "datum": self.datum.text().strip() or None,
            "handelse": self.handelse.currentData() if self.datum.text().strip() else None,
            "lank": self.lank.text().strip() or None,
            "referensIdentitet": self.identitet.text().strip() or None,
            "specifikReferens": self.specifik.text().strip() or None,
        }


def describe_decision(decision: dict, number: int) -> str:
    """Beslutet på en rad: nummer, typ och när det fick laga kraft eller antogs."""
    text = f"{number}. {_text(decision.get('beslutstyp')).capitalize() or 'Beslut utan typ'}"
    for key, label in (("datumLagakraft", "laga kraft"), ("datumAntagande", "antaget")):
        if decision.get(key):
            return f"{text}, {label} {_text(decision[key])[:10]}"
    return text


def describe_document(document: dict) -> str:
    role = ROLE_TITLES.get(document.get("roll"), document.get("roll") or "")
    kind = ", ".join(documents_module.contents(document.get("innehall"))) or document.get("underlagstyp") or ""
    return f"{role}{' (' + kind + ')' if kind else ''}: {document.get('namn') or ''}"


class DecisionPanel(QObject):
    """Beslutsinformationen och handlingarna som två rutor (``decision_box``, ``documents_box``) att lägga i valfri
    dialog. ``apply()`` sparar dem i planen; ``changed`` sänds när något ändras."""

    changed = pyqtSignal()
    decisions_changed = pyqtSignal()  # ett beslut har lagts till eller tagits bort

    def __init__(self, controller: PlanController, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.decisions = controller.decisions()  # besluten som de sparas: det valda skrivs hit när man byter
        self.index = 0  # det valda beslutet
        self.provisions = controller.provision_rows()
        self._saved_links = {row["fid"]: row["beslut"] for row in self.provisions}

        self.instans = _combo(cl.KOMMUNINSTANS)
        self.beslutstyp = _combo(cl.BESLUTSTYP)
        self.diarie_kommun = QLineEdit()
        self.diarie_fullmaktige = QLineEdit()
        self.dates = {}
        for key in ("datumPaborjat", "datumAntagande", "genomforandetidStartar"):
            self.dates[key] = DateLineEdit()
        self.lagakraft = DateLineEdit(multiple=True)
        self.lagakraft.setPlaceholderText("ÅÅÅÅ-MM-DD (flera separeras med semikolon)")
        # genomförandetiden är obligatorisk och visas på fliken Plan (se PlanInfoDialog)
        self.impl_value = QSpinBox()
        self.impl_value.setRange(0, MAX_IMPLEMENTATION_MONTHS)
        self.impl_value.setSpecialValueText("ej angiven")
        self.impl_unit = QComboBox()
        self.impl_unit.addItem("år", "ar")
        self.impl_unit.addItem("månader", "manader")
        self.impl_unit.currentIndexChanged.connect(self._update_range)
        self.impl_value.setAccessibleName("Genomförandetid")
        self.impl_unit.setAccessibleName("Genomförandetidens enhet")
        self.implementation = QWidget()
        impl_layout = QHBoxLayout(self.implementation)
        impl_layout.setContentsMargins(0, 0, 0, 0)
        impl_layout.addWidget(self.impl_value)
        impl_layout.addWidget(self.impl_unit)
        impl_layout.addStretch(1)
        self.arkiv = QLineEdit()
        self.foregaende = QLineEdit()
        self.foregaende.setPlaceholderText("flera separeras med semikolon")
        self.domar = QLineEdit()
        self.domar.setPlaceholderText("flera separeras med semikolon")
        self.error = QLabel()
        self.error.setStyleSheet(theme.text_style("error"))
        self.error.setWordWrap(True)

        self.which = QComboBox()
        self.which.setAccessibleName("Beslut")
        self.btn_amend = QPushButton("Lägg till ändring")
        self.btn_amend.setToolTip("Lägger till ett beslut om ändring av detaljplanen. Det som planen innehåller nu hör till de "
                                  "tidigare besluten. Bestämmelser som du sedan lägger till eller ändrar hör till ändringen.")
        if not controller.supports_amendments():
            self.btn_amend.setEnabled(False)
            self.btn_amend.setToolTip("Planen är gjord med en äldre version av pluginet. Öppna den med Öppna i verktygsfältet, så "
                                      "uppgraderas den.")
        self.btn_drop = QPushButton("Ta bort beslutet")
        self.btn_drop.setToolTip("Tar bort det valda beslutet. Bestämmelserna ligger kvar och hör då till det första beslutet.")
        self.btn_links = QPushButton("Bestämmelser…")
        self.btn_links.setToolTip("Visa och ändra vilket beslut bestämmelserna hör till.")
        self.btn_notes = QPushButton("Borttaget och ändrat…")
        self.btn_notes.setToolTip("Visa vad den valda ändringen har tagit bort och ändrat.")
        decision_buttons, content_buttons = QHBoxLayout(), QHBoxLayout()
        for row, buttons in ((decision_buttons, (self.btn_amend, self.btn_drop)),
                             (content_buttons, (self.btn_links, self.btn_notes))):
            for button in buttons:
                row.addWidget(button)
            row.addStretch(1)
        # genomförandetiden står på fliken Plan, men vid beslutet när planen har flera: då har de var sin
        self.plan_slot, self.decision_slot = QWidget(), QWidget()
        for slot in (self.plan_slot, self.decision_slot):
            QVBoxLayout(slot).setContentsMargins(0, 0, 0, 0)

        form = QFormLayout()
        self.form = form
        form.addRow("Beslut", self.which)
        form.addRow("Beslutsinstans", self.instans)
        form.addRow("Beslutstyp", self.beslutstyp)
        form.addRow("Diarienummer kommun", self.diarie_kommun)
        form.addRow("Diarienummer fullmäktige", self.diarie_fullmaktige)
        form.addRow(f"Datum påbörjat <span style='color:{theme.colour('error')}'>*</span>", self.dates["datumPaborjat"])
        form.addRow("Datum antagande", self.dates["datumAntagande"])
        form.addRow("Datum laga kraft", self.lagakraft)
        form.addRow("Genomförandetid", self.decision_slot)
        form.addRow("Genomförandetiden startar", self.dates["genomforandetidStartar"])
        form.addRow("Arkividentitet kommun", self.arkiv)
        form.addRow("Föregående plans beteckning", self.foregaende)
        form.addRow("Berörd doms målnummer", self.domar)
        decision_hint = QLabel(f"Fält markerade med <span style='color:{theme.colour('error')}'>*</span> är obligatoriska "
                               "för leverans och gula tills de är ifyllda.")
        decision_hint.setWordWrap(True)
        theme.mute(decision_hint)
        self.decision_box = QWidget()
        box_layout = QVBoxLayout(self.decision_box)
        box_layout.addWidget(decision_hint)
        box_layout.addLayout(decision_buttons)
        box_layout.addLayout(content_buttons)
        box_layout.addLayout(form)
        box_layout.addWidget(self.error)
        box_layout.addStretch(1)

        self.documents: list[dict] = controller.documents()
        self.list = QListWidget()
        self.list.setMinimumHeight(140)
        self.list.setAccessibleName("Handlingar")
        self.btn_add = QPushButton("Lägg till…")
        self.btn_edit = QPushButton("Ändra…")
        self.btn_remove = QPushButton("Ta bort")
        buttons = QHBoxLayout()
        for button in (self.btn_add, self.btn_edit, self.btn_remove):
            buttons.addWidget(button)
        buttons.addStretch(1)
        hint = QLabel("Planbeskrivning, beslutshandlingar (plankarta, protokoll, laga kraftbevis) och "
                      "planeringsunderlag. Vid laga kraft krävs en planbeskrivning och en beslutshandling som innehåller "
                      "plankartan (ett protokoll som också innehåller plankartan räcker).")
        hint.setWordWrap(True)
        theme.mute(hint)
        self.docs_note = QLabel()
        self.docs_note.setWordWrap(True)
        self.docs_note.setStyleSheet(theme.text_style("error"))
        self.laga_kraft = False
        self.documents_box = QWidget()
        documents_layout = QVBoxLayout(self.documents_box)
        documents_layout.addWidget(hint)
        documents_layout.addWidget(self.docs_note)
        documents_layout.addWidget(self.list, 1)
        documents_layout.addLayout(buttons)

        self._load(controller.decision_values())
        self._reload_documents()
        for edit in (*self.dates.values(), self.lagakraft):
            edit.textChanged.connect(self._validate)
        self.impl_value.valueChanged.connect(self._validate)
        self.impl_unit.currentIndexChanged.connect(self._validate)
        self.btn_add.clicked.connect(self.add_document)
        self.btn_edit.clicked.connect(self.edit_document)
        self.btn_remove.clicked.connect(self.remove_document)
        self.list.itemSelectionChanged.connect(self._update_buttons)
        self.list.itemDoubleClicked.connect(lambda *_: self.edit_document())
        self.which.currentIndexChanged.connect(self._choose)
        self.btn_amend.clicked.connect(self.add_amendment)
        self.btn_drop.clicked.connect(self.drop_decision)
        self.btn_links.clicked.connect(self.choose_links)
        self.btn_notes.clicked.connect(self.show_notes)
        self._arrange()
        self._validate()
        self._update_buttons()

    # -- beslut ----------------------------------------------------------------------------
    def _choose(self, index: int) -> None:
        """Visar ett annat av planens beslut. Det som fyllts i för det förra finns kvar tills man sparar."""
        self.decisions[self.index].update(self.values())
        self.which.setItemText(self.index, describe_decision(self.decisions[self.index], self.index + 1))
        self._show(index)

    def _show(self, index: int) -> None:
        self.index = index
        self._load(self.decisions[index])
        self._validate()

    @property
    def several(self) -> bool:
        """Om planen har flera beslut, alltså har ändrats."""
        return len(self.decisions) > 1

    def _arrange(self) -> None:
        """Visar listan med beslut, och genomförandetiden på sin plats, efter hur många beslut planen har."""
        self.which.blockSignals(True)
        self.which.clear()
        for number, decision in enumerate(self.decisions, 1):
            self.which.addItem(describe_decision(decision, number))
        self.which.setCurrentIndex(self.index)
        self.which.blockSignals(False)
        self.form.setRowVisible(self.which, self.several)
        self.form.setRowVisible(self.decision_slot, self.several)
        (self.decision_slot if self.several else self.plan_slot).layout().addWidget(self.implementation)
        self.btn_drop.setVisible(self.several)
        self.btn_links.setVisible(self.several)
        self.btn_notes.setVisible(self.several)

    def add_amendment(self) -> None:
        """Lägger till ett beslut om ändring. Det som inte hör till något beslut än hör till det planen antogs med."""
        if not self.decisions:
            self.decisions.append({})
        self.decisions[self.index].update(self.values())
        if not self.several:
            self.decisions[0]["nummer"] = 1
            for row in self.provisions:
                row["beslut"] = "1"
        earlier = "; ".join(str(decision["nummer"]) for decision in self.decisions)
        for document in self.documents:  # de gamla handlingarna ska inte följa med ändringens beslut
            if document.get("roll") == "beslutshandling" and not document.get("beslut"):
                document["beslut"] = earlier
        self.decisions.append({"nummer": decisions_module.next_number(self.decisions),
                               "beslutstyp": decisions_module.AMENDMENT,
                               "instansInomKommunen": self.decisions[0].get("instansInomKommunen")})
        self._show(len(self.decisions) - 1)
        self._arrange()
        self.decisions_changed.emit()

    def drop_decision(self) -> None:
        """Tar bort det valda beslutet (inte det första). Det som hörde till det hör sedan till det första."""
        if self.index == 0:
            return
        number = self.decisions.pop(self.index)["nummer"]
        for linked in (*self.provisions, *self.documents):
            if str(number) in decisions_module.split(linked.get("beslut")):
                linked["beslut"] = decisions_module.without(linked["beslut"], number, self.decisions[0]["nummer"])
        if not self.several:
            self.decisions[0]["nummer"] = None
            for linked in (*self.provisions, *self.documents):
                linked["beslut"] = None
        self._show(min(self.index, len(self.decisions) - 1))
        self._arrange()
        self._validate()
        self.decisions_changed.emit()

    def show_notes(self) -> None:
        AmendmentNotesDialog(self.controller.amendment_notes(self.decisions[self.index]["nummer"]), self.decision_box).exec()

    def choose_links(self) -> None:
        self.decisions[self.index].update(self.values())
        choices = [(str(decision["nummer"]), describe_decision(decision, number))
                   for number, decision in enumerate(self.decisions, 1)]
        dialog = ProvisionDecisionsDialog(self.provisions, choices, self.decision_box)
        if dialog.exec():
            links = dialog.links()
            for row in self.provisions:
                row["beslut"] = links.get(row["fid"], row["beslut"])

    def adoption(self) -> dict:
        """Beslutet då planen antogs, som det är ifyllt nu: planens genomförandetid och påbörjandedatum."""
        return self.values() if self.index == 0 else self.decisions[0]

    def _load(self, values: dict) -> None:
        for combo, key in ((self.instans, "instansInomKommunen"), (self.beslutstyp, "beslutstyp")):
            combo.setCurrentIndex(max(combo.findData(values.get(key)), 0))
        self.diarie_kommun.setText(_text(values.get("diarienummerKommun")))
        self.diarie_fullmaktige.setText(_text(values.get("diarienummerFullmaktige")))
        for key, edit in self.dates.items():
            edit.setText(_text(values.get(key))[:10])
        self.lagakraft.setText("; ".join(part.strip()[:10] for part in _text(values.get("datumLagakraft")).split(";")
                                         if part.strip()))
        self._set_months(values.get("genomforandetid"))
        self.arkiv.setText(_text(values.get("arkividentitetKommun")))
        self.foregaende.setText(_text(values.get("foregaendePlansBeteckning")))
        self.domar.setText(_text(values.get("berordDomsMalnummer")))

    def problems(self) -> list[str]:
        found = []
        labels = {"datumPaborjat": "Datum påbörjat", "datumAntagande": "Datum antagande",
                  "genomforandetidStartar": "Genomförandetiden startar"}
        for key, edit in self.dates.items():
            if edit.text().strip() and not valid_date(edit.text().strip()):
                found.append(f"{labels[key]} ska anges som ÅÅÅÅ-MM-DD.")
        for part in self.lagakraft.text().split(";"):
            if part.strip() and not valid_date(part.strip()):
                found.append("Datum laga kraft ska anges som ÅÅÅÅ-MM-DD (flera separeras med semikolon).")
                break
        return found

    def _mark_fields(self) -> None:
        for key, edit in self.dates.items():
            text = edit.text().strip()
            invalid = bool(text) and not valid_date(text)
            missing = key == "datumPaborjat" and not text
            _mark(edit, missing=missing, invalid=invalid)
        lagakraft_invalid = any(part.strip() and not valid_date(part.strip())
                                for part in self.lagakraft.text().split(";"))
        _mark(self.lagakraft, invalid=lagakraft_invalid)

    def months(self) -> Optional[int]:
        """Genomförandetiden i månader (så lagras den i beslutsinformationen), eller None om den inte är angiven."""
        value = self.impl_value.value()
        if value <= 0:
            return None
        return value * 12 if self.impl_unit.currentData() == "ar" else value

    def _set_months(self, months) -> None:
        try:
            months = int(months)
        except (TypeError, ValueError):
            months = 0
        if months > 0 and months % 12 == 0:
            self.impl_unit.setCurrentIndex(self.impl_unit.findData("ar"))
            self._update_range()
            self.impl_value.setValue(months // 12)
        else:
            self.impl_unit.setCurrentIndex(self.impl_unit.findData("manader"))
            self._update_range()
            self.impl_value.setValue(max(0, min(months, MAX_IMPLEMENTATION_MONTHS)))

    def _update_range(self, *_) -> None:
        """Genomförandetiden kan högst vara 15 år (PBL 4 kap. 21 §): större värden går inte att välja."""
        self.impl_value.setMaximum(MAX_IMPLEMENTATION_MONTHS // 12 if self.impl_unit.currentData() == "ar"
                                   else MAX_IMPLEMENTATION_MONTHS)

    def _validate(self, *_) -> None:
        problems = self.problems()
        self.error.setText("\n".join(problems))
        self.which.setEnabled(not problems)  # ett felskrivet datum ska rättas där det syns
        self.btn_amend.setEnabled(not problems and self.controller.supports_amendments())
        self.btn_drop.setEnabled(self.index > 0)
        self.btn_notes.setEnabled(self.index > 0)
        self._mark_fields()
        self.changed.emit()

    def values(self) -> dict:
        def semicolons(text: str) -> Optional[str]:
            parts = [part.strip() for part in text.split(";") if part.strip()]
            return "; ".join(parts) or None

        values = {
            "instansInomKommunen": self.instans.currentData(),
            "beslutstyp": self.beslutstyp.currentData(),
            "diarienummerKommun": self.diarie_kommun.text().strip() or None,
            "diarienummerFullmaktige": self.diarie_fullmaktige.text().strip() or None,
            "datumLagakraft": semicolons(self.lagakraft.text()),
            "genomforandetid": self.months(),
            "arkividentitetKommun": self.arkiv.text().strip() or None,
            "foregaendePlansBeteckning": semicolons(self.foregaende.text()),
            "berordDomsMalnummer": semicolons(self.domar.text()),
        }
        values.update({key: edit.text().strip() or None for key, edit in self.dates.items()})
        return values

    # -- handlingar ------------------------------------------------------------------------
    def set_laga_kraft(self, laga_kraft: bool) -> None:
        """Vid laga kraft ska beslutshandlingen vara plankartan."""
        self.laga_kraft = laga_kraft
        self._update_documents_note()
        self.changed.emit()

    def missing_documents(self) -> list[str]:
        """Handlingar som saknas: planbeskrivning och en beslutshandling (vid laga kraft en som innehåller plankartan)."""
        return documents_module.missing(self.documents, self.laga_kraft)

    def _update_documents_note(self) -> None:
        missing = self.missing_documents()
        kind = "error" if self.laga_kraft else "warning"
        self.docs_note.setStyleSheet(theme.text_style(kind))
        prefix = "Saknas (krävs vid laga kraft): " if self.laga_kraft else "Krävs vid laga kraft: "
        self.docs_note.setText((prefix + " och ".join(missing) + ".") if missing else "")
        self.docs_note.setVisible(bool(missing))

    def _reload_documents(self) -> None:
        self.list.clear()
        for index, document in enumerate(self.documents):
            item = QListWidgetItem(describe_document(document))
            item.setData(Qt.ItemDataRole.UserRole, index)
            self.list.addItem(item)
        self._update_buttons()
        self._update_documents_note()
        self.changed.emit()

    def _selected(self) -> Optional[int]:
        item = self.list.currentItem()
        return None if item is None else item.data(Qt.ItemDataRole.UserRole)

    def _update_buttons(self) -> None:
        selected = self._selected() is not None
        self.btn_edit.setEnabled(selected)
        self.btn_remove.setEnabled(selected)

    def _choices(self) -> Optional[list[dict]]:
        return self.decisions if self.several else None

    def add_document(self) -> None:
        dialog = DocumentDialog(self.documents_box, decisions=self._choices())
        if dialog.exec():
            self.documents.append(dialog.values())
            self._reload_documents()
            self.list.setCurrentRow(self.list.count() - 1)

    def edit_document(self) -> None:
        index = self._selected()
        if index is None:
            return
        dialog = DocumentDialog(self.documents_box, self.documents[index], self._choices())
        if dialog.exec():
            self.documents[index] = {**self.documents[index], **dialog.values()}
            self._reload_documents()
            self.list.setCurrentRow(index)

    def remove_document(self) -> None:
        index = self._selected()
        if index is not None:
            del self.documents[index]
            self._reload_documents()

    def apply(self) -> None:
        """Sparar beslutsinformationen och handlingarna i planen (redigeringsbufferten)."""
        links = {row["fid"]: row["beslut"] for row in self.provisions if row["beslut"] != self._saved_links[row["fid"]]}
        if self.several or links or len(self.controller.decisions()) > 1:
            self.decisions[self.index].update(self.values())
            self.controller.set_decisions(self.decisions, links)
        else:
            self.controller.set_decision(self.values())
        self.controller.set_documents(self.documents)
