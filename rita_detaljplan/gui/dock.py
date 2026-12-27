"""Pluginets paneler i QGIS huvudfönster. Filen är gemensam för Rita Detaljplan och Rita Översiktsplan."""
from __future__ import annotations

from typing import Optional

from qgis.PyQt import sip
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import QDockWidget, QWidget


def add_panel(iface, title: str, name: str, widget: QWidget,
              area: Qt.DockWidgetArea = Qt.DockWidgetArea.BottomDockWidgetArea) -> QDockWidget:
    """En ny panel med ``widget`` i. ``name`` är namnet som QGIS minns panelens plats under."""
    dock = QDockWidget(title)
    dock.setObjectName(name)
    dock.setWidget(widget)
    iface.addDockWidget(area, dock)
    return dock


def raise_panel(dock: QDockWidget) -> None:
    dock.show()
    dock.raise_()


def remove_panel(iface, dock: Optional[QDockWidget]) -> None:
    """Tar bort panelen när pluginet stängs av (den hör till QGIS huvudfönster)."""
    if dock is not None and not sip.isdeleted(dock):
        iface.removeDockWidget(dock)
        dock.deleteLater()
