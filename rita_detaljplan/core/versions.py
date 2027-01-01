"""Planens version i NGP: vad som har ändrats sedan planen senast levererades.

En plan som redan finns i NGP uppdateras genom att den levereras igen med samma objektidentitet: den nya leveransen ersätter
den förra. Lantmäteriets specifikation för detaljplan 4.1 säger inte när ``objektversion`` ska räknas upp. Pluginet gör
så här: varje objekt som skiljer sig från den förra leveransen får nästa versionsnummer och ett nytt ``versionGiltigFran``,
och de som är oförändrade behåller sina. Planen räknas som ändrad så snart något i den är det.

För att kunna jämföra sparas ett avtryck av leveransen i planens metadata (``dp_meta``), så att det följer med planen i
filen och i databasen, också till kollegor och kopior. Avtrycket sparas när en plan har levererats till produktionsmiljön,
när en fil markeras som levererad och när en leverans importeras som samma plan. Saknas det levereras objekten med den
version de har i planens tabeller.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterable, Optional

from qgis.core import QgsProject

from . import checkout, storage
from .project import find_plan_group

META_KEY = "levererad"
_VERSION_KEYS = ("objektidentitet", "objektversion", "versionGiltigFran")


@dataclass(frozen=True)
class Changes:
    """Planens version i leveransen och vad som skiljer den från den förra. ``previous`` är None om pluginet inte vet att
    planen har levererats."""
    version: int = 1
    previous: Optional[int] = None
    added: int = 0
    changed: int = 0
    removed: int = 0

    @property
    def is_new_version(self) -> bool:
        return self.previous is not None and self.version != self.previous

    def describe(self) -> str:
        if self.previous is None:
            return ""
        if not self.is_new_version:
            return f"Planen är levererad förut som version {self.previous} och är oförändrad sedan dess."
        counts = [f"{count} {one if count == 1 else many}" for count, one, many in (
            (self.added, "ny", "nya"), (self.changed, "ändrad", "ändrade"), (self.removed, "borttagen", "borttagna")) if count]
        what = f" Bestämmelser: {', '.join(counts)}." if counts else " Inga bestämmelser är ändrade, bara planens uppgifter."
        return f"Planen är levererad förut. Nu blir den version {self.version} och ersätter version {self.previous}." + what


def _canonical(value):
    """Ordningen i listor med bara text (till exempel identiteter) betyder inget, och ska inte räknas som en ändring."""
    if isinstance(value, dict):
        return {key: _canonical(item) for key, item in value.items()}
    if isinstance(value, list):
        return sorted(value) if all(isinstance(item, str) for item in value) else [_canonical(item) for item in value]
    return value


def _print(properties: dict) -> str:
    content = {key: _canonical(value) for key, value in properties.items() if key not in _VERSION_KEYS}
    return hashlib.sha256(json.dumps(content, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:16]


def _objects(collection: dict) -> list[dict]:
    return [feature["properties"] for feature in collection["features"]]


def snapshot(collection: dict, differs: Optional[Iterable[str]] = None) -> dict:
    """Avtrycket av en leverans. ``differs``: identiteter på objekt som inte är likadana i det som faktiskt är levererat (till
    exempel bestämmelser som översattes vid importen) och därför ska räknas som ändrade nästa gång."""
    differs = set(differs or ())
    found = _objects(collection)
    return {"plan": found[0]["objektidentitet"],
            "objekt": {p["objektidentitet"]: [p["objektversion"], p["versionGiltigFran"],
                                              "" if p["objektidentitet"] in differs else _print(p)] for p in found}}


def apply(collection: dict, delivered: Optional[dict], now: Optional[str] = None) -> Changes:
    """Sätter version och datum på objekten i ``collection`` (ändras på plats), jämfört med avtrycket ``delivered``."""
    plan, *provisions = _objects(collection)
    if not delivered or delivered.get("plan") != plan["objektidentitet"]:
        return Changes(plan["objektversion"])
    before = delivered["objekt"]
    now = now or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    def set_version(properties: dict, force: bool = False) -> bool:
        version, valid_from, content = before[properties["objektidentitet"]]
        changed = force or content != _print(properties)
        properties["objektversion"] = version + 1 if changed else version
        properties["versionGiltigFran"] = now if changed else valid_from
        return changed

    known = [p for p in provisions if p["objektidentitet"] in before]
    changed = sum([set_version(p) for p in known])
    added = len(provisions) - len(known)
    removed = len(set(before) - {p["objektidentitet"] for p in provisions} - {plan["objektidentitet"]})
    set_version(plan, force=bool(changed or added or removed))
    return Changes(plan["objektversion"], before[plan["objektidentitet"]][0], added, changed, removed)


# -- var avtrycket ligger ------------------------------------------------------------------------
def place_of(project: QgsProject) -> Optional[storage.Storage]:
    """Där den aktiva planen hör hemma. En utcheckad plan hör hemma i databasen: där ser också kollegorna vad som är
    levererat, och det gäller även om utcheckningen kastas."""
    group = find_plan_group(project)
    return checkout.group_source(project, group) if group is not None else None


def read(place: Optional[storage.Storage]) -> Optional[dict]:
    """Avtrycket av den senaste leveransen, eller None om det saknas eller inte går att tolka."""
    try:
        data = json.loads(place.read_meta().get(META_KEY) or "null") if place is not None else None
        if isinstance(data, dict) and isinstance(data["plan"], str) and data["plan"] in data["objekt"] and all(
                isinstance(version, int) for version, _valid_from, _content in data["objekt"].values()):
            return data
    except (ValueError, KeyError, TypeError, AttributeError):
        pass
    return None


def write(place: Optional[storage.Storage], data: dict) -> None:
    """Sparar avtrycket. Kastar ``PostgisError`` eller ``sqlite3.Error`` om det inte går att skriva."""
    if place is not None:
        place.write_meta(META_KEY, json.dumps(data, ensure_ascii=False, separators=(",", ":")))
