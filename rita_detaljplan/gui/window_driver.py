"""Läser och styr Rita Detaljplans egna fönster åt AI-assistenten, utan mus och skärmbild.

Fönstret beskrivs som text: flikar, texter och numrerade kontroller. Ändringarna görs i samma kontroller som användaren ser,
och följer samma regler: en grå knapp går inte att trycka på. Bara pluginets egna fönster nås, aldrig QGIS eller andra
tilläggs. Lösenord läses inte och skrivs inte, och det som inte går att ta tillbaka lämnas åt användaren (``_users_own``)."""
from __future__ import annotations

import re
from html import unescape
from typing import Optional

from qgis.PyQt import sip
from qgis.PyQt.QtCore import QDate, QItemSelectionModel, QPoint, Qt
from qgis.PyQt.QtGui import QAction
from qgis.PyQt.QtWidgets import (QAbstractButton, QAbstractItemView, QAbstractSpinBox, QApplication, QCheckBox, QComboBox,
                                 QDateEdit, QDialogButtonBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QHeaderView,
                                 QInputDialog, QLabel, QLineEdit, QListView, QMessageBox, QPlainTextEdit, QProgressBar, QRadioButton, QSplitter,
                                 QTabBar, QTextEdit, QToolButton, QWidget)

from .dialog_window import CLOSE, TitleBar

PACKAGE = __name__.split(".")[0]
OWN = "ritaDetaljplan"  # egenskap på en meddelanderuta som hör till QGIS huvudfönster men är pluginets
USER_ONLY = "baraAnvandaren"  # egenskap på en kontroll som AI:n inte får röra
# frågor som skyddar någon annans arbete, eller något som inte går att ta tillbaka
USER_QUESTIONS = ("Bryt lås", "Bryt låset", "Bryt skrivskydd", "Ta bort plan", "Kasta utcheckningen")
USER_WINDOWS = ("SettingsDialog",)  # adresser och nycklar till Lantmäteriet
MAX_TEXTS, MAX_TEXT, MAX_CONTROLS, MAX_ROWS, MAX_CHOICES, MAX_VALUE = 60, 400, 150, 50, 30, 3000
FIELDS = (QLineEdit, QComboBox, QAbstractButton, QPlainTextEdit, QTextEdit, QAbstractItemView, QAbstractSpinBox)
CHROME = ("qt_toolbar_ext_button", CLOSE)  # fönstrens egna knappar, som inte hör till innehållet
INNER = (QComboBox, QAbstractSpinBox, QTabBar, QAbstractItemView, QLineEdit)  # deras delar är inga egna kontroller


class DriverError(RuntimeError):
    """Det gick inte. Texten går till AI:n."""


def text_of(html: str) -> str:
    text = re.sub(r"<(style|script).*?</\1>", "", html or "", flags=re.S | re.I)
    text = re.sub(r"<br\s*/?>|</p>|</li>|</div>", "\n", text) if "<" in text else text
    text = unescape(re.sub(r"</?[a-zA-Z][^<>]*>", "", text))
    return re.sub(r"[ \t]+", " ", text).strip()


def _ours(widget: QWidget) -> bool:
    return type(widget).__module__.split(".")[0] == PACKAGE or bool(widget.property(OWN))


def _own(window: QWidget) -> bool:
    """Är fönstret pluginets? En fråga hör till fönstret den ställs från. Andra QGIS-fönster gör inte det, även om de öppnats
    från ett av pluginets: de kan till exempel visa inloggningar."""
    if _ours(window):
        return True
    parent = window.parentWidget() if isinstance(window, (QMessageBox, QInputDialog)) else None
    while parent is not None:
        if _ours(parent):
            return True
        parent = parent.parentWidget()
    return False


def ours(window: QWidget) -> QWidget:
    """Märker en fråga som ligger över QGIS huvudfönster som pluginets."""
    window.setProperty(OWN, True)
    return window


def users_choice(*controls) -> None:
    """Kontroller som bara användaren får röra."""
    for control in controls:
        control.setProperty(USER_ONLY, True)


def _is_card(widget: QWidget) -> bool:
    """Korten i Tagga planbeskrivning: rutor som går att klicka på."""
    return getattr(widget, "_clickable", False) is True and hasattr(widget, "clicked")


def _secret(widget: QWidget) -> bool:
    return isinstance(widget, QLineEdit) and widget.echoMode() != QLineEdit.EchoMode.Normal


class WindowDriver:
    Error = DriverError

    def __init__(self, extra=lambda: []):
        self._extra = extra  # paneler i QGIS huvudfönster som också är pluginets
        self._window: Optional[QWidget] = None
        self._controls: dict[str, object] = {}

    # -- vilket fönster ---------------------------------------------------------------------------
    @staticmethod
    def blocking() -> Optional[QWidget]:
        """Dialogrutan som låser resten av QGIS, om en är öppen."""
        return QApplication.activeModalWidget()

    def windows(self) -> list[QWidget]:
        modal = self.blocking()
        if modal is not None:
            return [modal] if _own(modal) and not isinstance(modal, QFileDialog) else []
        found = [w for w in QApplication.topLevelWidgets()
                 if w.isWindow() and w.isVisible() and w.windowTitle() and type(w).__module__.split(".")[0] == PACKAGE]
        return found + [w for w in self._extra() if w is not None and w.isVisible()]

    def _pick(self, title: str = "") -> QWidget:
        modal = self.blocking()
        found = self.windows()
        if modal is not None and not found:
            if isinstance(modal, QFileDialog):
                raise DriverError("En filruta är öppen i QGIS. Användaren väljer filen, eller stänger rutan så att du kan ange fil.")
            raise DriverError(f"Fönstret {modal.windowTitle()} hör inte till Rita Detaljplan. Be användaren svara i det.")
        if title:
            found = [w for w in found if title.lower() in self.title(w).lower()]
        if not found:
            raise DriverError("Inget sådant fönster är öppet. Öppna det med oppna_fonster.")
        active = QApplication.activeWindow()
        return active if active in found else found[-1]

    @staticmethod
    def title(window: QWidget) -> str:
        return text_of(window.windowTitle()) or window.accessibleName() or type(window).__name__

    # -- läsa ---------------------------------------------------------------------------------------
    def read(self, title: str = "", rows_of: str = "", first: int = 1) -> str:
        """Fönstret som text. ``rows_of`` och ``first``: fortsätt en lång lista från den raden."""
        if rows_of:
            view = self._find(rows_of)
            if not isinstance(view, QAbstractItemView):
                raise DriverError(f"{rows_of} är ingen lista.")
            return "\n".join(self._rows(view, max(first, 1))) or "Inga fler rader."
        window = self._window = self._pick(title)
        self._controls = {}
        others = [self.title(w) for w in self.windows() if w is not window]
        lines = [f"Fönster: {self.title(window)}" + (f" (också öppna: {', '.join(others)})" if others else "")]
        for tabs in window.findChildren(QTabBar):
            if tabs.isVisibleTo(window) and tabs.count():
                names = [text_of(tabs.tabText(i)) + (" (vald)" if i == tabs.currentIndex() else "") for i in range(tabs.count())]
                lines.append("Flikar: " + ", ".join(names))
        widgets = [w for w in window.findChildren(QWidget) if w.isVisibleTo(window) and w is not window]
        cards = [w for w in widgets if _is_card(w)]
        fields = [w for w in widgets if isinstance(w, FIELDS) and not isinstance(w, QHeaderView)
                  and not isinstance(w.parentWidget(), INNER) and w.objectName() not in CHROME]
        inside = {label for card in cards for label in card.findChildren(QLabel)}
        labels = [w for w in widgets if isinstance(w, QLabel) and w not in inside and text_of(w.text())
                  and not isinstance(w.parentWidget(), TitleBar)]
        used: set = set()
        body = []
        for widget in sorted(fields + self._shown_cards(cards), key=lambda w: self._place(w, window)):
            body.append((widget, self._card(widget) if _is_card(widget) else self._line(widget, window, used)))
        texts = [(w, f"text: {self._short(text_of(w.text()), MAX_TEXT)}") for w in labels if w not in used]
        texts += [(w, f"grupp: {text_of(w.title())}") for w in window.findChildren(QGroupBox) if w.isVisibleTo(window) and w.title()]
        for widget in window.findChildren(QProgressBar):
            if widget.isVisibleTo(window):
                texts.append((widget, f"förlopp: {widget.value()} av {widget.maximum()}"))
        everything = sorted(texts[:MAX_TEXTS] + body[:MAX_CONTROLS], key=lambda pair: self._place(pair[0], window))
        lines += [line for _, line in everything]
        if len(body) > MAX_CONTROLS or len(texts) > MAX_TEXTS:
            lines.append("(Fönstret har mer än det som visas här.)")
        if isinstance(window, QMessageBox) and window.informativeText() and text_of(window.informativeText()) not in "\n".join(lines):
            lines.append(f"text: {text_of(window.informativeText())}")
        return "\n".join(lines)

    def _card(self, card: QWidget) -> str:
        marked = getattr(card, "_selected", False)
        text = " / ".join(filter(None, (text_of(w.text()) for w in card.findChildren(QLabel) if w.isVisibleTo(card))))
        return f"{self._number(card)} | kort{' (valt)' if marked else ''} | {self._short(text, MAX_VALUE if marked else 160)}"

    @staticmethod
    def _shown_cards(cards: list) -> list:
        """Avsnitten i en planbeskrivning finns också i en lista: av dem visas bara det valda."""
        return [c for c in cards if type(c).__name__ != "SectionCard" or getattr(c, "_selected", False)]

    @staticmethod
    def _short(text: str, limit: int) -> str:
        text = re.sub(r"\s*\n\s*", " / ", text)
        return text if len(text) <= limit else text[:limit] + "…"

    @staticmethod
    def _place(widget: QWidget, window: QWidget) -> tuple:
        """Uppifrån och ned, men en panel i taget där fönstret är delat i paneler sida vid sida."""
        point = widget.mapTo(window, QPoint(0, 0))
        for splitter in window.findChildren(QSplitter):
            for i in range(splitter.count()):
                if splitter.widget(i).isAncestorOf(widget):
                    return splitter.mapTo(window, QPoint(0, 0)).y() // 8, i, point.y() // 8, point.x()
        return point.y() // 8, -1, 0, point.x()

    def _number(self, control) -> str:
        key = f"k{len(self._controls) + 1}"
        self._controls[key] = control
        return key

    def _line(self, widget: QWidget, window: QWidget, used: set) -> str:
        name = self.name(widget, used)
        state = "" if widget.isEnabled() else " | grå" + (f": {text_of(widget.toolTip())[:160]}" if widget.toolTip() else "")
        if self._users_own(widget):
            state += " | bara användaren"
        text = f"{self._number(widget)} | {self._kind(widget)} | {name}{self._value(widget)}{state}"
        menu = widget.menu() if hasattr(widget, "menu") and callable(widget.menu) else None
        if menu is not None:
            for action in menu.actions():
                if not action.isSeparator() and action.text():
                    text += f"\n{self._number(action)} | menyval i {name} | {text_of(action.text())}" + ("" if action.isEnabled() else " | grå")
        if isinstance(widget, QAbstractItemView):
            text += "".join(f"\n    {row}" for row in self._rows(widget, 1))
        return text

    @staticmethod
    def _kind(widget: QWidget) -> str:
        for cls, kind in ((QRadioButton, "val"), (QCheckBox, "kryssruta"), (QAbstractButton, "knapp"), (QComboBox, "lista att välja i"),
                          (QAbstractItemView, "rader"), (QAbstractSpinBox, "tal"), (QLineEdit, "fält")):
            if isinstance(widget, cls):
                return "datum" if isinstance(widget, QDateEdit) else kind
        return "textruta"

    @staticmethod
    def name(widget: QWidget, used: Optional[set] = None) -> str:
        """Kontrollens namn: det den heter för en skärmläsare, annars texten som hör till den i fönstret."""
        used = used if used is not None else set()
        if isinstance(widget, QAbstractButton) and text_of(widget.text()):
            return text_of(widget.text()).replace("&", "")
        if widget.accessibleName():
            return text_of(widget.accessibleName())
        for label in widget.window().findChildren(QLabel):
            if label.buddy() is widget:
                used.add(label)
                return text_of(label.text())
        child, parent = widget, widget.parentWidget()
        while parent is not None and not child.isWindow():
            for form in parent.findChildren(QFormLayout) + ([parent.layout()] if isinstance(parent.layout(), QFormLayout) else []):
                label = form.labelForField(child)
                if label is None:  # fältet ligger i en rad med fler
                    label = next((form.labelForField(form.itemAt(i).layout()) for i in range(form.count())
                                  if form.itemAt(i).layout() is not None and form.itemAt(i).layout().indexOf(child) >= 0), None)
                if isinstance(label, QLabel):
                    used.add(label)
                    return text_of(label.text())
            child, parent = parent, parent.parentWidget()
        for row in widget.parentWidget().findChildren(QHBoxLayout) if widget.parentWidget() is not None else []:
            place = row.indexOf(widget)
            label = row.itemAt(place - 1).widget() if place > 0 else None
            if isinstance(label, QLabel) and text_of(label.text()):  # texten till vänster på samma rad
                used.add(label)
                return text_of(label.text())
        hint = widget.placeholderText() if hasattr(widget, "placeholderText") else ""
        return text_of(hint or widget.toolTip()) or "(utan namn)"

    def _value(self, widget: QWidget) -> str:
        if _secret(widget):
            return " | lösenord, visas inte"
        if isinstance(widget, (QCheckBox, QRadioButton)) or (isinstance(widget, QAbstractButton) and widget.isCheckable()):
            return " | " + ("ja" if widget.isChecked() else "nej")
        if isinstance(widget, QAbstractButton):
            return ""
        if isinstance(widget, QComboBox):
            choices = [text_of(widget.itemText(i)) for i in range(widget.count())]
            shown = "; ".join(choices[:MAX_CHOICES]) + (f"; … ({len(choices)} val)" if len(choices) > MAX_CHOICES else "")
            return f" | \"{text_of(widget.currentText())}\" | val: {shown}"
        if isinstance(widget, QAbstractSpinBox):
            return f" | \"{widget.text()}\""
        if isinstance(widget, QLineEdit):
            return f" | \"{self._short(widget.text(), MAX_VALUE)}\""
        if isinstance(widget, (QPlainTextEdit, QTextEdit)):
            return f" | \"{self._short(widget.toPlainText(), MAX_VALUE)}\"" + (" | går inte att ändra" if widget.isReadOnly() else "")
        return ""

    def _rows(self, view: QAbstractItemView, first: int) -> list[str]:
        model = view.model()
        if model is None:
            return []
        root, marked = view.rootIndex(), view.selectionModel()
        total, columns = model.rowCount(root), 1 if isinstance(view, QListView) else model.columnCount(root)
        lines = []
        heads = [str(model.headerData(c, Qt.Orientation.Horizontal) or "") for c in range(columns)]
        if columns > 1 and first == 1:
            lines.append("kolumner: " + " ; ".join(heads))
        for row in range(first - 1, min(total, first - 1 + MAX_ROWS)):
            if hasattr(view, "isRowHidden") and self._hidden(view, row, root):
                continue
            cells = [model.index(row, c, root) for c in range(columns)]
            text = " ; ".join(self._short(text_of(str(cell.data() or "")), 200) for cell in cells)
            state = " (vald)" if marked is not None and any(marked.isSelected(c) for c in cells) else ""
            if cells and self._checkable(cells[0]):
                state += " (ikryssad)" if self._checked(cells[0]) else " (inte ikryssad)"
            lines.append(f"rad {row + 1}{state}: {text}")
        if total > first - 1 + MAX_ROWS:
            lines.append(f"({total} rader: läs fler med rader_i och fran_rad)")
        return lines

    @staticmethod
    def _hidden(view, row: int, root) -> bool:
        try:
            return view.isRowHidden(row)
        except TypeError:  # trädvyer vill ha föräldern också
            return view.isRowHidden(row, root)

    @staticmethod
    def _checkable(index) -> bool:
        """En rad med kryssruta. Vanliga rader har också flaggan, men inget läge."""
        return bool(index.flags() & Qt.ItemFlag.ItemIsUserCheckable) and index.data(Qt.ItemDataRole.CheckStateRole) is not None

    @staticmethod
    def _checked(index) -> bool:
        return Qt.CheckState(index.data(Qt.ItemDataRole.CheckStateRole)) == Qt.CheckState.Checked

    # -- vad som är användarens ------------------------------------------------------------------------
    def _users_own(self, control) -> bool:
        if isinstance(control, QAction):
            return bool(control.property(USER_ONLY))
        if control.property(USER_ONLY) or _secret(control):
            return True
        window = control.window()
        cancel = False
        if isinstance(control, QAbstractButton):
            box = control.parentWidget()
            role = box.buttonRole(control) if isinstance(box, QDialogButtonBox) else None
            if isinstance(window, QMessageBox):
                role = window.buttonRole(control)
                if role == QMessageBox.ButtonRole.DestructiveRole:
                    return True
                cancel = role in (QMessageBox.ButtonRole.RejectRole, QMessageBox.ButtonRole.NoRole)
            elif role is not None:
                cancel = role == QDialogButtonBox.ButtonRole.RejectRole
        if cancel:
            return False
        return type(window).__name__ in USER_WINDOWS or (isinstance(window, QMessageBox) and window.windowTitle() in USER_QUESTIONS)

    def _find(self, key: str):
        control = self._controls.get(key.strip())
        if control is None:
            raise DriverError(f"{key} finns inte. Läs fönstret med las_fonster.")
        if self._window is None or sip.isdeleted(self._window) or sip.isdeleted(control) or self._window not in self.windows():
            raise DriverError("Fönstret har stängts eller ändrats. Läs det igen med las_fonster.")
        return control

    def _usable(self, key: str):
        control = self._find(key)
        if self._users_own(control):
            raise DriverError(f"{key} är något användaren gör själv. Be användaren göra det.")
        if not control.isEnabled():
            tip = text_of(control.toolTip())
            raise DriverError(f"{key} är grå just nu." + (f" {tip}" if tip else ""))
        if isinstance(control, QWidget) and not control.isVisibleTo(self._window):
            raise DriverError(f"{key} syns inte längre. Läs fönstret igen.")
        return control

    # -- styra -----------------------------------------------------------------------------------------
    def choose_tab(self, name: str) -> str:
        window = self._window if self._window is not None and not sip.isdeleted(self._window) and self._window in self.windows() \
            else self._pick()
        for tabs in window.findChildren(QTabBar):
            for i in range(tabs.count()):
                if text_of(tabs.tabText(i)).lower() == name.strip().lower() and tabs.isVisibleTo(window):
                    if not tabs.isTabEnabled(i):
                        raise DriverError(f"Fliken {name} är grå just nu.")
                    tabs.setCurrentIndex(i)
                    return text_of(tabs.tabText(i))
        raise DriverError(f"Fliken {name} finns inte i fönstret.")

    def fill(self, key: str, value: str) -> str:
        """Fyller i ett fält, väljer i en lista eller markerar rader. Returnerar fältets namn."""
        control = self._usable(key)
        if isinstance(control, QAction) or _is_card(control):
            raise DriverError(f"{key} går inte att fylla i. Använd tryck.")
        name = self.name(control)
        if isinstance(control, QAbstractButton):
            self._check(control, key, value)
        elif isinstance(control, QComboBox):
            self._choose(control, name, value)
        elif isinstance(control, QAbstractItemView):
            self._mark(control, name, value)
        elif isinstance(control, QAbstractSpinBox):
            self._number_in(control, name, value)
        elif control.isReadOnly():
            raise DriverError(f"{name} går inte att ändra.")
        elif isinstance(control, QLineEdit):
            if len(value) > control.maxLength():
                raise DriverError(f"{name} får vara högst {control.maxLength()} tecken.")
            before = control.text()
            control.setText(value)
            if not control.hasAcceptableInput() and value:
                control.setText(before)
                raise DriverError(f"{name} kan inte vara \"{value}\".")
            control.textEdited.emit(control.text())
            control.editingFinished.emit()
        else:
            control.setPlainText(value)
        return name

    @staticmethod
    def _check(button: QAbstractButton, key: str, value: str) -> None:
        if not button.isCheckable() or value.lower() not in ("ja", "nej"):
            raise DriverError(f"{key} kan bara vara ja eller nej." if button.isCheckable() else f"{key} är en knapp. Använd tryck.")
        wanted = value.lower() == "ja"
        if isinstance(button, QRadioButton) and not wanted:
            raise DriverError("Välj det alternativ som ska gälla i stället.")
        if button.isChecked() != wanted:
            button.click()

    @staticmethod
    def _choose(combo: QComboBox, name: str, value: str) -> None:
        wanted = value.strip().lower()
        texts = [text_of(combo.itemText(i)).lower() for i in range(combo.count())]
        open_ = [i for i in range(combo.count())  # rubriker i listan går inte att välja
                 if combo.model().index(i, combo.modelColumn()).flags() & Qt.ItemFlag.ItemIsEnabled]
        near = [i for i in open_ if texts[i] == wanted] or [i for i in open_ if wanted and wanted in texts[i]]
        if len(near) == 1 or (near and texts[near[0]] == wanted):
            combo.setCurrentIndex(near[0])
            combo.activated.emit(near[0])
        elif combo.isEditable() and not near:
            combo.setEditText(value)
            combo.lineEdit().editingFinished.emit()
        else:
            some = [combo.itemText(i) for i in (near or open_)][:MAX_CHOICES]
            raise DriverError(f"{name}: välj ett av {', '.join(map(text_of, some))}.")

    @staticmethod
    def _number_in(spin: QAbstractSpinBox, name: str, value: str) -> None:
        if isinstance(spin, QDateEdit):
            date = QDate.fromString(value.strip(), "yyyy-MM-dd")
            if not date.isValid():
                raise DriverError(f"{name} ska vara ett datum, ÅÅÅÅ-MM-DD.")
            spin.setDate(date)
            return
        try:
            number = float(value.replace(",", ".").replace("\u00a0", "").strip())
        except ValueError:
            raise DriverError(f"{name} ska vara ett tal.") from None
        if not hasattr(spin, "minimum") or not spin.minimum() <= number <= spin.maximum():
            raise DriverError(f"{name} går inte att sätta till {value}.")
        spin.setValue(type(spin.value())(number))
        spin.editingFinished.emit()

    def _mark(self, view: QAbstractItemView, name: str, value: str) -> None:
        model, root, column = view.model(), view.rootIndex(), 0
        try:
            rows = [int(part) - 1 for part in value.replace("rad", "").split(",") if part.strip()]
        except ValueError:
            raise DriverError(f"{name}: ange radernas nummer, till exempel \"2\" eller \"1,3\".") from None
        cells = [model.index(row, column, root) for row in rows]
        if any(row < 0 or not cell.isValid() for row, cell in zip(rows, cells)):
            raise DriverError(f"{name} har {model.rowCount(root)} rader.")
        if any(not cell.flags() & Qt.ItemFlag.ItemIsEnabled for cell in cells):
            raise DriverError(f"{name}: en av raderna går inte att välja.")
        every = [model.index(row, column, root) for row in range(model.rowCount(root))]
        if any(self._checkable(cell) for cell in every):
            for row, cell in enumerate(every):
                if self._checkable(cell) and self._checked(cell) != (row in rows):
                    model.setData(cell, Qt.CheckState.Checked if row in rows else Qt.CheckState.Unchecked, Qt.ItemDataRole.CheckStateRole)
            return
        if len(rows) > 1 and view.selectionMode() == QAbstractItemView.SelectionMode.SingleSelection:
            raise DriverError(f"I {name} går det bara att välja en rad.")
        choice = view.selectionModel()
        flags = QItemSelectionModel.SelectionFlag
        if choice is None:
            raise DriverError(f"{name} går inte att välja i.")
        choice.clearSelection()
        for cell in cells:
            choice.select(cell, flags.Select | flags.Rows)
        if cells:
            choice.setCurrentIndex(cells[-1], flags.NoUpdate)
            view.scrollTo(cells[-1])
        if len(cells) == 1:
            view.clicked.emit(cells[0])  # några listor gör något först vid ett klick

    def button(self, key: str) -> tuple:
        """(namn, funktion som trycker). Trycket görs för sig: det kan öppna ett nytt fönster som väntar på svar."""
        control = self._usable(key)
        if isinstance(control, QAction):
            return text_of(control.text()), control.trigger
        if _is_card(control):
            return "kortet", control.clicked.emit
        if not isinstance(control, QAbstractButton):
            raise DriverError(f"{key} är ingen knapp. Använd falt.")
        if isinstance(control, QToolButton) and control.menu() is not None and \
                control.popupMode() == QToolButton.ToolButtonPopupMode.InstantPopup:
            raise DriverError(f"{key} öppnar en meny. Tryck på ett av menyvalen i stället.")
        return self.name(control), control.click
