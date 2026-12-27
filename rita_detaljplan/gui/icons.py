"""Pluginets ikoner, i den variant som syns i QGIS tema: ``icons`` i ljust tema och ``icons/dark`` i mörkt.

De mörka görs av de ljusa med ``tools/build_dark_icons.py``. Temat läses när ikonen hämtas; QGIS byter tema först efter en
omstart. Filen är gemensam för Rita Detaljplan och Rita Översiktsplan."""
from __future__ import annotations

from pathlib import Path

from qgis.PyQt.QtGui import QIcon

from . import theme

ICONS = Path(__file__).resolve().parent.parent / "icons"


def icon(name: str) -> QIcon:
    path = ICONS / "dark" / name if theme.is_dark() else ICONS / name
    return QIcon(str(path if path.exists() else ICONS / name))
