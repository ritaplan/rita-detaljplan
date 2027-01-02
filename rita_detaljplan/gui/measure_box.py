"""Rutan vid muspekaren medan man ritar: längd och vinkel, radie eller bredd. Man skriver siffrorna direkt, som i ett
CAD-program. Tab går till nästa fält och Enter sätter punkten.

Måtten och låsen finns bara i QGIS Avancerad digitalisering. Rutan läser dem därifrån och skriver dit, så att QGIS panel alltid
visar samma sak. Rutan tar aldrig tangentbordet från kartan: den lyssnar på kartans tangenter medan den syns och lämnar alla
andra till QGIS. Har man slagit på QGIS egen ruta vid muspekaren visas den i stället för den här."""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Callable, Optional

from qgis.core import QgsSnappingConfig, QgsUnitTypes
from qgis.gui import QgsAdvancedDigitizingDockWidget, QgsMapCanvas
from qgis.PyQt.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer
from qgis.PyQt.QtGui import QColor, QFontMetrics, QMouseEvent, QPainter, QPen
from qgis.PyQt.QtWidgets import QApplication, QToolButton, QWidget

from . import theme
from .dialog_window import fill

OFFSET = 14  # från muspekaren till rutans hörn
PAD, GAP = 7, 6
VALUE_WIDTH = 58  # rymmer "1234,56 m"
ROW = 17
LOCK = 7
SMALL = .85  # texten jämfört med QGIS övriga text
OPACITY = .7  # bakgrunden: kartan syns igenom, men texten är tät
AHEAD = 40  # så långt fram, i bildpunkter, om muspekaren inte är åt något håll
MOUSE = (QEvent.Type.MouseMove, QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease)
NONE = Qt.MouseButton.NoButton
NO_MODIFIER = Qt.KeyboardModifier.NoModifier
KEYPAD = Qt.KeyboardModifier.KeypadModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier
# QGIS går till ett fält i sin panel med de här tangenterna. Panelen syns inte medan planen redigeras, så tangentbordet skulle
# hamna i ett osynligt fält. X, Y, Z och M finns bara i panelen.
PANEL_KEYS = (Qt.Key.Key_X, Qt.Key.Key_Y, Qt.Key.Key_Z, Qt.Key.Key_M)


@dataclass(frozen=True)
class Field:
    name: str
    angle: bool = False


LENGTH, DISTANCE, WIDTH_OF, RADIUS_OF = Field("Längd"), Field("Avstånd"), Field("Bredd"), Field("Radie")
ANGLE = Field("Vinkel", angle=True)
LINE = (LENGTH, ANGLE)
MOVE = "move"
# Fälten för varje punkt efter den första, per form i QGIS. Måtten i QGIS gäller från förra punkten, så en punkt där de inte säger
# något om formen har inga fält. Formens sista punkt sätts med högerklick, de andra och alla punkter på en linje med vänster.
SHAPES = {
    "circle-by-a-center-point-and-another-point": ((RADIUS_OF,),),
    "circle-from-2-points": ((Field("Diameter"), ANGLE),),
    "circle-from-3-points": (LINE, LINE),
    "circular-string-by-radius": (LINE, ()),
    "regular-polygon-from-center-point": ((RADIUS_OF, ANGLE),),
    "regular-polygon-from-center-and-a-corner": ((RADIUS_OF, ANGLE),),
    "regular-polygon-from-2-points": (LINE,),
    "rectangle-from-3-points-distance": (LINE, (WIDTH_OF,)),
    "rectangle-from-3-points-projected": (LINE, ()),
    "ellipse-center-2-points": (LINE, ()),
}


def turn(degrees: float) -> float:
    """Samma vinkel mellan -180 och 180."""
    return degrees - 360 * math.ceil(degrees / 360 - .5)


def number(text: str) -> Optional[float]:
    try:
        return float(text.replace(",", "."))
    except ValueError:
        return None


class MeasureBox(QWidget):
    # Planen redigeras. På klassen, eftersom Qt kan skicka händelser till filtret också medan Python städar bort rutan och dess
    # egna värden redan är borta.
    _active = False

    def __init__(self, canvas: QgsMapCanvas, dock: QgsAdvancedDigitizingDockWidget, shape: Callable[[], Optional[str]]):
        super().__init__(canvas)
        self.setObjectName("DetaljplanMeasureBox")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)  # kartan får alla klick, också under rutan
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        font = self.font()
        font.setPointSizeF(font.pointSizeF() * SMALL)
        self.setFont(font)
        self._dock, self._shape = dock, shape
        self._inside = False  # muspekaren är i kartan
        self._mouse = QPoint()
        self._points = 0
        self._sending = False  # en händelse som rutan själv skickar till kartan
        self._steered: Optional[QPoint] = None  # platsen i den, om den inte är muspekarens
        self.fields: tuple[Field, ...] = ()
        self.current = 0
        self.typed = ""  # det man har skrivit i fältet, tomt tills man börjar skriva
        self._set_here: set[bool] = set()  # lås som satts i rutan (vinkel: True, längd: False)
        self._later = QTimer(self)
        self._later.setSingleShot(True)
        self._later.setInterval(0)
        self._later.timeout.connect(self.refresh)
        for signal in (dock.valueDistanceChanged, dock.valueAngleChanged, dock.lockDistanceChanged, dock.lockAngleChanged,
                       dock.cadEnabledChanged):
            signal.connect(self._refresh_later)
        canvas.installEventFilter(self)
        canvas.viewport().installEventFilter(self)
        self.hide()

    @property
    def _canvas(self) -> QgsMapCanvas:
        """Inte sparad i rutan, så att den inte håller kartan vid liv när QGIS stängs."""
        return self.parentWidget()

    def set_active(self, active: bool) -> None:
        self._active = active
        self.refresh()

    # -- läget i QGIS ----------------------------------------------------------------------------
    def _refresh_later(self, *_) -> None:
        self._later.start()

    def _wanted_fields(self) -> tuple[Field, ...]:
        if not (self._active and self._inside and self._dock.cadEnabled()) or self._dock.floater().active():
            return ()
        step, shape = self._step(), self._shape()
        if step < 0:
            return ()
        if shape is None:
            return LINE
        if shape == MOVE:
            return DISTANCE, ANGLE
        steps = SHAPES.get(shape, ())
        return steps[step] if step < len(steps) else ()

    def _step(self) -> int:
        """Vilken punkt som ska sättas: 0 är den andra, den första som har mått. QGIS räknar med muspekaren som den sista."""
        return self._dock.pointsCount() - 2

    def refresh(self) -> None:
        points = self._dock.pointsCount() if self._active else 0
        fields = self._wanted_fields()
        if points != self._points or fields != self.fields and fields and self.fields:
            self._points = points
            self.current, self.typed = 0, ""
            self._set_here.clear()
        self._heed_others()
        if fields:
            self.fields = fields
            self._place()
            self.show()
            self.raise_()
            self.update()
        else:
            self.hide()

    def _heed_others(self) -> None:
        """Ett mått som har ändrats eller låsts upp någon annanstans, till exempel i QGIS panel, gäller före det man skrev här."""
        for field in self.fields:
            if field.angle not in self._set_here:
                continue
            here = field == self.fields[self.current] and number(self.typed) is not None
            off = self.value(field) - number(self.typed) if here else 0
            if not self.locked(field):
                self._set_here.discard(field.angle)
            elif abs(turn(off) if field.angle else off) < 1e-6:
                continue
            if here:
                self.typed = ""

    def _constraint(self, field: Field):
        return self._dock.constraintAngle() if field.angle else self._dock.constraintDistance()

    def locked(self, field: Field) -> bool:
        return self._constraint(field).lockMode() == QgsAdvancedDigitizingDockWidget.CadConstraint.LockMode.HardLock

    def value(self, field: Field) -> float:
        """Vinkeln räknas alltid från öster, också när QGIS räknar den från förra linjen (förvalet från andra linjen)."""
        value = self._constraint(field).value()
        return turn(value + self._reference()) if field.angle else value

    def _reference(self) -> float:
        """Vinkeln som QGIS räknar från."""
        if not self._dock.constraintAngle().relative():
            return 0.0
        (start, has_start), (end, has_end) = self._dock.penultimatePointV2(), self._dock.previousPointV2()
        return math.degrees(math.atan2(end.y() - start.y(), end.x() - start.x())) if has_start and has_end else 0.0

    def text(self, field: Field) -> str:
        decimals = 1 if field.angle else 2
        value = round(self.value(field), decimals) + 0.0  # + 0.0: inte "-0,0"
        return f"{value:.{decimals}f}".replace(".", ",")

    def _apply(self) -> None:
        """Det skrivna gäller direkt: linjen följer med medan man skriver."""
        field, value = self.fields[self.current], number(self.typed)
        if value is None or not field.angle and value <= 0:
            self._release(field)
            return
        put = self._dock.setAngle if field.angle else self._dock.setDistance
        put(repr(turn(value - self._reference()) if field.angle else value), QgsAdvancedDigitizingDockWidget.WidgetSetMode.ReturnPressed)
        self._set_here.add(field.angle)
        if field.angle:
            self._send(QEvent.Type.MouseMove, NONE, NONE)  # åt det skrivna hållet, se _ahead

    def _release(self, field: Field) -> None:
        self._set_here.discard(field.angle)
        if self.locked(field):
            button = self._dock.findChild(QToolButton, "mLockAngleButton" if field.angle else "mLockDistanceButton")
            if button is not None:
                button.click()
                self._send(QEvent.Type.MouseMove, NONE, NONE)  # linjen går tillbaka till muspekaren

    # -- tangenter och mus -----------------------------------------------------------------------
    def eventFilter(self, watched, event) -> bool:  # noqa: N802 - Qt-namn
        if not self._active:
            return False
        kind = event.type()
        if watched is self._canvas:
            if kind in (QEvent.Type.KeyPress, QEvent.Type.ShortcutOverride) and self.isVisible():
                if kind == QEvent.Type.KeyPress:
                    return self._key(event)
                if self._is_ours(event):
                    event.accept()  # kommer som en vanlig tangent i stället för som kortkommando
                    return True
        elif self._sending or kind == QEvent.Type.MouseMove and event.position().toPoint() == self._steered:
            return False  # också QGIS eget eko av platsen som rutan nyss skickade: muspekaren är någon annanstans
        elif kind in MOUSE and self._ahead(event.position().toPoint()) != event.position().toPoint():
            self._mouse, self._inside = event.position().toPoint(), True
            self._send(kind, event.button(), event.buttons(), event.modifiers())
            self._refresh_later()
            return True
        elif kind == QEvent.Type.MouseMove:
            self._mouse, self._inside = event.position().toPoint(), True
            self._refresh_later()
        elif kind in (QEvent.Type.Leave, QEvent.Type.Enter):
            self._inside = kind == QEvent.Type.Enter
            self._refresh_later()
        elif kind == QEvent.Type.MouseButtonRelease:
            self._refresh_later()
        return False

    def _is_ours(self, event) -> bool:
        key, held = event.key(), event.modifiers() & ~KEYPAD
        if key == Qt.Key.Key_Backtab or key == Qt.Key.Key_Tab and held in (NO_MODIFIER, SHIFT):
            return True
        if held != NO_MODIFIER:
            return False
        if key in (Qt.Key.Key_D, Qt.Key.Key_A, *PANEL_KEYS):
            return not self._panel_is_seen()
        if key == Qt.Key.Key_Backspace:
            return bool(self.typed) or self._current_set_here()
        if key == Qt.Key.Key_Escape:
            return bool(self._set_here) or bool(self.typed)
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            return bool(self._set_here)
        return self._fits(event.text())

    def _panel_is_seen(self) -> bool:
        return self._dock.isVisible() and not self._dock.testAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)

    def _current_set_here(self) -> bool:
        return self.fields[self.current].angle in self._set_here

    def _fits(self, text: str) -> bool:
        if len(text) != 1:
            return False
        if text in ",.":
            return not ("," in self.typed or "." in self.typed)
        return text in "0123456789" or text == "-" and not self.typed and self.fields[self.current].angle

    def _key(self, event) -> bool:
        if not self._is_ours(event):
            # Håller man ned Backsteg ska fältet tömmas, inte den senaste punkten försvinna.
            return event.key() == Qt.Key.Key_Backspace and event.isAutoRepeat()
        key = event.key()
        if key in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
            back = key == Qt.Key.Key_Backtab or event.modifiers() & SHIFT
            self._go_to((self.current + (-1 if back else 1)) % len(self.fields))
        elif key in (Qt.Key.Key_D, Qt.Key.Key_A):
            wanted = [i for i, field in enumerate(self.fields) if field.angle == (key == Qt.Key.Key_A)]
            if wanted:
                self._go_to(wanted[0])
        elif key == Qt.Key.Key_Backspace:
            self.typed = self.typed[:-1]
            self._apply()
        elif key == Qt.Key.Key_Escape:
            for field in self.fields:
                if field.angle in self._set_here:
                    self._release(field)
            self.typed = ""
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._click()
        elif key not in PANEL_KEYS:
            self.typed += event.text()
            self._apply()
        self._refresh_later()
        self.update()
        return True

    def _go_to(self, index: int) -> None:
        self.current, self.typed = index, ""

    def _click(self) -> None:
        """Sätter punkten, som ett klick där muspekaren är. QGIS flyttar den till de låsta måtten."""
        last = self._step() == len(SHAPES.get(self._shape() or "", ())) - 1
        button = Qt.MouseButton.RightButton if last else Qt.MouseButton.LeftButton
        self._send(QEvent.Type.MouseButtonPress, button, button)
        self._send(QEvent.Type.MouseButtonRelease, button, NONE)
        if not self.locked(ANGLE):
            self._set_here.clear()
        self._send(QEvent.Type.MouseMove, NONE, NONE)  # nästa linje går till muspekaren

    def _send(self, kind, button, held, modifiers=NO_MODIFIER) -> None:
        viewport, where = self._canvas.viewport(), self._ahead(self._mouse)
        event = QMouseEvent(kind, QPointF(where), QPointF(viewport.mapToGlobal(where)), button, held, modifiers)
        # Är muspekaren nära en gräns fäster QGIS punkten mot den och kan då lägga rektangeln på andra sidan om linjen.
        utils = self._canvas.snappingUtils() if self._width_is_typed() else None
        before = utils.config() if utils is not None else None
        if utils is not None:
            config = QgsSnappingConfig(before)
            config.setEnabled(False)
            utils.setConfig(config)
        self._steered = where if where != self._mouse else None
        self._sending = True
        try:
            QApplication.sendEvent(viewport, event)
        finally:
            self._sending = False
            if utils is not None:
                utils.setConfig(before)

    def _width_is_typed(self) -> bool:
        return self.isVisible() and self.fields == (WIDTH_OF,) and False in self._set_here

    def _beside(self, mouse: QPoint) -> QPoint:
        """Rakt ut från linjens slut, på den sida om linjen där muspekaren är: bredden gäller vinkelrätt mot linjen."""
        (first, has_first), (last, has_last) = self._dock.penultimatePointV2(), self._dock.previousPointV2()
        if not (has_first and has_last):
            return mouse
        to_screen = self._canvas.getCoordinateTransform().transform
        start, end = to_screen(first.x(), first.y()), to_screen(last.x(), last.y())
        along_x, along_y = end.x() - start.x(), end.y() - start.y()
        length = math.hypot(along_x, along_y)
        side = along_x * (mouse.y() - end.y()) - along_y * (mouse.x() - end.x())
        if not length or not side:
            return mouse
        reach = math.copysign(max(AHEAD, self.value(WIDTH_OF) / self._canvas.mapUnitsPerPixel()), side) / length
        return QPoint(round(end.x() - along_y * reach), round(end.y() + along_x * reach))

    def _ahead(self, mouse: QPoint) -> QPoint:
        """En låst vinkel är i QGIS en linje åt båda hållen, och punkten hamnar på den sida där muspekaren är. Är vinkeln skriven i
        rutan ska linjen alltid gå åt det skrivna hållet. Är muspekaren bakom får QGIS därför platsen mitt emot."""
        if self._width_is_typed():
            return self._beside(mouse)
        if True not in self._set_here or not self.isVisible():
            return mouse
        point, exists = self._dock.previousPointV2()
        if not exists:
            return mouse
        angle, pixel = math.radians(self.value(ANGLE)), self._canvas.mapUnitsPerPixel()
        to_screen = self._canvas.getCoordinateTransform().transform
        start = to_screen(point.x(), point.y())
        tip = to_screen(point.x() + math.cos(angle) * pixel * AHEAD, point.y() + math.sin(angle) * pixel * AHEAD)
        along = (mouse.x() - start.x()) * (tip.x() - start.x()) + (mouse.y() - start.y()) * (tip.y() - start.y())
        if along > AHEAD:
            return mouse
        if along > -AHEAD:  # rakt åt sidan, eller på startpunkten
            return QPoint(round(tip.x()), round(tip.y()))
        return QPoint(round(2 * start.x() - mouse.x()), round(2 * start.y() - mouse.y()))

    # -- utseende --------------------------------------------------------------------------------
    def _unit(self, field: Field) -> str:
        return "°" if field.angle else QgsUnitTypes.toAbbreviatedString(self._canvas.mapUnits())

    def _name_width(self) -> int:
        return max(QFontMetrics(self.font()).horizontalAdvance(field.name) for field in self.fields)

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt-namn
        return QSize(PAD + self._name_width() + GAP + VALUE_WIDTH + LOCK + PAD, len(self.fields) * ROW + PAD)

    def _place(self) -> None:
        """Till höger om och under muspekaren, eller på andra sidan om det inte får plats."""
        size, room = self.sizeHint(), self._canvas.rect()
        left, top = self._mouse.x() + OFFSET, self._mouse.y() + OFFSET
        if left + size.width() > room.width():
            left = self._mouse.x() - OFFSET - size.width()
        if top + size.height() > room.height():
            top = self._mouse.y() - OFFSET - size.height()
        self.setGeometry(QRect(QPoint(left, top), size))

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt-namn
        """Liten och lågmäld: ingen skugga, och fältet man skriver i har bara ett streck under."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setOpacity(OPACITY)
        painter.setPen(QPen(QColor(fill("@LINE")), 1))
        painter.setBrush(QColor(fill("@CARD")))
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), 4, 4)
        painter.setOpacity(1)
        for index, field in enumerate(self.fields):
            self._paint_row(painter, index, field)

    def _paint_row(self, painter: QPainter, index: int, field: Field) -> None:
        left, top = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, PAD / 2 + index * ROW
        name = QRectF(PAD, top, self._name_width(), ROW)
        value = QRectF(name.right() + GAP, top, VALUE_WIDTH, ROW)
        locked, here = self.locked(field), index == self.current
        typing = here and bool(self.typed)
        muted, text, accent = QColor(theme.colour("muted")), QColor(fill("@TEXT")), QColor(fill("@FOCUS"))
        painter.setPen(muted)
        painter.drawText(name, left, field.name)
        shown = self.typed if typing else self.text(field)
        wide = QFontMetrics(self.font()).horizontalAdvance(shown)
        painter.setPen(text)
        painter.drawText(value, left, shown)
        painter.setPen(muted)
        painter.drawText(value.adjusted(wide + (1 if field.angle else 4), 0, 0, 0), left, self._unit(field))
        if here:
            painter.setPen(QPen(accent, 1))
            painter.drawLine(QPointF(value.left(), top + ROW - 1.5), QPointF(value.left() + max(wide, 18), top + ROW - 1.5))
        if typing:
            painter.setPen(QPen(text, 1))
            painter.drawLine(QPointF(value.left() + wide + .5, top + 3), QPointF(value.left() + wide + .5, top + ROW - 4))
        if locked:
            self._paint_lock(painter, QPointF(self.width() - PAD - LOCK, top + ROW / 2 - 4.5), accent)

    @staticmethod
    def _paint_lock(painter: QPainter, corner: QPointF, colour: QColor) -> None:
        painter.setPen(QPen(colour, 1.1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawArc(QRectF(corner.x() + 1.5, corner.y() + .5, 4, 6), 0, 180 * 16)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(colour)
        painter.drawRoundedRect(QRectF(corner.x(), corner.y() + 3.5, 7, 5), 1, 1)
