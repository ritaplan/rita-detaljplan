"""Översikten över planens bestämmelser: en rad per bestämmelse med antalet ytor, linjer och punkter som har den, och var de
finns. Samma bestämmelse räknas som i teckenförklaringen (``rows.identity``), och ordningen är densamma."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Hashable

from qgis.core import NULL, QgsProject

from . import assignments, rows
from . import catalog as cat
from .legend import FORMS, _is_height, _order
from .project import find_layer

AREA_TABLES = (cat.USE_LAYER, *cat.PROPERTY_LAYERS)
MISSING = "Saknar bestämmelse"
MISSING_NAMES = {cat.USE_LAYER: "Användningsområden", "egenskap_yta": "Egenskapsområden", "egenskap_linje": "Egenskapslinjer",
                 "egenskap_punkt": "Egenskapspunkter"}


@dataclass(frozen=True)
class Entry:
    """En rad i översikten. ``key`` pekar ut samma rad när planen läses om."""
    key: Hashable
    group: str
    name: str
    detail: str
    count: int


def _group(row: dict) -> str:
    form = row.get("anvandningsform") or "Övrigt"
    return f"{form} – {'användning' if row.get('tabell') == cat.USE_LAYER else 'egenskaper'}"


def _key(row: dict) -> tuple:
    if _is_height(row):  # markens höjd i olika punkter är en rad, som i teckenförklaringen
        return _group(row), row.get("planbestammelsekatalogreferens"), row["beteckning"][0]
    return (_group(row), *rows.identity(row))


def _areas(project: QgsProject) -> dict[tuple, int]:
    """(tabell, objektidentitet) -> objektets id, för allt som kan ha bestämmelser."""
    found = {}
    for table in AREA_TABLES:
        layer = find_layer(project, table)
        if layer is not None:
            found.update({(table, f["objektidentitet"]): f.id() for f in layer.getFeatures() if f["objektidentitet"] != NULL})
    return found


def _collect(project: QgsProject) -> tuple[dict[tuple, dict], dict[tuple, set]]:
    """Bestämmelserna och ytorna de ligger på. Rader vars yta är borttagen räknas inte: de städas bort när planen sparas."""
    areas = _areas(project)
    examples: dict[tuple, dict] = {}
    places: dict[tuple, set] = {}
    lacking = set(areas)
    for row in assignments.read_rows(project):
        area = (row.get("tabell"), row.get("yta"))
        if area not in areas:
            continue
        key = _key(row)
        examples.setdefault(key, row)
        places.setdefault(key, set()).add((area[0], areas[area]))
        lacking.discard(area)
    for table, identity in lacking:
        places.setdefault((MISSING, table), set()).add((table, areas[(table, identity)]))
    return examples, places


def read(project: QgsProject) -> list[Entry]:
    examples, places = _collect(project)

    def order(item):
        key, row = item
        form = row.get("anvandningsform")
        return (FORMS.index(form) if form in FORMS else len(FORMS), row.get("tabell") != cat.USE_LAYER,
                _order(row.get("beteckning")), rows.display_text(row))

    result = [Entry((MISSING, table), MISSING, MISSING_NAMES[table], "", len(places[(MISSING, table)]))
              for table in AREA_TABLES if (MISSING, table) in places]
    for key, row in sorted(examples.items(), key=order):
        name = f"{row['beteckning'][0]}0,0" if _is_height(row) else (row.get("beteckning") or "–")
        text = ((row.get("bestammelseformulering") or "").split(" ska vara")[0].strip() if _is_height(row)
                else rows.display_text_with_units(row))
        result.append(Entry(key, _group(row), name, text, len(places[key])))
    return result


def locate(project: QgsProject, key: Hashable) -> dict[str, list[int]]:
    """Objekten som en rad gäller, per lager. Läses när man klickar: objektens id ändras när planen sparas."""
    found: dict[str, list[int]] = {}
    for table, fid in sorted(_collect(project)[1].get(key, ())):
        found.setdefault(table, []).append(fid)
    return found
