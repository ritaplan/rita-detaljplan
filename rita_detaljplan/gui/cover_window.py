"""Ett fönster med omslag: en karta över hela ytan, pluginets märke och version, och uppgifterna på ett kort till höger.

Används när en ny plan skapas. Filen är gemensam för Rita Detaljplan och Rita Översiktsplan."""
from __future__ import annotations

import re
from pathlib import Path

from qgis.PyQt.QtCore import QEvent, QPointF, QRectF, QSize, Qt, QTimer
from qgis.PyQt.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from qgis.PyQt.QtWidgets import (QBoxLayout, QDialogButtonBox, QFrame, QHBoxLayout, QLabel, QLayout, QScrollArea, QVBoxLayout,
                                 QWidget)

from . import theme
from .about_dialog import logo_pixmap, metadata
from .dialog_window import RADIUS, SHARE, DialogWindow, TitleBar, _edges

PICTURE = Path(__file__).resolve().parent.parent / "data" / "omslag.jpg"
CAPTION = "Förslag till stadsplan för Lidköpings stad, 1906"
WIDTH, HEIGHT = 960, 600
CARD, SPACE, INSIDE = 440, 24, 26  # kortets bredd, luften runt det och i det
LOGO = 76
NARROW = 800  # smalare än så görs fönstret bara om skärmen är smalare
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


class CoverWindow(DialogWindow):
    """``set_content`` tar emot fälten och knapparna. Fönstret flyttas genom att man drar i kartan eller i rubriken."""

    TINT = ""  # färgen som läggs över kartan

    def __init__(self, name: str, parent=None):
        super().__init__(parent)
        self.setStyleSheet(SHEET)
        self._picture = QPixmap(str(PICTURE))
        self._fields: QWidget | None = None
        self._area = QScrollArea()
        self.card = QFrame()
        self.card.setObjectName("coverCard")
        self.card.setFixedWidth(CARD)
        row = QHBoxLayout(self)
        row.setContentsMargins(SPACE + 12, SPACE, SPACE, SPACE)
        row.setSpacing(SPACE)
        row.addLayout(self._brand(name), 1)
        row.addWidget(self.card)

    def _brand(self, name: str) -> QVBoxLayout:
        meta = metadata()
        logo = QLabel()
        logo.setPixmap(logo_pixmap(LOGO))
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
        column.setSpacing(6)
        column.addStretch(1)
        column.addWidget(logo)
        column.addSpacing(6)
        column.addWidget(self.name)
        column.addLayout(facts)
        column.addSpacing(14)
        column.addWidget(self.caption)
        return column

    def set_content(self, fields: QLayout, buttons: QDialogButtonBox) -> None:
        self.title_bar = TitleBar(self)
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
        self._buttons.setContentsMargins(INSIDE, 10, INSIDE, 18)
        self._buttons.addWidget(buttons)
        column = QVBoxLayout(self.card)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addWidget(self.title_bar)
        column.addWidget(self._area, 1)
        column.addLayout(self._buttons)
        self._mark_primary(buttons)

    # -- storlek ----------------------------------------------------------------------
    def _needed(self) -> int:
        """Höjden som alla fält får plats i."""
        inside = CARD - 2
        layout = self._fields.layout()
        fields = layout.totalHeightForWidth(inside) if layout.hasHeightForWidth() else layout.totalSizeHint().height()
        return (2 * SPACE + 2 + self.title_bar.sizeHint().height() + fields + self._buttons.totalSizeHint().height())

    def _dress(self) -> None:
        if self._handles:
            return
        self._handles = tuple(_edges(self))
        room = self.screen().availableGeometry().size()
        width = min(max(NARROW, int(room.width() * SHARE)), WIDTH, room.width())
        if width < 900:  # en smal skärm: namnet får plats bredvid kortet
            self.setStyleSheet(SHEET.replace("36px", "26px"))
        self.setMinimumSize(min(NARROW, room.width()), min(420, room.height()))
        height = max(HEIGHT, self._needed())
        kept = self.remembered_size()
        if kept is not None:
            width, height = max(self.minimumWidth(), kept.width()), max(self.minimumHeight(), kept.height())
        self.resize(min(width, room.width()), min(height, room.height()))

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 - Qt-namn
        if watched is self._fields and event.type() == QEvent.Type.LayoutRequest and self.isVisible():
            QTimer.singleShot(0, self._grow)
        return super().eventFilter(watched, event)

    def _grow(self) -> None:
        """Fler fält, till exempel för databasen: fönstret växer om de inte får plats, men aldrig utanför skärmen."""
        if self._needed() <= self.height():
            return
        room = self.screen().availableGeometry()
        self.resize(self.width(), min(self._needed(), room.height()))
        self.move(self.x(), max(room.top(), min(self.y(), room.bottom() + 1 - self.height())))

    # -- flytta fönstret i kartan -------------------------------------------------------
    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt-namn
        self.title_bar.mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        self.title_bar.mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self.title_bar.mouseReleaseEvent(event)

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
