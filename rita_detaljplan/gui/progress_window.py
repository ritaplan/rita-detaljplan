"""Fönstret som visar hur långt ett moment har kommit, med Avbryt där det är säkert (se ``core.progress``).

Filen är gemensam för Rita Detaljplan och Rita Översiktsplan."""
from __future__ import annotations

import time
from contextlib import contextmanager
from typing import Optional

from qgis.PyQt.QtCore import QEventLoop, Qt
from qgis.PyQt.QtWidgets import QApplication, QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout

from ..core import progress
from . import theme
from .dialog_window import DialogWindow

DELAY = 0.4  # sekunder: ett moment som är klart innan dess visar inget fönster
PAUSE = 0.05  # så ofta ritas fönstret om som mest
STEPS = 1000


class ProgressWindow(DialogWindow):
    RESIZABLE = CLOSABLE = False

    def __init__(self, title: str, cancellable: bool, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setWindowModality(Qt.WindowModality.ApplicationModal)
        self.setFixedWidth(440)
        self._cancel = False
        self._started = self._drawn = time.monotonic()
        self._waiting = False
        self.heading, self.text = QLabel(), QLabel(title + " …")
        for label in (self.heading, self.text):
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setWordWrap(True)
        self.heading.hide()
        theme.mute(self.text)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(8)
        self.bar.setRange(0, 0)
        self.bar.setAccessibleName("Förlopp")
        self.cancel_button = QPushButton("Avbryt")
        self.cancel_button.setAutoDefault(False)
        self.cancel_button.setVisible(cancellable)
        self.cancel_button.clicked.connect(self.reject)
        self._cancellable = cancellable
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(self.cancel_button)
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.addWidget(self.heading)
        layout.addWidget(self.text)
        layout.addWidget(self.bar)
        layout.addLayout(row)

    # -- core.progress ------------------------------------------------------------------
    def wants_to_cancel(self) -> bool:
        return self._cancel

    def show(self, heading: str, text: str, share: Optional[float], now: bool, locked: bool) -> None:  # noqa: A003
        if heading:
            self.heading.setText(heading)
            self.heading.show()
        if text and not self._cancel:
            self.text.setText(text)
        if share is None:
            self.bar.setRange(0, 0)
        else:
            self.bar.setRange(0, STEPS)
            self.bar.setValue(round(STEPS * min(max(share, 0.0), 1.0)))
        self.cancel_button.setEnabled(not locked and not self._cancel)
        moment = time.monotonic()
        if not self.isVisible():
            if not now and (locked or moment - self._started < DELAY):
                return
            super().show()
            self._wait_cursor(not self._cancellable)
        elif not now and moment - self._drawn < PAUSE:
            return
        self._drawn = moment
        if locked and not now:
            self.repaint()  # inget annat i QGIS får köras medan planens lager byter plats
        else:
            flags = QEventLoop.ProcessEventsFlag
            QApplication.processEvents(flags.ExcludeUserInputEvents if locked or not self._cancellable else flags.AllEvents)

    # -- fönstret -----------------------------------------------------------------------
    def reject(self) -> None:
        """Avbryt eller Esc. Fönstret ligger kvar tills momentet har städat efter sig."""
        if not self._cancellable or self._cancel:
            return
        self._cancel = True
        self.text.setText("Avbryter …")
        self.cancel_button.setEnabled(False)

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt-namn
        self.reject()
        event.ignore()

    def _wait_cursor(self, on: bool) -> None:
        if on and not self._waiting:
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        elif not on and self._waiting:
            QApplication.restoreOverrideCursor()
        self._waiting = on

    def start(self) -> None:
        self._wait_cursor(True)  # tills fönstret visas

    def finish(self) -> None:
        self._wait_cursor(False)
        self.hide()
        self.deleteLater()


@contextmanager
def busy(parent, title: str, cancellable: bool = False):
    """Visar förloppet för det som görs i ``with``-blocket. ``progress.Cancelled`` kastas vidare till den som anropar."""
    if progress.active():  # ett moment i ett annat: det yttre fönstret visar båda
        yield
        return
    window = ProgressWindow(title, cancellable, parent)
    window.start()
    try:
        with progress.listen(window):
            yield
    finally:
        window.finish()
