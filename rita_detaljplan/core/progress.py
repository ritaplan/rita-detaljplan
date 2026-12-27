"""Hur långt ett moment har kommit, och om användaren vill avbryta det.

Momenten (utcheckning, export, arkivpaket …) talar om vad de gör med ``report``. Finns det ett fönster som visar förloppet får
det veta det, annars händer ingenting. Trycker användaren på Avbryt kastar nästa ``report`` ``Cancelled``, och momentet städar
efter sig som vid ett fel. Det som inte får avbrytas halvvägs ligger i ``locked``. Filen är gemensam för Rita Detaljplan och
Rita Översiktsplan."""
from __future__ import annotations

import threading
from contextlib import contextmanager
from typing import Optional, Protocol


class Cancelled(Exception):
    """Användaren avbröt."""

    cancelled = True  # för moduler som måste gå att läsa in ensamma, som ``archive``

    def __init__(self):
        super().__init__("Avbrutet.")


class Listener(Protocol):
    def show(self, heading: str, text: str, share: Optional[float], now: bool, locked: bool) -> None: ...

    def wants_to_cancel(self) -> bool: ...


_listener: Optional[Listener] = None
_locks = 0
_part: Optional[tuple[str, int, int]] = None  # rubrik, nummer (från 0) och antal, när flera planer behandlas i följd


def active() -> bool:
    return _listener is not None


@contextmanager
def listen(listener: Listener):
    global _listener
    before, _listener = _listener, listener
    try:
        yield listener
    finally:
        _listener = before


@contextmanager
def locked():
    """Går inte att avbryta: till exempel medan planens lager byter plats."""
    global _locks
    _locks += 1
    try:
        yield
    finally:
        _locks -= 1


@contextmanager
def part(heading: str, number: int, total: int):
    """En plan av flera. Stapeln visar då hela arbetet, inte bara den planen."""
    global _part
    before, _part = _part, (heading, number, total)
    try:
        report("")
        yield
    finally:
        _part = before


def report(text: str, done: Optional[int] = None, total: Optional[int] = None, now: bool = False) -> None:
    """``done`` av ``total`` är klart. ``now``: visa fönstret direkt, eftersom nästa steg kan ta tid utan att höra av sig."""
    if _listener is None or threading.current_thread() is not threading.main_thread():
        return
    if not _locks and _listener.wants_to_cancel():
        raise Cancelled()
    share = done / total if done is not None and total else None
    heading = ""
    if _part is not None:
        heading, number, count = _part
        share = (number + (share or 0.0)) / count if count > 1 else share
        heading = f"{heading} ({number + 1} av {count})" if count > 1 else heading
    _listener.show(heading, text, share, now, bool(_locks))
    if not _locks and _listener.wants_to_cancel():
        raise Cancelled()
