"""AI-assistentens verktyg för bestämmelser ur en pdf: AI-appen läser pdf:en och lämnar bestämmelserna i en lista, som
användaren granskar i QGIS (se ``core.pdf_list``)."""
from __future__ import annotations

from typing import Callable, Optional

from . import bestammelse as bm
from . import codelists as cl
from . import rows
from .ai_window_tools import ToolError
from .pdf_list import MAX_ITEMS, MAX_TEXT, Item, letters

_TEXT = {"type": "string"}
PDF_TOOL = {
    "name": "bestammelser_fran_pdf",
    "description": "Lägger planbestämmelser ur en pdf i en lista som öppnas i QGIS, där användaren granskar och importerar dem. "
                   "Inget läggs i planen. Rader utan nummer läggs till, rader med nummer ändras. Utan rader visas listan igen.",
    "input_schema": {"type": "object", "properties": {
        "bestammelser": {"type": "array", "items": {"type": "object", "properties": {
            "text": {**_TEXT, "description": "Bestämmelsen ordagrant ur pdf:en."},
            "beteckning": {**_TEXT, "description": "Beteckningen i pdf:en, t.ex. \"e3\". Tom om den saknas."},
            "bestammelse": {**_TEXT, "description": "Id från sok_bestammelse. Tomt om inget passar: då väljer användaren."},
            "varden": {"type": "array", "items": _TEXT, "description": "Ett värde per variabel, i samma ordning som i sökträffen."},
            "vardetyp": {**_TEXT, "enum": ["min", "max", "exakt"], "description": "Bara om sökträffen frågar efter den."},
            "enhet": {**_TEXT, "description": "Bara om sökträffen frågar efter den."},
            "kontrollera": {**_TEXT, "description": "Vad användaren behöver ta ställning till. Tomt om du är säker."},
            "nummer": {"type": "number", "description": "Radens nummer i listan, om en rad ska ändras. Ange bara det som ändras."}},
            "additionalProperties": False}},
        "fil": {**_TEXT, "description": "Pdf:ens namn."},
        "genomforandetid": {"type": "number", "description": "Genomförandetiden i månader, om den står i pdf:en. Den ska inte vara "
                                                             "en egen rad."},
        "borja_om": {**_TEXT, "enum": ["ja"], "description": "Tar bort det i listan som inte är importerat, innan raderna läggs till."}},
        "required": ["bestammelser"], "additionalProperties": False}}
_FIELDS = PDF_TOOL["input_schema"]["properties"]["bestammelser"]["items"]["properties"]


class PdfTools:
    """Del av ``ai_tools.PlanTools``."""

    def _bestammelser_fran_pdf(self, bestammelser: list, fil: str = "", genomforandetid: Optional[float] = None,
                               borja_om: str = "") -> Callable[[], str]:
        plans, catalog = self.controller.pdf_list, self.catalog()
        if plans.plan is None:
            raise ToolError("Ingen detaljplan är öppen.")
        host = self._need_host()
        if genomforandetid is not None and (genomforandetid != int(genomforandetid) or not 0 < genomforandetid <= 600):
            raise ToolError("genomforandetid ska vara ett helt antal månader.")
        items = plans.items(catalog)
        kept = [item for item in items if item.saved] if borja_om else items
        # allt kontrolleras innan något ändras, så att ett fel inte lämnar halva listan
        allowed = {e.id: e for e in catalog.search("", include_interpretation=True)}
        problems, changes = [], []
        for place, data in enumerate(bestammelser, 1):
            try:
                changes.append(self._pdf_change(data, kept, allowed))
            except ToolError as exc:
                problems.append(f"Rad {place} i anropet: {exc}")
        if len(kept) + sum(old is None for old, _ in changes) > MAX_ITEMS:
            problems.append(f"Listan får ha högst {MAX_ITEMS} rader.")
        if problems:
            raise ToolError("Inget lades till. " + " ".join(problems[:20]))
        if borja_om:
            plans.forget_new(catalog)
            items = plans.items(catalog)
        for old, new in changes:
            if old is None:
                items.append(new)
            else:
                vars(old).update(vars(new))
        if fil:
            plans.source = fil.replace("\\", "/").rpartition("/")[2][:120]
        if genomforandetid is not None:
            plans.months = int(genomforandetid)
        added = sum(old is None for old, _ in changes)
        said = [f"{added} bestämmelser från pdf"] if added else []
        said += [f"ändrade {len(changes) - added} rader"] if len(changes) > added else []
        self.did = f"Lade i listan: {', '.join(said)}" if said else "Visade listan från pdf"
        return self._later(host.show_pdf_list, answer=lambda: self._pdf_answer(catalog))

    def _pdf_change(self, data: object, items: list[Item], allowed: dict) -> tuple[Optional[Item], Item]:
        """(raden som ändras eller None, det nya innehållet)."""
        if not isinstance(data, dict) or set(data) - set(_FIELDS):
            raise ToolError(f"ska vara ett objekt med några av {', '.join(_FIELDS)}.")
        for name, value in data.items():
            kind = _FIELDS[name]["type"]
            right = (isinstance(value, list) and all(isinstance(v, str) and len(v) <= MAX_TEXT for v in value) if kind == "array"
                     else isinstance(value, (int, float)) and not isinstance(value, bool) if kind == "number"
                     else isinstance(value, str) and len(value) <= MAX_TEXT)
            if not right or value not in _FIELDS[name].get("enum", [value]):
                raise ToolError(f"{name} har fel form.")
        old = None
        if "nummer" in data:
            number = data["nummer"]
            if number != int(number) or not 1 <= number <= len(items):
                raise ToolError(f"rad {number:g} finns inte i listan.")
            old = items[int(number) - 1]
        elif not data.get("text", "").strip():
            raise ToolError("text saknas.")
        new = Item(**vars(old)) if old is not None else Item("")
        new.text, new.label = data.get("text", new.text).strip(), data.get("beteckning", new.label).strip()
        if "beteckning" in data:
            new.own_label, new.index = letters(new.label) or None, None
        if "bestammelse" in data:
            new.entry = allowed.get(data["bestammelse"])
            if new.entry is None and data["bestammelse"]:
                raise ToolError("bestammelse finns inte i katalogen. Hämta id med sok_bestammelse.")
            if new.own_label is None:
                new.own_label = letters(new.label) or None
            new.values, new.formulation, new.index = bm.default_values(new.entry) if new.entry is not None else [], None, None
        if {"varden", "vardetyp", "enhet"} & set(data):
            if new.entry is None:
                raise ToolError("värden behöver en bestammelse.")
            if data.get("enhet") and data["enhet"] not in cl.ENHET:
                raise ToolError(f"enhet ska vara någon av {', '.join(cl.ENHET)}.")
            given = data.get("varden", [v.value for v in new.values])
            if len(given) > len(new.values):
                raise ToolError(f"bestämmelsen tar {len(new.values)} värden men fick {len(given)}.")
            given = [*given, *[""] * (len(new.values) - len(given))]
            defaults = bm.default_values(new.entry)
            new.values = [bm.VariableValue(d.variable, value.strip(), d.vardetyp or data.get("vardetyp") or v.vardetyp,
                                           d.enhet or data.get("enhet") or v.enhet)
                          if d.variable.datatype == "decimaltal" else bm.VariableValue(d.variable, value.strip())
                          for d, v, value in zip(defaults, new.values, given)]
        if "kontrollera" in data:
            new.note = data["kontrollera"].strip()
            new.check = bool(new.note)
        new.chosen = not new.check and not new.problems()
        return old, new

    def _pdf_answer(self, catalog) -> str:
        """Listan så som den blev, för AI:n."""
        plans = self.controller.pdf_list
        built = plans.rows(catalog)
        lines = ["Listan är öppen i QGIS. Användaren granskar den och trycker på Importera. Be användaren titta extra på raderna som ska "
                 "kontrolleras."]
        for number, item in enumerate(plans.items(catalog), 1):
            row = built.get(item)
            lines.append(f"{number}. {'importerad, ' if item.saved else ''}{item.outcome} | i pdf:en: {item.label} {item.text[:80]} | "
                         f"blir: {rows.describe(row) if row else 'går inte att importera än. ' + ' '.join(item.problems())}")
        return "\n".join(lines)

    # -- de importerade ---------------------------------------------------------------------------
    def _pdf_lines(self) -> list[str]:
        """De importerade bestämmelserna, i svaret från las_planen."""
        catalog = self.catalog()
        used = {rows.identity(r) for r in self.controller.all_rows()}
        built = self.controller.pdf_list.rows(catalog)
        lines = [f"pdf:{number} | {rows.describe(built[item])} | i pdf:en: {item.label or 'ingen beteckning'}"
                 f"{'' if rows.identity(built[item]) in used else ' | inte använd än'}"
                 for number, item in enumerate(self.controller.pdf_list.items(catalog), 1) if item.saved and item in built]
        return ["", "Importerade från pdf, att lägga på ytor:", *lines] if lines else []

    def _pdf_item(self, reference: str) -> Optional[Item]:
        kind, _, number = reference.partition(":")
        if kind != "pdf":
            return None
        items = self.controller.pdf_list.items(self.catalog())
        item = items[int(number) - 1] if number.isdecimal() and 1 <= int(number) <= len(items) else None
        if item is None or not item.saved or item.problems():
            raise ToolError(f"{reference} finns inte bland de importerade bestämmelserna. Läs planen igen.")
        return item
