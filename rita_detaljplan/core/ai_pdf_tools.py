"""AI-assistentens verktyg för bestämmelser ur en pdf: AI-appen läser pdf:en och lämnar bestämmelserna i en lista, som
användaren granskar i QGIS (se ``core.pdf_list``)."""
from __future__ import annotations

import base64
from pathlib import Path
from typing import Callable, Optional

from . import bestammelse as bm
from . import codelists as cl
from . import corrections, old_plans, pdf_page, rows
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
            "fil": {**_TEXT, "description": "Namnet på pdf:en där raden står, om flera är valda. Annars den som anges i fil för hela listan, eller den som visades senast."},
            "sida": {"type": "number", "description": "Sidan där raden står. Ange sida och del när du har läst med visa_pdf: "
                                                      "användaren ser då bildutklippet bredvid raden."},
            "del": {"type": "array", "items": {"type": "number"},
                    "description": "Var på sidan, i procent som i visa_pdf: [vänster, överkant, höger, nederkant]. En snäv ruta runt texten "
                                   "eller, om värdet står på kartan, runt siffran."},
            "nummer": {"type": "number", "description": "Radens nummer i listan, om en rad ska ändras. Ange bara det som ändras."}},
            "additionalProperties": False}},
        "fil": {**_TEXT, "description": "Pdf:ens namn. Gäller de rader som inte har ett eget fil."},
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
        "fil": {**_TEXT, "description": "Namnet på en pdf eller inskannad bild (tif, png, jpg) som användaren har valt, eller hela sökvägen om användaren har angett den. "
                                       "Utelämna den annars."},
        "sida": {"type": "number", "description": "Sidans nummer, från 1."},
        "del": {"type": "array", "items": {"type": "number"},
                "description": "Delen som ska förstoras: [vänster, överkant, höger, nederkant] i procent av sidan, t.ex. [0, 0, 35, 52]. "
                               "Utelämna den för hela sidan."},
        "vrid": {"type": "number", "description": "90, 180 eller 270: vrider bilden medurs, om texten ligger ned. del räknas på "
                                                  "sidan innan den vrids."},
        "linjer": {**_TEXT, "enum": ["ja"], "description": "När sidan är inpassad med passa_in_karta: ritar lagrets linjer (röda) och planens ytor (blå) "
                                                           "ovanpå kartan, så att det syns om de ligger rätt."},
        "byt": {**_TEXT, "enum": ["ja"], "description": "Låter användaren välja fler eller andra pdf:er i QGIS."}},
        "required": [], "additionalProperties": False}}
AGAIN_TOOL = {
    "name": "las_siffror_igen",
    "description": "Andra läsningen av siffrorna i listan från pdf. Visar bildutklippet för en rad i taget, utan värdet. Läs siffrorna i "
                   "bilden som om du inte hade sett dem förut och anropa igen med dem, så får du nästa. Pluginet jämför med listan och "
                   "markerar raden om läsningarna skiljer sig. Kör det när listan är lämnad.",
    "input_schema": {"type": "object", "properties": {
        "nummer": {"type": "number", "description": "Raden du nyss såg. Utelämna den första gången."},
        "siffror": {"type": "array", "items": _TEXT, "description": "Alla siffror du ser i bilden som hör till raden, t.ex. [\"4,4\", \"7,6\"]. Tom "
                                                                 "lista om de inte går att läsa."}},
        "required": [], "additionalProperties": False}}
ERA_TOOL = {
    "name": "aldre_plan",
    "description": "Berättar hur planbestämmelser såg ut det år planen är från: var de står, vad bokstäver och tecken på kartan betydde, hur "
                   "kraven formulerades och vad man lätt missar. Anropa det innan du läser en plan från före 2015.",
    "input_schema": {"type": "object", "properties": {
        "ar": {"type": "number", "description": "Året planen upprättades, eller antogs om det andra inte går att läsa."}},
        "required": ["ar"], "additionalProperties": False}}
UNTRANSLATED_REASON = "eftersom ingen bestämmelse i dagens katalog betyder samma sak"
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


def _is_part(value) -> bool:
    return (isinstance(value, list) and len(value) == 4 and value[0] < value[2] and value[1] < value[3]
            if isinstance(value, list) and all(isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 100 for v in value) else False)


def _cells(part) -> set[tuple[int, int]]:
    """Rutorna på 5 procent vars mitt ligger i delen."""
    return {(x, y) for x in range(20) for y in range(20)
            if part[0] <= 5 * x + 2.5 <= part[2] and part[1] <= 5 * y + 2.5 <= part[3]}


def _unread(state: dict) -> list[tuple[int, int, int, int]]:
    return [tile for tile in state["tiles"] if len(_cells(tile) - state["cells"]) > 0.15 * len(_cells(tile))]


def _boxes(tiles) -> str:
    return ", ".join(str(list(tile)) for tile in tiles)


class PdfTools:
    """Del av ``ai_tools.PlanTools``."""
    pdf_path = ""  # pdf:en som visa_pdf visar
    pdf_shown = 1  # sidan som visades senast
    plan_year = 0  # året från aldre_plan

    @property
    def pdf_files(self) -> dict[str, str]:
        """Pdf:erna som användaren har valt eller angett: namn och sökväg."""
        return self.__dict__.setdefault("_pdf_files", {})

    @property
    def pdf_read(self) -> dict[tuple[str, int], dict]:
        """Per fil och sida: antal sidor, delarna kartan behöver läsas i och vilka rutor (5 procent) som har visats förstorade."""
        return self.__dict__.setdefault("_pdf_read", {})

    def _pick_pdf(self, paths: list[str]) -> None:
        for path in paths:
            self.pdf_files[Path(path).name] = path
        if paths:
            self.pdf_path = paths[0]

    def _aldre_plan(self, ar: float) -> Callable[[], str]:
        if ar != int(ar) or not 1800 <= ar <= 2100:
            raise ToolError("ar ska vara ett årtal, till exempel 1964.")
        self.plan_year = int(ar)
        self.did = f"Läste om planer från {int(ar)}"
        return lambda: old_plans.guide(int(ar))

    def _visa_pdf(self, fil: str = "", sida: float = 1, del_: Optional[list] = None, vrid: float = 0, byt: str = "",
                  linjer: str = "") -> Callable[[], str]:
        if fil in self.pdf_files and Path(self.pdf_files[fil]).is_file():
            self.pdf_path = self.pdf_files[fil]
        elif fil:
            # en nätverksadress från AI:n får QGIS att logga in på en främmande dator. En sådan fil väljer användaren själv
            if fil.replace("\\", "/").startswith("//"):
                raise ToolError("Filen ligger på en nätverksadress. Anropa visa_pdf utan fil, med byt \"ja\", så väljer användaren den i QGIS.")
            path = Path(fil).expanduser()
            if not path.is_absolute() or not pdf_page.readable(str(path)) or not path.is_file():
                raise ToolError(f"{fil} finns inte eller är ingen pdf eller bild (tif, png, jpg). Ange hela sökvägen, eller utelämna fil så väljer användaren i QGIS.")
            self._pick_pdf([str(path)])
        elif byt or not self.pdf_path or not Path(self.pdf_path).is_file():
            host = self._need_host()
            self.did = "Bad dig välja en pdf"
            return self._later(lambda: host.choose_pdf(self._pick_pdf), answer=lambda: "En filruta har öppnats i QGIS. Be användaren "
                               "välja pdf:en där och säga till i chatten. Står bestämmelserna i en egen handling kan användaren markera "
                               "båda filerna på en gång. Anropa sedan visa_pdf igen, utan fil.")
        part = del_ or [0, 0, 100, 100]
        if not _is_part(part) or part[2] - part[0] < 1 or part[3] - part[1] < 1:
            raise ToolError("del ska vara [vänster, överkant, höger, nederkant] i procent, 0 till 100, med minst 1 procent emellan.")
        if vrid not in (0, 90, 180, 270):
            raise ToolError("vrid ska vara 0, 90, 180 eller 270.")
        name = Path(self.pdf_path).name
        try:
            pages = pdf_page.page_count(self.pdf_path)
            if sida != int(sida) or not 1 <= sida <= pages:
                raise ToolError(f"{name} har {pages} {'sida' if pages == 1 else 'sidor'}.")
            draw = self._overlay(self.pdf_path, int(sida), part) if linjer else None
            data, size = pdf_page.render(self.pdf_path, int(sida), tuple(part), int(vrid), draw)
        except pdf_page.PdfError as exc:
            raise ToolError(str(exc)) from exc
        self.image = {"data": base64.b64encode(data).decode("ascii"), "mimeType": "image/jpeg"}
        self.pdf_shown = int(sida)
        whole = part == [0, 0, 100, 100]
        self.did = f"Läste sida {sida:g} i {name}" + ("" if whole else ", förstorad")
        answer = f"{name}, sida {sida:g} av {pages}, " + ("hela sidan." if whole else f"del {[round(v, 1) for v in part]}.")
        others = [other for other in self.pdf_files if other != name]
        if others and whole:
            answer += f" Användaren har också valt {', '.join(others)}."
        state = self.pdf_read.setdefault((self.pdf_path, int(sida)), {"pages": pages, "tiles": pdf_page.tiles(*size), "cells": set()})
        if whole:
            answer += " Är det en karta är den för förminskad för siffror. Läs den i förstorade delar: " + _boxes(state["tiles"]) + "."
        else:
            # en del som är större än de föreslagna räknas inte som läst: siffrorna är då för små
            widest = max(t[2] - t[0] for t in state["tiles"]) + 6, max(t[3] - t[1] for t in state["tiles"]) + 6
            if part[2] - part[0] <= widest[0] and part[3] - part[1] <= widest[1]:
                state["cells"] |= _cells(part)
            left = _unread(state)
            answer += f" Kvar att läsa förstorat, om det inte är tomt papper: {_boxes(left)}." if left else " Hela sidan är nu läst i förstorade delar."
            answer += " Går en siffra inte att läsa säkert: förstora bara den, i en del på ungefär 5 till 10 procent."
        if linjer:
            answer = (f"{name}, sida {sida:g}, del {[round(v, 1) for v in part]}. Rött är linjerna i lagret som kartan passades in mot, blått är "
                      "planens ytor. De ska ligga på kartans streck.")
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
                if fil in self.pdf_files and isinstance(data, dict) and "del" in data:
                    data = {"fil": fil, **data}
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
            right = (_is_part(value) if name == "del"
                     else isinstance(value, list) and all(isinstance(v, str) and len(v) <= MAX_TEXT for v in value) if kind == "array"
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
            new.entry, new.corrected = allowed.get(data["bestammelse"]), False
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
        if new.entry is not None and new.entry.tolkning:  # planens egen text och varför den inte är tolkad
            known = {"äldre bestämmelse": new.text, "orsak": UNTRANSLATED_REASON}
            new.values = [bm.VariableValue(v.variable, known[v.variable.name]) if not v.value and v.variable.name in known else v
                          for v in new.values]
        if "del" in data or "sida" in data:
            new.place = self._place(data)
        if {"varden", "bestammelse", "del", "sida"} & set(data):
            new.read_again = False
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
        return "\n".join(lines + self._pdf_doubts(catalog))

    def _pdf_doubts(self, catalog) -> list[str]:
        """Det som tyder på att något är missat eller fel läst. Pluginet jämför listan med sig själv: det läser inte pdf:en."""
        items = list(enumerate(self.controller.pdf_list.items(catalog), 1))
        doubts, covered = [], {}
        codes = {e.kod: e for e in catalog.search("", include_interpretation=True)}
        for _, item in items:
            covered.setdefault(item.text, set()).update([item.entry.underkategori or item.entry.kategori] if item.entry else [])
        told = set()
        for number, item in items:
            if item.saved:
                continue
            wrong = old_plans.unsupported(f"{item.label} {item.text}", old_plans.figures(v.value for v in item.values))
            if wrong:
                doubts.append(f"Rad {number}: {', '.join(wrong)} står inte i text. Läs siffran igen. Kommer den från kartan: skriv det i text.")
            strange = old_plans.odd(item.text, old_plans.figures(v.value for v in item.values))
            if strange:
                doubts.append(f"Rad {number}: {strange}. Läs siffran och decimaltecknet igen.")
            before = [i for i in corrections.chosen_before(item.text) if catalog.get(i) is not None]
            if before and not item.corrected and (item.entry is None or item.entry.id not in before):
                doubts.append(f"Rad {number}: för samma formulering valde användaren förra gången {' och '.join(before)}. Välj samma, om "
                              "inget i den här planen talar emot det.")
            found = old_plans.topics(item.text)
            if item.entry is None and found:
                doubts.append(f"Rad {number}: kan vara {' eller '.join(t.name for t in found)}. Sök med hela texten i sok_bestammelse.")
            elif len(found) > 1 and item.text not in told:
                told.add(item.text)
                missing = [t.name for t in found if not {codes[c].underkategori or codes[c].kategori for c in t.codes if c in codes}
                           & covered[item.text]]
                if missing:
                    doubts.append(f"Rad {number}: texten verkar också handla om {', '.join(missing)}. Är det ett eget krav ska det vara en egen rad.")
        if 0 < self.plan_year < old_plans.REGULATED:
            free = [str(n) for n, item in items if not item.saved and not item.corrected and item.entry is not None and self.free(item.entry)
                    and any(self.untold(e) and self._same_heading(e, item.entry) for e in codes.values())]
            if free:
                doubts.append(f"Rad {', '.join(free[:40])}: fritext är till för nya planer. Boverket rekommenderar tolkningsbestämmelsen under samma "
                              "rubrik. Byt, om inte användaren vill ha fritext.")
        if self.pdf_read:
            lost = [str(n) for n, item in items if not item.saved and item.place is None]
            if lost:
                doubts.append(f"Rad {', '.join(lost[:40])}: ange sida och del, så att användaren ser var det står.")
            if self._to_read_again():
                doubts.append("Siffrorna är bara lästa en gång. Anropa las_siffror_igen.")
        if 0 < self.plan_year < 1988:
            named = {t.name for _, item in items for t in old_plans.topics(item.text)}
            absent = [name for name in old_plans.USUAL if name not in named]
            if absent:
                doubts.append(f"Inget i listan handlar om {', '.join(absent)}. Titta efter det en gång till, men lägg bara till det som står i planen.")
        for (path, page), state in self.pdf_read.items():
            left = _unread(state) if state["cells"] else []
            if left:
                doubts.append(f"{Path(path).name}, sida {page}: inte läst förstorat i {_boxes(left)}.")
        for path in {path for path, _ in self.pdf_read}:
            pages = next(state["pages"] for (other, _), state in self.pdf_read.items() if other == path)
            unseen = [str(n) for n in range(1, pages + 1) if (path, n) not in self.pdf_read]
            if unseen:
                doubts.append(f"{Path(path).name}: sida {', '.join(unseen[:20])} är inte visad.")
        for name, path in self.pdf_files.items():
            if self.pdf_read and not any(path == other for other, _ in self.pdf_read):
                doubts.append(f"{name} är vald men inte läst.")
        return ["", "Kontrollera det här själv innan du säger att listan är klar, och rätta med nummer:", *doubts[:30]] if doubts else []

    def _place(self, data: dict) -> tuple:
        if "del" not in data or "sida" not in data:
            raise ToolError("ange både sida och del.")
        path = self.pdf_files.get(data["fil"], "") if data.get("fil") else self.pdf_path
        state = next((s for (other, _), s in self.pdf_read.items() if other == path), None)
        if state is None:
            raise ToolError("sida och del gäller en pdf som du har läst med visa_pdf. Ange dess namn i fil.")
        if data["sida"] != int(data["sida"]) or not 1 <= data["sida"] <= state["pages"]:
            raise ToolError(f"sidan finns inte: pdf:en har {state['pages']}.")
        return path, int(data["sida"]), tuple(data["del"])

    def _to_read_again(self) -> list[tuple[int, Item]]:
        return [(n, item) for n, item in enumerate(self.controller.pdf_list.items(self.catalog()), 1)
                if not item.saved and not item.read_again and item.place is not None and old_plans.figures(v.value for v in item.values)]

    def _las_siffror_igen(self, nummer: float = 0, siffror: Optional[list] = None) -> Callable[[], str]:
        said = ""
        if nummer:
            row = dict(self._to_read_again()).get(nummer)
            if row is None or siffror is None:
                raise ToolError("Ange numret på raden du nyss såg, och siffrorna i bilden.")
            seen = old_plans.numbers(" ".join(str(s) for s in siffror))
            differs = [f for f in old_plans.figures(v.value for v in row.values) if not old_plans.stated(f, seen | old_plans.shares(seen))]
            row.read_again = True
            if differs:
                row.check, row.chosen = True, False
                again = ", ".join(str(s) for s in siffror) or "inget läsbart"
                row.note = f"{row.note} Två läsningar gav olika siffror: {', '.join(differs)} och {again}.".strip()
                said = (f"Rad {nummer:g}: läsningarna skiljer sig ({', '.join(differs)} i listan). Raden är markerad för användaren. Förstora "
                        "siffran mer med visa_pdf. Ser du då säkert vad det står: rätta raden, men behåll texten i kontrollera. ")
        left = self._to_read_again()
        host = self._need_host()
        self.did = "Läste siffrorna i pdf:en en gång till"
        if not left:
            return self._later(host.show_pdf_list, answer=lambda: said + "Alla siffror som har en plats i pdf:en är nu lästa två gånger.")
        number, item = left[0]
        path, page, part = item.place
        try:
            data, _ = pdf_page.render(path, page, pdf_page.around(part))
        except pdf_page.PdfError as exc:
            raise ToolError(str(exc)) from exc
        self.image = {"data": base64.b64encode(data).decode("ascii"), "mimeType": "image/jpeg"}
        value = set(old_plans.figures(v.value for v in item.values))
        label = "" if value & set(old_plans.figures([item.label])) else item.label  # annars står svaret i frågan
        text = f"{said}Rad {number}, {len(left)} kvar. Vilka siffror i bilden hör till {label or 'raden'}? Gå inte efter minnet."
        return lambda: text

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
