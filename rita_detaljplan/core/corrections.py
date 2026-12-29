"""Användarens egna val för formuleringar i äldre planer: när användaren har bytt bestämmelse på en rad ur en pdf och importerat
den, föreslås samma bestämmelse nästa gång formuleringen dyker upp. Sparas i QGIS-profilen på den egna datorn."""
from __future__ import annotations

import json
from typing import Iterable

from qgis.core import QgsSettings

from . import old_plans

KEY = "rita_detaljplan/pdf_rattningar"
MAX = 300  # formuleringar; de äldsta glöms


def _read() -> dict[str, list[str]]:
    try:
        found = json.loads(str(QgsSettings().value(KEY, "") or "{}"))
    except json.JSONDecodeError:
        return {}
    if not isinstance(found, dict):
        return {}
    return {text: ids for text, ids in found.items() if isinstance(ids, list) and ids and all(isinstance(i, str) for i in ids)}


def remember(text: str, entry_ids: Iterable[str]) -> None:
    """Bestämmelserna som formuleringen blev. Det senaste valet gäller."""
    key, ids = old_plans.normalise(text), list(dict.fromkeys(entry_ids))
    if not ids or not any(c.isalpha() for c in key):
        return
    known = _read()
    known.pop(key, None)
    known[key] = ids
    QgsSettings().setValue(KEY, json.dumps(dict(list(known.items())[-MAX:]), ensure_ascii=False))


def chosen_before(text: str) -> list[str]:
    """Id för bestämmelserna som användaren valde förra gången, eller en tom lista."""
    known = _read()
    found = old_plans.closest(text, known)
    return known[found] if found else []


def usual(topic: str) -> list[str]:
    """Id för bestämmelserna som användaren senast valde för samma slags krav, skrivet på ett annat sätt."""
    for text, ids in reversed(_read().items()):
        if [t.name for t in old_plans.topics(text)] == [topic]:
            return ids
    return []


def count() -> int:
    return len(_read())


def forget() -> None:
    QgsSettings().remove(KEY)
