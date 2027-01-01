"""Bygger rita_detaljplan/data/dxf/mall.dxf: den tomma DXF-fil (AutoCAD 2007) som ``core.dxf`` fyller med planen.

En DXF-fil för AutoCAD behöver tabeller, layouter och ordlistor som inte har med planen att göra. De skapas här med
biblioteket ezdxf (MIT), så att pluginet inte behöver ha med det. Kör bara om mallen ska göras om::

    pip install ezdxf
    python tools/build_dxf_template.py

Platserna som ``core.dxf`` fyller i är kommentarer (gruppkod 999) med namnet inom @.
"""
from __future__ import annotations

import io
from pathlib import Path

import ezdxf

TARGET = Path(__file__).resolve().parent.parent / "rita_detaljplan" / "data" / "dxf" / "mall.dxf"
TABLES = ("LTYPE", "LAYER", "STYLE", "BLOCK_RECORD")
HEADER_KEPT = ("$ACADVER", "$DWGCODEPAGE", "$INSUNITS", "$MEASUREMENT")


def tags(text: str) -> list[tuple[str, str]]:
    lines = text.splitlines()
    return [(code.strip(), value) for code, value in zip(lines[::2], lines[1::2])]


def build() -> str:
    doc = ezdxf.new("R2007", setup=False, units=6)  # 6 = meter
    stream = io.StringIO()
    doc.write(stream)
    source = tags(stream.getvalue())
    result: list[tuple[str, str]] = []
    section = table = ""
    i = 0
    while i < len(source):
        code, value = source[i]
        following = source[i + 1][1] if i + 1 < len(source) else ""
        if (code, value) == ("0", "SECTION"):
            section = following
            result += source[i:i + 2]
            i += 2
            if section == "HEADER":  # bara det som behövs: resten får programmets standardvärden
                while source[i] != ("0", "ENDSEC"):
                    if source[i][0] == "9" and source[i][1] in HEADER_KEPT:
                        result += source[i:i + 2]
                    i += 1
                result.append(("999", "@HEADER@"))
            continue
        if (code, value) == ("0", "TABLE"):
            table = following
        if (code, value) == ("0", "ENDTAB") and table in TABLES:
            result.append(("999", f"@{table}@"))
        if (code, value) == ("0", "ENDSEC") and section in ("BLOCKS", "ENTITIES"):
            result.append(("999", f"@{section}@"))
        result.append((code, value))
        i += 1
    result = without_ezdxf_marks(result)
    return "".join(f"{code}\n{value}\n" for code, value in result)


def without_ezdxf_marks(source: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Utan ordlistan där ezdxf skriver tid och version: mallen ska bli likadan varje gång."""
    at = source.index(("3", "EZDXF_META"))
    handle = source[at + 1][1]
    groups: list[list[tuple[str, str]]] = []
    for tag in source[:at] + source[at + 2:]:
        if tag[0] == "0" or not groups:
            groups.append([])
        groups[-1].append(tag)
    return [tag for group in groups
            if not (group[0][1] in ("DICTIONARY", "DICTIONARYVAR") and (("5", handle) in group or ("330", handle) in group))
            and ("2", "EZDXF") not in group
            for tag in group]


if __name__ == "__main__":
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    TARGET.write_text(build(), encoding="utf-8", newline="\n")
    print(TARGET)
