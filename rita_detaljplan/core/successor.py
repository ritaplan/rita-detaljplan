"""Efterträdare till en bestämmelse från en äldre planbestämmelsekatalog.

Boverkets katalog säger själv vilken post som ersätter en upphörd (``ersatts_av``). Har en gammal post exakt en
efterträdare i dagens katalog, efter att ha följt hänvisningarna hela vägen, får en importerad bestämmelse den i stället
för att behållas som en gammal post: den får då en vanlig beteckning på kartan och en plats i teckenförklaringen, och
levereras med en referens som finns i dagens katalog. Är efterträdaren osäker (flera, eller ingen) görs ingenting: då
behålls bestämmelsen som den är, se ``assignments.add_carried``. Ingenting gissas.

Texten i filen ändras inte. Är efterträdaren en fritextpost (formuleringen är en enda variabel) blir filens text värdet.
Är den en post för äldre bestämmelser (variablerna *äldre bestämmelse* och *orsak*) blir filens text värdet och orsaken en
fast text. Annars följer värdena med efter variabelns namn. Går det inte ihop behålls den gamla posten.

Ren Python (inget QGIS).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from . import bestammelse as bm
from . import catalog as cat

REASON = "eftersom planen är gjord med en äldre planbestämmelsekatalog"  # värdet på variabeln [orsak:text]
FALLBACK_LABEL = "ö"  # beteckning när katalogens beteckning ska väljas av planförfattaren och inget värde duger


@dataclass(frozen=True)
class Translation:
    """En gammal bestämmelse uttryckt med dagens katalog: posten, värdena och beteckningen på kartan."""
    entry: cat.CatalogEntry
    values: list[bm.VariableValue]
    label: Optional[str]


def current_successors(catalog: cat.Catalog, entry: cat.CatalogEntry) -> list[cat.CatalogEntry]:
    """Posterna i dagens katalog som ersätter ``entry``, efter att ha följt hänvisningarna genom poster som själva
    har upphört. Utan dubbletter, i katalogens ordning."""
    found: dict[str, cat.CatalogEntry] = {}
    seen = {entry.id}
    queue = list(entry.ersatts_av)
    while queue:
        successor = catalog.get(queue.pop(0))
        if successor is None or successor.id in seen:
            continue
        seen.add(successor.id)
        if successor.is_current:
            found[successor.id] = successor
        else:
            queue.extend(successor.ersatts_av)
    return list(found.values())


def successor(catalog: cat.Catalog, entry: cat.CatalogEntry, table: str) -> Optional[cat.CatalogEntry]:
    """Den enda posten i dagens katalog som ersätter ``entry`` och går att leverera i ``table``, annars None."""
    found = [s for s in current_successors(catalog, entry) if s.deliverable]
    return found[0] if len(found) == 1 and found[0].fits_layer(table) else None


def values_for(entry: cat.CatalogEntry, provision_values: list[dict], text: str) -> Optional[list[bm.VariableValue]]:
    """Värdena för ``entry`` ur filens värden (``provision_values``, med ``beskrivning`` som namn) och filens text. None
    om de inte går att fylla i utan att gissa eller om de inte duger."""
    variables = entry.variables
    if not variables:
        return []
    text = (text or "").strip()
    if len(variables) == 1 and variables[0].datatype == "text" and entry.formulering.strip() == variables[0].token:
        values = [bm.VariableValue(variables[0], text)]  # en fritextpost: hela filens text är värdet
        return values if text and not bm.check(entry, values) else None
    defaults = {v.variable.name: v for v in bm.default_values(entry)}
    given = {str(item.get("beskrivning")): item for item in provision_values if isinstance(item, dict)}
    values: list[bm.VariableValue] = []
    open_text: list[int] = []
    for variable in variables:
        item = given.get(variable.name)
        if item is not None and str(item.get("variabelvarde", "")).strip():
            default = defaults[variable.name]
            values.append(bm.VariableValue(variable, str(item["variabelvarde"]).strip(),
                                           item.get("vardetyp") or default.vardetyp, item.get("enhet") or default.enhet))
        elif variable.name == "orsak" and variable.datatype == "text":
            values.append(bm.VariableValue(variable, REASON))
        elif variable.optional:
            values.append(defaults[variable.name])
        elif variable.datatype == "text":
            open_text.append(len(values))
            values.append(bm.VariableValue(variable))
        else:
            return None  # ett tal som filen inte har: det går inte att hitta på
    if len(open_text) > 1 or (open_text and not text):
        return None
    if open_text:
        values[open_text[0]] = bm.VariableValue(values[open_text[0]].variable, text)
    return values if not bm.check(entry, values) else None


def roman(number: int) -> str:
    """Romerska siffror (1 -> I, 3 -> III, 12 -> XII), som våningsantal skrivs på en plankarta."""
    result = ""
    for value, symbol in ((1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"), (50, "L"),
                          (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")):
        while number >= value:
            result += symbol
            number -= value
    return result


def label_text(entry: cat.CatalogEntry, values: list[bm.VariableValue]) -> Optional[str]:
    """Det som ska stå i katalogens beteckning när den har en variabel (se ``rows.label_for``). Våningsantal blir romerska
    siffror (variabeln heter då *romerska siffror*), ett tal med samma namn som variabeln skrivs som det är, och i övrigt
    används ``FALLBACK_LABEL`` (numreras automatiskt). None om beteckningen inte har någon variabel."""
    if not entry.label_variables:
        return None
    name = entry.label_variables[0].name
    numbers = [bm.normalize_decimal(v.value) for v in values if v.variable.datatype == "decimaltal"]
    if "romerska" in name:
        number = next((n for n in numbers if n is not None), None)
        if number is not None and float(number) == int(float(number)) and int(float(number)) > 0:
            return roman(int(float(number)))
    else:
        same = next((bm.normalize_decimal(v.value) for v in values if v.variable.name == name
                     and v.variable.datatype == "decimaltal"), None)
        if same is not None:
            return same
    return FALLBACK_LABEL


def translate(catalog: cat.Catalog, entry: cat.CatalogEntry, table: str, provision_values: list[dict],
              text: str) -> Optional[Translation]:
    """Bestämmelsen uttryckt med efterträdaren i dagens katalog, eller None om den inte har en entydig sådan."""
    new = successor(catalog, entry, table)
    if new is None:
        return None
    values = values_for(new, provision_values, text)
    if values is None:
        return None
    return Translation(new, values, label_text(new, values))
