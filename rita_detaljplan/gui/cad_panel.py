"""QGIS Avancerad digitalisering medan planen redigeras: påslagen, med rutan för längd och vinkel vid muspekaren, men utan
att panelen syns.

QGIS kopplar funktionen till sin panel: varje gång ett ritverktyg väljs visas panelen igen om den är dold, och i vissa
versioner stängs funktionen av när panelen döljs. Panelen döljs därför inte, utan ritas inte ut: den görs till ett eget fönster
med ``WA_DontShowOnScreen``. För QGIS är den då synlig. När redigeringen slutar läggs den tillbaka, också när projektet stängs,
annars sparar QGIS den som ett löst fönster till nästa start.

Den som vill se panelen tar fram den i QGIS meny Visa → Paneler.
"""
from __future__ import annotations

from qgis.core import QgsProject
from qgis.gui import QgsAdvancedDigitizingFloater
from qgis.PyQt.QtCore import QCoreApplication, QObject, Qt, QTimer
from qgis.PyQt.QtWidgets import QAction

QGIS_CONTEXT = "QgsAdvancedDigitizingDockWidget"  # där QGIS översätter panelens texter
SHOW_FLOATER, SHOW_XY = "Show Floater", "Show XY Coordinates"  # knapparna saknar objektnamn i QGIS


class CadPanel(QObject):
    def __init__(self, iface, parent=None):
        super().__init__(parent)
        self._dock = iface.cadDockWidget()
        self._active = False  # planen redigeras
        self._concealed = False
        self._was_floating = False
        self._declined = False  # användaren har stängt av Avancerad digitalisering under redigeringen
        if self._dock is None:
            return
        self._dock.toggleViewAction().triggered.connect(self._panel_asked_for)
        action = self._enable_action()
        if action is not None:
            action.triggered.connect(self._switched_by_user)
        QgsProject.instance().aboutToBeCleared.connect(self.stop)

    def start(self) -> None:
        """Redigeringen pågår. Får anropas hur ofta som helst."""
        if self._dock is None:
            return
        if not self._active:
            self._active, self._declined = True, False
            self._show_floater()
            self._conceal()
        # Nästa varv i händelseloopen: direkt när ett ritverktyg väljs har QGIS inte hunnit bli klar med det.
        QTimer.singleShot(0, self._enable)

    def stop(self) -> None:
        """Redigeringen är slut: panelen läggs tillbaka (dold), och QGIS andra lager ritas som vanligt igen. Har användaren
        tagit fram panelen lämnas den som den är."""
        if not self._active:
            return
        self._active = False
        if self._concealed:
            self._put_back()
            self._end_session()
            self._dock.hide()

    def _enable_action(self):
        return self._dock.findChild(QAction, "mEnableAction")

    def _enable(self) -> None:
        """Slår på funktionen med QGIS egen knapp. Den är grå tills ett ritverktyg är valt."""
        if not self._active or self._declined:
            return
        action = self._enable_action()
        if action is not None and action.isEnabled() and not action.isChecked():
            action.trigger()

    def _end_session(self) -> None:
        """Annars slår QGIS på funktionen, och visar panelen, nästa gång man ritar i något annat lager. Utan ritverktyg är knappen
        grå och avstängd fast QGIS minns att funktionen är på. Ett tryck nollställer det."""
        action = self._enable_action()
        if action is None:
            return
        if action.isEnabled():
            if action.isChecked():
                action.trigger()
            return
        action.setEnabled(True)
        action.trigger()
        action.setEnabled(False)

    def _switched_by_user(self, checked: bool = False) -> None:
        if self._active:
            self._declined = not checked

    def _conceal(self) -> None:
        dock = self._dock
        self._was_floating = dock.isFloating()
        dock.hide()
        dock.setFloating(True)
        dock.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
        dock.show()
        self._concealed = True

    def _put_back(self) -> None:
        self._concealed = False
        self._dock.hide()
        self._dock.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, False)
        self._dock.setFloating(self._was_floating)

    def _panel_asked_for(self, _checked: bool = False) -> None:
        """Visa → Paneler → Avancerad digitalisering. Panelen är redan ikryssad där, så första klicket ska visa den."""
        if self._concealed:
            self._put_back()
            self._dock.show()
            QTimer.singleShot(0, self._enable)

    def _show_floater(self) -> None:
        """Rutan vid muspekaren på, och X och Y i den av: bara längd och vinkel behövs när man ritar en plan."""
        floater = self._dock.floater()
        item = QgsAdvancedDigitizingFloater.FloaterItem
        self._check(SHOW_FLOATER, True)
        floater.setActive(True)
        self._check(SHOW_XY, False)
        floater.setItemVisibility(item.XCoordinate, False)
        floater.setItemVisibility(item.YCoordinate, False)

    def _check(self, text: str, on: bool) -> None:
        """Kryssar i eller ur ett val i panelens meny, så att den visar det som gäller. Själva läget sätts också direkt på rutan,
        ifall texten har ändrats i QGIS."""
        name = QCoreApplication.translate(QGIS_CONTEXT, text)
        for action in self._dock.findChildren(QAction):
            if action.text() in (name, text) and action.isCheckable():
                if action.isChecked() != on:
                    action.trigger()
                return
