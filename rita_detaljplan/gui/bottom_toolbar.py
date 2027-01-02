"""En flytande verktygsrad ovanpå kartduken, längst ned, listlös och halvgenomskinlig – som ett CAD-program.
Byggd som en riktig ``QToolBar`` (samma bas som "Rita Detaljplan" högst upp, se ``PlanToolBar``): knapparnas
storlek och utseende blir desamma som i ett vanligt QGIS-verktygsfält, vi behöver bara kalla ``addAction``.

Den är barn till kartduken (inte QGIS eget huvudfönster/dockningssystem): en flytande panel ovanpå kartan,
centrerad längst ned och storleksanpassad efter sitt innehåll. Går inte att dra runt (det behövs inte) – bara
osynlig tills den behövs, se ``PlanToolBar`` för när den visas (när en geometri är vald att rita).

Historik: var tidigare ett vanligt, dockat verktygsfält (``iface.addToolBar``, dra till valfri kant) – det bytte
vi tillbaka från eftersom det inte alls kändes bättre i praktiken."""
from __future__ import annotations

from qgis.PyQt.QtCore import QEvent, QSize, Qt
from qgis.PyQt.QtWidgets import QToolBar

from . import theme

ICON_SIZE = QSize(28, 28)  # standardvärde om ingen ikonstorlek anges (se __init__): PlanToolBar skickar alltid
# med QGIS egen ``iface.iconSize()`` i stället, så raden matchar QGIS aktuella inställning (Inställningar →
# Alternativ → Allmänt) i stället för ett fast värde – annars blir den fel storlek jämfört med resten av QGIS
# så fort användaren har en annan ikonstorlek inställd.
BOTTOM_MARGIN = 14  # avstånd till kartvyns nederkant, i pixlar


class BottomToolBar(QToolBar):
    """Verktygen som ändrar formen på något ritat: Markera och QGIS egna (Brytpunkter, Dela, Parallell m.fl.), som
    flyter ovanpå kartduken. Knapparna läggs till av ``PlanToolBar`` med ``add_group``, med ett streck mellan grupperna.
    Dold som standard: ``PlanToolBar`` visar den bara medan planen redigeras."""

    def __init__(self, canvas, icon_size: QSize = ICON_SIZE):
        super().__init__("Rita Detaljplan – fler verktyg", canvas)
        self._canvas = canvas
        self.setObjectName("DetaljplanBottomToolBar")
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.setIconSize(icon_size)
        self.setMovable(False)
        # QToolBar ritar inte ut stylesheetens bakgrund/kant själv (till skillnad från t.ex. QFrame) om man inte
        # sätter WA_StyledBackground – annars syns bara knapparna flytande ovanpå kartan, ingen bakgrund/kant.
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.follow_theme()

        canvas.installEventFilter(self)
        self.hide()  # osynlig tills PlanToolBar visar den (en geometri vald att rita)
        self.reposition()

    def follow_theme(self) -> None:
        # halvgenomskinlig, i temats färg: ikonerna för mörkt tema är ljusa och syns inte mot en ljus rad
        background, border = ("50, 50, 50, 215", "255, 255, 255, 70") if theme.is_dark() else ("245, 245, 245, 190", "0, 0, 0, 60")
        self.setStyleSheet(
            "#DetaljplanBottomToolBar {"
            f"  background-color: rgba({background});"
            f"  border: 1px solid rgba({border});"
            "  border-radius: 6px;"
            "}"
        )

    def add_action(self, action) -> None:
        """Lägger till en knapp för ``action`` längst till höger i raden."""
        self.addAction(action)
        self.reposition()  # bredden ändras när knappar läggs till

    def add_group(self, *actions) -> None:
        """Lägger till en grupp knappar, med ett streck före om raden redan har knappar. ``None`` (ett av QGIS verktyg
        som inte hittades) hoppas över."""
        found = [action for action in actions if action is not None]
        if not found:
            return
        if self.actions():
            self.addSeparator()
        for action in found:
            self.add_action(action)

    # -- placering (flytande, listlös, centrerad längst ned i kartduken) ------------------------
    def reposition(self) -> None:
        """Lägger raden centrerad längst ned i kartduken, storleksanpassad efter innehållet. Körs vid start och
        varje gång kartduken ändrar storlek eller raden får nya knappar."""
        width, height = self.sizeHint().width(), self.sizeHint().height()
        x = max((self._canvas.width() - width) // 2, 0)
        self.setGeometry(x, max(self._canvas.height() - height - BOTTOM_MARGIN, 0), width, height)
        self.raise_()

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 - Qt-namn
        if event.type() == QEvent.Type.Resize and obj is getattr(self, "_canvas", None):  # None: raden är på väg att tas bort
            self.reposition()
        return False
