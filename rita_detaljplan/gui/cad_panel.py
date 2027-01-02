"""QGIS Avancerad digitalisering medan planen redigeras: påslagen, med vår egen ruta för mått vid muspekaren (se
measure_box.py), men utan att panelen syns.

QGIS kopplar funktionen till sin panel: varje gång ett ritverktyg väljs visas panelen igen om den är dold, och i vissa
versioner stängs funktionen av när panelen döljs. Panelen döljs därför inte, utan ritas inte ut: den görs till ett eget fönster
med ``WA_DontShowOnScreen``. För QGIS är den då synlig. När redigeringen slutar läggs den tillbaka, också när projektet stängs,
annars sparar QGIS den som ett löst fönster till nästa start.

Den som vill se panelen tar fram den i QGIS meny Visa → Paneler.
"""
from __future__ import annotations

from qgis.core import QgsProject
from qgis.PyQt.QtCore import QCoreApplication, QObject, Qt, QTimer
from qgis.PyQt import sip
from qgis.PyQt.QtWidgets import QAction

from .measure_box import MeasureBox

QGIS_CONTEXT = "QgsAdvancedDigitizingDockWidget"  # där QGIS översätter panelens texter
SHOW_FLOATER = "Show Floater"  # QGIS egen ruta vid muspekaren. Knappen saknar objektnamn i QGIS


class CadPanel(QObject):
    def __init__(self, iface, parent=None, shape=lambda: None):
        super().__init__(parent)
        self._dock = iface.cadDockWidget()
        self._floater_was_on = False
        self._active = False  # planen redigeras
        self._concealed = False
        self._was_floating = False
        self._declined = False  # användaren har stängt av Avancerad digitalisering under redigeringen
        if self._dock is None:
            return
        self.box = box = MeasureBox(iface.mapCanvas(), self._dock, shape)

        def remove_box():
            if not sip.isdeleted(box):
                sip.delete(box)  # inte deleteLater, se PlanToolBar och raden med ritverktyg. Qt tar bort händelsefiltren själv.

        # Tillsammans med verktygsfältet, innan Qt börjar ta bort det som ligger i det. Kartan får inte vara med här: är det den
        # sista referensen till den rivs hela kartan mitt i verktygsfältets uppstädning, och QGIS kraschar.
        (parent if parent is not None else self).destroyed.connect(remove_box)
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
            self._floater_was_on = self._dock.floater().active()
            self._set_floater(False)
            self._conceal()
            self.box.set_active(True)
        # Nästa varv i händelseloopen: direkt när ett ritverktyg väljs har QGIS inte hunnit bli klar med det.
        QTimer.singleShot(0, self._enable)

    def stop(self) -> None:
        """Redigeringen är slut: panelen läggs tillbaka (dold), och QGIS andra lager ritas som vanligt igen. Har användaren
        tagit fram panelen lämnas den som den är."""
        if not self._active:
            return
        self._active = False
        self.box.set_active(False)
        if self._floater_was_on:
            self._set_floater(True)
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

    def _set_floater(self, on: bool) -> None:
        """QGIS egen ruta vid muspekaren. Den är av medan vår visas och läggs sedan tillbaka som användaren hade den. Slår man på
        den under redigeringen visas den i stället för vår."""
        self._check(SHOW_FLOATER, on)
        self._dock.floater().setActive(on)

    def _check(self, text: str, on: bool) -> None:
        """Kryssar i eller ur ett val i panelens meny, så att den visar det som gäller. Själva läget sätts också direkt på rutan,
        ifall texten har ändrats i QGIS."""
        name = QCoreApplication.translate(QGIS_CONTEXT, text)
        for action in self._dock.findChildren(QAction):
            if action.text() in (name, text) and action.isCheckable():
                if action.isChecked() != on:
                    action.trigger()
                return
