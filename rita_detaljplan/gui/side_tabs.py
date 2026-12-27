"""Flikar som en meny till vänster, för fönster med många avsnitt. ``SideTabs`` används som ett ``QTabWidget``. En fliktext som
slutar med ✘ visas med ett rött märke, och ``set_done`` visar en grön bock. Filen är gemensam för Rita Detaljplan och Rita
Översiktsplan."""
from __future__ import annotations

from qgis.PyQt.QtCore import QRect, QRectF, QSize, Qt
from qgis.PyQt.QtGui import QColor, QIcon, QPainter, QPen, QPixmap, QPolygonF
from qgis.PyQt.QtCore import QPointF
from qgis.PyQt.QtWidgets import QTabBar, QTabWidget

from . import theme
from .dialog_window import ICONS, TOKENS

MISSING = " ✘"
ROW, PAD, ICON, MARK = 32, 8, 18, 14  # radens höjd, luften i den, ikonens och märkets storlek


def _colour(name: str) -> QColor:
    return QColor(TOKENS[name][theme.is_dark()])


class SideBar(QTabBar):
    def tabSizeHint(self, index: int) -> QSize:  # noqa: N802 - Qt-namn
        names = [self.tabText(i).removesuffix(MISSING) for i in range(self.count())]
        font = self.font()
        font.setBold(False)
        self.setFont(font)
        widest = max(self.fontMetrics().horizontalAdvance(name) for name in names)
        return QSize(widest + ICON + MARK + 6 * PAD, ROW)

    def minimumTabSizeHint(self, index: int) -> QSize:  # noqa: N802
        return self.tabSizeHint(index)

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        for index in range(self.count()):
            self._paint_tab(painter, index)

    def _paint_tab(self, painter: QPainter, index: int) -> None:
        chosen = index == self.currentIndex()
        row = self.tabRect(index).adjusted(PAD, 1, -PAD, -1)
        painter.setPen(Qt.PenStyle.NoPen)
        if chosen:
            painter.setBrush(_colour("ACCENT"))
            painter.drawRoundedRect(QRectF(row), 6, 6)
        text = QColor("#ffffff") if chosen else _colour("TEXT")
        place = QRect(row.left() + PAD, row.center().y() - ICON // 2 + 1, ICON, ICON)
        painter.drawPixmap(place, self._tinted(self.tabIcon(index), text))
        painter.setPen(text)
        name = self.tabText(index)
        painter.drawText(row.adjusted(2 * PAD + ICON, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                         name.removesuffix(MISSING))
        missing = name.endswith(MISSING)
        if missing or self.tabData(index):
            self._paint_mark(painter, QRectF(row.right() - PAD - MARK, row.center().y() - MARK / 2 + 0.5, MARK, MARK), missing)

    def _tinted(self, icon: QIcon, colour: QColor) -> QPixmap:
        """Ikonen i textens färg, så att den syns på raden vad den än har för bakgrund."""
        pixmap = icon.pixmap(QSize(ICON, ICON), self.devicePixelRatioF())
        if not pixmap.isNull():
            painter = QPainter(pixmap)
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
            painter.fillRect(pixmap.rect(), colour)
            painter.end()
        return pixmap

    @staticmethod
    def _paint_mark(painter: QPainter, place: QRectF, missing: bool) -> None:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#c9372c" if missing else "#2c8a4b"))
        painter.drawEllipse(place)
        painter.setPen(QPen(QColor("#ffffff"), 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.setBrush(Qt.BrushStyle.NoBrush)

        def at(x: float, y: float) -> QPointF:
            return QPointF(place.left() + x * place.width(), place.top() + y * place.height())
        if missing:
            painter.drawLine(at(0.33, 0.33), at(0.67, 0.67))
            painter.drawLine(at(0.67, 0.33), at(0.33, 0.67))
        else:
            painter.drawPolyline(QPolygonF([at(0.29, 0.52), at(0.44, 0.67), at(0.71, 0.36)]))


class SideTabs(QTabWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setTabBar(SideBar())
        self.setTabPosition(QTabWidget.TabPosition.West)
        self.setObjectName("sideTabs")

    def add(self, page, name: str, symbol: str) -> int:
        """``symbol`` är en fil i icons/controls."""
        return self.addTab(page, QIcon(f"{ICONS}/{symbol}.svg"), name)

    def set_done(self, index: int, done: bool) -> None:
        """En bock när avsnittet är klart."""
        self.tabBar().setTabData(index, done)
        self.tabBar().update()

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt-namn
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        side = QRectF(0, 0, self.tabBar().width(), self.height())
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_colour("SIDE"))
        painter.drawRoundedRect(side, 7, 7)
