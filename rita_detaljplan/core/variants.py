"""Byt till rätt variant: samma bestämmelse för en annan användningsform.

Boverkets katalog har många egenskapsbestämmelser i flera varianter med exakt samma formulering, en per användningsform:
"Byggnad får inte rivas" finns för både kvartersmark och allmän plats. I planer från andra verktyg är ofta fel variant
vald, så att en bestämmelse för allmän plats ligger på kvartersmark. Här hittas den motsvarande bestämmelsen för den
användningsform som egenskapen ligger på. Bytet gör ``assignments.change_variant``, när användaren ber om det: ibland är
det användningen som är fel, och det kan bara planförfattaren avgöra.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from . import catalog as cat
from . import validation


@dataclass(frozen=True)
class Swap:
    """En bestämmelse med fel användningsform och motsvarande post för den form den ligger på."""
    row_fid: int  # raden i tabellen ``bestammelse``
    table: str
    fid: int  # ytan, linjen eller punkten
    text: str  # formuleringen
    old: cat.CatalogEntry
    new: cat.CatalogEntry


def counterpart(catalog: cat.Catalog, entry: cat.CatalogEntry, table: str, form: str) -> Optional[cat.CatalogEntry]:
    """Den valbara posten i ``catalog`` med exakt samma formulering som ``entry`` men för användningsformen ``form``, och
    för samma lager. None om det inte finns exakt en: ingenting gissas. En formulering som bara är en variabel säger
    inte vad bestämmelsen handlar om, så då måste också kategorin vara densamma."""
    text = entry.formulering.strip()
    found = [e for e in catalog.search(layer=table, anvandningsform=form, include_interpretation=True)
             if e.anvandningsform == form and e.formulering.strip() == text]
    same = [e for e in found if (e.kategori, e.underkategori) == (entry.kategori, entry.underkategori)]
    if same:
        found = same
    elif len(entry.variables) == 1 and text == entry.variables[0].token:
        return None
    return found[0] if len(found) == 1 else None


def find(data: validation.PlanData, catalog: cat.Catalog) -> list[Swap]:
    """Alla bestämmelser i planen som kan bytas. Ligger egenskapen på användningar av flera former går det inte att säga
    vilken som avses, och då föreslås inget byte."""
    swaps = []
    for area, row, under in validation.wrong_forms(data):
        entry = catalog.get(row.get("planbestammelsekatalogreferens"))
        if entry is None or len(under) != 1 or row.get("_fid") is None:
            continue
        new = counterpart(catalog, entry, area.table, next(iter(under)))
        if new is not None:
            swaps.append(Swap(row["_fid"], area.table, area.fid, row.get("bestammelseformulering") or entry.formulering,
                              entry, new))
    return swaps
