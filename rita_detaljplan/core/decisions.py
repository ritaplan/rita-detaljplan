"""Planens beslut när den har ändrats: vilket beslut en bestämmelse hör till.

En plan med ett beslut har inga kopplingar, allt hör till det. Läggs en ändring till numreras besluten, och varje bestämmelse
och beslutshandling pekar på sitt beslut med numret (``model.NUMMER``, ``model.BESLUT``). Bestämmelser som läggs till eller
ändras medan en ändring pågår hör till ändringen.
"""
from __future__ import annotations

from typing import Iterable, Optional

from qgis.core import NULL, QgsProject

from . import model
from .project import apply_attributes, find_layer

ADOPTION = "antagande av ny detaljplan"
AMENDMENT = "antagande om ändring"


def _clean(value):
    return None if value == NULL or value is None else value


def split(text) -> list[str]:
    """Numren i en koppling ("1; 2")."""
    return [part.strip() for part in str(text or "").split(";") if part.strip()]


def without(text, number: int, instead: int) -> Optional[str]:
    """Kopplingen utan beslutet ``number``. Blir den tom hör raden till beslutet ``instead``."""
    left = [part for part in split(text) if part != str(number)]
    return "; ".join(left) or str(instead)


def supported(project: QgsProject) -> bool:
    """Om planens tabeller har kolumnerna för flera beslut (schema 13). Ett äldre projekt (.qgz) som öppnas direkt saknar dem."""
    layers = [(find_layer(project, table.name), field.name) for table, field in model.DECISION_LINKS]
    return all(layer is not None and layer.fields().indexOf(name) >= 0 for layer, name in layers)


def _numbered(project: QgsProject) -> list[tuple[int, bool]]:
    """(nummer, om beslutet har laga kraft) för planens beslut, i ordning. Tom om planen har ett beslut."""
    layer = find_layer(project, model.BESLUTSINFORMATION.name)
    if layer is None or layer.fields().indexOf(model.NUMMER.name) < 0 or layer.featureCount() < 2:
        return []
    return sorted((int(number), bool(_clean(feature["datumLagakraft"]))) for feature in layer.getFeatures()
                  if (number := _clean(feature[model.NUMMER.name])) is not None)


def for_new(project: QgsProject) -> Optional[str]:
    """Beslutet som en ny bestämmelse hör till: det senaste. None om planen bara har ett beslut."""
    numbered = _numbered(project)
    return str(numbered[-1][0]) if len(numbered) > 1 else None


def mark_changed(project: QgsProject, row_fid: int) -> None:
    """En ändrad bestämmelse hör till ändringen som pågår. Har det senaste beslutet laga kraft är det en rättelse, och
    bestämmelsen behåller sitt beslut."""
    numbered = _numbered(project)
    if len(numbered) > 1 and not numbered[-1][1]:
        link(project, {row_fid: str(numbered[-1][0])})


def link(project: QgsProject, links: dict[int, Optional[str]]) -> None:
    """Kopplar bestämmelserna ({radens fid: nummer}) till sina beslut."""
    layer = find_layer(project, model.BESTAMMELSE.name)
    for fid, numbers in links.items():
        apply_attributes(layer, [fid], {model.BESLUT.name: numbers})


def next_number(decisions: Iterable[dict]) -> int:
    return max((int(d.get("nummer") or 0) for d in decisions), default=0) + 1
