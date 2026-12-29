"""AI-assistentens verktyg för bestämmelser ur en pdf: AI-appen läser pdf:en och lämnar bestämmelserna i en lista, som
användaren granskar i QGIS (se ``core.pdf_list``)."""
from __future__ import annotations

import base64
from pathlib import Path
from typing import Callable, Optional

from . import bestammelse as bm
from . import codelists as cl
from . import pdf_page, rows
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
PAGE_TOOL = {
    "name": "visa_pdf",
    "description": "Visar en sida ur en pdf på användarens dator som bild, hel eller en förstorad del. Använd det för plankartor: en pdf "
                   "som bifogats i chatten är så förminskad att små siffror blir fel. Utan fil visas den pdf som valdes senast, och är ingen "
                   "vald får användaren välja den i QGIS.",
    "input_schema": {"type": "object", "properties": {
        "fil": {**_TEXT, "description": "Hela sökvägen, om användaren har angett den. Utelämna den annars."},
        "sida": {"type": "number", "description": "Sidans nummer, från 1."},
        "del": {"type": "array", "items": {"type": "number"},
                "description": "Delen som ska förstoras: [vänster, överkant, höger, nederkant] i procent av sidan, t.ex. [0, 0, 35, 52]. "
                               "Utelämna den för hela sidan."},
        "vrid": {"type": "number", "description": "90, 180 eller 270: vrider bilden medurs, om texten ligger ned. del räknas på "
                                                  "sidan innan den vrids."},
        "byt": {**_TEXT, "enum": ["ja"], "description": "Låter användaren välja en annan pdf i QGIS."}},
        "required": [], "additionalProperties": False}}
PARTS = ("[0, 0, 36, 52], [32, 0, 68, 52], [64, 0, 100, 52], [0, 48, 36, 100], [32, 48, 68, 100] och [64, 48, 100, 100]",
         "[0, 0, 52, 36], [48, 0, 100, 36], [0, 32, 52, 68], [48, 32, 100, 68], [0, 64, 52, 100] och [48, 64, 100, 100]")
# Ord i äldre planer som katalogen inte har, och vad man söker på i stället. Det bygger på hur kommunerna själva har översatt
# planer från före 1988 i NGP. Används bara när ordet inte ger några träffar.
OLDER_WORDS = {
    "allmänt ändamål": ("annan kvartersmark",), "allmänna ändamål": ("annan kvartersmark",),
    "bostadsändamål": ("bostäder",), "handelsändamål": ("detaljhandel",), "industriändamål": ("industri", "verksamheter"),
    "småindustri": ("verksamheter", "industri"), "hantverk": ("verksamheter",), "samlingslokal": ("centrum",),
    "samlingsändamål": ("centrum",), "föreningslokal": ("centrum",), "kyrkligt": ("religiösa", "begravningsplats"),
    "parkeringsändamål": ("parkering",), "fordonsparkering": ("parkering",), "järnvägsändamål": ("järnväg",),
    "idrottsändamål": ("idrottsplats",), "byggnadshöjd": ("högsta höjd på byggnadsverk",),
    "gatuhöjd": ("markens höjd över nollplanet",), "väghöjd": ("markens höjd över nollplanet",),
    "taklutning": ("takvinkel",), "fristående": ("friliggande",),
    "sammanbygg": ("en- och tvåbostadshus", "placering av byggnadsverk"), "gårdsbyggnad": ("endast förses med", "annan utnyttjandegrad"),
    "uthus": ("endast förses med", "annan utnyttjandegrad"), "garage": ("endast förses med", "annan utnyttjandegrad"),
    "huvudbyggnad": ("annan utnyttjandegrad", "lägenhetsfördelning"), "tomtplats": ("fastighetsstorlek", "annan utnyttjandegrad"),
    "tomtstorlek": ("fastighetsstorlek",), "bebyggas": ("får inte förses med",), "korsprickning": ("endast förses med",),
    "prickning": ("får inte förses med",),
    "vindsinredning": ("byggnaders användning",), "ledningsområde": ("markreservat underjordiska ledningar",),
    "högspänning": ("markreservat luftledning",), "brandmur": ("annat utförande",), "skyddsområde": ("vegetation",),
}
_FIELDS = PDF_TOOL["input_schema"]["properties"]["bestammelser"]["items"]["properties"]


def newer_words(text: str) -> tuple[str, ...]:
    """Det man söker på i stället för ett ord som bara finns i äldre planer."""
    return next((new for old, new in OLDER_WORDS.items() if old in text.lower()), ())


class PdfTools:
    """Del av ``ai_tools.PlanTools``."""
    pdf_path = ""  # pdf:en som visa_pdf visar

    def _pick_pdf(self, path: str) -> None:
        if path:
            self.pdf_path = path

    def _visa_pdf(self, fil: str = "", sida: float = 1, del_: Optional[list] = None, vrid: float = 0, byt: str = "") -> Callable[[], str]:
        if fil:
            # en nätverksadress från AI:n får QGIS att logga in på en främmande dator. En sådan fil väljer användaren själv
            if fil.replace("\\", "/").startswith("//"):
                raise ToolError("Filen ligger på en nätverksadress. Anropa visa_pdf utan fil, med byt \"ja\", så väljer användaren den i QGIS.")
            path = Path(fil).expanduser()
            if not path.is_absolute() or path.suffix.lower() != ".pdf" or not path.is_file():
                raise ToolError(f"{fil} finns inte eller är ingen pdf. Ange hela sökvägen, eller utelämna fil så väljer användaren i QGIS.")
            self.pdf_path = str(path)
        elif byt or not self.pdf_path or not Path(self.pdf_path).is_file():
            host = self._need_host()
            self.did = "Bad dig välja en pdf"
            return self._later(lambda: host.choose_pdf(self._pick_pdf), answer=lambda: "En filruta har öppnats i QGIS. Be användaren "
                               "välja pdf:en där och säga till i chatten. Anropa sedan visa_pdf igen, utan fil.")
        part = del_ or [0, 0, 100, 100]
        if len(part) != 4 or any(isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 100 for v in part) \
                or part[2] - part[0] < 1 or part[3] - part[1] < 1:
            raise ToolError("del ska vara [vänster, överkant, höger, nederkant] i procent, 0 till 100, med minst 1 procent emellan.")
        if vrid not in (0, 90, 180, 270):
            raise ToolError("vrid ska vara 0, 90, 180 eller 270.")
        name = Path(self.pdf_path).name
        try:
            pages = pdf_page.page_count(self.pdf_path)
            if sida != int(sida) or not 1 <= sida <= pages:
                raise ToolError(f"{name} har {pages} {'sida' if pages == 1 else 'sidor'}.")
            data, wide = pdf_page.render(self.pdf_path, int(sida), tuple(part), int(vrid))
        except pdf_page.PdfError as exc:
            raise ToolError(str(exc)) from exc
        self.image = {"data": base64.b64encode(data).decode("ascii"), "mimeType": "image/jpeg"}
        whole = part == [0, 0, 100, 100]
        self.did = f"Läste sida {sida:g} i {name}" + ("" if whole else ", förstorad")
        answer = f"{name}, sida {sida:g} av {pages}, " + ("hela sidan." if whole else f"del {[round(v, 1) for v in part]}.")
        if whole:
            answer += (" Är det en karta är den för förminskad för siffror. Läs den i förstorade delar: "
                       f"{PARTS[0] if wide else PARTS[1]}. Ta mindre delar där texten är liten.")
        return lambda: answer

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
