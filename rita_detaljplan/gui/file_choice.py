"""Filrutor som också går att besvara utan mus.

``FileDialog`` är QGIS vanliga filruta. Har AI-assistenten i förväg sagt vilken fil det gäller (``answer``) används den i
stället, och ingen ruta öppnas. En fil som redan finns skrivs aldrig över på det sättet: den frågan ställs bara i filrutan."""
from __future__ import annotations

import fnmatch
import re
from pathlib import Path
from typing import Optional

from qgis.PyQt.QtWidgets import QFileDialog

_answer: Optional[Path] = None
problem = ""  # varför sökvägen inte gick att använda


def answer(path: str) -> None:
    """Sökvägen nästa filruta ska få. Tom text: filrutan visas som vanligt."""
    global _answer, problem
    _answer, problem = (Path(path).expanduser() if path else None), ""


def waiting() -> bool:
    return _answer is not None


def _take() -> Path:
    global _answer
    path, _answer = _answer, None
    return path


def _refuse(text: str) -> str:
    global problem
    problem = text
    return ""


def _fits(path: Path, name_filter: str) -> bool:
    patterns = [p for part in re.findall(r"\(([^)]*)\)", name_filter or "") for p in part.split()]
    return not patterns or any(fnmatch.fnmatch(path.name.lower(), p.lower()) for p in patterns if p != "*")


def _existing(name_filter: str) -> str:
    path = _take()
    if not path.is_absolute() or not path.is_file():
        return _refuse(f"Filen {path} finns inte. Ange hela sökvägen.")
    return str(path) if _fits(path, name_filter) else _refuse(f"Filen {path.name} har fel format. Välj {name_filter}.")


class FileDialog(QFileDialog):
    @staticmethod
    def getOpenFileName(parent=None, caption="", directory="", filter="", *args, **kwargs):  # noqa: A002, N802 - Qt-namn
        if waiting():
            return _existing(filter), filter
        return QFileDialog.getOpenFileName(parent, caption, directory, filter, *args, **kwargs)

    @staticmethod
    def getOpenFileNames(parent=None, caption="", directory="", filter="", *args, **kwargs):  # noqa: A002, N802
        if waiting():
            path = _existing(filter)
            return [path] if path else [], filter
        return QFileDialog.getOpenFileNames(parent, caption, directory, filter, *args, **kwargs)

    @staticmethod
    def getSaveFileName(parent=None, caption="", directory="", filter="", *args, **kwargs):  # noqa: A002, N802
        if not waiting():
            return QFileDialog.getSaveFileName(parent, caption, directory, filter, *args, **kwargs)
        return new_file(_take(), filter), filter

    @staticmethod
    def getExistingDirectory(parent=None, caption="", directory="", *args, **kwargs):  # noqa: N802
        if not waiting():
            return QFileDialog.getExistingDirectory(parent, caption, directory, *args, **kwargs)
        path = _take()
        return str(path) if path.is_absolute() and path.is_dir() else _refuse(f"Mappen {path} finns inte. Ange hela sökvägen.")


def new_file(path: Path, name_filter: str) -> str:
    """Sökvägen till en ny fil, eller en tom text (och ``problem``) om den inte går att använda."""
    if not path.is_absolute() or not path.parent.is_dir():
        return _refuse(f"Mappen {path.parent} finns inte. Ange hela sökvägen.")
    if path.exists():
        return _refuse(f"{path.name} finns redan. Välj ett annat namn, eller låt användaren välja filen själv.")
    return str(path) if _fits(path, name_filter) else _refuse(f"Filen {path.name} har fel format. Välj {name_filter}.")
