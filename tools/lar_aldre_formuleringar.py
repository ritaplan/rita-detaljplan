"""Räknar hur kommunerna i NGP har översatt formuleringar ur planer till och med 2020 till planbestämmelsekatalogen, och skriver
``rita_detaljplan/data/aldre_formuleringar.json`` som AI-assistenten slår upp i.

    python tools/lar_aldre_formuleringar.py <zip eller mapp med planer> [fler …]          # skriver datafilen
    python tools/lar_aldre_formuleringar.py --prova <zip eller mapp med planer> [fler …]   # hur ofta förslagen stämmer

Bara formuleringar som minst två kommuner har använt tas med, utan siffror och områdesbokstäver, så inget ur en enskild plan
följer med. Planerna checkas inte in. Ingen QGIS behövs."""
from __future__ import annotations

import importlib.util
import json
import sys
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "rita_detaljplan" / "data"
LAST_YEAR = 2020  # därefter är planerna skrivna med katalogens egna formuleringar
LATER = ("saknas", "tolkad", "tolkning")  # ord i texter som är skrivna när planen digitaliserades, inte i planen

# Boverkets förklarande text, inklistrad som om den vore planens egen formulering
HANDBOOK = ("genom att det är tillåtet att", "bebyggelsens utformning kan påverkas", "utformningen av allmän plats skall anges",
            "där husen kan placeras fritt", "är en generell bestämmelse som", "är avsedd främst för", "är avsett främst för",
            "kan i mindre omfattning inrymma")


def _module():
    """old_plans utan QGIS: paketet själv importerar QGIS."""
    spec = importlib.util.spec_from_file_location("old_plans", ROOT / "rita_detaljplan" / "core" / "old_plans.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


old_plans = _module()


def files(source: Path):
    if source.is_dir():
        yield from (p.read_bytes() for p in sorted(source.rglob("*.json")) if not p.name.endswith(".ref.json"))
        return
    with zipfile.ZipFile(source) as archive:
        for name in sorted(archive.namelist()):
            if name.endswith(".json") and not name.endswith(".ref.json"):
                yield archive.read(name)


def current_codes() -> dict[str, set[str]]:
    """Katalogens id -> koden som gäller i dag; en utgången post följs till sina ersättare."""
    entries = {e["id"]: e for e in json.loads((DATA / "planbestammelsekatalog.json").read_text(encoding="utf-8"))["entries"]}

    def follow(entry_id: str, depth: int = 0) -> set[str]:
        entry = entries.get(entry_id)
        if entry is None or depth > 6:
            return set()
        if not entry.get("slutar_galla"):
            return {entry["kod"]}
        return {kod for other in entry.get("ersatts_av", []) for kod in follow(other, depth + 1)}
    return {entry_id: follow(entry_id) for entry_id in entries}


def pairs(sources: list[Path]):
    """(plan, kommun, ursprunglig formulering, koder) för varje bestämmelse där kommunen har angett den ursprungliga texten."""
    codes, plans = current_codes(), set()
    for source in sources:
        for raw in files(source):
            try:
                found = [f["properties"] for f in json.loads(raw.decode("utf-8-sig"))["features"]]
                plan = next(p for p in found if p["feature:typ"] == "detaljplan")
            except (ValueError, KeyError, StopIteration, TypeError):
                continue
            decided = [str(d)[:4] for b in plan.get("beslutsinformation") or [] for d in b.get("datumLagakraft") or [] if d]
            if plan["objektidentitet"] in plans or not decided or not decided[0].isdigit() or not 1850 < int(min(decided)) <= LAST_YEAR:
                continue
            plans.add(plan["objektidentitet"])
            seen = set()
            for p in found:
                text = " ".join((p.get("ursprungligBestammelseformulering") or "").split())
                chosen = codes.get(p.get("planbestammelsekatalogreferens"), set())
                if not text or text == p.get("bestammelseformulering") or not chosen or any(word in text.lower() for word in LATER + HANDBOOK) or (text, *chosen) in seen:
                    continue
                seen.add((text, *chosen))
                yield plan["objektidentitet"], plan.get("kommun"), text, chosen


def learn(found) -> dict[str, list]:
    users, choices = defaultdict(set), defaultdict(lambda: defaultdict(set))
    for _, municipality, text, chosen in found:
        key = old_plans.normalise(text)
        if 1 < len(key.split()) and len(key) <= 260:
            users[key].add(municipality)
            for kod in chosen:
                choices[key][kod].add(municipality)
    result = {}
    for key in sorted((k for k in users if len(users[k]) >= 2), key=lambda k: (-len(users[k]), k)):
        ranked = sorted(((kod, len(who)) for kod, who in choices[key].items()), key=lambda c: (-c[1], c[0]))
        result[key] = [[kod, count] for kod, count in ranked if count > 1 or ranked[0][1] < 3][:4]  # ett udda val räknas inte mot många
    return result


def main(arguments: list[str]) -> None:
    trial = "--prova" in arguments
    found = list(pairs([Path(a) for a in arguments if a != "--prova"]))
    print(f"{len(found)} formuleringar ur {len({f[0] for f in found})} planer i {len({f[1] for f in found})} kommuner")
    if not trial:
        learned = learn(found)
        rows = ",\n".join(f"{json.dumps(k, ensure_ascii=False)}: {json.dumps(v)}" for k, v in learned.items())
        text = (f'{{"planer": {len({f[0] for f in found})}, "kommuner": {len({f[1] for f in found})}, "formuleringar": {{\n{rows}\n}}}}')
        (DATA / "aldre_formuleringar.json").write_text(text + "\n", encoding="utf-8", newline="\n")
        print(f"{len(learned)} formuleringar som minst två kommuner har använt")
        return
    # en kommun i taget hålls utanför, så att den inte prövas mot sina egna val
    right, suggested, known, misses = 0, 0, 0, Counter()
    municipalities = sorted({f[1] or "" for f in found})
    for part in range(5):
        held = set(municipalities[part::5])
        learned = learn(f for f in found if (f[1] or "") not in held)
        for _, municipality, text, chosen in found:
            if (municipality or "") not in held:
                continue
            match = old_plans.closest(text, learned)
            codes = {c[0] for c in learned[match]} if match else set()
            known += bool(match)
            codes |= {c for topic in old_plans.topics(text) for c in topic.codes}
            suggested += bool(codes)
            right += bool(codes & chosen)
            if not codes & chosen:
                misses[f"{sorted(chosen)[0]} < {old_plans.normalise(text)[:110]}"] += 1
    total = max(1, len(found))
    print(f"rätt post bland förslagen: {right} ({right / total:.1%}), något förslag: {suggested} ({suggested / total:.1%}), "
          f"formuleringen känd från en annan kommun: {known} ({known / total:.1%})")
    for text, count in misses.most_common(60):
        print(count, text)


if __name__ == "__main__":
    main(sys.argv[1:])
