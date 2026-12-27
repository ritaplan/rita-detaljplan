"""Importrapporten: hur en importerad leverans översattes till dagens planbestämmelsekatalog, bestämmelse för bestämmelse."""
from __future__ import annotations

import csv
from pathlib import Path

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import (QApplication, QCheckBox, QDialogButtonBox, QHBoxLayout, QLabel,
                                 QPlainTextEdit, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout)

from .dialog_window import DialogWindow
from .file_choice import FileDialog as QFileDialog  # filrutan, som AI-assistenten kan besvara
from ..controller import ADMINISTRATIVE, FOLDED, KEPT, SKIPPED, TRANSLATED, TITLES, UNCHANGED, ImportSummary
from . import theme

# utfall -> (namn i rapporten, förklaring, färg)
OUTCOMES = {
    UNCHANGED: ("Fanns i dagens katalog", "Bestämmelsen finns i dagens katalog och lades in som den var.", None),
    TRANSLATED: ("Bytt mot efterträdare",
                 "Den gamla bestämmelsen har exakt en efterträdare i dagens katalog (enligt Boverkets egen hänvisning) och "
                 "fick den. Filens text och värden behölls.", "good"),
    KEPT: ("Behölls som den är",
           "Ingen entydig efterträdare finns, så bestämmelsen behölls med den gamla katalogreferensen och filens egen "
           "text. Inget gissades.", "warning"),
    ADMINISTRATIVE: ("Administrativ",
                     "Administrativa bestämmelser behölls som de är på en egen egenskapsyta och levereras tillbaka som "
                     "administrativa.", "warning"),
    FOLDED: ("Ingår i planens uppgifter",
             "Bestämmelsen står redan bland planens egna uppgifter (genomförandetiden) och lades inte som egen "
             "bestämmelse, så att den inte visas två gånger.", "good"),
    SKIPPED: ("Hoppades över", "Bestämmelsen kunde inte läggas in. Ytan skapades ändå, utan den.", "error"),
}
COLUMNS = ("Antal", "Utfall", "Yta", "Bestämmelse i filen", "Blev", "Beteckning", "Hur det gjordes")


class ImportReportDialog(DialogWindow):
    def __init__(self, summary: ImportSummary, file_name: str = "", parent=None):
        super().__init__(parent)
        self.summary = summary
        self.setWindowTitle("Importrapport")
        self.resize(1100, 680)
        self.setMinimumSize(900, 520)

        self.heading = QLabel(f"Importerade {summary.provisions} bestämmelser på {summary.areas} ytor"
                              + (f" från {file_name}." if file_name else "."))
        self.heading.setStyleSheet("font-weight: bold;")
        self.heading.setWordWrap(True)
        self.counts = QLabel(self.counts_text())
        self.counts.setWordWrap(True)
        self.coordinates = QLabel(self.coordinates_text())
        self.coordinates.setWordWrap(True)

        present = [outcome for outcome in OUTCOMES if any(line.outcome == outcome for line in summary.report)]
        self.filters: dict[str, QCheckBox] = {}
        filter_row = QHBoxLayout()
        for outcome in present:
            box = QCheckBox(OUTCOMES[outcome][0])
            box.setChecked(True)
            box.setToolTip(OUTCOMES[outcome][1])
            box.toggled.connect(self._fill)
            self.filters[outcome] = box
            filter_row.addWidget(box)
        filter_row.addStretch(1)

        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setWordWrap(True)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setStretchLastSection(True)

        self.warnings = QPlainTextEdit()
        self.warnings.setReadOnly(True)
        self.warnings.setMaximumHeight(110)
        self.warnings.setPlainText("\n".join(f"• {warning}" for warning in summary.warnings))
        self.warnings_label = QLabel("Varningar och anmärkningar")
        self.warnings_label.setVisible(bool(summary.warnings))
        self.warnings.setVisible(bool(summary.warnings))

        self.btn_copy = QPushButton("Kopiera som text")
        self.btn_copy.clicked.connect(self.copy)
        self.btn_save = QPushButton("Spara som CSV…")
        self.btn_save.clicked.connect(self.save)
        self.table.setAccessibleName("Bestämmelser")
        self.warnings.setAccessibleName("Att kontrollera")
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close.button(QDialogButtonBox.StandardButton.Close).setText("Stäng")
        close.rejected.connect(self.reject)
        buttons = QHBoxLayout()
        buttons.addWidget(self.btn_copy)
        buttons.addWidget(self.btn_save)
        buttons.addStretch(1)
        buttons.addWidget(close)

        layout = QVBoxLayout(self)
        layout.addWidget(self.heading)
        layout.addWidget(self.counts)
        layout.addWidget(self.coordinates)
        layout.addLayout(filter_row)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.warnings_label)
        layout.addWidget(self.warnings)
        layout.addLayout(buttons)
        self._fill()

    # -- innehåll ---------------------------------------------------------------------------
    def counts_text(self) -> str:
        s = self.summary
        parts = [(s.unchanged, "fanns i dagens katalog"), (s.translated, "bytta mot en efterträdare"),
                 (s.old, "behölls som de är"), (s.kept, "behölls som de står men följer inte reglerna"),
                 (s.administrative, "administrativa behölls"),
                 (s.skipped, "hoppades över")]
        text = ("Av dem: " + ", ".join(f"{count} {name}" for count, name in parts if count) + "."
                if any(count for count, _ in parts) else "")
        if s.folded:
            text += (" Dessutom gick " + (f"{s.folded} bestämmelser" if s.folded > 1 else "1 bestämmelse")
                     + " upp i planens egna uppgifter (genomförandetiden) och räknas inte med här.")
        return text.strip()

    def coordinates_text(self) -> str:
        s = self.summary
        if not s.epsg:
            return ""
        if s.epsg_from:
            names = ", ".join(f"EPSG:{code}" for code in s.epsg_from)
            return f"Koordinatsystem: geometrin i filen ({names}) räknades om till planens EPSG:{s.epsg}."
        return f"Koordinatsystem: EPSG:{s.epsg}, som i filen."

    @staticmethod
    def _values(line) -> tuple:
        """Raden som tabellens kolumner: antal, utfall, yta, bestämmelse i filen, vad den blev, beteckning, hur."""
        old = f"{line.old_code}\n{line.old_text}".strip()
        new = ("" if not line.new_code else f"{line.new_code} (samma)" if line.new_code == line.old_code
               else line.new_code)
        return (str(line.count), OUTCOMES[line.outcome][0], TITLES.get(line.table, line.table), old, new, line.label,
                line.note)

    def _sorted(self, lines) -> list:
        order = list(OUTCOMES)
        return sorted(lines, key=lambda line: (order.index(line.outcome), -line.count, line.old_code))

    def rows(self) -> list[tuple]:
        """Alla tabellens rader (oavsett filtret), för text och CSV."""
        return [self._values(line) for line in self._sorted(self.summary.report)]

    def _fill(self, *_) -> None:
        shown = self._sorted(line for line in self.summary.report
                             if self.filters.get(line.outcome) is None or self.filters[line.outcome].isChecked())
        self.table.setRowCount(len(shown))
        for row, line in enumerate(shown):
            colour = OUTCOMES[line.outcome][2]
            for column, value in enumerate(self._values(line)):
                item = QTableWidgetItem(value)
                item.setToolTip(value)
                if column == 1 and colour is not None:
                    item.setForeground(theme.brush(colour))
                align = Qt.AlignmentFlag.AlignRight if column == 0 else Qt.AlignmentFlag.AlignLeft
                item.setTextAlignment(align | Qt.AlignmentFlag.AlignTop)
                self.table.setItem(row, column, item)
        self.table.resizeColumnsToContents()
        for column, width in ((3, 280), (4, 320)):
            self.table.setColumnWidth(column, min(max(self.table.columnWidth(column), 140), width))
        self.table.resizeRowsToContents()

    def text(self) -> str:
        """Hela rapporten som text (för att klistra in i ett mail eller en handling)."""
        lines = [self.heading.text(), self.counts.text(), self.coordinates.text(), ""]
        for outcome, (name, explanation, _colour) in OUTCOMES.items():
            if any(line.outcome == outcome for line in self.summary.report):
                lines.append(f"{name}: {explanation}")
        lines.append("")
        lines.append("\t".join(COLUMNS))
        for row in self.rows():
            lines.append("\t".join(value.replace("\n", " – ") for value in row))
        if self.summary.warnings:
            lines += ["", "Varningar och anmärkningar:", *(f"- {warning}" for warning in self.summary.warnings)]
        return "\n".join(line for line in lines if line is not None).strip() + "\n"

    def copy(self) -> None:
        QApplication.clipboard().setText(self.text())

    def write_csv(self, path: str | Path) -> None:
        """Tabellen som CSV (semikolon och UTF-8 med BOM, så att svenska Excel öppnar den rätt)."""
        with open(path, "w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.writer(handle, delimiter=";")
            writer.writerow(COLUMNS)
            for row in self.rows():
                writer.writerow([value.replace("\n", " – ") for value in row])

    def save(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Spara importrapporten", "importrapport.csv", "CSV (*.csv)")
        if path:
            self.write_csv(path)
