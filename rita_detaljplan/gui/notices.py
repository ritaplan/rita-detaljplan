"""Pluginets senaste meddelanden i QGIS meddelandefält. De försvinner efter några sekunder: listan låter AI-assistenten läsa dem."""
from __future__ import annotations

import time
from collections import deque

from qgis.core import Qgis

from . import messages

TITLE = "Rita Detaljplan"
LEVELS = {Qgis.MessageLevel.Warning: "Varning", Qgis.MessageLevel.Critical: "Fel"}
recent: deque = deque(maxlen=20)  # (löpnummer, klockslag, sort, text)
_count = 0


def push(bar, title: str, text: str, level=Qgis.MessageLevel.Info, seconds: int | None = None) -> None:
    global _count
    _count += 1
    recent.append((_count, time.strftime("%H:%M"), LEVELS.get(level, "Klart"), text))
    messages.push(bar, title, text, level, seconds)


def last() -> int:
    return _count


def since(number: int) -> list[str]:
    return [f"{kind}: {text}" for n, _clock, kind, text in recent if n > number]
