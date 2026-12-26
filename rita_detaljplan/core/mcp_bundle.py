"""Tillägget till Claude-appen: en ``.mcpb``-fil (zip) med bryggan ``mcp/index.js``, en ikon och beskrivningen av verktygen.

Filen byggs när användaren klickar på Installera, ur samma lista som pluginet använder, så att de alltid stämmer överens."""
from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path

from .ai_tools import INSTRUCTIONS, TOOLS

PLUGIN = Path(__file__).resolve().parent.parent
FILE_NAME = "rita-detaljplan.mcpb"


def plugin_version() -> str:
    for line in (PLUGIN / "metadata.txt").read_text(encoding="utf-8").splitlines():
        if line.startswith("version="):
            return line.partition("=")[2].strip()
    raise ValueError("Versionen saknas i metadata.txt.")


def fingerprint(script: str = "index.js") -> str:
    """Ändras bara när tillägget gör det, så att användaren inte behöver installera om det för varje ny version av pluginet."""
    content = json.dumps([INSTRUCTIONS, TOOLS], ensure_ascii=False).encode("utf-8")
    code = (PLUGIN / "mcp" / script).read_bytes().replace(b"\r\n", b"\n")
    return hashlib.sha256(content + code).hexdigest()[:12]


def listing(script: str = "index.js") -> dict:
    """Det bryggan behöver veta om verktygen, i filen ``tools.json`` bredvid den."""
    return {"version": plugin_version(), "build": fingerprint(script), "instructions": INSTRUCTIONS, "tools": TOOLS}


def manifest() -> dict:
    return {
        "manifest_version": "0.3", "name": "rita-detaljplan", "display_name": "Rita Detaljplan", "version": plugin_version(),
        "description": "Låter Claude läsa och rita i den detaljplan som är öppen i QGIS med pluginet Rita Detaljplan.",
        "long_description": "Kräver QGIS 4 med pluginet Rita Detaljplan. Claude når planen bara medan panelen AI-assistent är "
                            "öppen i QGIS. Inget sparas eller levereras: det gör du själv, och allt som ritats kan ångras.",
        "author": {"name": "Rita Plan", "url": "https://ritaplan.xyz"}, "homepage": "https://ritaplan.xyz",
        "license": "GPL-2.0-or-later", "icon": "icon.png",
        "server": {"type": "node", "entry_point": "index.js",
                   "mcp_config": {"command": "node", "args": ["${__dirname}/index.js"]}},
        "tools": [{"name": t["name"], "description": t["description"]} for t in TOOLS],
        "compatibility": {"platforms": ["win32", "darwin"]},
    }


def build(folder: Path) -> Path:
    """Skriver tillägget i mappen och returnerar filen."""
    target = Path(folder) / FILE_NAME
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as bundle:
        bundle.writestr("manifest.json", json.dumps(manifest(), ensure_ascii=False, indent=2))
        bundle.writestr("tools.json", json.dumps(listing(), ensure_ascii=False, indent=2))
        for name in ("index.js", "icon.png"):
            bundle.write(PLUGIN / "mcp" / name, name)
    return target
