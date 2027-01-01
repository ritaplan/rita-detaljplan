"""Skriver en DXF-fil (AutoCAD 2007, AC1021) med lager, linjetyper, block, fyllda ytor och texter. Ren Python, utan QGIS.

Filen byggs av en tom mall (``data/dxf/mall.dxf``, se ``tools/build_dxf_template.py``) som fylls med det som ritats. Formatet är
valt för att det är det äldsta som är i UTF-8 (å, ä och ö i lagernamn) och har fria färger, så att även äldre
CAD-program kan läsa filen.

Mönster (prickmark, korsmark) ritas med block och inte som skraffering: LibreCAD och QCAD läser bara ett mönsters namn och
letar efter det bland sina egna, så ett eget mönster försvinner där.

Alla mått är i ritningens enhet, meter. Linjetyper och mönster har sina mått inbyggda, så de ser rätt ut utan att någon
skala behöver ställas in i CAD-programmet. Linjebredder är i millimeter på papper, som i alla CAD-program.
"""
from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Iterable, Iterator, Optional, Sequence

TEMPLATE = Path(__file__).resolve().parent.parent / "data" / "dxf" / "mall.dxf"
MODEL_SPACE, LAYER_TABLE, LTYPE_TABLE, STYLE_TABLE, BLOCK_TABLE = "17", "1", "2", "5", "9"  # handtag i mallen
PLOT_STYLE, MATERIAL = "13", "21"
FIRST_HANDLE = 0x1000  # mallens egna handtag är lägre
LINEWEIGHTS = (0, 5, 9, 13, 15, 18, 20, 25, 30, 35, 40, 50, 53, 60, 70, 80, 90, 100, 106, 120, 140, 158, 200, 211)
BLACK = (0, 0, 0)
CONTINUOUS = "Continuous"
ROW_SIZES = (64, 16, 4, 1)
SUBSCRIPTS = str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789")

Point = tuple[float, float]
Colour = tuple[int, int, int]


def number(value: float) -> str:
    text = f"{value:.10f}".rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def layer_name(text: str) -> str:
    """Ett giltigt lagernamn: några tecken är förbjudna i DXF."""
    allowed = "".join("-" if c < " " or c in '<>/\\":;?*|=,`' else c for c in text)
    return re.sub(r"\s+", " ", allowed).strip()[:200] or "0"


def lineweight(mm: float) -> int:
    """Närmaste tillåtna linjebredd, i hundradels millimeter."""
    return min(LINEWEIGHTS, key=lambda w: abs(w - mm * 100))


def mtext(text: str) -> str:
    """Texten som MTEXT: radbrytningar, och nedsänkta siffror (e₁) som riktigt nedsänkta siffror. Tecknen ₀–₉ finns inte i
    alla typsnitt."""
    escaped = text.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")
    escaped = re.sub("[₀-₉]+", lambda m: "{\\H0.7x;\\S^ " + m[0].translate(SUBSCRIPTS) + ";}", escaped)
    escaped = escaped.replace("\n", "\\P").replace("\t", " ")
    return "".join(c for c in escaped if c >= " ")  # styrtecken får inte finnas i filen


def _aci(colour: Colour) -> int:
    """Färgnumret för program som inte läser den fria färgen: svart blir 7 (svart på ljus och vitt på mörk bakgrund)."""
    named = {7: (0, 0, 0), 1: (255, 0, 0), 2: (255, 255, 0), 3: (0, 255, 0), 4: (0, 255, 255), 5: (0, 0, 255), 6: (255, 0, 255),
             8: (128, 128, 128), 9: (192, 192, 192), 11: (255, 127, 127), 31: (255, 191, 127), 33: (165, 124, 82),
             41: (255, 223, 127), 51: (255, 255, 127), 71: (191, 255, 127), 91: (127, 255, 127), 131: (127, 255, 255),
             151: (127, 191, 255), 191: (191, 127, 255), 231: (255, 127, 191), 254: (204, 204, 204)}
    return min(named, key=lambda index: sum((a - b) ** 2 for a, b in zip(named[index], colour)))


class Drawing:
    def __init__(self):
        self._next = FIRST_HANDLE
        self._parts: dict[str, list[str]] = {name: [] for name in
                                             ("LTYPE", "LAYER", "STYLE", "BLOCK_RECORD", "BLOCKS", "ENTITIES")}
        self._target = self._parts["ENTITIES"]
        self._owner = MODEL_SPACE
        self._layers: dict[str, Colour] = {}
        self._names: set[str] = set()  # linjetyper, typsnitt och block som finns
        self._box: Optional[list[float]] = None
        self.objects = 0

    # -- grund ------------------------------------------------------------------------
    def _handle(self) -> str:
        self._next += 1
        return f"{self._next:X}"

    @staticmethod
    def _tags(target: list[str], *pairs) -> None:
        for code, value in pairs:
            target.append(f"{code}\n{number(value) if isinstance(value, float) else value}\n")

    def _once(self, kind: str, name: str) -> bool:
        new = (kind, name) not in self._names
        self._names.add((kind, name))
        return new

    def _entity(self, kind: str, layer: str, subclass: str, *pairs, colour: Optional[Colour] = None) -> None:
        extra = []
        if colour is not None and colour != self._layers.get(layer):
            extra = self._colour(colour)
        self._tags(self._target, (0, kind), (5, self._handle()), (330, self._owner), (100, "AcDbEntity"), (8, layer), *extra,
                   (100, subclass), *pairs)
        self.objects += self._owner == MODEL_SPACE

    @staticmethod
    def _colour(colour: Colour) -> list[tuple]:
        pairs = [(62, _aci(colour))]
        if colour != BLACK:  # svart lämnas som färg 7, så att det syns även på mörk bakgrund
            pairs.append((420, colour[0] << 16 | colour[1] << 8 | colour[2]))
        return pairs

    def _grow(self, points: Iterable[Point]) -> None:
        if self._owner != MODEL_SPACE:
            return
        for x, y in points:
            box = self._box = self._box or [x, y, x, y]
            box[0], box[1], box[2], box[3] = min(box[0], x), min(box[1], y), max(box[2], x), max(box[3], y)

    # -- tabeller ---------------------------------------------------------------------
    def layer(self, name: str, colour: Colour = BLACK, linetype: str = CONTINUOUS, width_mm: Optional[float] = None) -> str:
        """Lägger till lagret om det inte finns och returnerar dess namn. Objekten ärver lagrets färg, linjetyp och bredd."""
        name = layer_name(name)
        if name in self._layers:
            return name
        self._layers[name] = colour
        self._tags(self._parts["LAYER"], (0, "LAYER"), (5, self._handle()), (330, LAYER_TABLE),
                   (100, "AcDbSymbolTableRecord"), (100, "AcDbLayerTableRecord"), (2, name), (70, 0), *self._colour(colour),
                   (6, linetype), (370, -3 if width_mm is None else lineweight(width_mm)), (390, PLOT_STYLE), (347, MATERIAL))
        return name

    def linetype(self, name: str, pattern: Sequence[float], description: str = "") -> str:
        """En streckad linjetyp: omväxlande streck och luckor, i meter, med början på ett streck."""
        if self._once("LTYPE", name):
            self._tags(self._parts["LTYPE"], (0, "LTYPE"), (5, self._handle()), (330, LTYPE_TABLE),
                       (100, "AcDbSymbolTableRecord"), (100, "AcDbLinetypeTableRecord"), (2, name), (70, 0), (3, description),
                       (72, 65), (73, len(pattern)), (40, float(sum(pattern))))
            for index, length in enumerate(pattern):
                self._tags(self._parts["LTYPE"], (49, float(-length if index % 2 else length)), (74, 0))
        return name

    def style(self, name: str, font: str) -> str:
        if self._once("STYLE", name):
            self._tags(self._parts["STYLE"], (0, "STYLE"), (5, self._handle()), (330, STYLE_TABLE),
                       (100, "AcDbSymbolTableRecord"), (100, "AcDbTextStyleTableRecord"), (2, name), (70, 0), (40, 0.0),
                       (41, 1.0), (50, 0.0), (71, 0), (42, 2.5), (3, font), (4, ""))
        return name

    def block(self, name: str, draw) -> str:
        """Ett block, ritat av ``draw(self)`` runt origo. Det som ritas på lager 0 får det lagers utseende där blocket sätts in."""
        if not self._once("BLOCK", name):
            return name
        record = self._handle()
        self._tags(self._parts["BLOCK_RECORD"], (0, "BLOCK_RECORD"), (5, record), (330, BLOCK_TABLE),
                   (100, "AcDbSymbolTableRecord"), (100, "AcDbBlockTableRecord"), (2, name), (340, 0), (70, 6), (280, 1),
                   (281, 0))
        previous = self._target, self._owner
        self._target, self._owner = [], record  # eget utrymme: ``draw`` kan i sin tur skapa block
        self._tags(self._target, (0, "BLOCK"), (5, self._handle()), (330, record), (100, "AcDbEntity"), (8, "0"),
                   (100, "AcDbBlockBegin"), (2, name), (70, 0), (10, 0.0), (20, 0.0), (30, 0.0), (3, name), (1, ""))
        draw(self)
        self._tags(self._target, (0, "ENDBLK"), (5, self._handle()), (330, record), (100, "AcDbEntity"), (8, "0"),
                   (100, "AcDbBlockEnd"))
        self._parts["BLOCKS"] += self._target
        self._target, self._owner = previous
        return name

    # -- objekt -----------------------------------------------------------------------
    def polyline(self, layer: str, points: Sequence[Point], closed: bool = False, bulges: Sequence[float] = (),
                 width_mm: Optional[float] = None, colour: Optional[Colour] = None) -> None:
        """En polylinje. Linjetypens streck löper genom brytpunkterna i stället för att börja om. ``bulges``: bågar."""
        pairs: list[tuple] = [(90, len(points)), (70, 128 | int(closed))]
        for index, (x, y) in enumerate(points):
            pairs += [(10, float(x)), (20, float(y))]
            if bulges and bulges[index]:
                pairs.append((42, float(bulges[index])))
        weight = [] if width_mm is None else [(370, lineweight(width_mm))]
        at = len(self._target)
        self._entity("LWPOLYLINE", layer, "AcDbPolyline", *pairs, colour=colour)
        if weight:  # hör till AcDbEntity, före AcDbPolyline
            marker = self._target.index("100\nAcDbPolyline\n", at)
            self._target[marker:marker] = [f"{code}\n{value}\n" for code, value in weight]
        self._grow(points)

    def insert(self, layer: str, block: str, at: Point, rotation: float = 0.0) -> None:
        self._entity("INSERT", layer, "AcDbBlockReference", (2, block), (10, float(at[0])), (20, float(at[1])), (30, 0.0),
                     (50, float(rotation % 360)))
        self._grow([at])

    def text(self, layer: str, text: str, at: Point, height: float, style: str, rotation: float = 0.0,
             attachment: int = 5) -> None:
        """Text som MTEXT. ``height`` är versalhöjden i meter, ``attachment`` 5 = centrerad på punkten, 7 = nedre vänster."""
        content = mtext(text)
        chunks = [content[i:i + 250] for i in range(0, len(content), 250)]
        self._entity("MTEXT", layer, "AcDbMText", (10, float(at[0])), (20, float(at[1])), (30, 0.0), (40, float(height)),
                     (41, 0.0), (71, attachment), (72, 5), *((3, chunk) for chunk in chunks[:-1]),
                     (1, chunks[-1] if chunks else ""), (7, style), (50, float(rotation % 360)))
        self._grow([at])

    def fill(self, layer: str, rings: Sequence[Sequence[Point]], bulges: Sequence[Sequence[float]] = (),
             colour: Optional[Colour] = None) -> None:
        """En fylld yta. ``rings``: alla ringar, även hålen: det som ligger innanför ett udda antal ringar fylls."""
        pairs: list[tuple] = [(10, 0.0), (20, 0.0), (30, 0.0), (210, 0.0), (220, 0.0), (230, 1.0), (2, "SOLID"),
                              (70, 1), (71, 0), (91, len(rings))]
        for number_, ring in enumerate(rings):
            points = list(ring[:-1] if len(ring) > 1 and tuple(ring[0]) == tuple(ring[-1]) else ring)
            arcs = bulges[number_] if bulges else ()
            pairs += [(92, 3 if number_ == 0 else 2), (72, int(bool(arcs))), (73, 1), (93, len(points))]
            for index, (x, y) in enumerate(points):
                pairs += [(10, float(x)), (20, float(y))]
                if arcs:
                    pairs.append((42, float(arcs[index])))
            pairs.append((97, 0))
            self._grow(points)
        pairs += [(75, 0), (76, 1), (98, 0)]
        self._entity("HATCH", layer, "AcDbHatch", *pairs, colour=colour)

    def row(self, layer: str, block: str, at: Point, count: int, step: float) -> None:
        """``count`` stycken av ett block i en vågrät rad. Långa rader byggs av block med 64, 16 och 4 stycken, så att en yta
        med tusentals prickar ändå blir få objekt."""
        x, size = at[0], ROW_SIZES[0]
        while count:
            while size > count:
                size //= 4
            self.insert(layer, self._row_block(block, size, step), (x, at[1]))
            x, count = x + size * step, count - size

    def _row_block(self, block: str, size: int, step: float) -> str:
        if size == 1:
            return block
        smaller = self._row_block(block, size // 4, step)
        return self.block(f"{block}_X{size}", lambda d: [d.insert("0", smaller, (i * size // 4 * step, 0.0))
                                                         for i in range(4)])

    # -- filen ------------------------------------------------------------------------
    def content(self) -> str:
        x0, y0, x1, y1 = self._box or (0.0, 0.0, 1.0, 1.0)
        header: list[str] = []
        self._tags(header, (9, "$EXTMIN"), (10, float(x0)), (20, float(y0)), (30, 0.0), (9, "$EXTMAX"), (10, float(x1)),
                   (20, float(y1)), (30, 0.0), (9, "$LTSCALE"), (40, 1.0), (9, "$CELTSCALE"), (40, 1.0),
                   (9, "$PSLTSCALE"), (70, 0), (9, "$LWDISPLAY"), (290, 1), (9, "$HANDSEED"), (5, f"{self._next + 1:X}"))
        text = TEMPLATE.read_text(encoding="utf-8")
        for name, part in {"HEADER": header, **self._parts}.items():
            text = text.replace(f"999\n@{name}@\n", "".join(part))
        # hela ritningen i vyn när filen öppnas
        centre = f"12\n{number((x0 + x1) / 2)}\n22\n{number((y0 + y1) / 2)}\n"
        text = text.replace("12\n0.0\n22\n0.0\n", centre, 1)
        return text.replace("\n40\n1000.0\n41\n1.34\n", f"\n40\n{number(max(y1 - y0, (x1 - x0) / 1.34, 1.0) * 1.1)}\n41\n1.34\n", 1)

    def save(self, path: Path) -> None:
        Path(path).write_text(self.content(), encoding="utf-8", newline="\r\n")


# -- mönster -------------------------------------------------------------------------------
def rows(rings: Sequence[Sequence[Point]], spacing: float, start: float) -> Iterator[tuple[int, float, float, float]]:
    """Skär en yta med vågräta linjer: (linjens nummer, y, x där linjen går in i ytan, x där den går ut). ``start``: y för
    linje noll. Hål räknas bort: en linje genom ett hål ger två bitar."""
    edges = [(a, b) for ring in rings for a, b in zip(ring, [*ring[1:], ring[0]]) if a[1] != b[1]]
    if not edges:
        return
    crossings: dict[int, list[float]] = {}
    for (x0, y0), (x1, y1) in edges:
        low, high = min(y0, y1), max(y0, y1)
        for index in range(math.ceil((low - start) / spacing), math.ceil((high - start) / spacing)):
            y = start + index * spacing  # low <= y < high: en linje genom ett hörn räknas en gång
            crossings.setdefault(index, []).append(x0 + (y - y0) / (y1 - y0) * (x1 - x0))
    for index, found in sorted(crossings.items()):
        found.sort()
        for left, right in zip(found[::2], found[1::2]):
            yield index, start + index * spacing, left, right
