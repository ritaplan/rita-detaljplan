"""Gör ikonerna för mörkt tema (``icons/dark``) av de ljusa: samma teckning, med färgerna utbytta.

Kör skriptet när en ikon har ändrats eller tillkommit. Ikonerna ritas med färgerna i ``COLOURS`` och ``KEEP``, så att de
hör ihop och syns i båda teman. Filen är gemensam för Rita Detaljplan och Rita Översiktsplan.

    python tools/build_dark_icons.py
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

COLOURS = {  # ljust tema -> mörkt tema
    "#2b3338": "#e8ecee",  # linjer
    "#ffffff": "#3d464c",  # papper: dokument, lådor, muspekare
    "#6b757b": "#aab4b9", "#e3e7e9": "#4a5358",  # grått
    "#2f6fb5": "#86bbf2", "#d3e6f8": "#34536f",  # blått
    "#23833f": "#74d793", "#dcf1e1": "#29503a",  # grönt
    "#c62828": "#ff948b", "#fadad7": "#653431",  # rött
    "#b3560b": "#f3aa66", "#fbe0c8": "#5f4128",  # orange
    "#0e6a5b": "#57c9b0",  # tagga planbeskrivning och bokmärken
    "#008a99": "#4fdbe8", "#d5f3f6": "#23525a",  # hjälpobjekt
    "#8a5200": "#ffe485",  # kanten på skölden med varningar
}
KEEP = {  # samma i båda: plankartans färger, det som ritas ovanpå dem och märkena i hörnet
    "#ffe485",  # Bostäder på plankartan
    "#f3cd57", "#b3a994", "#a9e09b", "#db9a8e",
    "#2b3339",  # linjer ovanpå gult
    "#2a8a48", "#fffffe",  # grönt märke med vitt tecken
}


def dark(svg: str) -> str:
    """Ikonen för mörkt tema. En färg som inte finns i paletten ger ett fel, så att ingen ikon blir osynlig."""
    unknown = set(re.findall(r"#[0-9a-fA-F]{3,8}\b", svg)) - set(COLOURS) - KEEP
    if unknown:
        raise ValueError(f"färger utanför paletten: {', '.join(sorted(unknown))}")
    return re.sub(r"#[0-9a-f]{6}", lambda m: COLOURS.get(m[0], m[0]), svg)


def icon_folder() -> Path:
    return next(ROOT.glob("rita_*/icons"))


def main() -> None:
    target = icon_folder() / "dark"
    target.mkdir(exist_ok=True)
    names = set()
    for path in sorted(icon_folder().glob("*.svg")):
        try:
            text = dark(path.read_text(encoding="utf-8"))
        except ValueError as exc:
            raise SystemExit(f"{path.name}: {exc}") from exc
        (target / path.name).write_text(text, encoding="utf-8", newline="\n")
        names.add(path.name)
    for path in target.glob("*.svg"):
        if path.name not in names:
            path.unlink()  # den ljusa ikonen finns inte längre
    print(f"{len(names)} ikoner i {target.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
