"""Pluginets fönster: samma stil för alla dialoger och frågor, den som AI-assistentens panel har.

Fönstret ritar sin egen ram: rundade hörn, en rubrikrad med ikon, namn och kryss. Uppgifter som hör ihop ligger i en ruta.
Det flyttas i rubrikraden och ändrar storlek i kanterna, som ett vanligt fönster. ``DialogWindow`` ersätter ``QDialog``,
``MessageBox`` ersätter ``QMessageBox`` och ``InputDialog`` ersätter ``QInputDialog``. Filen är gemensam för Rita Detaljplan
och Rita Översiktsplan."""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from qgis import utils
from qgis.core import QgsSettings
from qgis.PyQt.QtCore import QEvent, QPoint, QRect, QRectF, QSize, Qt
from qgis.PyQt.QtGui import QColor, QIcon, QPainter, QPen
from qgis.PyQt.QtWidgets import (QAbstractItemView, QAbstractSpinBox, QBoxLayout, QDateTimeEdit, QDialog, QDialogButtonBox,
                                 QFormLayout, QFrame, QGridLayout, QGroupBox, QHBoxLayout, QInputDialog, QLabel, QLayout,
                                 QLineEdit, QMainWindow, QMessageBox, QPushButton, QScrollArea, QSizePolicy, QSpacerItem, QStackedWidget,
                                 QToolButton, QVBoxLayout, QWidget)

from . import theme

GREY = ("#f5f5f7", "#2b2b2d")  # fönstrets yta i (ljust tema, mörkt tema), samma som AI-assistentens panel
WIDTH, SMALL = 900, 640  # så breda öppnas dialogerna, och de som bara har några fält
FEW_FIELDS = 540  # en dialog som inte behöver vara bredare än så öppnas i den mindre bredden
UNLIMITED = 16777215  # Qt:s största höjd: fältet har ingen egen gräns
SHARE = 0.92  # på en smal skärm görs en dialog inte bredare än den här delen av skärmen
BESIDE = 12  # luften mellan en dialog och kartans kanter
ENOUGH = 360  # en dialog kläms inte lägre än så för att rymmas i kartan
TOP = 60  # plats för QGIS meddelanderad, som visas överst i kartan
RADIUS, EDGE, ICON = 8, 6, 22
SIZES = __name__.partition(".")[0] + "/fonsterstorlek"  # här sparas storleken på de fönster som användaren har dragit i
MARGINS = (14, 12, 14, 12)  # luften runt innehållet
CLOSE = "windowClose"  # kryssets namn, så att AI-assistenten kan skilja det från dialogens egen knapp Stäng
ICONS = (Path(__file__).resolve().parent.parent / "icons" / "controls").as_posix()

# (ljust tema, mörkt tema)
TOKENS = {
    "TEXT": ("#2c2c2e", "#e8e8ea"),
    "WINDOW": GREY,
    "CARD": ("#ffffff", "#38383b"),
    "FIELD": ("#ffffff", "#1f1f21"),
    "BORDER": ("#c9c9ce", "#5a5a5f"),
    "LINE": ("#d6d6da", "#4b4b4f"),
    "BUTTON": ("#ffffff", "#4a4a4e"),
    "HOVER": ("#ececf0", "#58585d"),
    "PRESSED": ("#dcdce0", "#66666b"),
    "TRACK": ("#e3e3e7", "#1f1f21"),
    "CHOSEN": ("#ffffff", "#57575c"),
    "SIDE": ("#e6e6ea", "#232325"),
    "ACCENT": ("#1f6fd0", "#1f6fd0"),
    "STRONGER": ("#195cad", "#3584e0"),
    "FOCUS": ("#1f6fd0", "#6bb0ff"),
    "SELECTED": ("#dce9f9", "#2f4a6b"),
    "FAINT": ("#8a8a8f", "#8f8f94"),
    "ARROWS": ("light", "dark"),
}
STYLE = """
QWidget { color: @TEXT; }
QLabel, QCheckBox, QRadioButton { background: transparent; border: none; padding: 0; margin: 0; }
QFrame#windowLine { background-color: @LINE; border: none; }
QToolButton { background: transparent; border: none; border-radius: 6px; padding: 4px; }
QToolButton:hover { background-color: @HOVER; }
QToolButton:pressed, QToolButton:checked { background-color: @PRESSED; }
QToolButton[button="true"] { background-color: @BUTTON; border: 1px solid @BORDER; padding: 4px 12px; }
QToolButton[button="true"]:hover { background-color: @HOVER; }
QToolButton::menu-indicator { image: none; }
QPushButton { border: 1px solid @BORDER; border-radius: 6px; padding: 4px 12px; background-color: @BUTTON; }
QPushButton:hover { background-color: @HOVER; }
QPushButton:pressed, QPushButton:checked { background-color: @PRESSED; }
QPushButton:focus { border-color: @FOCUS; }
QPushButton:disabled { color: @FAINT; background-color: transparent; border-color: @LINE; }
QPushButton[primary="true"] { background-color: @ACCENT; border-color: @ACCENT; color: #ffffff; font-weight: bold; }
QPushButton[primary="true"]:hover { background-color: @STRONGER; }
QPushButton[primary="true"]:focus { border-color: @STRONGER; }
QPushButton[primary="true"]:disabled { background-color: transparent; border-color: @LINE; color: @FAINT; }
QPushButton[compact="true"] { padding: 4px 2px; }
QLineEdit, QPlainTextEdit, QTextEdit, QComboBox, QAbstractSpinBox {
    background-color: @FIELD; border: 1px solid @BORDER; border-radius: 5px; padding: 3px 6px; }
QPlainTextEdit, QTextEdit { padding: 2px; }
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QComboBox:focus, QAbstractSpinBox:focus { border-color: @FOCUS; }
QLineEdit:disabled, QPlainTextEdit:disabled, QTextEdit:disabled, QComboBox:disabled, QAbstractSpinBox:disabled {
    background-color: transparent; color: @FAINT; }
QComboBox QLineEdit, QAbstractSpinBox QLineEdit, QAbstractItemView QLineEdit {
    background-color: transparent; border: none; border-radius: 0; padding: 0; }
QComboBox::drop-down, QDateEdit::drop-down {
    subcontrol-origin: border; subcontrol-position: center right; width: 22px; border: none; background: transparent; }
QComboBox::down-arrow, QDateEdit::down-arrow { image: url("@ICONS/down-@ARROWS.svg"); width: 10px; height: 10px; }
QAbstractSpinBox { padding-right: 20px; }
QAbstractSpinBox::up-button { subcontrol-origin: border; subcontrol-position: top right; width: 18px; border: none; background: transparent; }
QAbstractSpinBox::down-button { subcontrol-origin: border; subcontrol-position: bottom right; width: 18px; border: none; background: transparent; }
QAbstractSpinBox::up-button:hover, QAbstractSpinBox::down-button:hover { background-color: @HOVER; }
QAbstractSpinBox::up-arrow { image: url("@ICONS/up-@ARROWS.svg"); width: 8px; height: 8px; }
QAbstractSpinBox::down-arrow { image: url("@ICONS/down-@ARROWS.svg"); width: 8px; height: 8px; }
QCheckBox::indicator, QRadioButton::indicator, QAbstractItemView::indicator {
    width: 13px; height: 13px; background-color: @FIELD; border: 1px solid @FAINT; border-radius: 3px; }
QRadioButton::indicator { border-radius: 7px; }
QCheckBox:focus, QRadioButton:focus { border: none; outline: none; }
QCheckBox::indicator:hover, QRadioButton::indicator:hover, QCheckBox::indicator:focus, QRadioButton::indicator:focus {
    border-color: @FOCUS; }
QCheckBox::indicator:checked, QAbstractItemView::indicator:checked {
    background-color: @ACCENT; border-color: @ACCENT; image: url("@ICONS/check.svg"); }
QRadioButton::indicator:checked { background-color: @ACCENT; border-color: @ACCENT; image: url("@ICONS/dot.svg"); }
QCheckBox::indicator:indeterminate { background-color: @ACCENT; border: 4px solid @FIELD; width: 7px; height: 7px; }
QCheckBox::indicator:disabled, QRadioButton::indicator:disabled { background-color: @BUTTON; border-color: @LINE; }
QCheckBox:disabled, QRadioButton:disabled { color: @FAINT; }
QgsColorButton { min-width: 60px; border: 1px solid @BORDER; }
QGroupBox { background-color: @CARD; border: 1px solid @LINE; border-radius: 7px; margin-top: 24px; padding: 0; font-weight: bold; }
QGroupBox::title { subcontrol-origin: margin; subcontrol-position: top left; padding: 2px 0; }
QGroupBox[card="plain"] { margin-top: 0; }
QGroupBox[card="none"] { background: transparent; border: none; border-radius: 0; margin-top: 22px; }
QFrame#choiceCard { background-color: @CARD; }
QTabWidget::pane { border: none; }
QTabBar { background: transparent; }
QTabBar::tab { background-color: @TRACK; color: @TEXT; border: 1px solid @TRACK; margin: 0; padding: 4px 14px; }
QTabBar::tab:first, QTabBar::tab:only-one { border-top-left-radius: 6px; border-bottom-left-radius: 6px; }
QTabBar::tab:last, QTabBar::tab:only-one { border-top-right-radius: 6px; border-bottom-right-radius: 6px; }
QTabBar::tab:selected { background-color: @CHOSEN; border: 1px solid @BORDER; border-radius: 6px; font-weight: bold; }
QListView, QTreeView, QTableView { background-color: @FIELD; border: 1px solid @LINE; border-radius: 6px;
    gridline-color: @LINE; selection-background-color: @SELECTED; selection-color: @TEXT; }
QListView::item, QTreeView::item { padding: 3px 0; }
QListView::item:selected, QTreeView::item:selected, QTableView::item:selected {
    background-color: @SELECTED; color: @TEXT; }
QHeaderView, QTableCornerButton::section { background: transparent; border: none; }
QHeaderView::section { background: transparent; border: none; border-bottom: 1px solid @LINE; padding: 4px; font-weight: bold; }
QScrollArea { background: transparent; border: none; }
QScrollBar:vertical { width: 8px; background: transparent; margin: 0; }
QScrollBar:horizontal { height: 8px; background: transparent; margin: 0; }
QScrollBar::handle { background: rgba(128, 128, 128, 120); border-radius: 4px; }
QScrollBar::handle:vertical { min-height: 24px; }
QScrollBar::handle:horizontal { min-width: 24px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: none; }
QProgressBar { background-color: @TRACK; border: none; border-radius: 4px; text-align: center; }
QProgressBar::chunk { background-color: @ACCENT; border-radius: 4px; }
"""
PANEL = """
#ritaPanel { background-color: @WINDOW; }
QPushButton { padding: 2px 10px; }
QListView::item { padding: 1px 0; }
"""


def fill(sheet: str) -> str:
    """Byter namnen på färgerna, som @CARD, mot färgerna i temat som gäller nu."""
    sheet = sheet.replace("@ICONS", ICONS)
    for name, colours in TOKENS.items():
        sheet = sheet.replace("@" + name, colours[theme.is_dark()])
    return sheet


def style() -> str:
    """Formatmallen för temat som gäller nu."""
    return fill(STYLE)


def panel_style() -> str:
    """Samma stil för en panel som ligger fast i QGIS. Den är tätare än en dialog, så att kartan får mer plats."""
    return fill(STYLE + PANEL)


def background() -> QColor:
    """Tät: genom en genomskinlig dialog lyser texten i fönstret bakom."""
    return QColor(GREY[theme.is_dark()])


def roomy(width: int, room: QSize) -> int:
    """Dialogens bredd när den öppnas: en av två, så att fönstren ligger lika. En dialog som behöver mer får det, om skärmen
    räcker."""
    wanted = min(SMALL if width <= FEW_FIELDS else WIDTH, int(room.width() * SHARE))
    return min(max(width, wanted), room.width())


def card(content: QLayout) -> QGroupBox:
    """En ruta utan rubrik för uppgifter som hör ihop."""
    box = QGroupBox()
    box.setProperty("card", "plain")
    box.setLayout(content)
    return box


def dress_group(group: QGroupBox) -> None:
    """Gruppen blir en ruta. En lista eller tabell är redan en ruta, och då får gruppen ingen egen."""
    if group.property("card") is None and any(isinstance(child, QAbstractItemView) and child.parent() is group
                                              for child in group.findChildren(QAbstractItemView)):
        group.setProperty("card", "none")
    group.layout().setContentsMargins(*((0, 2, 0, 4) if group.property("card") == "none" else (10, 9, 10, 9)))
    group.style().unpolish(group)
    group.style().polish(group)


EXPANDING = (QSizePolicy.Policy.Expanding, QSizePolicy.Policy.MinimumExpanding)


def _grows(item, hidden: bool = False) -> bool:
    """Om något i layouten har nytta av mer höjd, som en lista eller ett textfält. Med ``hidden`` räknas även det som är
    dolt just nu."""
    if item.layout() is not None:
        inner = item.layout()
        return any(_grows(inner.itemAt(index), hidden) for index in range(inner.count()))
    if item.spacerItem() is not None:
        return bool(item.expandingDirections() & Qt.Orientation.Vertical)
    widget = item.widget()
    if widget is None or widget.maximumHeight() < UNLIMITED or widget.isHidden() and not hidden:
        return False
    return widget.sizePolicy().verticalPolicy() in EXPANDING or (
        widget.layout() is not None and _grows(widget.layout(), hidden))


def _filler() -> QSpacerItem:
    return QSpacerItem(0, 0, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Expanding)


def gather(window: QWidget) -> None:
    """Håller ihop innehållet när fönstret görs större. Qt sprider annars ut den höjd som blir över mellan fälten."""
    for widget in window.findChildren(QWidget):
        policy = widget.sizePolicy()
        if widget.minimumHeight() == widget.maximumHeight() and policy.verticalPolicy() in EXPANDING:
            policy.setVerticalPolicy(QSizePolicy.Policy.Fixed)
            widget.setSizePolicy(policy)
    pages = [window]
    for area in window.findChildren(QScrollArea):
        pages.append(area.widget())
    for stack in window.findChildren(QStackedWidget):  # även sidorna i en QTabWidget
        pages.extend(stack.widget(index) for index in range(stack.count()))
    for page in pages:
        layout = page.layout() if page is not None else None
        if layout is None or _grows(layout):
            continue
        if isinstance(layout, QBoxLayout) and layout.direction() == QBoxLayout.Direction.TopToBottom:
            last = layout.itemAt(layout.count() - 1)
            buttons = last is not None and isinstance(last.widget(), QDialogButtonBox)  # knapparna ligger kvar längst ned
            for index in range(layout.count()):
                if _grows(layout.itemAt(index), True) and layout.stretch(index) == 0:
                    layout.setStretch(index, 1)  # visas listan senare får den höjden
            layout.insertItem(layout.count() - 1 if buttons else layout.count(), _filler())
        elif isinstance(layout, QFormLayout):
            layout.addItem(_filler())
        elif isinstance(layout, QGridLayout):
            layout.setRowStretch(layout.rowCount(), 1)


def line(parent=None) -> QFrame:
    """En tunn linje, som den under rubrikraden."""
    rule = QFrame(parent)
    rule.setObjectName("windowLine")
    rule.setFixedHeight(1)
    return rule


class TitleBar(QWidget):
    """Ikon, fönstrets namn och kryss. Fönstret flyttas genom att man drar här."""

    def __init__(self, window: QDialog, closable: bool = True):
        super().__init__(window)
        self._grabbed = None  # pekarens plats i fönstret, om systemet inte kan flytta det åt oss
        self.icon = QLabel()
        if window.testAttribute(Qt.WidgetAttribute.WA_SetWindowIcon):
            self.icon.setPixmap(window.windowIcon().pixmap(QSize(ICON, ICON)))
        else:
            self.icon.hide()
        self.title = QLabel(window.windowTitle())
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        self.title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        font = self.title.font()
        font.setBold(True)
        font.setPointSizeF(font.pointSizeF() * 1.15)
        self.title.setFont(font)
        window.windowTitleChanged.connect(self.title.setText)
        self.close_button = QToolButton()
        self.close_button.setObjectName(CLOSE)
        self.close_button.setText("✕")
        self.close_button.setToolTip("Stäng")
        self.close_button.setAccessibleName("Stäng fönstret")
        self.close_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.close_button.setVisible(closable)
        self.close_button.clicked.connect(window.close)
        row = QHBoxLayout()
        row.setContentsMargins(MARGINS[0], 9, 8, 7)
        row.setSpacing(8)
        row.addWidget(self.icon)
        row.addWidget(self.title, 1)
        row.addWidget(self.close_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addLayout(row)
        layout.addWidget(line())
        # hela namnet får plats i bredd, men ett långt namn får inte göra fönstret bredare än skärmen
        needed = self.title.fontMetrics().horizontalAdvance(window.windowTitle()) + ICON + 80
        self.setMinimumWidth(min(needed, 420))

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt-namn
        if event.button() != Qt.MouseButton.LeftButton:
            return
        handle = self.window().windowHandle()
        if handle is None or not handle.startSystemMove():
            self._grabbed = event.globalPosition().toPoint() - self.window().pos()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._grabbed is not None:
            self.window().move(event.globalPosition().toPoint() - self._grabbed)

    def mouseReleaseEvent(self, _event) -> None:  # noqa: N802
        self._grabbed = None


class Edge(QWidget):
    """En osynlig kant som fönstrets storlek ändras i."""

    def __init__(self, window: QDialog, edges: Qt.Edge, cursor: Qt.CursorShape):
        super().__init__(window)
        self.edges = edges
        self.setCursor(cursor)

    def place(self, size: QSize) -> None:
        left, right = bool(self.edges & Qt.Edge.LeftEdge), bool(self.edges & Qt.Edge.RightEdge)
        top, bottom = bool(self.edges & Qt.Edge.TopEdge), bool(self.edges & Qt.Edge.BottomEdge)
        corner = (left or right) and (top or bottom)
        thick = 2 * EDGE if corner else EDGE
        x = 0 if left else size.width() - thick if right else 2 * EDGE
        y = 0 if top else size.height() - thick if bottom else 2 * EDGE
        self.setGeometry(x, y, thick if left or right else size.width() - 4 * EDGE,
                         thick if top or bottom else size.height() - 4 * EDGE)
        self.raise_()

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt-namn
        handle = self.window().windowHandle()
        if event.button() == Qt.MouseButton.LeftButton and handle is not None:
            self.window().user_resizes()
            handle.startSystemResize(self.edges)


def _edges(window: QDialog) -> list[Edge]:
    left, right, top, bottom = Qt.Edge.LeftEdge, Qt.Edge.RightEdge, Qt.Edge.TopEdge, Qt.Edge.BottomEdge
    shape = Qt.CursorShape
    return [Edge(window, edges, cursor) for edges, cursor in (
        (left, shape.SizeHorCursor), (right, shape.SizeHorCursor), (top, shape.SizeVerCursor), (bottom, shape.SizeVerCursor),
        (left | top, shape.SizeFDiagCursor), (right | bottom, shape.SizeFDiagCursor),
        (right | top, shape.SizeBDiagCursor), (left | bottom, shape.SizeBDiagCursor))]


class _Styled:
    """Det som är gemensamt för pluginets fönster. Rubrikraden läggs dit när fönstret visas, för då är innehållet klart."""

    RESIZABLE = CLOSABLE = True
    title_bar = None
    _handles: tuple = ()
    _size_before: Optional[QSize] = None  # storleken innan användaren drog i en kant

    def _style_window(self) -> None:
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)  # hörnen utanför rundningen
        self.setStyleSheet("")

    def setStyleSheet(self, sheet: str) -> None:  # noqa: N802 - Qt-namn
        """En dialogs egna regler läggs till efter de gemensamma."""
        super().setStyleSheet(style() + fill(sheet))

    def _dress(self) -> None:
        layout = self.layout()
        if self.title_bar is not None or layout is None:
            return
        self.title_bar = TitleBar(self, self.CLOSABLE)
        layout.setMenuBar(self.title_bar)  # Qt:s plats för en rad ovanför innehållet, utanför marginalerna
        layout.setContentsMargins(*MARGINS)
        for box in self.findChildren(QDialogButtonBox):
            self._mark_primary(box)
        for group in self.findChildren(QGroupBox):
            if group.layout() is not None and not group.objectName():
                dress_group(group)
        for area in self.findChildren(QScrollArea):
            for page in (area.viewport(), area.widget()):
                if page is not None:
                    page.setAutoFillBackground(False)  # Qt fyller annars sidan med temats egen grå
        for spin in self.findChildren(QAbstractSpinBox):
            if not isinstance(spin, QDateTimeEdit) and spin.findChild(QLineEdit) is not None:
                spin.findChild(QLineEdit).setTextMargins(4, 0, 0, 0)  # formatmallens luft når inte fältet inuti
        gather(self)
        if self.RESIZABLE and layout.sizeConstraint() != QLayout.SizeConstraint.SetFixedSize:
            self._handles = tuple(_edges(self))
            self._set_size(layout)

    def _set_size(self, layout: QLayout) -> None:
        """Storleken som dialogen har valt, eller den innehållet vill ha. Den ryms i kartan om innehållet gör det, så att
        panelerna bredvid syns. Qt:s egen storlek går inte över två tredjedelar av skärmens höjd, och då kläms innehållet."""
        chosen = self.testAttribute(Qt.WidgetAttribute.WA_Resized)
        size = self.size() if chosen else self.sizeHint().expandedTo(self.minimumSize())  # en dialog kan ha fält som heter width
        room, field = self.screen().availableGeometry().size(), self._field().size()
        least = layout.totalMinimumSize().expandedTo(self.minimumSize())
        kept = self.remembered_size()
        if kept is not None:  # så stor som användaren gjorde den senast, men innehållet ska alltid få plats
            width = min(max(kept.width(), least.width()), room.width())
            self.resize(width, min(max(kept.height(), self._least_height(width)), room.height()))
            return
        width = roomy(size.width(), room)
        width = min(max(min(width, field.width()), least.width(), min(width, FEW_FIELDS)), room.width())
        height = size.height() + (self.title_bar.sizeHint().height() if chosen else 0)
        if layout.hasHeightForWidth():
            needed = layout.totalHeightForWidth(width)
            height = max(height, needed) if chosen else max(needed, self.minimumHeight())  # bredare: färre rader text
        else:
            height = max(height, layout.totalMinimumSize().height())
        height = max(min(height, field.height()), self._least_height(width), min(height, ENOUGH))
        self.resize(width, min(height, room.height()))

    def _least_height(self, width: int) -> int:
        """Lägsta höjden som innehållet får plats i, med rubrikraden."""
        layout = self.layout()
        if not layout.hasHeightForWidth():
            return layout.totalMinimumSize().height()
        return max(layout.minimumHeightForWidth(width) + self.title_bar.sizeHint().height(), self.minimumHeight())

    def _field(self) -> QRect:
        """Ytan som dialogen helst håller sig inom: kartan, nedanför QGIS meddelanden. Syns ingen karta är det skärmen."""
        over = self._over()
        if over is None or not over.isVisible():
            return self.screen().availableGeometry()
        whole = QRect(over.mapToGlobal(QPoint(0, 0)), over.size()).intersected(over.screen().availableGeometry())
        return whole.adjusted(BESIDE, TOP, -BESIDE, -BESIDE)

    def _over(self) -> Optional[QWidget]:
        """Det som dialogen öppnas över: kartan, eller fönstret som den hör till, till exempel layouten."""
        iface = utils.iface
        parent = self.parentWidget()
        root = parent.window() if parent is not None else None
        while root is not None and root.parentWidget() is not None:
            root = root.parentWidget().window()
        if iface is not None and (root is None or root is iface.mainWindow()):
            return iface.mapCanvas()
        return root

    def place(self) -> None:
        """Alla dialoger öppnas på samma ställe: mitt över kartan i sidled, nedanför QGIS meddelanden, och alltid helt på
        skärmen."""
        over = self._over()
        if over is None or not over.isVisible():
            return
        room = over.screen().availableGeometry()
        spot = over.mapToGlobal(QPoint((over.width() - self.width()) // 2, TOP))
        self.move(max(room.left(), min(spot.x(), room.right() + 1 - self.width())),
                  max(room.top(), min(spot.y(), room.bottom() + 1 - self.height())))

    @staticmethod
    def _mark_primary(box: QDialogButtonBox) -> None:
        """Knappen som gör det dialogen är till för får färg. Stäng och Avbryt är aldrig det."""
        for button in box.buttons():
            if isinstance(button, QPushButton) and box.buttonRole(button) == QDialogButtonBox.ButtonRole.AcceptRole:
                button.setProperty("primary", True)
                button.setIcon(QIcon())  # ikonernas färger syns inte mot den blå knappen
                button.style().unpolish(button)
                button.style().polish(button)
                return

    def setVisible(self, visible: bool) -> None:  # noqa: N802 - Qt-namn
        opens = visible and not self.isVisible()
        if visible:
            self._dress()
        if opens:
            self.place()
        if not visible:
            self._remember_size()
        super().setVisible(visible)
        if opens:
            self.place()  # frågor och en del dialoger får sin storlek först när de visas

    def user_resizes(self) -> None:
        """Anropas när användaren börjar dra i en kant."""
        if self._size_before is None:
            self._size_before = self.size()

    def remembered_size(self) -> Optional[QSize]:
        """Storleken som användaren gav fönstret senast, eller None."""
        try:
            width, height = (int(part) for part in str(QgsSettings().value(f"{SIZES}/{type(self).__name__}", "")).split("x"))
        except ValueError:
            return None
        return QSize(width, height) if width > 0 and height > 0 else None

    def _chosen_size(self) -> QSize:
        return self.size()

    def _remember_size(self) -> None:
        """Bara en storlek som användaren själv har valt sparas, inte den som skärmen eller innehållet har gett."""
        if self._size_before is None or self.size() == self._size_before:
            return
        size = self._chosen_size()
        QgsSettings().setValue(f"{SIZES}/{type(self).__name__}", f"{size.width()}x{size.height()}")

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        for edge in self._handles:
            edge.place(event.size())

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(255, 255, 255, 60) if theme.is_dark() else QColor(0, 0, 0, 70)))
        painter.setBrush(background())
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), RADIUS, RADIUS)


class DialogWindow(_Styled, QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._style_window()


class AppWindow(_Styled, QMainWindow):
    """Ett större fönster med egna steg, som Tagga planbeskrivning. Det ser ut som dialogerna, men kan även minimeras och fylla
    skärmen. ``set_header`` får raden överst, som fönstret flyttas i."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._grabbed = None
        self._header: Optional[QWidget] = None
        self._style_window()
        self.setContentsMargins(1, 1, 1, RADIUS)  # innehållet ligger innanför de rundade hörnen

    def set_header(self, header: QFrame) -> None:
        self._header = header
        header.installEventFilter(self)
        for text, name, tip, action in (("–", "windowMinimize", "Minimera", self.showMinimized),
                                        ("□", "windowMaximize", "Fyll skärmen, eller återställ storleken", self.toggle_full),
                                        ("✕", CLOSE, "Stäng", self.close)):
            button = QToolButton()
            button.setObjectName(name)
            button.setText(text)
            button.setToolTip(tip)
            button.setAccessibleName("Stäng fönstret" if name == CLOSE else tip)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.clicked.connect(lambda _checked=False, act=action: act())
            header.layout().addWidget(button)

    def toggle_full(self) -> None:
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 - Qt-namn
        if watched is self._header:
            if event.type() == QEvent.Type.MouseButtonDblClick:
                self.toggle_full()
                return True
            if event.type() == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
                handle = self.windowHandle()
                if handle is None or not handle.startSystemMove():
                    self._grabbed = event.globalPosition().toPoint() - self.pos()
            elif event.type() == QEvent.Type.MouseMove and self._grabbed is not None:
                self.move(event.globalPosition().toPoint() - self._grabbed)
            elif event.type() == QEvent.Type.MouseButtonRelease:
                self._grabbed = None
        return super().eventFilter(watched, event)

    def _dress(self) -> None:
        if self._handles:
            return
        super().setStyleSheet(self.styleSheet())  # sidor som lades till innan de fick ett fönster har inte fått sin stil
        self._handles = tuple(_edges(self))
        room, kept = self.screen().availableGeometry().size(), self.remembered_size()
        self.resize((kept or self.size()).expandedTo(self.minimumSizeHint()).boundedTo(room))

    def place(self) -> None:
        if not self.isMaximized():
            super().place()

    def _remember_size(self) -> None:
        if not self.isMaximized():
            super()._remember_size()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        for edge in self._handles:
            edge.setVisible(not self.isMaximized())


class MessageBox(_Styled, QMessageBox):
    """En fråga eller ett besked. Den stängs med sina knappar (eller Esc), så den har inget kryss."""

    RESIZABLE = CLOSABLE = False

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style_window()

    def _dress(self) -> None:
        super()._dress()
        chosen = self.defaultButton()
        if chosen is not None:
            for button in self.buttons():
                button.setProperty("primary", button is chosen)

    @classmethod
    def _ask(cls, icon, parent, title, text, buttons, default):
        box = cls(icon, title, text, buttons, parent)
        if default != QMessageBox.StandardButton.NoButton:
            box.setDefaultButton(default)
        return QMessageBox.StandardButton(box.exec())

    @classmethod
    def question(cls, parent, title, text,
                 buttons=QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                 defaultButton=QMessageBox.StandardButton.NoButton):  # noqa: N803 - Qt-namn
        return cls._ask(QMessageBox.Icon.Question, parent, title, text, buttons, defaultButton)

    @classmethod
    def warning(cls, parent, title, text, buttons=QMessageBox.StandardButton.Ok,
                defaultButton=QMessageBox.StandardButton.NoButton):  # noqa: N803
        return cls._ask(QMessageBox.Icon.Warning, parent, title, text, buttons, defaultButton)


class InputDialog(_Styled, QInputDialog):
    """En fråga med ett fält."""

    RESIZABLE = False

    def __init__(self, parent=None):
        super().__init__(parent)
        self._style_window()

    def _dress(self) -> None:
        self.sizeHint()  # QInputDialog lägger ut sina fält först när storleken behövs
        super()._dress()

    @classmethod
    def getText(cls, parent, title, label, echo=QLineEdit.EchoMode.Normal, text=""):  # noqa: N802 - Qt-namn
        box = cls(parent)
        box.setWindowTitle(title)
        box.setLabelText(label)
        box.setTextEchoMode(echo)
        box.setTextValue(text)
        accepted = box.exec() == QDialog.DialogCode.Accepted
        return (box.textValue() if accepted else ""), accepted

    @classmethod
    def getItem(cls, parent, title, label, items, current=0, editable=True):  # noqa: N802
        box = cls(parent)
        box.setWindowTitle(title)
        box.setLabelText(label)
        box.setComboBoxItems(items)
        box.setComboBoxEditable(editable)
        box.setTextValue(items[current])
        accepted = box.exec() == QDialog.DialogCode.Accepted
        return (box.textValue() if accepted else items[current]), accepted
