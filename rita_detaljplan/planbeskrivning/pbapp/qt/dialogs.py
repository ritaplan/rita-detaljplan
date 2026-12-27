"""Pluginets egna fönster i QGIS, och Qt:s vanliga när programmet körs fristående."""
from . import IN_QGIS

if IN_QGIS:
    from ....gui.dialog_window import DialogWindow, MessageBox  # noqa: F401
else:
    from PySide6.QtWidgets import QDialog as DialogWindow  # noqa: F401
    from PySide6.QtWidgets import QMessageBox as MessageBox  # noqa: F401
