"""Listan över de planer man senast arbetade med, som visas under Öppna.

Listan sparas i QGIS användarprofil. En plan i en databas sparas med anslutningens namn, aldrig med adress eller lösenord.
Filen är gemensam för Rita Detaljplan och Rita Översiktsplan."""
from __future__ import annotations

import dataclasses
import json
import os
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Iterable, Optional

from qgis.core import QgsSettings

LIMIT = 5
WAIT = 0.5  # sekunder: så länge väntar menyn på besked om filerna finns (en nätverksenhet kan vara borta)
MONTHS = ("jan", "feb", "mars", "apr", "maj", "juni", "juli", "aug", "sep", "okt", "nov", "dec")


@dataclasses.dataclass(frozen=True)
class RecentPlan:
    """En plan i en fil (``path``) eller i en databas (``connection``, ``schema`` och ``plan_id``)."""
    name: str
    path: str = ""
    connection: str = ""
    schema: str = ""
    plan_id: str = ""
    kommun: str = ""
    status: str = ""
    project: str = ""  # projektfilen planen låg i, med bakgrundskarta och andra lager
    opened: str = ""  # tidpunkt (ISO 8601)

    @property
    def in_database(self) -> bool:
        return bool(self.connection)

    @property
    def key(self) -> tuple:
        if self.in_database:
            return self.connection, self.schema, self.plan_id
        return (os.path.normcase(os.path.abspath(self.path)),)

    @property
    def details(self) -> str:
        return ", ".join(text for text in (self.kommun, self.status) if text)

    @property
    def where(self) -> str:
        return " · ".join((self.connection, self.schema, self.plan_id)) if self.in_database else self.path


def _parse(data) -> Optional[RecentPlan]:
    if not isinstance(data, dict):
        return None
    names = [field.name for field in dataclasses.fields(RecentPlan)]
    plan = RecentPlan(**{name: str(data.get(name) or "") for name in names})
    return plan if plan.name and (plan.path or plan.in_database) else None


class RecentPlans:
    """``setting`` är inställningens nyckel: varje plugin har sin egen lista."""

    def __init__(self, setting: str):
        self._setting = setting

    def plans(self) -> list[RecentPlan]:
        """Planerna, den senaste först. En trasig inställning ger en tom lista."""
        try:
            stored = json.loads(str(QgsSettings().value(self._setting, "") or "[]"))
        except ValueError:
            return []
        found = [_parse(data) for data in stored] if isinstance(stored, list) else []
        return [plan for plan in found if plan is not None][:LIMIT]

    def add(self, plan: RecentPlan, now: Optional[datetime] = None) -> None:
        """Lägger planen först. Fanns den redan i listan ersätts den."""
        plan = dataclasses.replace(plan, opened=(now or datetime.now()).isoformat(timespec="seconds"))
        self._write([plan] + [other for other in self.plans() if other.key != plan.key])

    def clear(self) -> None:
        self._write([])

    def _write(self, plans: list[RecentPlan]) -> None:
        text = json.dumps([dataclasses.asdict(plan) for plan in plans[:LIMIT]], ensure_ascii=False)
        QgsSettings().setValue(self._setting, text)


def when(opened: str, today: Optional[date] = None) -> str:
    """Tidpunkten som man säger den: "i dag 14:20", "i går", "21 dec" eller "21 dec 2025"."""
    try:
        moment = datetime.fromisoformat(opened)
    except ValueError:
        return ""
    today = today or date.today()
    if moment.date() == today:
        return f"i dag {moment:%H:%M}"
    if moment.date() == today - timedelta(days=1):
        return "i går"
    text = f"{moment.day} {MONTHS[moment.month - 1]}"
    return text if moment.year == today.year else f"{text} {moment.year}"


def missing_files(plans: Iterable[RecentPlan], wait: float = WAIT) -> set[str]:
    """Sökvägarna till de planer vars fil inte finns. Den som inte hinner svara räknas som att den finns, så att menyn aldrig
    hänger sig på en nätverksenhet."""
    missing: set[str] = set()

    def look(path: str) -> None:
        if not Path(path).is_file():
            missing.add(path)

    threads = [threading.Thread(target=look, args=(plan.path,), daemon=True) for plan in plans if not plan.in_database]
    for thread in threads:
        thread.start()
    deadline = time.monotonic() + wait
    for thread in threads:
        thread.join(max(0.0, deadline - time.monotonic()))
    return set(missing)
