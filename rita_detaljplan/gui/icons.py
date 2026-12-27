"""Pluginets ikoner. Samma ikon används i ljust och mörkt tema: teckningen har en vit kant, så att de mörka linjerna syns också
mot en mörk bakgrund. Filen är gemensam för Rita Detaljplan och Rita Översiktsplan."""
from __future__ import annotations

from pathlib import Path

from qgis.PyQt.QtGui import QIcon

ICONS = Path(__file__).resolve().parent.parent / "icons"


def icon(name: str) -> QIcon:
    return QIcon(str(ICONS / name))
