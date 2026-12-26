"""Färger för text och fält i dialogerna, som går att läsa både i ljust och mörkt tema.

QGIS har mörka teman (Night Mapping, Blend of Gray). Där är mörkt rött eller en gråad etikett nästan osynlig, så färgerna
väljs efter temats egen bakgrund när en dialog öppnas. Alla har minst kontrasten 4,5:1 mot bakgrunden (WCAG AA). Filen är
gemensam för Rita Detaljplan och Rita Översiktsplan."""
from __future__ import annotations

from qgis.PyQt.QtGui import QBrush, QColor, QGuiApplication, QPalette
from qgis.PyQt.QtWidgets import QLabel

# (ljust tema, mörkt tema)
COLOURS = {
    "error": ("#b3261e", "#ffa9a1"),
    "warning": ("#855300", "#f2b84b"),
    "good": ("#197537", "#7ddc97"),
    "muted": ("#595959", "#c0c0c0"),  # förklarande text
    "link": ("#1f5f99", "#8ec5ff"),
}
REQUIRED = ("background-color: #fff3cd; color: #1f1f1f;", "background-color: #54451a; color: #ffffff;")  # gult: ska fyllas i
INVALID = ("background-color: #f8d7da; color: #1f1f1f;", "background-color: #5e2529; color: #ffffff;")  # rött: felskrivet


def is_dark() -> bool:
    return QGuiApplication.palette().color(QPalette.ColorRole.Window).lightness() < 128


def colour(kind: str) -> str:
    """Färgen som text (``#rrggbb``), till formatmallar och HTML."""
    return COLOURS[kind][is_dark()]


def brush(kind: str) -> QBrush:
    return QBrush(QColor(colour(kind)))


def text_style(kind: str) -> str:
    return f"color: {colour(kind)};"


def required_style() -> str:
    return REQUIRED[is_dark()]


def invalid_style() -> str:
    return INVALID[is_dark()]


def mute(label: QLabel) -> QLabel:
    """Dämpad färg för förklarande text. En avstängd etikett blir också grå, men så blek att den är svår att läsa."""
    label.setStyleSheet(text_style("muted"))
    return label
