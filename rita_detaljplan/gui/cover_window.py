"""Ett fönster med omslag: en karta med pluginets märke och version till vänster, och uppgifterna till höger.

Används när en ny plan skapas. Filen är gemensam för Rita Detaljplan och Rita Översiktsplan."""
from __future__ import annotations

import re
from pathlib import Path

from qgis.PyQt.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, QSize, QSizeF, Qt, QTimer
from qgis.PyQt.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from qgis.PyQt.QtWidgets import (QBoxLayout, QComboBox, QDialogButtonBox, QFrame, QHBoxLayout, QLabel, QLayout, QScrollArea,
                                 QVBoxLayout, QWidget)

from . import theme
from .about_dialog import logo_pixmap, metadata
from .dialog_window import GREY, RADIUS, DialogWindow, TitleBar

PICTURE = Path(__file__).resolve().parent.parent / "data" / "omslag.jpg"
CAPTION = "Förslag till stadsplan för Lidköpings stad, 1906"
WIDTH = 850  # bredden när fönstret inte ligger över en karta
CARD, WIDEST, SHARE = 400, 560, 0.555  # fältens del: minsta och största bredd, och andelen av fönstret däremellan
SPACE, INSIDE = 26, 30  # luften runt märket och fälten
LOGO = 60
FOCUS = 0.42  # vilken del av bilden som syns när den beskärs, från vänster: kvarteren vid torget
HEIGHT = 520  # lägsta höjden då
LOWEST = 280  # är kartan lägre får fönstret ligga närmare kartans kanter
AIR = 12  # luften runt fönstret i en liten karta
BESIDE, ABOVE = 25, 50  # luften mellan fönstret och kartans kanter, samma som QGIS startruta har
SHADE = QColor(15, 17, 20)
TINT_STRENGTH = 0.7
SHEET = """
QFrame#coverCard QLabel[cover="label"] { font-weight: 600; }
QDialogButtonBox { button-layout: 1; }
QLabel[cover="name"] { color: #ffffff; font-size: 28px; font-weight: bold; }
QLabel[cover="text"] { color: #ffffff; font-size: 13px; }
QLabel[cover="caption"] { color: #e4e4e4; font-size: 11px; }
"""


def crs_name(description: str) -> str:
    """Koordinatsystemet som man säger det: "SWEREF 99 TM"."""
    inside = re.search(r"\[(.+)\]", description)
    return inside.group(1) if inside else description


def labelled(text: str, content) -> QVBoxLayout:
    """Ett fält med namnet ovanför."""
    label = QLabel(text)
    label.setProperty("cover", "label")
    column = QVBoxLayout()
    column.setSpacing(4)
    column.addWidget(label)
    if isinstance(content, QLayout):
        column.addLayout(content)
    else:
        label.setBuddy(content)
        if isinstance(content, QComboBox):  # listan får bli smalare än sin längsta rad, så att allt ryms i en smal karta
            content.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            content.setMinimumContentsLength(8)
        column.addWidget(content)
    return column


def side_by_side(*columns: QBoxLayout) -> QHBoxLayout:
    row = QHBoxLayout()
    row.setSpacing(14)
    for column in columns:
        row.addLayout(column, 1)
    return row


class Heading(TitleBar):
    """Rubriken över fälten. Fönstret följer kartan och flyttas därför inte."""

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt-namn
        event.ignore()


class CoverWindow(DialogWindow):
    """``set_content`` tar emot fälten och knapparna. Fönstret fyller kartan och följer den när den ändras, som QGIS startruta."""

    RESIZABLE = False
    TINT = ""  # färgen som läggs över kartan

    def __init__(self, name: str, parent=None):
        super().__init__(parent)
        self.setStyleSheet(SHEET)
        self._picture = QPixmap(str(PICTURE))
        self._fields: QWidget | None = None
        self._followed: set[QWidget] = set()
        self._area = QScrollArea()
        self.card = QFrame()
        self.card.setObjectName("coverCard")
        row = self._row = QHBoxLayout(self)
        row.setSizeConstraint(QHBoxLayout.SizeConstraint.SetNoConstraint)  # fönstret ska kunna krympa med kartan
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self.side = QWidget()
        self.side.setLayout(self._brand(name))
        row.addWidget(self.side, 1)
        row.addWidget(self.card)

    def _brand(self, name: str) -> QVBoxLayout:
        meta = metadata()
        self.logo = QLabel()
        self.logo.setPixmap(logo_pixmap(LOGO))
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
        column.setContentsMargins(SPACE, SPACE, SPACE, SPACE - 6)
        column.setSpacing(6)
        column.addStretch(1)
        column.addWidget(self.logo)
        column.addSpacing(6)
        column.addWidget(self.name)
        column.addLayout(facts)
        column.addSpacing(14)
        column.addWidget(self.caption)
        return column

    def set_content(self, fields: QLayout, buttons: QDialogButtonBox) -> None:
        self.title_bar = Heading(self)
        self.title_bar.findChild(QFrame, "windowLine").hide()
        self.title_bar.layout().itemAt(0).layout().setContentsMargins(INSIDE, 18, 14, 8)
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
        self._buttons.setContentsMargins(INSIDE, 10, INSIDE, 20)
        self._buttons.addWidget(buttons)
        column = QVBoxLayout(self.card)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addWidget(self.title_bar)
        column.addWidget(self._area, 1)
        column.addLayout(self._buttons)
        self._mark_primary(buttons)

    # -- storlek och plats ------------------------------------------------------------
    def _card_height(self, width: int = CARD) -> int:
        """Höjden på fältens del när alla fält får plats."""
        layout = self._fields.layout()
        fields = layout.totalHeightForWidth(width) if layout.hasHeightForWidth() else layout.totalSizeHint().height()
        return self.title_bar.sizeHint().height() + fields + self._buttons.totalSizeHint().height()

    def _room(self) -> QRect:
        """Fönstret fyller kartan, med samma luft till kanterna som QGIS startruta. Syns inte kartan, eller är den för liten
        för fälten, ligger fönstret mitt på skärmen."""
        over = self._over()
        if over is not None and over.isVisible():
            canvas = QRect(over.mapToGlobal(QPoint(0, 0)), over.size())
            room = canvas.intersected(over.screen().availableGeometry())
            for beside, above in ((BESIDE, ABOVE), (AIR, AIR)):  # en liten karta: mindre luft, så att fälten syns
                inside = room.adjusted(beside, above, -beside, -above)
                if inside.width() >= CARD and inside.height() >= min(LOWEST, self._card_height()):
                    return inside
        screen = (over or self).screen().availableGeometry()
        room = QRect(QPoint(0, 0), QSize(min(WIDTH, screen.width()), min(max(self._card_height(), HEIGHT), screen.height())))
        room.moveCenter(screen.center())
        return room

    def _dress(self) -> None:
        self.place()

    def place(self) -> None:
        room = self._room()
        self._arrange(room.size())
        self.setGeometry(room)

    def _arrange(self, size: QSize) -> None:
        """Fälten syns alltid. Kartan ligger till vänster, ovanför i en hög och smal karta, eller göms när det är trångt."""
        self.name.ensurePolished()
        brand = self.side.layout().totalMinimumSize()
        beside = size.width() >= brand.width() + CARD and size.height() >= brand.height()
        above = size.height() - self._card_height(size.width())
        stacked = not beside and above >= brand.height()
        self.side.setVisible(beside or stacked)
        self._row.setDirection(QBoxLayout.Direction.LeftToRight if beside else QBoxLayout.Direction.TopToBottom)
        if beside:
            width = min(max(CARD, round(size.width() * SHARE)), WIDEST, size.width() - brand.width())
            self.card.setFixedSize(width, size.height())
        else:
            self.card.setFixedSize(size.width(), size.height() - (above if stacked else 0))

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
        outline = QPainterPath()
        outline.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), RADIUS, RADIUS)
        painter.fillPath(outline, QColor(GREY[theme.is_dark()]))
        if self.side.isVisible():
            painter.save()
            painter.setClipPath(outline)
            self._paint_map(painter, QRectF(self.side.geometry()))
            painter.restore()
        painter.setPen(QPen(QColor(0, 0, 0, 90)))
        painter.drawPath(outline)

    def _paint_map(self, painter: QPainter, room: QRectF) -> None:
        painter.setClipRect(room, Qt.ClipOperation.IntersectClip)
        painter.fillRect(room, SHADE)
        if not self._picture.isNull():  # kartan fyller sin del, och det som inte får plats faller utanför
            size = QSizeF(self._picture.size()).scaled(room.size(), Qt.AspectRatioMode.KeepAspectRatioByExpanding)
            corner = QPointF(room.x() - (size.width() - room.width()) * FOCUS, room.y())
            painter.drawPixmap(QRectF(corner, size), self._picture, QRectF(self._picture.rect()))
        if self.TINT:  # som färgat glas: linjerna i kartan syns lika bra
            tint = QColor(self.TINT)
            tint.setAlphaF(TINT_STRENGTH)
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Multiply)
            painter.fillRect(room, tint)
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        if theme.is_dark():
            painter.fillRect(room, QColor(0, 0, 0, 45))
        shade = QLinearGradient(room.bottomLeft(), QPointF(room.x(), room.bottom() - max(room.height() * 0.66, 220)))
        for place, strength in ((0.0, 220), (0.45, 165), (1.0, 0)):  # mörkare nedåt, så att texten går att läsa
            shade.setColorAt(place, QColor(SHADE.red(), SHADE.green(), SHADE.blue(), strength))
        painter.fillRect(room, shade)
