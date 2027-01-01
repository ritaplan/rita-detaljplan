"""Planens beslut när den har ändrats: vilket beslut en bestämmelse hör till.

En plan med ett beslut har inga kopplingar, allt hör till det. Läggs en ändring till numreras besluten, och varje bestämmelse
och beslutshandling pekar på sitt beslut med numret (``model.NUMMER``, ``model.BESLUT``). Bestämmelser som läggs till eller
ändras medan en ändring pågår hör till ändringen, som också antecknar vad den tagit bort och ändrat (``model.ANDRINGAR``).
"""
from __future__ import annotations

import json
from typing import Iterable, Optional

from qgis.core import NULL, QgsFeatureRequest, QgsGeometry, QgsPointXY, QgsProject

from . import model
from . import rows as rows_module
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


def ongoing(project: QgsProject) -> Optional[int]:
    """Numret på ändringen som pågår: det senaste beslutet, om planen har flera och det saknar datum för laga kraft."""
    numbered = _numbered(project)
    return numbered[-1][0] if len(numbered) > 1 and not numbered[-1][1] else None


def mark_changed(project: QgsProject, row: dict, what: str) -> None:
    """Bestämmelsen ``row`` (som den var före) har ändrats och hör till ändringen som pågår. Har det senaste beslutet laga
    kraft är det en rättelse, och bestämmelsen behåller sitt beslut."""
    number = ongoing(project)
    if number is not None:
        _note(project, number, row, what)
        link(project, {row["_fid"]: str(number)})


def mark_removed(project: QgsProject, rows: list[dict]) -> None:
    """Bestämmelserna ska tas bort: ändringen som pågår antecknar dem. En som kom till i samma ändring antecknas inte."""
    number = ongoing(project)
    for row in rows if number is not None else []:
        _note(project, number, row, REMOVED)


# -- vad en ändring har gjort med de bestämmelser som fanns före den -----------------------------
REMOVED, CHANGED, RESHAPED = "borttagen", "ändrad", "ny form"
_ORDER = (RESHAPED, CHANGED, REMOVED)  # har flera saker hänt med en bestämmelse gäller den sista


def _decision(project: QgsProject, number: int):
    """(lagret, beslutet), eller (None, None) om kolumnen saknas (ett äldre projekt som öppnats direkt)."""
    layer = find_layer(project, model.BESLUTSINFORMATION.name)
    if layer is None or layer.fields().indexOf(model.ANDRINGAR.name) < 0:
        return None, None
    feature = next((f for f in layer.getFeatures() if _clean(f[model.NUMMER.name]) == number), None)
    return (layer, feature) if feature is not None else (None, None)


def _read(feature) -> list[dict]:
    try:
        found = json.loads(_clean(feature[model.ANDRINGAR.name]) or "[]")
    except (TypeError, ValueError):
        return []
    return [note for note in found if isinstance(note, dict)] if isinstance(found, list) else []


def _note(project: QgsProject, number: int, row: dict, what: str) -> None:
    layer, feature = _decision(project, number)
    if layer is None:
        return
    notes = _read(feature)
    note = next((n for n in notes if n.get("id") == row.get("objektidentitet")), None)
    if note is None:
        if split(row.get(model.BESLUT.name)) == [str(number)]:
            return  # kom till i ändringen: den fanns inte före
        size, point = _place(project, row)
        notes.append({"id": row.get("objektidentitet"), "vad": what, "text": rows_module.display_text_with_units(row),
                      "beteckning": row.get("beteckning") or "", "lager": row.get("tabell"), "area": size, "punkt": point})
    elif _ORDER.index(what) > _ORDER.index(note.get("vad", RESHAPED)):
        note["vad"] = what  # texten är kvar som den var före ändringen
    else:
        return
    apply_attributes(layer, [feature.id()], {model.ANDRINGAR.name: json.dumps(notes, ensure_ascii=False)})


def _place(project: QgsProject, row: dict) -> tuple[Optional[int], Optional[list[float]]]:
    """(storlek i kvadratmeter, en punkt i ytan). En yta som just tagits bort finns kvar i filen tills planen sparas."""
    layer = find_layer(project, row.get("tabell") or "")
    if layer is None:
        return None, None
    request = QgsFeatureRequest().setFilterExpression(f"\"objektidentitet\" = '{row.get('yta')}'")
    for source in (layer, layer.dataProvider()):
        feature = next(iter(source.getFeatures(request)), None)
        if feature is not None and not feature.geometry().isEmpty():
            geometry = feature.geometry()
            point = geometry.pointOnSurface().asPoint()
            return round(geometry.area()) or None, [round(point.x(), 3), round(point.y(), 3)]
    return None, None


def notes(project: QgsProject, number: int) -> list[dict]:
    """Det ändringen har gjort med bestämmelserna som fanns före den (``vad``, ``text``, ``beteckning``, ``lager``, ``area``).
    En borttagen bestämmelse som ändå finns kvar på samma plats, för att ytan gått upp i en annan, är inte med."""
    layer, feature = _decision(project, number)
    return [note for note in (_read(feature) if layer is not None else [])
            if note.get("vad") != REMOVED or not _still_there(project, note)]


def _still_there(project: QgsProject, note: dict) -> bool:
    layer = find_layer(project, note.get("lager") or "")
    if layer is None or not note.get("punkt"):
        return False
    point = QgsGeometry.fromPointXY(QgsPointXY(*note["punkt"]))
    areas = {_clean(f["objektidentitet"]) for f in layer.getFeatures(point.boundingBox().buffered(0.01))
             if f.geometry().distance(point) < 0.01}
    if not areas:
        return False
    table = find_layer(project, model.BESTAMMELSE.name)
    names = table.fields().names()
    return any(rows_module.display_text_with_units({n: _clean(v) for n, v in zip(names, f.attributes())}) == note.get("text")
               for f in table.getFeatures() if _clean(f["yta"]) in areas)


def link(project: QgsProject, links: dict[int, Optional[str]]) -> None:
    """Kopplar bestämmelserna ({radens fid: nummer}) till sina beslut."""
    layer = find_layer(project, model.BESTAMMELSE.name)
    for fid, numbers in links.items():
        apply_attributes(layer, [fid], {model.BESLUT.name: numbers})


def next_number(decisions: Iterable[dict]) -> int:
    return max((int(d.get("nummer") or 0) for d in decisions), default=0) + 1
