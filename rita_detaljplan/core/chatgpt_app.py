"""Kopplar ihop ChatGPT-appen med Rita Detaljplan.

ChatGPT-appen startar lokala MCP-servrar som står i ``~/.codex/config.toml``. ``install`` lägger bryggan (``mcp/bridge.py``)
och listan över verktyg i en mapp i QGIS-profilen och skriver in den i filen. Allt annat i filen lämnas som det är: resultatet
läses tillbaka och jämförs innan det sparas, och originalet sparas bredvid."""
from __future__ import annotations

import json
import os
import re
import sys
import tomllib
from pathlib import Path

from qgis.PyQt.QtCore import QUrl
from qgis.PyQt.QtGui import QDesktopServices

from .mcp_bundle import PLUGIN, fingerprint, listing

NAME = "rita-detaljplan"
SCRIPT = "bridge.py"
BACKUP = "config.fore-rita-detaljplan.toml"


class ConfigError(RuntimeError):
    """Appens inställningsfil kunde inte ändras. Texten är till användaren."""


def config_file() -> Path:
    return Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "config.toml"


def python() -> Path:
    """Pythontolken som följer med QGIS. ``sys.executable`` är QGIS själv i Windows."""
    names = ("python.exe", "python3.exe") if sys.platform == "win32" else ("bin/python3",)
    for folder in (sys.prefix, sys.base_prefix):
        for name in names:
            if (Path(folder) / name).is_file():
                return Path(folder) / name
    raise ConfigError("Hittade inte den Python som följer med QGIS.")


def _entry(values: dict) -> str:
    """Tabellen i TOML. Strängar, tal, sant/falskt och listor av strängar skrivs likadant i JSON och TOML."""
    lines = [f"[mcp_servers.{NAME}]"]
    for key, value in values.items():
        name = key if re.fullmatch(r"[A-Za-z0-9_-]+", key) else json.dumps(key)
        lines.append(f"{name} = {json.dumps(value, ensure_ascii=False)}")
    return "\n".join(lines) + "\n"


def with_server(text: str, command: str, args: list) -> str:
    """Inställningsfilens text med bryggan inskriven. Användarens egna val för den (som ``enabled``) behålls."""
    try:
        before = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"ChatGPT-appens inställningsfil gick inte att läsa: {exc}") from exc
    servers = before.get("mcp_servers", {})
    old = servers.get(NAME, {}) if isinstance(servers, dict) else {}
    kept = {key: value for key, value in old.items() if isinstance(value, (str, bool, int, list)) and key not in ("command", "args")}
    head = re.compile(rf"\s*\[\s*mcp_servers\s*\.\s*[\"']?{NAME}[\"']?\s*\]")
    lines, inside = [], False
    for line in text.splitlines(keepends=True):
        if line.lstrip().startswith("["):
            inside = bool(head.match(line))
        if not inside:
            lines.append(line)
    rest = "".join(lines).rstrip()
    result = (rest + "\n\n" if rest else "") + _entry({"command": command, "args": args, **kept})
    expected = {**before, "mcp_servers": {**servers, NAME: {**old, "command": command, "args": args}}}
    try:
        same = tomllib.loads(result) == expected
    except tomllib.TOMLDecodeError:
        same = False
    if not same:
        raise ConfigError("ChatGPT-appens inställningsfil är skriven på ett sätt som pluginet inte kan ändra säkert.")
    return result


def install(folder: Path, channel: str) -> Path:
    """Lägger bryggan i ``folder`` och skriver in den i ChatGPT-appens inställningar. Returnerar inställningsfilen."""
    config = config_file()
    try:
        folder.mkdir(parents=True, exist_ok=True)
        (folder / SCRIPT).write_bytes((PLUGIN / "mcp" / SCRIPT).read_bytes())
        (folder / "tools.json").write_text(json.dumps(listing(SCRIPT), ensure_ascii=False, indent=2), encoding="utf-8")
        original = config.read_bytes() if config.exists() else b""
        text = with_server(original.decode("utf-8-sig"), str(python()), ["-I", str(folder / SCRIPT), channel]).encode("utf-8")
        if text != original:
            config.parent.mkdir(parents=True, exist_ok=True)
            if original:
                config.with_name(BACKUP).write_bytes(original)
            fresh = config.with_name(config.name + ".tmp")
            fresh.write_bytes(text)
            os.replace(fresh, config)
    except (OSError, UnicodeDecodeError) as exc:
        raise ConfigError(f"Kopplingen till ChatGPT kunde inte installeras: {exc}") from exc
    return config


def needs_update() -> bool:
    """Om bryggan är installerad men gammal, eller pekar på en Python som inte längre finns (QGIS har uppdaterats)."""
    try:
        entry = tomllib.loads(config_file().read_text(encoding="utf-8-sig"))["mcp_servers"][NAME]
        script = Path(entry["args"][1])
        build = json.loads(script.with_name("tools.json").read_text(encoding="utf-8"))["build"]
    except FileNotFoundError as exc:
        return Path(str(exc.filename)) != config_file()  # utan inställningsfil är inget installerat
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        return False
    return build != fingerprint(SCRIPT) or not Path(entry["command"]).is_file()


def start() -> bool:
    """Öppnar en ny lokal chatt i ChatGPT-appen. False om appen inte finns."""
    return QDesktopServices.openUrl(QUrl("codex://threads/new"))
