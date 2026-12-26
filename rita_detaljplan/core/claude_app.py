"""Startar Claude-appen, och hittar den på Windows för att öppna tillägget i den.

Dagens installation av Claude på Windows är ett apppaket som inte alltid kopplar sig till ``.mcpb``-filer. Då vet Windows inte
vad filen ska öppnas med, så programmet letas upp här och får filen direkt."""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Optional

from qgis.PyQt.QtCore import QProcess

PACKAGE = "Claude_pzs8sxrjxfjjc"
PACKAGES = r"Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel\Repository\Packages"


def _version(name: str) -> tuple:
    """Versionen i ett paketnamn, ``Claude_1.2.3.0_x64__pzs8sxrjxfjjc``, eller i en mapp, ``app-1.2.3``."""
    digits = name.replace("app-", "").split("_")
    text = digits[1] if len(digits) > 1 else digits[0]
    return tuple(int(part) for part in text.split(".") if part.isdigit())


def _package_roots() -> list:
    """Mapparna för de Claude-paket som är installerade för användaren, nyast först."""
    import winreg

    name, _, publisher = PACKAGE.partition("_")
    found = []
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, PACKAGES) as packages:
            for index in range(winreg.QueryInfoKey(packages)[0]):
                full = winreg.EnumKey(packages, index)
                if full.startswith(name + "_") and full.endswith("__" + publisher):
                    with winreg.OpenKey(packages, full) as key:
                        found.append((_version(full), Path(winreg.QueryValueEx(key, "PackageRootFolder")[0])))
    except OSError:
        pass  # inget paket: den äldre installationen provas i stället
    return [root for _number, root in sorted(found, key=lambda item: item[0], reverse=True)]


def find() -> Optional[Path]:
    """Claude-appens programfil, eller None. Bara på Windows; på andra system öppnas tillägget med systemets filkoppling."""
    if sys.platform != "win32":
        return None
    candidates = [root / "app" / "claude.exe" for root in _package_roots()]
    old = Path(os.environ.get("LOCALAPPDATA", "")) / "AnthropicClaude"
    candidates += [folder / "claude.exe" for folder in sorted(old.glob("app-*"), key=lambda f: _version(f.name), reverse=True)]
    for program in candidates:
        try:
            if program.is_file():
                return program
        except OSError:
            continue
    return None


def start() -> bool:
    """Startar Claude-appen, eller tar fram dess fönster. False om appen inte hittades eller inte gick att starta."""
    if sys.platform == "darwin":
        return QProcess.startDetached("/usr/bin/open", ["-a", "Claude"])[0]
    program = find()
    return program is not None and QProcess.startDetached(str(program), [])[0]


def open_bundle(bundle: Path) -> bool:
    """Startar Claude-appen med tillägget. False om appen inte hittades eller inte gick att starta."""
    program = find()
    if program is None:
        return False
    started, _pid = QProcess.startDetached(str(program), [str(bundle)])
    return started
