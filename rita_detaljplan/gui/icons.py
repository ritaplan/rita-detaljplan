"""Pluginets ikoner, i den variant som syns i QGIS tema: ``icons`` i ljust tema och ``icons/dark`` i mörkt.

De mörka görs av de ljusa med ``tools/build_dark_icons.py``. Temat läses när ikonen hämtas, och ``refresh``
byter dem som redan visas när man byter tema i QGIS. Filen är gemensam för Rita Detaljplan och Rita Översiktsplan."""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from qgis.PyQt.QtCore import QObject
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QAbstractButton, QAction

from . import theme

ICONS = Path(__file__).resolve().parent.parent / "icons"
_NAMES: dict[int, str] = {}  # ikonens nyckel i Qt -> filens namn; en kopia av ikonen har samma nyckel


def icon(name: str) -> QIcon:
    path = ICONS / "dark" / name if theme.is_dark() else ICONS / name
    found = QIcon(str(path if path.exists() else ICONS / name))
    _NAMES[found.cacheKey()] = name
    return found


def refresh(*roots: Optional[QObject]) -> None:
    """Byter pluginets ikoner i ``roots`` till varianten för temat som gäller nu."""
    for root in roots:
        if root is None:
            continue
        for item in (*root.findChildren(QAction), *root.findChildren(QAbstractButton)):
            name = _NAMES.get(item.icon().cacheKey())
            if name is not None:
                item.setIcon(icon(name))
