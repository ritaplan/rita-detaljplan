"""Bestämmelser "inom användningsområdet" (t.ex. största byggnadsarea, e1) i ett kvarter som delas av egenskapsgränser.

En egenskapsgräns gäller fram till nästa egenskapsgräns av samma typ (Boverkets allmänna råd BFS 2020:6, 3.4). En yta över hela
kvarteret upphör alltså, läst på plankartan, där prickmarken börjar. Bestämmelsen läggs därför på varje del där det går att
bygga, tillsammans med delens egna (e1 h1), på samma sätt som en höjd. Orden "inom användningsområdet" säger vad andelen räknas
på, inte hur stor egenskapsytan ska vara: räkneområdet får ligga utanför egenskapsområdet (Boverket, Utnyttjandegrad).

  * Prickmark (ingen byggnad) och ringmark (bara under mark) får inte bestämmelsen.
  * Korsmark får den: komplementbyggnader får byggas där, och de räknas in i byggnadsarean.
  * En sekundär egenskapsgräns delar inte kvarteret: den får korsa vanliga utan att påverka det som de avgränsar.
  * Remsor smalare än ``MIN_WIDTH`` räknas inte som delar.

Modulen räknar bara; ``PlanController`` gör ändringarna och ``validation`` säger till när något inte stämmer."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Optional

from qgis.core import Qgis, QgsGeometry

from . import catalog as cat
from . import rules

MIN_WIDTH = 1.0  # meter: en smalare remsa är ingen del där det går att bygga
NOT_BUILDABLE = ("Marken får inte förses med byggnad/byggnadsverk",  # prickmark
                 "Marken får endast förses med byggnadsverk under mark")  # ringmark


def is_whole(row: dict) -> bool:
    return cat.is_whole_use_text(row.get("bestammelseformulering"))


@dataclass
class Item:
    """En egenskapsyta med sina bestämmelser."""
    fid: int
    geometry: QgsGeometry
    rows: list[dict] = field(default_factory=list)
    secondary: bool = False

    @property
    def blocked(self) -> bool:
        """Prickmark eller ringmark."""
        return any(row.get("symbol") in NOT_BUILDABLE for row in self.rows)

    @property
    def carries(self) -> bool:
        """Har någon bestämmelse som gäller hela användningsområdet."""
        return any(is_whole(row) for row in self.rows)

    @property
    def divisible(self) -> bool:
        """Har bara sådana bestämmelser. En sådan yta finns bara för deras skull och kan delas upp; en yta med egna
        bestämmelser har användaren ritat, och den lämnas som den är."""
        return bool(self.rows) and all(is_whole(row) for row in self.rows)

    @property
    def divides(self) -> bool:
        """Avgränsar en del av kvarteret: en vanlig egenskapsyta som har en bestämmelse."""
        return bool(self.rows) and not self.secondary


def overlaps(one: QgsGeometry, other: QgsGeometry) -> bool:
    return (one.boundingBox().intersects(other.boundingBox())
            and one.intersection(other).area() > rules.MIN_OVERLAP)


def _union(geometries: Iterable[QgsGeometry]) -> Optional[QgsGeometry]:
    geometries = list(geometries)
    return QgsGeometry.unaryUnion(geometries) if geometries else None


def buildable_parts(geometry: QgsGeometry) -> list[QgsGeometry]:
    """Ytans sammanhängande delar som är minst ``MIN_WIDTH`` breda någonstans, störst först."""
    if geometry.isNull() or geometry.isEmpty():
        return []
    parts = [part for part in geometry.asGeometryCollection()
             if part.type() == Qgis.GeometryType.Polygon and not part.buffer(-MIN_WIDTH / 2, 2).isEmpty()]
    return sorted(parts, key=lambda part: -part.area())


def free_parts(area: QgsGeometry, items: Iterable[Item]) -> list[QgsGeometry]:
    """Delarna av ``area`` som ingen av ytorna täcker."""
    return buildable_parts(rules.uncovered(area, _union(i.geometry for i in items if overlaps(i.geometry, area))))


def hosts(area: QgsGeometry, items: Iterable[Item]) -> list[Item]:
    """Ytorna i ``area`` som ska ha bestämmelsen själva: vanliga egenskapsytor där det går att bygga."""
    items = [i for i in items if i.divides and overlaps(i.geometry, area)]
    blocked = [i for i in items if i.blocked]
    return [i for i in items if not i.blocked and free_parts(i.geometry.intersection(area), blocked)]


def undivided(items: Iterable[Item]) -> list[tuple[Item, list[Item]]]:
    """Ytor med bara sådana bestämmelser som ligger under prickmark eller andra egenskapsytor, och de ytorna."""
    items = [i for i in items if i.divides]
    found = []
    for item in items:
        if item.divisible:
            over = [i for i in items if i is not item and not i.divisible and overlaps(i.geometry, item.geometry)]
            if over:
                found.append((item, over))
    return found


def missing_parts(use: QgsGeometry, items: Iterable[Item]) -> list[QgsGeometry]:
    """Byggbara delar av användningsytan som saknar bestämmelsen, när andra delar har den."""
    near = [i for i in items if i.rows and overlaps(i.geometry, use)]
    carrying = [i for i in near if i.carries and i.geometry.intersection(use).area() >= 0.5 * i.geometry.area()]
    if not carrying:
        return []
    return free_parts(use, [*carrying, *(i for i in near if i.blocked)])
