"""Rutan vid muspekaren medan man ritar: längd och vinkel, radie eller bredd. Man skriver siffrorna direkt, som i ett
CAD-program. Tab går till nästa fält och Enter sätter punkten.

Måtten och låsen finns bara i QGIS Avancerad digitalisering. Rutan läser dem därifrån och skriver dit, så att QGIS panel alltid
visar samma sak. Rutan tar aldrig tangentbordet från kartan: den lyssnar på kartans tangenter medan den syns och lämnar alla
andra till QGIS. Har man slagit på QGIS egen ruta vid muspekaren visas den i stället för den här."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Optional

from qgis.core import QgsUnitTypes
from qgis.gui import QgsAdvancedDigitizingDockWidget, QgsMapCanvas
from qgis.PyQt.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer
from qgis.PyQt.QtGui import QColor, QFont, QFontMetrics, QMouseEvent, QPainter, QPen
from qgis.PyQt.QtWidgets import QApplication, QToolButton

from . import theme
from .dialog_window import fill
from .edit_bar import SHADOW, Card

OFFSET = 16  # från muspekaren till rutans hörn
PAD, GAP = 10, 8
FIELD_WIDTH, FIELD_HEIGHT = 84, 24
ROW = 28
LOCK = 12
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


def number(text: str) -> Optional[float]:
    try:
        return float(text.replace(",", "."))
    except ValueError:
        return None


class MeasureBox(Card):
    # Planen redigeras. På klassen, eftersom Qt kan skicka händelser till filtret också medan Python städar bort rutan och dess
    # egna värden redan är borta.
    _active = False

    def __init__(self, canvas: QgsMapCanvas, dock: QgsAdvancedDigitizingDockWidget, shape: Callable[[], Optional[str]]):
        super().__init__(canvas)
        self.setObjectName("DetaljplanMeasureBox")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)  # kartan får alla klick, också under rutan
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._canvas, self._dock, self._shape = canvas, dock, shape
        self._inside = False  # muspekaren är i kartan
        self._mouse = QPoint()
        self._points = 0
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

    def remove(self) -> None:
        """Före kartan, annars ligger händelsefiltret kvar."""
        self._active = False
        self._canvas.removeEventFilter(self)
        self._canvas.viewport().removeEventFilter(self)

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
            off = abs(self._constraint(field).value() - number(self.typed)) % (360 if field.angle else float("inf")) if here else 0
            if not self.locked(field):
                self._set_here.discard(field.angle)
            elif min(off, 360 - off if field.angle else off) < 1e-6:
                continue
            if here:
                self.typed = ""

    def _constraint(self, field: Field):
        return self._dock.constraintAngle() if field.angle else self._dock.constraintDistance()

    def locked(self, field: Field) -> bool:
        return self._constraint(field).lockMode() == QgsAdvancedDigitizingDockWidget.CadConstraint.LockMode.HardLock

    def text(self, field: Field) -> str:
        decimals = 1 if field.angle else 2
        value = round(self._constraint(field).value(), decimals) + 0.0  # + 0.0: inte "-0,0"
        return f"{value:.{decimals}f}".replace(".", ",")

    def _apply(self) -> None:
        """Det skrivna gäller direkt: linjen följer med medan man skriver."""
        field, value = self.fields[self.current], number(self.typed)
        if value is None or not field.angle and value <= 0:
            self._release(field)
            return
        put = self._dock.setAngle if field.angle else self._dock.setDistance
        put(repr(value), QgsAdvancedDigitizingDockWidget.WidgetSetMode.ReturnPressed)
        self._set_here.add(field.angle)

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
        self._send(QEvent.Type.MouseMove, NONE, NONE)  # nästa linje går till muspekaren

    def _send(self, kind, button, held) -> None:
        viewport = self._canvas.viewport()
        QApplication.sendEvent(viewport, QMouseEvent(kind, QPointF(self._mouse), QPointF(viewport.mapToGlobal(self._mouse)),
                                                     button, held, NO_MODIFIER))

    # -- utseende --------------------------------------------------------------------------------
    def _unit(self, field: Field) -> str:
        return "°" if field.angle else QgsUnitTypes.toAbbreviatedString(self._canvas.mapUnits())

    def _name_width(self) -> int:
        return max(QFontMetrics(self.font()).horizontalAdvance(field.name) for field in self.fields)

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt-namn
        unit = max(QFontMetrics(self.font()).horizontalAdvance(self._unit(field)) for field in self.fields)
        width = PAD + self._name_width() + GAP + FIELD_WIDTH + GAP + unit + GAP + LOCK + PAD
        return QSize(width + 2 * SHADOW, len(self.fields) * ROW + PAD + 2 * SHADOW)

    def _place(self) -> None:
        """Till höger om och under muspekaren, eller på andra sidan om det inte får plats."""
        size, room = self.sizeHint(), self._canvas.rect()
        body = QSize(size.width() - 2 * SHADOW, size.height() - 2 * SHADOW)
        left, top = self._mouse.x() + OFFSET, self._mouse.y() + OFFSET
        if left + body.width() > room.width():
            left = self._mouse.x() - OFFSET - body.width()
        if top + body.height() > room.height():
            top = self._mouse.y() - OFFSET - body.height()
        self.setGeometry(QRect(QPoint(left - SHADOW, top - SHADOW), size))

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt-namn
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        for index, field in enumerate(self.fields):
            self._paint_row(painter, index, field)

    def _paint_row(self, painter: QPainter, index: int, field: Field) -> None:
        left, middle = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, SHADOW + PAD // 2 + index * ROW + ROW / 2
        name = QRectF(SHADOW + PAD, middle - ROW / 2, self._name_width(), ROW)
        box = QRectF(name.right() + GAP + .5, middle - FIELD_HEIGHT / 2 + .5, FIELD_WIDTH - 1, FIELD_HEIGHT - 1)
        locked, here = self.locked(field), index == self.current
        muted, text = QColor(theme.colour("muted")), QColor(fill("@TEXT"))
        painter.setPen(muted)
        painter.drawText(name, left, field.name)
        unit = QRectF(box.right() + GAP, name.top(), 60, ROW)
        painter.drawText(unit, left, self._unit(field))
        if here:
            painter.setPen(QPen(QColor(fill("@FOCUS")), 1.3))
            painter.setBrush(QColor(fill("@FIELD")))
            painter.drawRoundedRect(box, 5, 5)
        font = QFont(self.font())
        font.setBold(locked and not (here and self.typed))
        painter.setFont(font)
        shown = self.typed if here and self.typed else self.text(field)
        inner = box.adjusted(7, 0, -4, 0)
        wide = QFontMetrics(font).horizontalAdvance(shown)
        if here and not self.typed:  # markerat: det man skriver ersätter värdet
            painter.fillRect(QRectF(inner.left() - 1, middle - 8.5, wide + 2, 17), QColor(fill("@ACCENT")))
            text = QColor("#ffffff")
        painter.setPen(text)
        painter.drawText(inner, left, shown)
        if here and self.typed:
            painter.drawLine(QPointF(inner.left() + wide + 1.5, middle - 7.5), QPointF(inner.left() + wide + 1.5, middle + 7.5))
        painter.setFont(self.font())
        if locked:
            self._paint_lock(painter, QPointF(self.width() - SHADOW - PAD - LOCK, middle - 7))

    def _paint_lock(self, painter: QPainter, corner: QPointF) -> None:
        colour = QColor(fill("@FOCUS"))
        painter.setPen(QPen(colour, 1.6))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawArc(QRectF(corner.x() + 2.5, corner.y() + 1, 6, 9), 0, 180 * 16)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(colour)
        painter.drawRoundedRect(QRectF(corner.x(), corner.y() + 5.5, 11, 8), 1.5, 1.5)
