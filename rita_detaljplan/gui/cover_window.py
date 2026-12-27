"""Ett fönster med omslag: en karta över hela ytan, pluginets märke och version, och uppgifterna på ett kort till höger.

Används när en ny plan skapas. Filen är gemensam för Rita Detaljplan och Rita Översiktsplan."""
from __future__ import annotations

import re
from pathlib import Path

from qgis.PyQt.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer
from qgis.PyQt.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from qgis.PyQt.QtWidgets import (QBoxLayout, QDialogButtonBox, QFrame, QHBoxLayout, QLabel, QLayout, QScrollArea, QVBoxLayout,
                                 QWidget)

from . import theme
from .about_dialog import logo_pixmap, metadata
from .dialog_window import RADIUS, DialogWindow, TitleBar

BRAND = Path(__file__).resolve().parent.parent / "data" / "ritaplan.svg"
PICTURE = Path(__file__).resolve().parent.parent / "data" / "omslag.jpg"
CAPTION = "Förslag till stadsplan för Lidköpings stad, 1906"
WIDTH = 960  # bredden när fönstret inte ligger över en karta
CARD, SPACE, INSIDE = 440, 24, 26  # kortets bredd, luften runt det och i det
LOGO = 76
LOWEST = 280  # är kartan lägre får fönstret ligga närmare kartans kanter
AIR = 12  # luften när det är trångt
BESIDE, ABOVE = 25, 50  # luften mellan fönstret och kartans kanter, samma som QGIS startruta har
SHADE = QColor(15, 17, 20)
TINT_STRENGTH = 0.7
SHEET = """
QFrame#coverCard { background-color: @WINDOW; border: 1px solid @LINE; border-radius: 7px; }
QLabel[cover="name"] { color: #ffffff; font-size: 36px; font-weight: bold; }
QLabel[cover="text"] { color: #ffffff; font-size: 14px; }
QLabel[cover="caption"] { color: #e4e4e4; font-size: 11px; }
"""


def crs_name(description: str, epsg: int) -> str:
    """Koordinatsystemet som man säger det: "SWEREF 99 TM (EPSG:3006)"."""
    inside = re.search(r"\[(.+)\]", description)
    return f"{inside.group(1) if inside else description} (EPSG:{epsg})"


def labelled(text: str, content) -> QVBoxLayout:
    """Ett fält med namnet ovanför."""
    label = QLabel(text)
    column = QVBoxLayout()
    column.setSpacing(4)
    column.addWidget(label)
    if isinstance(content, QLayout):
        column.addLayout(content)
    else:
        label.setBuddy(content)
        column.addWidget(content)
    return column


def side_by_side(*columns: QBoxLayout) -> QHBoxLayout:
    row = QHBoxLayout()
    row.setSpacing(14)
    for column in columns:
        row.addLayout(column, 1)
    return row


class Heading(TitleBar):
    """Rubriken på kortet. Fönstret följer kartan och flyttas därför inte."""

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt-namn
        event.ignore()


class CoverWindow(DialogWindow):
    """``set_content`` tar emot fälten och knapparna. Fönstret fyller kartan och följer den när den ändras, som QGIS startruta."""

    RESIZABLE = False
    TINT = ""  # färgen som läggs över kartan

    def __init__(self, name: str, parent=None):
        super().__init__(parent)
        self._picture = QPixmap(str(PICTURE))
        self._fields: QWidget | None = None
        self._points = 0
        self._followed: set[QWidget] = set()
        self._area = QScrollArea()
        self.card = QFrame()
        self.card.setObjectName("coverCard")
        self.card.setFixedWidth(CARD)
        row = self._row = QHBoxLayout(self)
        row.setSizeConstraint(QHBoxLayout.SizeConstraint.SetNoConstraint)  # fönstret ska kunna krympa med kartan
        self.side = QWidget()
        self.side.setLayout(self._brand(name))
        row.addWidget(self.side, 1)
        row.addWidget(self.card, 0, Qt.AlignmentFlag.AlignVCenter)

    def _brand(self, name: str) -> QVBoxLayout:
        meta = metadata()
        self.logo, self.brand = QLabel(), QLabel()
        self.logo.setPixmap(logo_pixmap(LOGO))
        self.brand.setPixmap(logo_pixmap(LOGO, file=BRAND))
        self.brand.setAccessibleName("Rita Plan")
        logos = QHBoxLayout()
        logos.setSpacing(12)
        logos.addWidget(self.logo)
        logos.addWidget(self.brand)
        logos.addStretch(1)
        self.name = QLabel(name)
        self.name.setProperty("cover", "name")
        self.version = QLabel(f"Version {meta.get('version', '')}")
        homepage = meta.get("homepage", "")
        self.website = QLabel(f'<a href="{homepage}" style="color: #ffffff;">{homepage.partition("://")[2]}</a>')
        self.website.setOpenExternalLinks(True)
        self.website.setToolTip(homepage)
        self.website.setVisible(bool(homepage))
        facts = QHBoxLayout()
        facts.setSpacing(16)
        for label in (self.version, self.website):
            label.setProperty("cover", "text")
            facts.addWidget(label)
        facts.addStretch(1)
        self.caption = QLabel(CAPTION)
        self.caption.setProperty("cover", "caption")
        column = QVBoxLayout()
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(6)
        column.addStretch(1)
        column.addLayout(logos)
        column.addSpacing(6)
        column.addWidget(self.name)
        column.addLayout(facts)
        column.addSpacing(14)
        column.addWidget(self.caption)
        return column

    def set_content(self, fields: QLayout, buttons: QDialogButtonBox) -> None:
        self.title_bar = Heading(self)
        self.title_bar.findChild(QFrame, "windowLine").hide()
        self.title_bar.layout().itemAt(0).layout().setContentsMargins(INSIDE, 14, 10, 6)
        font = self.title_bar.title.font()
        font.setPointSizeF(font.pointSizeF() * 1.2)
        self.title_bar.title.setFont(font)
        self._fields = QWidget()
        self._fields.setLayout(fields)
        fields.setContentsMargins(INSIDE, 4, INSIDE, 4)
        self._fields.installEventFilter(self)
        self._area.setWidgetResizable(True)
        self._area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._area.setWidget(self._fields)
        for page in (self._area.viewport(), self._fields):
            page.setAutoFillBackground(False)
        self._buttons = QHBoxLayout()
        self._buttons.setContentsMargins(INSIDE, 10, INSIDE, 14)
        self._buttons.addWidget(buttons)
        column = QVBoxLayout(self.card)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addWidget(self.title_bar)
        column.addWidget(self._area, 1)
        column.addLayout(self._buttons)
        self._mark_primary(buttons)

    # -- storlek och plats ------------------------------------------------------------
    def _card_height(self) -> int:
        """Höjden på kortet när alla fält får plats."""
        inside = CARD - 2
        layout = self._fields.layout()
        fields = layout.totalHeightForWidth(inside) if layout.hasHeightForWidth() else layout.totalSizeHint().height()
        return 2 + self.title_bar.sizeHint().height() + fields + self._buttons.totalSizeHint().height()

    def _room(self) -> QRect:
        """Fönstret fyller kartan, med samma luft till kanterna som QGIS startruta. Syns inte kartan, eller är den för liten
        för fälten, ligger fönstret mitt på skärmen."""
        over = self._over()
        if over is not None and over.isVisible():
            canvas = QRect(over.mapToGlobal(QPoint(0, 0)), over.size())
            room = canvas.intersected(over.screen().availableGeometry())
            for beside, above in ((BESIDE, ABOVE), (AIR, AIR)):  # en liten karta: mindre luft, så att fälten syns
                inside = room.adjusted(beside, above, -beside, -above)
                if inside.width() >= CARD + 2 * AIR and inside.height() >= min(LOWEST, self._card_height() + 2 * AIR):
                    return inside
        screen = (over or self).screen().availableGeometry()
        room = QRect(QPoint(0, 0), QSize(min(WIDTH, screen.width()), min(self._card_height() + 2 * SPACE, screen.height())))
        room.moveCenter(screen.center())
        return room

    def _dress(self) -> None:
        self.place()

    def place(self) -> None:
        room = self._room()
        self._arrange(room.size())
        self.setGeometry(room)

    def _arrange(self, size: QSize) -> None:
        """Kortet med fälten syns alltid. Märkena och namnet ligger bredvid, ovanför i en hög och smal karta, eller göms."""
        points = 26 if size.width() < 900 else 48 if size.width() >= 1300 else 36
        if self._points != points:
            self._points = points
            self.setStyleSheet(SHEET.replace("36px", f"{points}px"))
        self.name.ensurePolished()
        brand, card = self.side.layout().totalMinimumSize(), self._card_height()
        beside = size.width() >= 3 * SPACE + 12 + brand.width() + CARD
        stacked = not beside and size.height() >= card + brand.height() + 3 * SPACE
        self.side.setVisible(beside or stacked)
        air = SPACE if size.height() >= card + 2 * SPACE else AIR
        left = SPACE + 12 if beside else max(AIR, (size.width() - CARD) // 2)
        self._row.setDirection(QBoxLayout.Direction.LeftToRight if beside else QBoxLayout.Direction.TopToBottom)
        self._row.setContentsMargins(left, air, SPACE if beside else left, air)
        self._row.setSpacing(SPACE if beside or stacked else 0)
        self.card.setFixedHeight(min(card, size.height() - 2 * air))

    def _follow(self) -> None:
        if self.isVisible():
            self.place()

    def showEvent(self, event) -> None:  # noqa: N802 - Qt-namn
        super().showEvent(event)
        over = self._over()
        if over is not None and not self._followed:
            self._followed = {over, over.window()}  # kartan ändras när en panel öppnas, och flyttas med QGIS fönster
            for widget in self._followed:
                widget.installEventFilter(self)

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        for widget in self._followed:
            widget.removeEventFilter(self)
        self._followed = set()

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 - Qt-namn
        if event.type() == (QEvent.Type.LayoutRequest if watched is self._fields else QEvent.Type.Resize) or (
                watched is not self._fields and event.type() == QEvent.Type.Move):
            QTimer.singleShot(0, self._follow)  # till exempel när fälten för databasen visas
        return super().eventFilter(watched, event)

    # -- kartan -------------------------------------------------------------------------
    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        frame = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        outline = QPainterPath()
        outline.addRoundedRect(frame, RADIUS, RADIUS)
        painter.fillPath(outline, SHADE)
        painter.save()
        painter.setClipPath(outline)
        if not self._picture.isNull():  # kartan fyller fönstret, och det som inte får plats faller utanför
            size = QSize(self._picture.size()).scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatioByExpanding)
            painter.drawPixmap(QRectF(0, 0, size.width(), size.height()), self._picture, QRectF(self._picture.rect()))
        if self.TINT:  # som färgat glas: linjerna i kartan syns lika bra
            tint = QColor(self.TINT)
            tint.setAlphaF(TINT_STRENGTH)
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Multiply)
            painter.fillRect(self.rect(), tint)
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        if theme.is_dark():
            painter.fillRect(self.rect(), QColor(0, 0, 0, 45))
        shade = QLinearGradient(QPointF(0, self.height()), QPointF(0, self.height() * 0.34))
        for place, strength in ((0.0, 220), (0.45, 165), (1.0, 0)):  # mörkare nedåt, så att texten går att läsa
            shade.setColorAt(place, QColor(SHADE.red(), SHADE.green(), SHADE.blue(), strength))
        painter.fillRect(self.rect(), shade)
        painter.restore()
        painter.setPen(QPen(QColor(0, 0, 0, 90)))
        painter.drawPath(outline)
