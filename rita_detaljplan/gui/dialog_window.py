"""Pluginets fönster: samma stil för alla dialoger och frågor, den som AI-assistentens panel har.

Fönstret ritar sin egen ram: rundade hörn, en rubrikrad med ikon, namn och kryss, och lugna ytor utan ramar runt grupperna.
Det flyttas i rubrikraden och ändrar storlek i kanterna, som ett vanligt fönster. ``DialogWindow`` ersätter ``QDialog``,
``MessageBox`` ersätter ``QMessageBox`` och ``InputDialog`` ersätter ``QInputDialog``. Filen är gemensam för Rita Detaljplan
och Rita Översiktsplan."""
from __future__ import annotations

from pathlib import Path

from qgis.PyQt.QtCore import QRectF, QSize, Qt
from qgis.PyQt.QtGui import QColor, QIcon, QPainter, QPalette, QPen
from qgis.PyQt.QtWidgets import (QAbstractSpinBox, QApplication, QDateTimeEdit, QDialog, QDialogButtonBox, QFrame, QGroupBox, QHBoxLayout, QInputDialog, QLabel,
                                 QLayout, QLineEdit, QMessageBox, QPushButton, QScrollArea, QSizePolicy, QToolButton,
                                 QVBoxLayout, QWidget)

from . import theme

GREY = "#f5f5f5"  # samma ljusgrå som AI-assistentens panel
OPACITY = 0.97  # nästan tätt: bakom en dialog ligger ofta text, inte bara kartan
RADIUS, EDGE, ICON = 10, 6, 22
MARGINS = (14, 12, 14, 12)  # luften runt innehållet
CLOSE = "windowClose"  # kryssets namn, så att AI-assistenten kan skilja det från dialogens egen knapp Stäng
ICONS = (Path(__file__).resolve().parent.parent / "icons" / "controls").as_posix()

# (ljust tema, mörkt tema)
TOKENS = {
    "FIELD": ("#ffffff", "rgba(0, 0, 0, 70)"),
    "BORDER": ("rgba(0, 0, 0, 55)", "rgba(255, 255, 255, 60)"),
    "LINE": ("rgba(128, 128, 128, 70)", "rgba(160, 160, 160, 70)"),
    "BUTTON": ("rgba(0, 0, 0, 16)", "rgba(255, 255, 255, 24)"),
    "HOVER": ("rgba(0, 0, 0, 32)", "rgba(255, 255, 255, 44)"),
    "PRESSED": ("rgba(0, 0, 0, 52)", "rgba(255, 255, 255, 66)"),
    "ACCENT": ("#2f6fb5", "#2f6fb5"),
    "STRONGER": ("#275e9a", "#3f82cb"),
    "FOCUS": ("#2f6fb5", "#8ec5ff"),
    "SELECTED": ("rgba(47, 111, 181, 60)", "rgba(110, 170, 235, 90)"),
    "FAINT": ("#8a8a8a", "#8f8f8f"),
    "ARROWS": ("light", "dark"),
}
STYLE = """
QFrame#windowLine { background-color: @LINE; border: none; }
QToolButton { border: none; border-radius: 6px; padding: 4px; }
QToolButton:hover { background-color: @HOVER; }
QToolButton:pressed, QToolButton:checked { background-color: @PRESSED; }
QToolButton[button="true"] { background-color: @BUTTON; padding: 6px 12px; }
QToolButton[button="true"]:hover { background-color: @HOVER; }
QToolButton::menu-indicator { image: none; }
QPushButton { border: none; border-radius: 6px; padding: 6px 12px; background-color: @BUTTON; }
QPushButton:hover { background-color: @HOVER; }
QPushButton:pressed, QPushButton:checked { background-color: @PRESSED; }
QPushButton:focus { border: 1px solid @FOCUS; padding: 5px 11px; }
QPushButton:disabled { color: @FAINT; }
QPushButton[primary="true"] { background-color: @ACCENT; color: #ffffff; font-weight: bold; }
QPushButton[primary="true"]:hover { background-color: @STRONGER; }
QPushButton[primary="true"]:disabled { background-color: @BUTTON; color: @FAINT; }
QPushButton[compact="true"] { padding: 6px 2px; }
QLineEdit, QPlainTextEdit, QTextEdit, QComboBox, QAbstractSpinBox {
    background-color: @FIELD; border: 1px solid @BORDER; border-radius: 6px; padding: 3px 6px; }
QPlainTextEdit, QTextEdit { padding: 2px; }
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QComboBox:focus, QAbstractSpinBox:focus { border-color: @FOCUS; }
QLineEdit:disabled, QPlainTextEdit:disabled, QTextEdit:disabled, QComboBox:disabled, QAbstractSpinBox:disabled {
    background-color: transparent; color: @FAINT; }
QComboBox QLineEdit, QAbstractSpinBox QLineEdit, QAbstractItemView QLineEdit {
    background-color: transparent; border: none; border-radius: 0; padding: 0; }
QComboBox::drop-down, QDateEdit::drop-down {
    subcontrol-origin: border; subcontrol-position: center right; width: 22px; border: none; }
QComboBox::down-arrow, QDateEdit::down-arrow { image: url("@ICONS/down-@ARROWS.svg"); width: 10px; height: 10px; }
QAbstractSpinBox { padding-right: 20px; }
QAbstractSpinBox::up-button { subcontrol-origin: border; subcontrol-position: top right; width: 18px; border: none; }
QAbstractSpinBox::down-button { subcontrol-origin: border; subcontrol-position: bottom right; width: 18px; border: none; }
QAbstractSpinBox::up-button:hover, QAbstractSpinBox::down-button:hover { background-color: @HOVER; }
QAbstractSpinBox::up-arrow { image: url("@ICONS/up-@ARROWS.svg"); width: 8px; height: 8px; }
QAbstractSpinBox::down-arrow { image: url("@ICONS/down-@ARROWS.svg"); width: 8px; height: 8px; }
QCheckBox::indicator, QRadioButton::indicator, QAbstractItemView::indicator {
    width: 13px; height: 13px; background-color: @FIELD; border: 1px solid @FAINT; border-radius: 3px; }
QRadioButton::indicator { border-radius: 7px; }
QCheckBox::indicator:hover, QRadioButton::indicator:hover { border-color: @FOCUS; }
QCheckBox::indicator:checked, QAbstractItemView::indicator:checked {
    background-color: @ACCENT; border-color: @ACCENT; image: url("@ICONS/check.svg"); }
QRadioButton::indicator:checked { background-color: @ACCENT; border-color: @ACCENT; image: url("@ICONS/dot.svg"); }
QCheckBox::indicator:indeterminate { background-color: @ACCENT; border: 4px solid @FIELD; width: 7px; height: 7px; }
QCheckBox::indicator:disabled, QRadioButton::indicator:disabled { background-color: @BUTTON; border-color: @LINE; }
QCheckBox:disabled, QRadioButton:disabled { color: @FAINT; }
QgsColorButton { min-width: 60px; border: 1px solid @BORDER; }
QGroupBox { border: none; margin-top: 22px; padding: 0; font-weight: bold; }
QGroupBox::title { subcontrol-origin: margin; subcontrol-position: top left; padding: 2px 0; }
QTabWidget::pane { border: none; border-top: 1px solid @LINE; }
QTabBar { background: transparent; }
QTabBar::tab { background: transparent; border: none; border-bottom: 2px solid transparent; padding: 6px 10px; }
QTabBar::tab:hover { background-color: @BUTTON; border-top-left-radius: 6px; border-top-right-radius: 6px; }
QTabBar::tab:selected { border-bottom-color: @FOCUS; font-weight: bold; }
QListView, QTreeView, QTableView { background-color: @FIELD; border: 1px solid @LINE; border-radius: 6px;
    gridline-color: @LINE; selection-background-color: @SELECTED; selection-color: palette(text); }
QListView::item, QTreeView::item { padding: 2px; }
QListView::item:selected, QTreeView::item:selected, QTableView::item:selected {
    background-color: @SELECTED; color: palette(text); }
QHeaderView, QTableCornerButton::section { background: transparent; border: none; }
QHeaderView::section { background: transparent; border: none; border-bottom: 1px solid @LINE; padding: 4px; }
QScrollArea { background: transparent; border: none; }
QScrollBar:vertical { width: 8px; background: transparent; margin: 0; }
QScrollBar:horizontal { height: 8px; background: transparent; margin: 0; }
QScrollBar::handle { background: rgba(128, 128, 128, 120); border-radius: 4px; }
QScrollBar::handle:vertical { min-height: 24px; }
QScrollBar::handle:horizontal { min-width: 24px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: none; }
QProgressBar { background-color: @BUTTON; border: none; border-radius: 4px; text-align: center; }
QProgressBar::chunk { background-color: @ACCENT; border-radius: 4px; }
"""


def style() -> str:
    """Formatmallen för temat som gäller nu."""
    sheet = STYLE.replace("@ICONS", ICONS)
    for name, colours in TOKENS.items():
        sheet = sheet.replace("@" + name, colours[theme.is_dark()])
    return sheet


def background() -> QColor:
    colour = QApplication.palette().color(QPalette.ColorRole.Window) if theme.is_dark() else QColor(GREY)
    colour.setAlphaF(OPACITY)
    return colour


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

    def _style_window(self) -> None:
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)  # hörnen utanför rundningen
        self.setStyleSheet("")

    def setStyleSheet(self, sheet: str) -> None:  # noqa: N802 - Qt-namn
        """En dialogs egna regler läggs till efter de gemensamma."""
        super().setStyleSheet(style() + sheet)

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
            if group.layout() is not None and not group.objectName():  # utan ram behövs ingen luft innanför den
                group.layout().setContentsMargins(0, 2, 0, 4)
        for area in self.findChildren(QScrollArea):
            for page in (area.viewport(), area.widget()):
                if page is not None:
                    page.setAutoFillBackground(False)  # Qt fyller annars sidan med temats egen grå
        for spin in self.findChildren(QAbstractSpinBox):
            if not isinstance(spin, QDateTimeEdit) and spin.findChild(QLineEdit) is not None:
                spin.findChild(QLineEdit).setTextMargins(4, 0, 0, 0)  # formatmallens luft når inte fältet inuti
        if self.RESIZABLE and layout.sizeConstraint() != QLayout.SizeConstraint.SetFixedSize:
            self._handles = tuple(_edges(self))
            self._set_size(layout)

    def _set_size(self, layout: QLayout) -> None:
        """Storleken som dialogen har valt, eller den innehållet vill ha. Qt:s egen storlek går inte över två tredjedelar av
        skärmens höjd, och då kläms innehållet ihop."""
        chosen = self.testAttribute(Qt.WidgetAttribute.WA_Resized)
        size = self.size() if chosen else self.sizeHint().expandedTo(self.minimumSize())  # en dialog kan ha fält som heter width
        width, height = size.width(), size.height() + (self.title_bar.sizeHint().height() if chosen else 0)
        needed = layout.totalHeightForWidth(width) if layout.hasHeightForWidth() else layout.totalMinimumSize().height()
        height = max(height, needed)
        if self.screen() is not None:
            room = self.screen().availableGeometry().size()
            width, height = min(width, room.width()), min(height, room.height())
        self.resize(width, height)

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
        if visible:
            self._dress()
        super().setVisible(visible)

    def user_resizes(self) -> None:
        """Anropas när användaren börjar dra i en kant."""

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        for edge in self._handles:
            edge.place(event.size())

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(255, 255, 255, 70) if theme.is_dark() else QColor(0, 0, 0, 90)))
        painter.setBrush(background())
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), RADIUS, RADIUS)


class DialogWindow(_Styled, QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._style_window()


class MessageBox(_Styled, QMessageBox):
    """En fråga eller ett besked. Den stängs med sina knappar (eller Esc), så den har inget kryss."""

    RESIZABLE = CLOSABLE = False

    def __init__(self, *args):
        super().__init__(*args)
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
