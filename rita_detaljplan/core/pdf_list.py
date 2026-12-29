"""Bestämmelser från en pdf: listan som AI-assistenten lämnar, som användaren granskar och sedan lägger på ytorna.

En pdf har inga ytor som går att läsa in, och en bestämmelse i planen måste ligga på en yta. Därför ligger listan bredvid planen:
i projektet, som katalogversionen, och inte i planens tabeller. Den levereras inte och syns inte i teckenförklaringen.

``PdfList.items`` är det man ser i fönstret: det som redan är importerat (``saved``) följt av det nya. Inget nytt sparas förrän
användaren trycker på Importera (``accept``)."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Iterable, Optional

from qgis.core import QgsProject

from . import bestammelse as bm
from . import catalog as cat
from . import corrections, old_plans, rows
from .project import MODE_SCOPE, _plan_key

# Utfallen i listan
FOUND, FREE, UNTRANSLATED, CHECK = "fanns i katalogen", "fritext", "har inte tolkats", "kontrollera"
MAX_ITEMS, MAX_TEXT = 300, 4000
_ROW = ("planbestammelsekatalogreferens", "bestammelseformulering", "bestammelsevarde", "avviker", "tabell", "beteckning",
        "beteckningsindex")
_NUMBERED = re.compile(r"(.*?\D)\s*(\d+)")


@dataclass(eq=False)
class Item:
    """En rad i listan: vad som står i pdf:en och vad det blir i planen."""
    text: str  # bestämmelsen som den står i pdf:en
    label: str = ""  # beteckningen i pdf:en, t.ex. "e3"
    entry: Optional[cat.CatalogEntry] = None
    values: list[bm.VariableValue] = field(default_factory=list)
    formulation: Optional[str] = None  # anpassad formulering, om användaren har skrivit en
    own_label: Optional[str] = None  # beteckningen där katalogen låter planförfattaren välja den
    note: str = ""  # vad AI:n vill att användaren kontrollerar
    check: bool = False
    chosen: bool = True
    saved: bool = False  # redan importerad
    index: Optional[int] = None  # siffran den fick när den importerades
    place: Optional[tuple] = None  # var den står: (sökväg, sida, (vänster, överkant, höger, nederkant) i procent)
    read_again: bool = False  # siffrorna har lästs en andra gång
    corrected: bool = False  # användaren har valt bestämmelsen

    def problems(self) -> list[str]:
        """Varför raden inte går att importera; tomt om den går."""
        if self.entry is None:
            return ["Välj en bestämmelse i katalogen."]
        return bm.check(self.entry, self.values, self.formulation) + rows.label_problems(self.entry, self.own_label)

    @property
    def outcome(self) -> str:
        if self.check or self.problems():
            return CHECK
        if self.entry.tolkning:
            return UNTRANSLATED
        return FREE if is_free_text(self.entry) else FOUND

    def display(self) -> str:
        return bm.display_text(self.entry, self.values, self.formulation) if self.entry is not None else ""


def is_free_text(entry: cat.CatalogEntry) -> bool:
    """En post där hela formuleringen är en variabel: "[buller:text]"."""
    return len(entry.variables) == 1 and entry.formulering.strip() == entry.variables[0].token


def letters(label: str) -> str:
    """"dagvatten1" -> "dagvatten"."""
    return (label or "").strip().rstrip("0123456789").strip()


def _index(item: Item, base: str) -> Optional[int]:
    """Siffran i pdf:ens beteckning, om bokstäverna är katalogens: 3 för "e3" när katalogen har "e#"."""
    found = _NUMBERED.fullmatch(item.label.strip())
    if found is None or "#" not in item.entry.beteckning or found[1].strip().lower() != base.lower():
        return None
    return int(found[2])


def build_rows(items: Iterable[Item], used: Iterable[dict] = ()) -> dict[Item, dict]:
    """Raderna som bestämmelserna blir, med beteckningar. Pdf:ens siffra behålls om den är ledig: e3 blir e3 även om e1 inte är
    med. ``used`` är raderna som redan finns i planen. Rader som inte går att importera utelämnas."""
    ready = [item for item in items if not item.problems()]
    taken, result = list(used), {}

    claims: dict[Item, tuple[str, int]] = {}  # siffran varje rad har i pdf:en; har två rader samma gäller den första
    for item in ready:
        base = rows.label_for(item.entry, None, item.own_label).replace("#", "").strip()
        index = item.index if item.index is not None else _index(item, base)
        if index is not None and (base, index) not in claims.values():
            claims[item] = base, index
    for item in sorted(ready, key=lambda i: i not in claims):
        row = rows.build_row(item.entry, item.values, None, item.formulation, taken, item.own_label)
        if item in claims and not any(rows.identity(other) == rows.identity(row) for other in taken):
            base, index = claims[item]
            if not any(other.get("beteckningsindex") == index and rows.base(other.get("beteckning"), index) == base
                       for other in taken):
                row = {**row, "beteckningsindex": index, "beteckning": rows.label_for(item.entry, index, item.own_label)}
        taken.append(row)
        result[item] = row
    return result


# -- det importerade, i projektet ------------------------------------------------------------------
def _stored(project: QgsProject) -> str:
    key = _plan_key(project, "pdf")
    return project.readEntry(MODE_SCOPE, key, "")[0] if key is not None else ""


def _records(text: str) -> list[dict]:
    """Det sparade. En projektfil kan komma från någon annan: det som inte har rätt form hoppas över."""
    try:
        found = json.loads(text or "[]")
    except json.JSONDecodeError:
        return []
    if not isinstance(found, list):
        return []
    return [r for r in found if isinstance(r, dict) and isinstance(r.get("rad"), dict)
            and all(isinstance(r["rad"].get(k), str) for k in _ROW[:2]) and isinstance(r["rad"].get(_ROW[2]), (str, type(None)))
            and isinstance(r["rad"].get("beteckning"), (str, type(None)))
            and isinstance(r["rad"].get("beteckningsindex"), (int, type(None)))]


def saved_rows(project: QgsProject) -> list[dict]:
    """De importerade bestämmelserna som rader, med samma nycklar som planens egna (se ``rows.build_row``) och ``pdf``:
    beteckningen i pdf:en."""
    return [{**{k: r["rad"].get(k) for k in _ROW}, "pdf": str(r.get("beteckning") or "")} for r in _records(_stored(project))]


def reserved(project: QgsProject, used: list[dict]) -> list[dict]:
    """De importerade raderna som planens egna rader inte krockar med. De räknas som upptagna när en ny bestämmelse får sin
    siffra, så att e3 i pdf:en blir e3 på kartan också när den läggs på först."""
    owners = {(r.get("beteckning"), r.get("beteckningsindex")): rows.identity(r) for r in used}
    return [r for r in saved_rows(project)
            if owners.get((r["beteckning"], r["beteckningsindex"]), rows.identity(r)) == rows.identity(r)]


class PdfList:
    """Listan för den aktiva planen."""

    def __init__(self, controller):
        self._controller = controller
        self._plan: Optional[str] = None
        self._read: Optional[str] = None  # det sparade som ``_items`` bygger på
        self._items: list[Item] = []
        self.source = ""  # pdf:ens namn
        self.months: Optional[int] = None  # genomförandetiden i pdf:en, i månader

    @property
    def plan(self) -> Optional[str]:
        return _plan_key(self._controller.project, "pdf")

    def items(self, catalog: cat.Catalog) -> list[Item]:
        plan, stored = self.plan, _stored(self._controller.project)
        if plan != self._plan:
            self._items, self.source, self.months = [], "", None
        if plan != self._plan or stored != self._read:
            self._items = self._load(stored, catalog) + [item for item in self._items if not item.saved]
            self._plan, self._read = plan, stored
        return self._items

    @staticmethod
    def _load(stored: str, catalog: cat.Catalog) -> list[Item]:
        result = []
        for record in _records(stored):
            row = record["rad"]
            entry = catalog.get(row["planbestammelsekatalogreferens"])
            result.append(Item(
                str(record.get("text") or ""), str(record.get("beteckning") or ""), entry,
                bm.values_from_attributes(entry, row.get("bestammelsevarde")) if entry is not None else [],
                row["bestammelseformulering"] if row.get("avviker") else None,
                rows.label_text(entry, row) if entry is not None else None, saved=True,
                index=row.get("beteckningsindex") if entry is not None and "#" in entry.beteckning else None))
        return result

    def rows(self, catalog: cat.Catalog) -> dict[Item, dict]:
        return build_rows(self.items(catalog), self._controller.all_rows())

    def forget_new(self, catalog: cat.Catalog) -> None:
        self._items = [item for item in self.items(catalog) if item.saved]
        self.source, self.months = "", None

    def forget_edits(self) -> None:
        """Det importerade läses om ur projektet. Det nya ligger kvar, så att listan kan öppnas igen."""
        self._read = None

    def accept(self, catalog: cat.Catalog) -> int:
        """Sparar de ikryssade raderna i projektet och glömmer de andra. Returnerar antalet."""
        items, built = self.items(catalog), self.rows(catalog)
        records, seen = [], set()
        for item in items:
            row = built.get(item)
            if not item.chosen or row is None or rows.identity(row) in seen:
                continue
            seen.add(rows.identity(row))
            records.append({"text": item.text, "beteckning": item.label, "rad": {k: row.get(k) for k in _ROW}})
        self._remember(items)
        project = self._controller.project
        project.writeEntry(MODE_SCOPE, self.plan, json.dumps(records, ensure_ascii=False))
        project.setDirty(True)
        self._items, self.source, self.months, self._read = [], "", None, None
        self._controller._changed()
        return len(records)

    @staticmethod
    def _remember(items: list[Item]) -> None:
        """Valen som användaren har gjort själv. Delades texten på flera rader hör alla radernas bestämmelser till den."""
        taken = [(old_plans.normalise(item.text), item) for item in items if item.chosen and not item.problems()]
        for key in dict.fromkeys(key for key, item in taken if item.corrected):
            same = [item for other, item in taken if other == key]
            corrections.remember(same[0].text, [item.entry.id for item in same])
